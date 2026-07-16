"""
Tests for saved report export endpoint behavior.
"""

from __future__ import annotations

import pytest

from app.routes import api


def _analysis_doc() -> dict:
    return {
        "id": "507f1f77bcf86cd799439011",
        "submitted_smiles": "CCO",
        "canonical_smiles": "CCO",
        "target": "EGFR",
        "disease": "cancer",
        "overall_recommendation": "Requires Expert Review",
        "recommendation_reasoning": "Maximum per-patent risk score of 50.",
        "evidence_sufficient": True,
        "report": {
            "executive_summary": "Evidence-grounded report.",
            "key_patents": ["US-1-A1"],
            "novelty_concerns": ["Potential overlap."],
            "manual_review_list": ["US-1-A1"],
        },
        "patents": [
            {
                "patent_id": "US-1-A1",
                "title": "Compound patent",
                "risk_score": 50.0,
                "confidence_label": "Medium",
                "score_inputs": {
                    "structural_similarity": 0.6,
                    "target_overlap": 1.0,
                    "disease_overlap": 0.0,
                    "legal_status_factor": 0.5,
                },
                "scoring_weights": {
                    "similarity": 0.5,
                    "target": 0.2,
                    "disease": 0.15,
                    "legal": 0.15,
                },
            }
        ],
    }


@pytest.mark.asyncio
async def test_export_analysis_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get_analysis(analysis_id: str):
        return _analysis_doc()

    monkeypatch.setattr(api.history, "get_analysis", fake_get_analysis)

    response = await api.export_analysis("507f1f77bcf86cd799439011", format="markdown")

    assert response.media_type == "text/markdown; charset=utf-8"
    assert b"PatentPilot Patentability Report" in response.body
    assert b"US-1-A1" in response.body


@pytest.mark.asyncio
async def test_export_analysis_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get_analysis(analysis_id: str):
        return _analysis_doc()

    monkeypatch.setattr(api.history, "get_analysis", fake_get_analysis)

    response = await api.export_analysis("507f1f77bcf86cd799439011", format="pdf")

    assert response.media_type == "application/pdf"
    assert response.body.startswith(b"%PDF-1.4")
