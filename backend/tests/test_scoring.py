"""
Unit tests for the explainable patent evaluation pipeline.
"""

from __future__ import annotations

from app.agents.patent_evaluation import (
    calculate_risk_level,
    calculate_risk_score,
    calculate_similarity_score,
    normalize_evidence_level,
)
from app.agents.scoring import compute_overall_recommendation, rank_patents
from app.agents.scoring import score_patent


def test_normalize_evidence_level_defaults_to_low() -> None:
    assert normalize_evidence_level("High") == "High"
    assert normalize_evidence_level("medium") == "Medium"
    assert normalize_evidence_level("unexpected") == "Low"


def test_similarity_score_uses_weighted_evidence_levels() -> None:
    evidence = {
        "moleculeMatch": "High",
        "targetMatch": "High",
        "indicationMatch": "Medium",
        "mechanismMatch": "Low",
    }

    score = calculate_similarity_score(evidence)

    assert score == 75.0


def test_risk_level_high_when_similarity_is_strong() -> None:
    evidence = {
        "moleculeMatch": "Medium",
        "targetMatch": "High",
        "indicationMatch": "High",
        "mechanismMatch": "Medium",
    }

    assert calculate_risk_level(88.0, evidence) == "High"


def test_risk_level_medium_and_low_thresholds() -> None:
    medium_evidence = {
        "moleculeMatch": "Medium",
        "targetMatch": "Medium",
        "indicationMatch": "Medium",
        "mechanismMatch": "Medium",
    }
    low_evidence = {
        "moleculeMatch": "Low",
        "targetMatch": "Low",
        "indicationMatch": "Low",
        "mechanismMatch": "Low",
    }

    assert calculate_risk_level(70.0, medium_evidence) == "Medium"
    assert calculate_risk_level(20.0, low_evidence) == "Low"


def test_risk_score_maps_risk_levels() -> None:
    assert calculate_risk_score("High") == 90
    assert calculate_risk_score("Medium") == 70
    assert calculate_risk_score("Low") == 30


def test_rank_patents_prefers_similarity_then_risk() -> None:
    patents = [
        {"patent_id": "B", "similarity_score": 72.0, "risk_score": 70, "confidence_label": "Medium"},
        {"patent_id": "A", "similarity_score": 88.0, "risk_score": 90, "confidence_label": "High"},
        {"patent_id": "C", "similarity_score": 55.0, "risk_score": 30, "confidence_label": "Low"},
    ]

    ranked = rank_patents(patents)

    assert [p["patent_id"] for p in ranked] == ["A", "B", "C"]


def test_prd_patent_score_uses_weighted_inputs() -> None:
    patent = {
        "patent_id": "A",
        "raw_similarity_score": 0.8,
        "target_match": 1.0,
        "disease_match": 0.0,
        "legal_status": "Active",
        "abstract": "Evidence.",
        "title": "Title",
        "pub_date": "20240101",
        "assignee": "Assignee",
    }

    score_patent(patent, has_target=True, has_disease=True)

    assert patent["risk_score"] == 75.0
    assert patent["risk_label"] == "High"
    assert patent["confidence_label"] == "High"
    assert patent["score_inputs"]["legal_status_factor"] == 1.0


def test_prd_patent_score_blends_stage_one_evidence_when_present() -> None:
    strong_patent = {
        "patent_id": "A",
        "raw_similarity_score": 0.8,
        "target_match": 1.0,
        "disease_match": 0.0,
        "legal_status": "Active",
        "molecule_match_level": "High",
        "target_match_level": "High",
        "indication_match_level": "Medium",
        "mechanism_match_level": "Low",
        "abstract": "Evidence.",
        "title": "Title",
        "pub_date": "20240101",
        "assignee": "Assignee",
    }
    weaker_patent = {
        "patent_id": "B",
        "raw_similarity_score": 0.8,
        "target_match": 1.0,
        "disease_match": 0.0,
        "legal_status": "Active",
        "molecule_match_level": "Low",
        "target_match_level": "Low",
        "indication_match_level": "Low",
        "mechanism_match_level": "Low",
        "abstract": "Evidence.",
        "title": "Title",
        "pub_date": "20240101",
        "assignee": "Assignee",
    }

    score_patent(strong_patent, has_target=True, has_disease=True)
    score_patent(weaker_patent, has_target=True, has_disease=True)

    assert strong_patent["risk_score"] != weaker_patent["risk_score"]
    assert strong_patent["score_inputs"]["evidence_score"] is not None


def test_overall_recommendation_uses_prd_thresholds() -> None:
    rec, reasoning = compute_overall_recommendation([75.0, 74.0, 39.0], True)
    assert rec == "High Patent Risk"
    assert "75" in reasoning

    rec, _ = compute_overall_recommendation([74.0, 40.0], True)
    assert rec == "Requires Expert Review"

    rec, _ = compute_overall_recommendation([39.0, 20.0], True)
    assert rec == "Low Patent Risk"


def test_overall_recommendation_requires_evidence() -> None:
    rec, reasoning = compute_overall_recommendation([95.0], False)
    assert rec == "Requires Expert Review"
    assert "Insufficient evidence" in reasoning
