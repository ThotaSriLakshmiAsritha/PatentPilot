"""
Tests for SureChEMBL exact-hit subject-matter filtering.
"""

from __future__ import annotations

from app.agents.retrieval import _subject_matter_relevance


def test_subject_matter_filter_keeps_pharma_patent() -> None:
    keep, reason = _subject_matter_relevance(
        {
            "title": (
                "A kind of ursolic acid-Aspirin Conjugate and the application "
                "in preparation prevention tumor metastasis medicine thereof"
            ),
            "abstract": "The compound is used for preparation of medicine.",
        }
    )

    assert keep is True
    assert "pharma" in reason


def test_subject_matter_filter_rejects_incidental_materials_hit() -> None:
    keep, reason = _subject_matter_relevance(
        {
            "title": "Optical film with adhesive layer",
            "abstract": "A display panel material mentions aspirin as an additive.",
        }
    )

    assert keep is False
    assert "incidental title domain" in reason


def test_subject_matter_filter_rejects_water_treatment_hit() -> None:
    keep, reason = _subject_matter_relevance(
        {
            "title": (
                "Can be used for the liquid-liquid extraction compositions "
                "for the treatment of water-soluble surfactant"
            ),
            "abstract": "A separation composition for water treatment.",
        }
    )

    assert keep is False
    assert "incidental title domain" in reason
