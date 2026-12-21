"""catalog/pipeline.yaml must not lie: every LLM / embedding call site and prompt belongs to a node."""

from src import pipeline_map
from src.flags import registry as flag_registry

ROOT = pipeline_map.ROOT
REG = pipeline_map.load()
NODES = REG["node_objs"]


def test_every_llm_call_file_is_on_the_map():
    mapped = {n.file for n in NODES.values()} | set(REG["not_drawn"]["files"])
    missing = sorted(pipeline_map.llm_call_files() - mapped)
    assert not missing, (
        f"File gọi LLM / embedding chưa có trên bản đồ: {missing} → thêm node vào catalog/pipeline.yaml "
        "(hoặc not_drawn nếu là hạ tầng), rồi chạy: python -m src.pipeline_map"
    )


def test_every_prompt_is_on_the_map():
    mapped = {n.prompt for n in NODES.values() if n.prompt} | set(REG["not_drawn"]["prompts"])
    prompts = {p.name for p in (ROOT / "prompts").glob("*.md")} - {"README.md"}
    assert not sorted(prompts - mapped), f"Prompt chưa thuộc node nào: {sorted(prompts - mapped)}"


def test_nodes_point_to_real_things():
    flags = flag_registry()
    for node in NODES.values():
        assert node.kind in pipeline_map.KINDS, f"{node.id}: kind lạ {node.kind}"
        assert node.stage in REG["stages"], f"{node.id}: stage lạ {node.stage}"
        assert (ROOT / node.file).is_file(), f"{node.id}: không có file {node.file}"
        if node.prompt:
            assert (ROOT / "prompts" / node.prompt).is_file(), f"{node.id}: không có prompt {node.prompt}"
        if node.flag:
            assert node.flag in flags, f"{node.id}: cờ {node.flag} không có trong catalog/flags.yaml"
    for path in REG["not_drawn"]["files"]:
        assert (ROOT / path).is_file(), f"not_drawn trỏ tới file không tồn tại: {path}"
    for name in REG["not_drawn"]["prompts"]:
        assert (ROOT / "prompts" / name).is_file(), f"not_drawn trỏ tới prompt không tồn tại: {name}"


def test_edges_connect_known_nodes():
    for edge in REG["edges"]:
        assert 2 <= len(edge) <= 3, f"cạnh sai dạng: {edge}"
        for end in edge[:2]:
            assert end in NODES, f"cạnh {edge} trỏ tới node lạ {end}"


def test_every_node_is_connected():
    touched = {end for edge in REG["edges"] for end in edge[:2]}
    assert not sorted(set(NODES) - touched), f"Node không có cạnh nào: {sorted(set(NODES) - touched)}"


def test_pipeline_doc_is_generated_from_registry():
    assert pipeline_map.DOC_PATH.read_text(encoding="utf-8") == pipeline_map.markdown(), (
        "docs/PIPELINE.md lệch catalog/pipeline.yaml → chạy: python -m src.pipeline_map"
    )
