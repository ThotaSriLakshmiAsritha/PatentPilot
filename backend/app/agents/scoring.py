"""
PatentPilot scoring helpers.

This module owns the deterministic PRD scoring path:
    0.50*S + 0.20*T + 0.15*D + 0.15*L

Scores are calculated on a 0-1 scale and converted to 0-100 only for
display compatibility with the existing frontend.
"""

from __future__ import annotations

from typing import Any

from app.agents.patent_evaluation import calculate_similarity_score

BASE_WEIGHTS: dict[str, float] = {
    "similarity": 0.50,
    "target": 0.20,
    "disease": 0.15,
    "legal": 0.15,
}


def _clamp01(value: float | int | None) -> float:
    try:
        numeric = float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if numeric > 1.0:
        numeric = numeric / 100.0
    return round(max(0.0, min(numeric, 1.0)), 4)


def legal_status_factor(legal_status: str | None) -> float:
    """Map real legal-status metadata into the PRD legal-status factor."""
    if not legal_status:
        return 0.0

    normalized = legal_status.strip().lower()
    if any(token in normalized for token in ("active", "granted", "pending", "filed")):
        return 1.0
    if "unknown" in normalized:
        return 0.5
    if any(
        token in normalized
        for token in ("expired", "lapsed", "revoked", "withdrawn", "abandoned")
    ):
        return 0.0
    return 0.5


def scoring_weights(has_target: bool, has_disease: bool) -> dict[str, float]:
    """
    Return PRD weights, redistributing omitted target/disease weight into
    structural similarity and legal status.
    """
    weights = BASE_WEIGHTS.copy()
    missing_weight = 0.0

    if not has_target:
        missing_weight += weights["target"]
        weights["target"] = 0.0
    if not has_disease:
        missing_weight += weights["disease"]
        weights["disease"] = 0.0

    if missing_weight:
        weights["similarity"] += missing_weight / 2.0
        weights["legal"] += missing_weight / 2.0

    return {key: round(value, 4) for key, value in weights.items()}


def metadata_completeness(patent: dict[str, Any]) -> dict[str, bool]:
    """Expose which EPO/metadata fields are present for confidence scoring."""
    return {
        "title": bool(patent.get("title")),
        "publication_date": bool(patent.get("pub_date")),
        "assignee": bool(patent.get("assignee")),
        "abstract": bool(patent.get("abstract")),
        "legal_status": bool(patent.get("legal_status")),
    }


def compute_patent_risk_score(
    similarity: float | None = None,
    target_match: float | None = None,
    disease_match: float | None = None,
    legal_status: str | None = None,
    has_target: bool | None = None,
    has_disease: bool | None = None,
    evidence: dict[str, Any] | None = None,
) -> float:
    """Compute a PRD-compatible per-patent risk score on a 0-100 scale."""
    if evidence is not None:
        similarity = evidence.get("similarity")
        target_match = evidence.get("target")
        disease_match = evidence.get("disease")
        legal_status = evidence.get("legal_status")
        has_target = evidence.get("has_target")
        has_disease = evidence.get("has_disease")

    weights = scoring_weights(bool(has_target), bool(has_disease))
    score = (
        weights["similarity"] * _clamp01(similarity)
        + weights["target"] * _clamp01(target_match)
        + weights["disease"] * _clamp01(disease_match)
        + weights["legal"] * legal_status_factor(legal_status)
    )
    return round(score * 100.0, 1)


def compute_patent_score(
    similarity: float | None = None,
    target_match: float | None = None,
    disease_match: float | None = None,
    legal_status: str | None = None,
    has_target: bool | None = None,
    has_disease: bool | None = None,
    evidence: dict[str, Any] | None = None,
) -> float:
    """Backward-compatible alias for compute_patent_risk_score."""
    return compute_patent_risk_score(
        similarity=similarity,
        target_match=target_match,
        disease_match=disease_match,
        legal_status=legal_status,
        has_target=has_target,
        has_disease=has_disease,
        evidence=evidence,
    )


def compute_confidence_label(
    similarity: float | None,
    target_match: float | None,
    disease_match: float | None,
    has_metadata: bool,
) -> str:
    """Compute confidence from measurable evidence, not LLM self-assessment."""
    score = _clamp01(similarity)
    target_or_disease_matched = (
        _clamp01(target_match) > 0.0 or _clamp01(disease_match) > 0.0
    )

    # PRD 7.6 treats abstract/legal status as key metadata.
    if score < 0.4 or not has_metadata:
        return "Low"
    if score > 0.7 and (
        target_or_disease_matched
    ) and has_metadata:
        return "High"
    if score >= 0.4:
        return "Medium"
    return "Low"


def score_patent(
    patent: dict[str, Any],
    *,
    has_target: bool,
    has_disease: bool,
) -> dict[str, Any]:
    """Attach explainable PRD score fields to a patent dict."""
    raw_similarity = _clamp01(
        patent.get("raw_similarity_score", patent.get("similarity_score", 0.0))
    )
    target_match = _clamp01(patent.get("target_match", 0.0)) if has_target else 0.0
    disease_match = _clamp01(patent.get("disease_match", 0.0)) if has_disease else 0.0
    legal_factor = legal_status_factor(patent.get("legal_status"))
    weights = scoring_weights(has_target, has_disease)
    metadata = metadata_completeness(patent)
    key_metadata_present = metadata["abstract"] and metadata["legal_status"]

    prd_score = compute_patent_risk_score(
        similarity=raw_similarity,
        target_match=target_match,
        disease_match=disease_match,
        legal_status=patent.get("legal_status"),
        has_target=has_target,
        has_disease=has_disease,
    )

    evidence_keys = (
        "molecule_match_level",
        "target_match_level",
        "indication_match_level",
        "mechanism_match_level",
    )
    evidence_present = any(patent.get(key) for key in evidence_keys)
    evidence_score = None
    if evidence_present:
        evidence_score = calculate_similarity_score(
            {
                "moleculeMatch": patent.get("molecule_match_level"),
                "targetMatch": patent.get("target_match_level"),
                "indicationMatch": patent.get("indication_match_level"),
                "mechanismMatch": patent.get("mechanism_match_level"),
            }
        )

    risk_score = prd_score
    if evidence_score is not None:
        # Keep PRD as the dominant term, but let structured evidence break ties.
        risk_score = round((prd_score * 0.8) + (evidence_score * 0.2), 1)

    patent["raw_similarity_score"] = raw_similarity
    patent["similarity_score"] = risk_score
    patent["risk_score"] = risk_score
    patent["patent_score"] = risk_score
    patent["risk_score_normalized"] = round(risk_score / 100.0, 4)
    patent["legal_status_factor"] = legal_factor
    patent["scoring_weights"] = weights
    patent["score_inputs"] = {
        "structural_similarity": raw_similarity,
        "target_overlap": target_match,
        "disease_overlap": disease_match,
        "legal_status_factor": legal_factor,
        "prd_score": prd_score,
        "evidence_score": evidence_score,
    }
    patent["metadata_completeness"] = metadata
    patent["confidence_label"] = compute_confidence_label(
        raw_similarity,
        target_match,
        disease_match,
        key_metadata_present,
    )

    if risk_score >= 75.0:
        patent["risk_label"] = "High"
    elif risk_score >= 40.0:
        patent["risk_label"] = "Medium"
    else:
        patent["risk_label"] = "Low"

    assumptions: list[str] = []
    if not has_target:
        assumptions.append(
            "No target submitted; target weight redistributed to similarity/legal status."
        )
    if not has_disease:
        assumptions.append(
            "No disease submitted; disease weight redistributed to similarity/legal status."
        )
    if assumptions:
        patent["scoring_assumptions"] = assumptions

    return patent


def rank_patents(patents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank patents by final similarity, then risk, then confidence."""

    def _rank_key(patent: dict[str, Any]) -> tuple[float, float, float, float]:
        raw_similarity = float(patent.get("raw_similarity_score", 0.0))
        risk = float(patent.get("risk_score", patent.get("patent_score", 0.0)))
        confidence = patent.get("confidence_label", "Low")
        confidence_rank = {"High": 3.0, "Medium": 2.0, "Low": 1.0}.get(confidence, 1.0)
        target = float(patent.get("target_match", 0.0))
        disease = float(patent.get("disease_match", 0.0))
        return (risk, raw_similarity, confidence_rank, max(target, disease))

    return sorted(patents, key=_rank_key, reverse=True)


def compute_overall_recommendation(
    patent_scores: list[float],
    evidence_sufficient: bool,
) -> tuple[str, str]:
    """
    Produce the top-level risk recommendation.

    Scores may be supplied as 0-1 or 0-100 values.
    """
    if not evidence_sufficient:
        return (
            "Requires Expert Review",
            "Insufficient evidence: fewer than 3 patents were found. "
            "Absence of matches does not guarantee freedom to operate.",
        )

    if not patent_scores:
        return (
            "Requires Expert Review",
            "No patents found. Cannot assess patentability risk "
            "without evidence.",
        )

    max_score = max(patent_scores)
    if max_score <= 1.0:
        max_score *= 100.0

    if max_score >= 75.0:
        return (
            "High Patent Risk",
            f"Maximum per-patent risk score of {max_score:.0f} meets "
            "the high-risk threshold (75). At least one patent shows "
            "significant weighted overlap with the submitted molecule.",
        )
    if max_score >= 40.0:
        return (
            "Requires Expert Review",
            f"Maximum per-patent risk score of {max_score:.0f} falls in "
            "the review range (40-74). Professional patent review is "
            "recommended.",
        )
    return (
        "Low Patent Risk",
        f"Maximum per-patent risk score of {max_score:.0f} is below "
        "the concern threshold (40). No significant weighted patent overlaps "
        "detected, but this is not a legal opinion.",
    )
