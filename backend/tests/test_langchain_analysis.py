"""
Tests for the optional LangChain patent evidence path.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.services import gemini_service as gemini_module
from app.services.gemini_service import GeminiService


SUCCESS_KEYS = {
    "moleculeMatch",
    "targetMatch",
    "indicationMatch",
    "mechanismMatch",
    "noveltyConcern",
    "confidence",
    "reason",
    "matchedFactors",
    "analysisMode",
}


def _patent_data() -> dict:
    return {
        "patent_id": "US-123-A1",
        "title": "Pharmaceutical compound for kinase inhibition",
        "abstract": "A compound and pharmaceutical composition for kinase inhibition.",
        "raw_similarity_score": 0.82,
        "target_match": 1.0,
        "disease_match": 0.0,
        "legal_status": "Active",
        "matched_factors": ["kinase", "compound"],
    }


def _molecule_context() -> dict:
    return {
        "smiles": "CCO",
        "target": "kinase",
        "disease": None,
    }


@pytest.mark.asyncio
async def test_langchain_explanation_returns_existing_evidence_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakePromptTemplate:
        def __init__(self, input_variables, template):
            self.input_variables = input_variables
            self.template = template

        def format(self, **kwargs):
            return self.template.format(**kwargs)

    class FakeChatGoogleGenerativeAI:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        async def ainvoke(self, prompt):
            return SimpleNamespace(
                content=json.dumps(
                    {
                        "moleculeMatch": "High",
                        "targetMatch": "High",
                        "indicationMatch": "Low",
                        "mechanismMatch": "Medium",
                        "noveltyConcern": "Medium",
                        "confidence": "High",
                        "reason": "The title and abstract discuss a kinase-inhibiting compound.",
                        "matchedFactors": ["kinase", "compound"],
                    }
                )
            )

    monkeypatch.setattr(
        gemini_module,
        "_load_langchain_classes",
        lambda: (FakePromptTemplate, FakeChatGoogleGenerativeAI),
    )

    service = GeminiService(api_key="test-key")
    result = await service.generate_patent_explanation_langchain(
        patent_data=_patent_data(),
        molecule_context=_molecule_context(),
    )

    assert set(result.keys()) == SUCCESS_KEYS
    assert result["analysisMode"] == "langchain"
    assert result["confidence"] == "High"


@pytest.mark.asyncio
async def test_langchain_explanation_falls_back_to_local_heuristic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakePromptTemplate:
        def __init__(self, input_variables, template):
            self.input_variables = input_variables
            self.template = template

        def format(self, **kwargs):
            return self.template.format(**kwargs)

    class FailingChatGoogleGenerativeAI:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        async def ainvoke(self, prompt):
            raise RuntimeError("quota exhausted")

    monkeypatch.setattr(
        gemini_module,
        "_load_langchain_classes",
        lambda: (FakePromptTemplate, FailingChatGoogleGenerativeAI),
    )

    service = GeminiService(api_key="test-key")
    result = await service.generate_patent_explanation_langchain(
        patent_data=_patent_data(),
        molecule_context=_molecule_context(),
    )

    assert SUCCESS_KEYS.issubset(result.keys())
    assert result["analysisMode"] == "local_heuristic"
    assert result["analysisStatus"]["source"] == "local_heuristic"
    assert result["reason"].startswith("Local heuristic analysis")
