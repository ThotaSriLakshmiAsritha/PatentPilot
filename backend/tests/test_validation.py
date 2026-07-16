"""
Tests for validation retry broadening and keyword fallback behavior.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.agents.validation import validate_evidence


@pytest.mark.asyncio
async def test_validation_retries_thresholds_and_keyword_fallback() -> None:
    calls: list[dict[str, Any]] = []

    async def fake_retrieve(
        canonical_smiles: str,
        target: str | None,
        disease: str | None,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        calls.append(kwargs)
        if kwargs.get("keyword_only"):
            return [{"patent_id": "KW1"}, {"patent_id": "KW2"}]
        if kwargs.get("threshold") == 0.5:
            return [{"patent_id": "B"}]
        if kwargs.get("threshold") == 0.3:
            return []
        return []

    patents, sufficient = await validate_evidence(
        [{"patent_id": "A"}],
        "CCO",
        "EGFR",
        "cancer",
        fake_retrieve,
    )

    assert sufficient is True
    assert [p["patent_id"] for p in patents] == ["A", "B", "KW1", "KW2"]
    assert calls[0]["threshold"] == 0.5
    assert calls[1]["threshold"] == 0.3
    assert calls[2]["keyword_only"] is True
