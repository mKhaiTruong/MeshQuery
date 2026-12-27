"""Offline business knowledge for future Agentic RAG indexing."""

from src.agents.agentic_rag.knowledge_base import (
    KnowledgeBase,
    KnowledgeBaseError,
    load_knowledge_base,
    shared_knowledge_base,
)
from src.agents.agentic_rag.schemas import KnowledgeDocument

__all__ = ["KnowledgeBase", "KnowledgeBaseError", "KnowledgeDocument", "load_knowledge_base", "shared_knowledge_base"]
