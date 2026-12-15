"""Fixture chung cho test Revise plan (tách từ tests/test_agents/test_plan_revision.py)."""

from unittest.mock import Mock

import pytest

from src.agents.plan_builder import QueryValidator


@pytest.fixture
def guard():
    validator = Mock(spec_set=QueryValidator)
    validator.estimate_rows.return_value = 10
    return validator
