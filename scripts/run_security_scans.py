"""Issue #116: audit installed Python packages and scan fetched Git history + local AI logs.

External scanner output is captured privately. Published reports use explicit field allowlists;
they never contain Gitleaks Secret/Match/Line fields or subprocess error text.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "scripts/security/gitleaks-audit.toml"


def command(args, *, timeout=240):
    env = os.environ | {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    # Select our explicit profile; ignore unrelated operator config in the environment.
    env.pop("GITLEAKS_CONFIG", None)
    env.pop("GITLEAKS_CONFIG_TOML", None)
    return subprocess.run(
        [str(arg) for arg in args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
    )


def git(*args):
    result = command(["git", *args])
    if result.returncode:
        raise ValueError("Git metadata unavailable")
    return result.stdout.strip()


def inventory(path):
    rows = sorted(
        {
            (dist.metadata["Name"].lower().replace("_", "-"), dist.version)
            for dist in importlib.metadata.distributions(path=[str(path)])
        }
    )
    return [{"name": name, "version": version} for name, version in rows]


def review_history_locations(findings):
    """Explain narrow known non-credential shapes; keep every scanner finding intact."""
    reviewed = []
    cache = {}
    for finding in findings:
        item = {"reference": finding["reference"], "classification": "NEEDS_REVIEW"}
        key = (finding["commit"], finding["file"])
        if finding["rule_id"] == "generic-api-key" and finding["file"] in {
            "eval/pilot/backend_events.txt",
            "docs/guide/chapter-13.md",
        }:
            if key not in cache:
                cache[key] = command(["git", "show", f"{key[0]}:{key[1]}"])
            source = cache[key]
            if source.returncode == 0:
                lines = source.stdout.splitlines()
                index = finding["start_line"] - 1
                if 0 <= index < len(lines):
                    line = lines[index]
                    uuid = r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"
                    log_shape = (
                        r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} (?:INFO|WARNING|ERROR) ai20k\.api api error ticket="
                        + uuid
                        + r" status=[45]\d{2} code=[a-z_]+"
                    )
                    if finding["file"] == "eval/pilot/backend_events.txt" and re.fullmatch(log_shape, line):
                        item.update(
                            classification="TICKET_IDENTIFIER",
                            reason="Generic API-key heuristic matched an API error event with a UUID ticket identifier; no credential value is recorded in this review.",
                        )
                    if finding["file"] == "docs/guide/chapter-13.md":
                        heading = next((text for text in reversed(lines[:index]) if text.startswith("#")), "")
                        literal = re.fullmatch(
                            r"\s*openai_client\s*=\s*OpenAI\(api_key=[\"\x27](sk-[^\"\x27]+)[\"\x27]\)\s*", line
                        )
                        if (
                            heading == "# SAI: Hardcoded API key"
                            and literal
                            and "..." in literal[1]
                            and len(literal[1]) < 30
                        ):
                            item.update(
                                classification="DOCUMENTATION_PLACEHOLDER",
                                reason="A shortened ellipsis-containing key in the book's explicitly incorrect hardcoding example; no credential value is reproduced.",
                            )
        reviewed.append(item)
    return {
        "method": "Source-context review, not provider credential validation; A/B review pending. Scanner findings were not suppressed.",
        "counts": dict(Counter(row["classification"] for row in reviewed)),
        "entries": reviewed,
    }


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def normalize_dependencies(raw):
    """Coalesce duplicated advisory records by overlapping public IDs/aliases."""
    packages = []
    raw_count = 0
    for dependency in raw["dependencies"]:
        item = {key: dependency[key] for key in ("name", "version") if key in dependency}
        if dependency.get("skip_reason"):
            item["status"] = "SKIPPED"
            item["vulnerabilities"] = []
            packages.append(item)
            continue
        groups = []
        for vulnerability in dependency.get("vulns", []):
            raw_count += 1
            ids = {vulnerability["id"], *vulnerability.get("aliases", [])}
            fixes = set(vulnerability.get("fix_versions", []))
            matching = [group for group in groups if group["ids"] & ids]
            for group in matching:
                ids |= group["ids"]
                fixes |= group["fixes"]
                groups.remove(group)
            groups.append({"ids": ids, "fixes": fixes})
        vulnerabilities = []
        for group in groups:
            public_ids = sorted(group["ids"])
            preferred = next((name for name in public_ids if name.startswith("CVE-")), public_ids[0])
            vulnerabilities.append(
                {
                    "id": preferred,
                    "aliases": public_ids,
                    "fix_versions": sorted(group["fixes"]),
                    "severity": "UNKNOWN",
                    "severity_source": None,
                }
            )
        item.update(
            status="FINDINGS" if vulnerabilities else "PASS",
            vulnerabilities=sorted(vulnerabilities, key=lambda row: row["id"]),
        )
        packages.append(item)
    return sorted(packages, key=lambda row: (row["name"], row.get("version", ""))), raw_count


def enrich_severity(packages, *, fetch=None):
    """Only public advisory IDs are sent to OSV; no source, logs or credentials."""
    if fetch is None:

        def fetch(advisory_id):
            request = urllib.request.Request(
                "https://api.osv.dev/v1/vulns/" + advisory_id, headers={"User-Agent": "P168-security-audit"}
            )
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)

    for package in packages:
        for vulnerability in package["vulnerabilities"]:
            advisory_id = next(
                (name for name in vulnerability["aliases"] if name.startswith("GHSA-")), vulnerability["aliases"][0]
            )
            try:
                advisory = fetch(advisory_id)
                severity = advisory.get("database_specific", {}).get("severity", "UNKNOWN").upper()
                vulnerability["severity"] = (
                    severity if severity in {"LOW", "MODERATE", "MEDIUM", "HIGH", "CRITICAL"} else "UNKNOWN"
                )
                vulnerability["severity_source"] = "https://osv.dev/vulnerability/" + advisory_id
                vulnerability["cvss"] = [
                    {"type": row["type"], "vector": row["score"]}
                    for row in advisory.get("severity", [])
                    if row.get("type") in {"CVSS_V2", "CVSS_V3", "CVSS_V4"}
                ]
            except (OSError, ValueError, KeyError, TypeError):
                vulnerability["severity_error"] = "advisory_metadata_unavailable"


def dependency_report(raw, returncode, before, after):
    if (
        returncode not in {0, 1}
        or not isinstance(raw, dict)
        or not isinstance(raw.get("dependencies"), list)
        or not raw["dependencies"]
    ):
        raise ValueError("pip-audit did not produce a complete dependency report")
    packages, raw_count = normalize_dependencies(raw)
    found = sum(len(package["vulnerabilities"]) for package in packages)
    skipped = sum(package["status"] == "SKIPPED" for package in packages)
    observed = {(row["name"].lower().replace("_", "-"), row.get("version")) for row in packages}
    expected = {(row["name"], row["version"]) for row in before}
    complete = not skipped and before == after and observed == expected
    if (returncode == 0 and found) or (returncode == 1 and not raw_count and not skipped):
        raise ValueError("pip-audit return code contradicts its report")
    return {
        "status": "INCOMPLETE" if not complete else "FINDINGS" if found else "PASS",
        "coverage_complete": complete,
        "environment_unchanged": before == after,
        "installed_package_count": len(before),
        "reported_package_count": len(packages),
        "skipped_package_count": skipped,
        "raw_advisory_records": raw_count,
        "unique_package_advisories": found,
        "inventory_sha256": digest(before),
        "dependencies": packages,
    }


def sanitized_findings(raw, returncode):
    if not isinstance(raw, list) or returncode not in {0, 10} or bool(raw) != (returncode == 10):
        raise ValueError("Gitleaks failed or its return code contradicts the report")
    safe = []
    for finding in raw:
        name = str(finding["File"]).replace("\\", "/")
        prefix = ROOT.as_posix().rstrip("/") + "/"
        if name.startswith(prefix):
            name = name[len(prefix) :]
        if name.startswith("/") or re.match(r"^[a-zA-Z]:", name) or ".." in Path(name).parts:
            raise ValueError("Unexpected finding path")
        item = {
            "rule_id": finding["RuleID"],
            "file": name,
            "start_line": int(finding["StartLine"]),
            "end_line": int(finding["EndLine"]),
            "commit": finding.get("Commit", ""),
            "review_status": "NEEDS_REVIEW",
        }
        item["reference"] = digest(item)[:20]
        safe.append(item)
    return {
        "status": "FINDINGS" if safe else "PASS",
        "finding_count": len(safe),
        "rules": dict(Counter(item["rule_id"] for item in safe)),
        "findings": safe,
    }


def log_manifest():
    directory = ROOT / ".ai-log"
    return [
        {
            "file": path.relative_to(ROOT).as_posix(),
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        for path in sorted(directory.rglob("*"))
        if path.is_file() and not path.is_symlink()
    ]


def scan_secrets(binary, mode, target, raw_path, empty_ignore):
    args = [
        binary,
        mode,
        target,
        "--config",
        PROFILE,
        "--gitleaks-ignore-path",
        empty_ignore,
        "--ignore-gitleaks-allow",
        "--redact=100",
        "--no-banner",
        "--no-color",
        "--log-level=error",
        "--exit-code=10",
        "--report-format=json",
        "--report-path",
        raw_path,
        "--max-target-megabytes=0",
    ]
    if mode == "git":
        args.append("--log-opts=--all --full-history -m")
    run = command(args)
    if not raw_path.exists():
        raise ValueError("Gitleaks report missing")
    return sanitized_findings(json.loads(raw_path.read_text(encoding="utf-8-sig")), run.returncode)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--audit-python",
        type=Path,
        required=True,
        help="Python with pip-audit installed in a SEPARATE tool environment",
    )
    cli.add_argument("--gitleaks", type=Path, required=True)
    cli.add_argument("--site-packages", type=Path, default=ROOT / ".venv/Lib/site-packages")
    cli.add_argument(
        "--output-dir", type=Path, required=True, help="Existing directory; the two output files must be new"
    )
    args = cli.parse_args(argv)
    for name in ("audit_python", "gitleaks", "site_packages", "output_dir"):
        setattr(args, name, getattr(args, name).resolve())
    if not args.site_packages.is_relative_to(ROOT):
        cli.error("Target package path must belong to this workspace")
    outputs = {
        name: args.output_dir / filename
        for name, filename in {"dependency": "dependency_audit.json", "secret": "secret_scan_summary.json"}.items()
    }
    if (
        not args.audit_python.is_file()
        or not args.gitleaks.is_file()
        or not args.site_packages.is_dir()
        or not args.output_dir.is_dir()
        or any(path.exists() for path in outputs.values())
    ):
        cli.error("Tools/target/output directory missing, or an output file already exists")
    before = inventory(args.site_packages)
    if not before:
        cli.error("Target environment has no package metadata")
    metadata = {
        "started_at": datetime.now(UTC).isoformat(),
        "commit_sha": git("rev-parse", "HEAD"),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "requirements_sha256": hashlib.sha256((ROOT / "requirements.txt").read_bytes()).hexdigest(),
    }
    temporary_root = (ROOT / "logs/security-audit-tmp").resolve()
    if not temporary_root.is_relative_to(ROOT):
        cli.error("Temporary root must stay inside the workspace")
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="run-", dir=temporary_root) as temporary:
        work = Path(temporary).resolve()
        if not work.is_relative_to(temporary_root):
            raise ValueError("Unexpected temporary directory")
        empty_ignore = work / "empty.gitleaksignore"
        empty_ignore.write_text("", encoding="utf-8")
        audit_version = command([args.audit_python, "-m", "pip_audit", "--version"]).stdout.strip()
        gitleaks_version = command([args.gitleaks, "version"]).stdout.strip()
        dependency = {
            "schema_version": "1.0.0",
            "issue": 116,
            "run": metadata
            | {"tool": audit_version, "service": "pypi", "target": ".venv/Lib/site-packages", "fix_applied": False},
        }
        raw_path = work / "pip-audit.json"
        try:
            run = command(
                [
                    args.audit_python,
                    "-m",
                    "pip_audit",
                    "--path",
                    args.site_packages,
                    "--format=json",
                    "--progress-spinner=off",
                    "--desc=off",
                    "--aliases=on",
                    "--strict",
                    "--output",
                    raw_path,
                ]
            )
            dependency.update(
                dependency_report(
                    json.loads(raw_path.read_text(encoding="utf-8")),
                    run.returncode,
                    before,
                    inventory(args.site_packages),
                )
            )
            enrich_severity(dependency["dependencies"])
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            dependency.update(status="ERROR", error_type=type(exc).__name__)
        refs = git("for-each-ref", "--format=%(refname) %(objectname)").splitlines()
        manifest = log_manifest()
        secret = {
            "schema_version": "1.0.0",
            "issue": 116,
            "run": metadata
            | {
                "tool": "gitleaks " + gitleaks_version,
                "profile_sha256": hashlib.sha256(PROFILE.read_bytes()).hexdigest(),
                "redaction": "100%; only location/rule/commit retained",
            },
            "history_scope": {
                "log_options": "--all --full-history -m",
                "shallow": git("rev-parse", "--is-shallow-repository") == "true",
                "reachable_commits": int(git("rev-list", "--all", "--count")),
                "refs": refs,
            },
            "local_ai_logs": {"manifest": manifest},
        }
        for scope, mode, target in (("git_history", "git", ROOT), ("ai_logs", "dir", ROOT / ".ai-log")):
            try:
                secret[scope] = scan_secrets(args.gitleaks, mode, target, work / f"{scope}.json", empty_ignore)
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                secret[scope] = {"status": "ERROR", "error_type": type(exc).__name__}
        if secret["git_history"]["status"] != "ERROR":
            secret["history_location_review"] = review_history_locations(secret["git_history"]["findings"])
        secret["coverage_complete"] = (
            bool(manifest)
            and manifest == log_manifest()
            and refs == git("for-each-ref", "--format=%(refname) %(objectname)").splitlines()
            and not secret["history_scope"]["shallow"]
            and all(secret[scope]["status"] != "ERROR" for scope in ("git_history", "ai_logs"))
        )
        secret["status"] = (
            "INCOMPLETE"
            if not secret["coverage_complete"]
            else "FINDINGS"
            if any(secret[scope]["status"] == "FINDINGS" for scope in ("git_history", "ai_logs"))
            else "PASS"
        )
        for name, value in (("dependency", dependency), ("secret", secret)):
            with outputs[name].open("x", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(value, ensure_ascii=True, indent=2) + "\n")
    print(
        json.dumps(
            {
                "dependency": dependency["status"],
                "secret": secret["status"],
                "outputs": [path.name for path in outputs.values()],
            }
        )
    )
    return int(dependency["status"] != "PASS" or secret["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
