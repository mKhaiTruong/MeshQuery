from copy import deepcopy

import pytest
import yaml

from src.agents.agentic_rag import KnowledgeBaseError, knowledge_base, load_knowledge_base, shared_knowledge_base
from src.agents.agentic_rag.knowledge_base import REPOSITORY_ROOT
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.query_registry import DOMAIN_REGISTRY, METRIC_REGISTRY, Domain


@pytest.fixture
def document():
    return {
        "document_id": "glossary.fixture",
        "title": "  Chiến dịch  ",
        "content": "  Một chiến dịch quảng cáo.  ",
        "category": "glossary",
        "domains": ["marketing"],
        "related_intents": ["UC03"],
        "related_metrics": ["ad_spend"],
        "aliases": [{"text": "  chiến dịch  ", "ambiguous": False}],
        "source_refs": [{"path": "catalog/data_products.yaml", "locator": "ad_spend: SUM(spend)"}],
        "owner": "fixture_owner",
        "version": 1,
        "approval_status": "pending_review",
        "access_scope": "manager_analyst",
    }


def write_bundle(directory, *documents, filename="knowledge.yaml", version=1):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / filename).write_text(
        yaml.safe_dump({"schema_version": 1, "bundle_version": version, "documents": list(documents)}),
        encoding="utf-8",
    )


def test_repository_bundle_covers_registered_knowledge():
    kb = load_knowledge_base()
    assert kb.bundle_version == 1
    assert {metric for doc in kb.documents if doc.category == "metric" for metric in doc.related_metrics} == set(
        METRIC_REGISTRY
    )
    assert {domain for doc in kb.documents if doc.category == "domain_metadata" for domain in doc.domains} == DOMAIN_REGISTRY
    supported = set(CAPABILITY_REGISTRY)
    assert {intent for doc in kb.documents if doc.category == "use_case" for intent in doc.related_intents} == supported
    assert {intent for doc in kb.documents for intent in doc.capabilities} == supported
    assert {intent for doc in kb.documents if doc.category == "question_example" for intent in doc.related_intents} == (
        supported
    )
    for doc in kb.documents:
        if doc.integration_status is None:
            continue
        runtime_statuses = {
            CAPABILITY_REGISTRY[intent].availability(set(doc.domains))
            for intent in doc.related_intents
        }
        expected_status = "domain_dependent" if len(runtime_statuses) > 1 else next(iter(runtime_statuses))
        assert doc.integration_status == expected_status, doc.document_id
    assert all(doc.approval_status == "approved" for doc in kb.documents)
    assert kb.documents_for_indexing(role="analyst", allowed_domains=DOMAIN_REGISTRY) == kb.documents
    assert kb.documents_for_indexing(role="manager", allowed_domains=DOMAIN_REGISTRY) == tuple(
        doc for doc in kb.documents if doc.access_scope == "manager_analyst"
    )
    ambiguous = {alias.text for doc in kb.documents for alias in doc.aliases if alias.ambiguous}
    assert {"ROAS", "doanh thu"} <= ambiguous


@pytest.fixture
def own_bundle(tmp_path, document, monkeypatch):
    """shared_knowledge_base() reading a bundle of its own, with a count of real loads."""
    write_bundle(tmp_path, document)
    loads = []

    def load():
        loads.append(1)
        return load_knowledge_base(tmp_path)

    monkeypatch.setattr(knowledge_base, "KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr(knowledge_base, "load_knowledge_base", load)
    knowledge_base._snapshot.cache_clear()
    yield tmp_path, loads
    knowledge_base._snapshot.cache_clear()


def test_shared_bundle_is_parsed_once_and_again_after_an_edit(own_bundle, document):
    directory, loads = own_bundle
    assert shared_knowledge_base() is shared_knowledge_base()
    assert len(loads) == 1
    write_bundle(directory, {**document, "title": "Chiến dịch quảng cáo mới"})
    assert shared_knowledge_base().documents[0].title == "Chiến dịch quảng cáo mới"
    assert len(loads) == 2


def test_shared_bundle_retries_after_an_error(own_bundle, document):
    directory, _ = own_bundle
    (directory / "knowledge.yaml").write_text("documents: [", encoding="utf-8")
    for _ in range(2):
        with pytest.raises(KnowledgeBaseError):
            shared_knowledge_base()
    write_bundle(directory, document)
    assert len(shared_knowledge_base().documents) == 1


def test_loading_normalizes_and_orders_documents_by_id(tmp_path, document):
    last = {**document, "document_id": "glossary.z"}
    first = {**document, "document_id": "glossary.a"}
    write_bundle(tmp_path, last, filename="a.yaml")
    write_bundle(tmp_path, first, filename="z.yaml")
    kb = load_knowledge_base(tmp_path)
    assert kb == load_knowledge_base(tmp_path)
    assert [doc.document_id for doc in kb.documents] == ["glossary.a", "glossary.z"]
    assert kb.documents[0].title == "Chiến dịch"
    assert kb.documents[0].content == "Một chiến dịch quảng cáo."
    assert kb.documents[0].aliases[0].text == "chiến dịch"


def test_duplicate_ids_across_files(tmp_path, document):
    write_bundle(tmp_path, document)
    write_bundle(tmp_path, document, filename="duplicate.yaml")
    with pytest.raises(KnowledgeBaseError, match="duplicate document_id"):
        load_knowledge_base(tmp_path)


@pytest.mark.parametrize(
    ("update", "message"),
    [
        ({"title": " "}, "title"),
        ({"new_field": True}, "new_field"),
        ({"domains": ["finance"]}, "domains"),
        ({"related_intents": ["predict"]}, "related_intents"),
        ({"related_metrics": ["net_sales"]}, "Unknown metric"),
        ({"related_metrics": ["reconciled_roas"]}, "Missing registry domains"),
        ({"category": "capability_policy", "capabilities": ["predict"]}, "capabilities"),
        ({"capabilities": ["UC03"]}, "Only capability policies"),
        ({"category": "capability_policy", "capabilities": ["compare_period"]}, "listed in related_intents"),
        ({"aliases": [{"text": "ROAS", "ambiguous": True}]}, "Ambiguous aliases"),
        ({"approval_status": "published"}, "approval_status"),
        ({"access_scope": "public"}, "access_scope"),
        ({"version": "1"}, "version"),
        ({"version": 0}, "version"),
        ({"source_refs": []}, "source_refs"),
        ({"source_refs": [{"path": "eval/datasets/ticket_semantics.yaml", "locator": "version"}]}, "Invalid provenance"),
        ({"source_refs": [{"path": "docs/../README.md", "locator": "README"}]}, "Invalid provenance"),
        ({"source_refs": [{"path": "docs/nonexistent.md", "locator": "missing"}]}, "Cannot read provenance"),
        ({"source_refs": [{"path": "catalog/data_products.yaml", "locator": "not-in-catalog"}]}, "Missing provenance locator"),
    ],
)
def test_invalid_document(tmp_path, document, update, message):
    write_bundle(tmp_path, {**document, **update})
    with pytest.raises(KnowledgeBaseError, match=message):
        load_knowledge_base(tmp_path)


def test_missing_provenance_field(tmp_path, document):
    del document["source_refs"]
    write_bundle(tmp_path, document)
    with pytest.raises(KnowledgeBaseError, match="source_refs"):
        load_knowledge_base(tmp_path)


def test_invalid_yaml(tmp_path):
    (tmp_path / "malformed.yaml").write_text("documents: [", encoding="utf-8")
    with pytest.raises(KnowledgeBaseError, match="malformed.yaml"):
        load_knowledge_base(tmp_path)


def test_inconsistent_bundle_versions(tmp_path, document):
    write_bundle(tmp_path, document)
    write_bundle(tmp_path, {**document, "document_id": "glossary.next"}, filename="next.yaml", version=2)
    with pytest.raises(KnowledgeBaseError, match="inconsistent bundle_version"):
        load_knowledge_base(tmp_path)


def test_indexing_respects_approval_role_and_all_required_domains(tmp_path, document):
    public = {**document, "document_id": "glossary.approved", "approval_status": "approved"}
    analyst = {**public, "document_id": "glossary.analyst", "access_scope": "analyst_only"}
    cross_domain = {**public, "document_id": "glossary.cross_domain", "domains": ["marketing", "sales"]}
    ambiguous = deepcopy(public)
    ambiguous.update(
        document_id="glossary.ambiguous", related_intents=[], aliases=[{"text": "ROAS", "ambiguous": True}]
    )
    write_bundle(tmp_path, document, public, analyst, cross_domain, ambiguous)
    kb = load_knowledge_base(tmp_path, repository_root=REPOSITORY_ROOT)
    marketing = {Domain.MARKETING}
    manager_docs = kb.documents_for_indexing(role="manager", allowed_domains=marketing)
    assert {doc.document_id for doc in manager_docs} == {"glossary.ambiguous", "glossary.approved"}
    assert manager_docs[0].aliases[0].ambiguous and not manager_docs[0].related_intents
    with pytest.raises(ValueError, match="analyst review indexes"):
        kb.documents_for_indexing(role="manager", allowed_domains=marketing, include_pending=True)
    review = kb.documents_for_indexing(role="analyst", allowed_domains=marketing, include_pending=True)
    assert {doc.document_id for doc in review} == {
        "glossary.ambiguous", "glossary.approved", "glossary.analyst", "glossary.fixture",
    }
    assert any(
        doc.document_id == "glossary.cross_domain"
        for doc in kb.documents_for_indexing(role="analyst", allowed_domains=DOMAIN_REGISTRY)
    )
