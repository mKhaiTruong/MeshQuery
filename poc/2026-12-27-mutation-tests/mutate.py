"""Break one spot of a module at a time and see whether its tests notice. $0, nothing under ``src/`` is written.

    python mutate.py --module src.agents.typed_answers --tests tests/test_agents tests/test_services --workers 6

First one unbroken run notes which tests call which function; a mutant then runs only the tests that call its function. Each worker imports the app once, then swaps ``__code__`` of the mutated function in memory and reruns the tests in the same process
(mutmut needs ``fork``, which Windows does not have). Limits: only code inside functions, so module level regexes are not covered.
A mutant that makes one test hang for ``--timeout`` seconds is ended and counts as noticed. Exit 1 when a mutant survives.
"""

import argparse
import ast
import contextlib
import copy
import importlib
import inspect
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import CodeType, FunctionType
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
_SWAP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.In: ast.NotIn,
         ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.And: ast.Or, ast.Or: ast.And, ast.Add: ast.Sub, ast.Sub: ast.Add}


def _skipped(node: ast.AST) -> bool:
    """Log lines and docstrings: nobody's answer depends on them."""
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
        return True
    return isinstance(node, ast.Call) and ast.unparse(node.func).startswith(("logger.", "MONITOR."))


def _variants(node: ast.AST) -> Iterator[tuple[str, ast.AST]]:
    """Every way to break ``node``: a short name and the node to put in its place."""
    if isinstance(node, ast.Compare):
        for i, op in enumerate(node.ops):
            if new := _SWAP.get(type(op)):
                out = copy.deepcopy(node)
                out.ops[i] = new()
                yield f"{type(op).__name__} -> {new.__name__}", out
    elif isinstance(node, ast.BoolOp):
        out = copy.deepcopy(node)
        out.op = _SWAP[type(node.op)]()
        yield f"{type(node.op).__name__} -> {type(out.op).__name__}", out
        for i, value in enumerate(node.values):
            out = copy.deepcopy(node)
            del out.values[i]
            yield f"drop `{ast.unparse(value)[:70]}`", out if len(out.values) > 1 else out.values[0]
    elif isinstance(node, ast.BinOp) and type(node.op) in _SWAP:
        out = copy.deepcopy(node)
        out.op = _SWAP[type(node.op)]()
        yield f"{type(node.op).__name__} -> {type(out.op).__name__}", out
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield "drop not", node.operand
    elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
        yield f"{node.value} -> {not node.value}", ast.Constant(not node.value)
    elif isinstance(node, ast.Constant) and isinstance(node.value, int):
        yield f"{node.value} -> {node.value + 1}", ast.Constant(node.value + 1)
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield f"{node.value[:40]!r} -> 'XX…'", ast.Constant("XX" + node.value)
    elif isinstance(node, ast.Return) and node.value is not None and not (isinstance(node.value, ast.Constant) and node.value.value is None):
        yield "return None", ast.Return(ast.Constant(None))
    elif isinstance(node, ast.If):
        yield "never enter the if", ast.If(ast.Constant(False), node.body, node.orelse)


def _spots(node: ast.AST, path: tuple = ()) -> Iterator[tuple[tuple, ast.AST]]:
    """Every node below ``node`` that may be broken, with the way to reach it."""
    for name, value in ast.iter_fields(node):
        if name in {"annotation", "returns", "args", "decorator_list"} and not isinstance(node, ast.Call):
            continue
        for index, child in enumerate(value) if isinstance(value, list) else [(None, value)]:
            if isinstance(child, ast.AST) and not _skipped(child) and not isinstance(child, ast.JoinedStr):
                yield (*path, (name, index)), child
                yield from _spots(child, (*path, (name, index)))


def _functions(tree: ast.Module) -> Iterator[tuple[str, tuple, ast.AST]]:
    for i, node in enumerate(tree.body):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield node.name, (("body", i),), node
        elif isinstance(node, ast.ClassDef):
            for j, item in enumerate(node.body):
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                    yield f"{node.name}.{item.name}", (("body", i), ("body", j)), item


def mutants(source: str) -> list[dict]:
    """Every mutant of a module, in a fixed order."""
    out = []
    for name, base, function in _functions(ast.parse(source)):
        for path, node in _spots(function, base):
            for what, new in _variants(node):
                out.append({"id": len(out), "function": name, "line": getattr(node, "lineno", function.lineno), "what": what, "path": path, "new": new})
    return out


def _mutated_code(source: str, filename: str, mutant: dict) -> CodeType:
    tree = ast.parse(source)
    node = tree
    for name, index in mutant["path"][:-1]:
        node = getattr(node, name) if index is None else getattr(node, name)[index]
    name, index = mutant["path"][-1]
    old = getattr(node, name) if index is None else getattr(node, name)[index]
    new = ast.copy_location(copy.deepcopy(mutant["new"]), old)
    if index is None:
        setattr(node, name, new)
    else:
        getattr(node, name)[index] = new
    code = compile(ast.fix_missing_locations(tree), filename, "exec")
    for part in mutant["function"].split("."):
        code = next(c for c in code.co_consts if isinstance(c, CodeType) and c.co_name == part)
    return code


def _target(module: object, name: str) -> FunctionType:
    for part in name.split("."):
        module = inspect.getattr_static(module, part)
    return inspect.unwrap(getattr(module, "__func__", module))


# --- which test calls which function: this file is also a pytest plugin (``-p mutate``) for that one run ---


def pytest_runtest_protocol(item: Any) -> None:
    """Note every function of the module that runs during one test, fixtures included."""
    watched, seen = os.environ.get("MUTATE_FILE"), set()
    if not watched:
        return
    names: dict[str, bool] = {}

    def trace(frame: Any, event: str, _arg: object) -> None:
        file = frame.f_code.co_filename
        if file not in names:
            names[file] = os.path.normcase(file) == watched
        if names[file]:
            seen.add(frame.f_code.co_qualname)

    item.mutate_seen = seen
    threading.settrace(trace)
    sys.settrace(trace)


def pytest_runtest_logfinish(nodeid: str) -> None:
    """Stop watching after each test."""
    sys.settrace(None)
    threading.settrace(None)  # type: ignore[arg-type]


def pytest_runtest_teardown(item: Any, nextitem: object) -> None:
    """Write down what the test called (setup + call; what only teardown calls is not a check)."""
    if seen := getattr(item, "mutate_seen", None):
        with Path(os.environ["MUTATE_OUT"], f"calls_{os.getpid()}.jsonl").open("a", encoding="utf-8") as out:
            out.write(json.dumps([item.nodeid, sorted(seen)]) + "\n")


def find_tests(module_file: Path, tests: list[str], workers: int, folder: str, env: dict[str, str]) -> dict[str, list[str]]:
    """Run ``tests`` once, unbroken, and return the tests that call each function; empty when they are not green."""
    env = env | {"MUTATE_FILE": os.path.normcase(module_file), "MUTATE_OUT": folder, "PYTHONPATH": str(Path(__file__).parent)}
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "mutate", "-n", str(workers), "--dist", "worksteal", *tests]
    ran = subprocess.run(command, cwd=ROOT, env=env, check=False, capture_output=True, text=True, encoding="utf-8")
    if ran.returncode:
        print(ran.stdout[-1500:])
        return {}
    calls: dict[str, list[str]] = {}
    for file in Path(folder).glob("calls_*.jsonl"):
        for line in file.read_text(encoding="utf-8").splitlines():
            test, names = json.loads(line)
            for name in names:
                calls.setdefault(name, []).append(test)
    own = module_file.stem  # test riêng của file này chạy trước: thường bắt được ngay
    return {name: sorted(set(found), key=lambda test: (own not in test.split("::")[0], test)) for name, found in calls.items()}


class _Watch:
    """Pytest plugin of the workers: names the failing tests, and calls ``on_hang`` when a single test takes too long."""

    def __init__(self, seconds: float) -> None:
        self.seconds, self.failed, self.timer = seconds, [], None
        self.on_hang: Any = lambda: os._exit(1)

    def stop(self) -> None:
        if self.timer:
            self.timer.cancel()

    def pytest_runtest_logstart(self) -> None:
        self.stop()
        self.timer = threading.Timer(self.seconds, self.on_hang)
        self.timer.daemon = True
        self.timer.start()

    def pytest_runtest_logreport(self, report: Any) -> None:
        if report.failed:
            self.failed.append(report.nodeid)


def work(args: argparse.Namespace) -> None:
    """One worker: run its share of the mutants, one JSON line each; a hanging one ends the process and the parent starts it again."""
    import pytest

    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    calls = json.loads(Path(args.log).with_name("calls.json").read_text(encoding="utf-8"))
    log = Path(args.log).open("a", encoding="utf-8")

    watch = _Watch(args.timeout)

    def noticed(tests: list[str], *, stop_at_first: bool = True) -> list[str]:
        """The tests that fail."""
        watch.failed = []
        options = ["-x"] if stop_at_first else []
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = int(pytest.main([*options, "-q", "-p", "no:cacheprovider", "-p", "no:xdist", "-W", "ignore", *tests], plugins=[watch])) if tests else 0
        watch.stop()
        return watch.failed or ([f"pytest exit {code}"] if code else [])

    module = importlib.import_module(args.module)
    source = Path(module.__file__).read_text(encoding="utf-8")
    done = {json.loads(line)["id"] for line in Path(args.log).read_text(encoding="utf-8").splitlines()}
    mine = mutants(source)[args.shard :: args.workers]
    for mutant in mine:
        if mutant["id"] in done:
            continue
        row = {key: mutant[key] for key in ("id", "function", "line", "what")}

        def hung(row: dict = row) -> None:
            log.write(json.dumps({**row, "result": "timeout"}) + "\n")
            log.flush()
            os._exit(9)

        function = _target(module, mutant["function"])
        original, function.__code__ = function.__code__, _mutated_code(source, module.__file__, mutant)
        watch.on_hang = hung
        try:
            row["result"] = "noticed" if noticed(calls.get(mutant["function"], [])) else "survived"
        finally:
            function.__code__ = original
        row["tests"] = len(calls.get(mutant["function"], []))
        log.write(json.dumps(row) + "\n")
        log.flush()
    # Chạy đi chạy lại trong cùng process mà code lành cũng đỏ thì mọi "noticed" ở trên vô nghĩa.
    if red := noticed(sorted({test for name in {m["function"] for m in mine} for test in calls.get(name, [])}), stop_at_first=False):
        log.write(json.dumps({"id": -1, "broken": red}) + "\n")
    log.close()


def main() -> int:
    """Find the tests, start the workers, then list the mutants no test noticed."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--module", required=True, help="dotted name, e.g. src.agents.typed_answers")
    parser.add_argument("--tests", nargs="+", default=["tests"], help="where to look for tests that call the module (default: all)")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=30, help="seconds for ONE test before the mutant counts as hanging")
    parser.add_argument("--shard", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--log", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.shard is not None:
        work(args)
        return 0

    started, file = time.perf_counter(), ROOT / (args.module.replace(".", "/") + ".py")
    source = file.read_text(encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in {"OPENAI_API_KEY", "OPENROUTER_API_KEY"}} | {"PYTHONIOENCODING": "utf-8"}
    with tempfile.TemporaryDirectory() as folder:
        calls = find_tests(file, args.tests, args.workers, folder, env)
        if not calls:
            print("the tests are not green before any mutation, or none calls the module: nothing measured")
            return 2
        found = time.perf_counter() - started
        Path(folder, "calls.json").write_text(json.dumps(calls), encoding="utf-8")
        logs = [Path(folder) / f"{k}.jsonl" for k in range(args.workers)]

        def run(k: int) -> None:
            logs[k].touch()
            command = [sys.executable, __file__, "--module", args.module, "--workers", str(args.workers), "--timeout", str(args.timeout), "--shard", str(k), "--log", str(logs[k])]
            while subprocess.run(command, cwd=ROOT, env=env, check=False).returncode == 9:
                pass

        threads = [threading.Thread(target=run, args=(k,)) for k in range(args.workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        rows = [json.loads(line) for log in logs for line in log.read_text(encoding="utf-8").splitlines()]
    if red := sorted({test for row in rows for test in row.get("broken", [])}):
        print("these tests fail when run again in one process with the code intact, so the numbers would mean nothing:", *red, sep="\n  ")
        return 2
    total = len(mutants(source))
    lines, alive = source.splitlines(), sorted((r for r in rows if r["result"] == "survived"), key=lambda r: r["id"])
    for row in alive:
        print(f"{file.stem}:{row['line']} {row['function']} ({row['tests']} tests) | {row['what']} | {lines[row['line'] - 1].strip()[:130]}")
    print(f"{args.module}: {total} mutants, measured {len(rows)}, noticed {len(rows) - len(alive)} (hung {sum(r['result'] == 'timeout' for r in rows)}), survived {len(alive)}, {found:.0f} + {time.perf_counter() - started - found:.0f}s")
    return 1 if alive or len(rows) != total else 0


if __name__ == "__main__":
    sys.exit(main())
