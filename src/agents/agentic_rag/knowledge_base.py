"""Load and filter versioned knowledge snapshots without connecting to data sources."""

from collections.abc import Set
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath

import yaml
from pydantic import ValidationError

from src.agents.agentic_rag.schemas import KnowledgeDocument, KnowledgeFile, KnowledgeRole, SourceReference
from src.agents.query_registry import DOMAIN_REGISTRY, Domain

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
KNOWLEDGE_DIR = REPOSITORY_ROOT / "catalog" / "knowledge"
SOURCE_ROOTS = frozenset({"catalog", "db", "docs", "golden", "prompts", "src"})


class KnowledgeBaseError(ValueError):
    """Knowledge files or their provenance are invalid."""


@dataclass(frozen=True)
class KnowledgeBase:
    bundle_version: int
    documents: tuple[KnowledgeDocument, ...]

    def documents_for_indexing(
        self, *, role: KnowledgeRole, allowed_domains: Set[Domain], include_pending: bool = False
    ) -> tuple[KnowledgeDocument, ...]:
        """Return metadata within the caller's scope. Pending is for review indexes."""
        if role not in {"manager", "analyst"} or not allowed_domains <= DOMAIN_REGISTRY:
            raise ValueError("Unknown role or domain scope")
        if include_pending and role != "analyst":
            raise ValueError("Only analyst review indexes may include pending documents")
        return tuple(
            document for document in self.documents
            if (document.approval_status == "approved" or include_pending)
            and (document.access_scope == "manager_analyst" or role == "analyst")
            and allowed_domains.issuperset(document.domains)
        )


def _check_provenance(
    reference: SourceReference, root: Path, knowledge_dir: Path, source_text: dict[Path, str]
) -> None:
    path = PurePosixPath(reference.path)
    if not path.parts or path.parts[0] not in SOURCE_ROOTS or ".." in path.parts or "\\" in reference.path:
        raise KnowledgeBaseError(f"Invalid provenance path: {reference.path}")
    source = (root / path).resolve()
    if not source.is_relative_to(root) or source.is_relative_to(knowledge_dir):
        raise KnowledgeBaseError(f"Provenance must point to an independent repository source: {reference.path}")
    resolved_path = source.relative_to(root)
    if not resolved_path.parts or resolved_path.parts[0] not in SOURCE_ROOTS:
        raise KnowledgeBaseError(f"Invalid resolved provenance source: {reference.path}")
    if source not in source_text:
        try:
            source_text[source] = source.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise KnowledgeBaseError(f"Cannot read provenance source: {reference.path}") from exc
    if reference.locator not in source_text[source]:
        raise KnowledgeBaseError(f"Missing provenance locator: {reference.path} ({reference.locator})")


def load_knowledge_base(
    knowledge_dir: Path = KNOWLEDGE_DIR, *, repository_root: Path = REPOSITORY_ROOT
) -> KnowledgeBase:
    """Validate YAML documents, registry references and repository provenance."""
    root, directory = repository_root.resolve(), knowledge_dir.resolve()
    files = sorted(directory.glob("*.yaml"))
    if not files:
        raise KnowledgeBaseError(f"No YAML knowledge files in {directory}")

    bundle_version = None
    documents: dict[str, KnowledgeDocument] = {}
    source_text: dict[Path, str] = {}
    for path in files:
        try:
            bundle = KnowledgeFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeError, yaml.YAMLError, ValidationError) as exc:
            raise KnowledgeBaseError(f"{path.name}: {exc}") from exc
        if bundle_version is not None and bundle.bundle_version != bundle_version:
            raise KnowledgeBaseError(f"{path.name}: inconsistent bundle_version")
        bundle_version = bundle.bundle_version
        for document in bundle.documents:
            if document.document_id in documents:
                raise KnowledgeBaseError(f"{path.name}: duplicate document_id {document.document_id}")
            for reference in document.source_refs:
                try:
                    _check_provenance(reference, root, directory, source_text)
                except KnowledgeBaseError as exc:
                    raise KnowledgeBaseError(f"{document.document_id}: {exc}") from exc
            documents[document.document_id] = document
    assert bundle_version is not None
    return KnowledgeBase(bundle_version, tuple(documents[key] for key in sorted(documents)))


@lru_cache(maxsize=1)
def _snapshot(signature: tuple[tuple[str, int, int], ...]) -> KnowledgeBase:
    return load_knowledge_base()


def shared_knowledge_base() -> KnowledgeBase:
    """The repository bundle, parsed once per process and again when one of its YAML files changes.

    Parsing costs ~40 ms (500+ ms on a busy machine, over the Planner's retrieval timeout, which then
    dropped the context without a word); a look in memory costs ~1 ms. Errors are not kept: the next call retries.
    """
    stats = [(path.name, path.stat()) for path in sorted(KNOWLEDGE_DIR.glob("*.yaml"))]
    return _snapshot(tuple((name, stat.st_mtime_ns, stat.st_size) for name, stat in stats))
