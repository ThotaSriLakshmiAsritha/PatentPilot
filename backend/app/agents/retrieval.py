"""
PatentPilot Retrieval Agent.

Orchestrates patent retrieval from SureChEMBL and keyword-based
target/disease matching.
"""

import asyncio
import logging
import re
from typing import Any

from app.config import settings
from app.services.epo_ops import EPOOPSClient
from app.services.surechembl import SureChEMBLClient

logger = logging.getLogger(__name__)

_ENTITY_ALIASES: dict[str, set[str]] = {
    "cox": {"cox", "cyclooxygenase", "prostaglandin-endoperoxide synthase"},
    "cox-1": {"cox-1", "cox1", "cyclooxygenase-1", "ptgs1"},
    "cox-2": {"cox-2", "cox2", "cyclooxygenase-2", "ptgs2"},
    "egfr": {"egfr", "erbb1", "epidermal growth factor receptor"},
    "vegfr2": {"vegfr2", "vegfr-2", "kdr", "flk1", "vascular endothelial growth factor receptor 2"},
    "pain": {"pain", "analgesia", "analgesic"},
    "inflammation": {"inflammation", "inflammatory", "anti-inflammatory"},
    "rheumatoid arthritis": {"rheumatoid arthritis", "ra", "arthritis"},
    "cancer": {"cancer", "tumor", "tumour", "neoplasm", "oncology"},
    "diabetes": {"diabetes", "diabetic", "hyperglycemia", "hyperglycaemia"},
}

_PHARMA_RELEVANCE_KEYWORDS = {
    "active component",
    "active ingredient",
    "administration",
    "analgesic",
    "antipyretic",
    "anti-inflammatory",
    "antitumor",
    "antiviral",
    "cancer",
    "capsule",
    "clinical",
    "disease",
    "dosage",
    "drug",
    "inhibitor",
    "medicament",
    "medicine",
    "metastasis",
    "pharmaceutical",
    "pharmacological",
    "prevention tumor",
    "receptor",
    "suppository",
    "tablet",
    "therapeutic",
    "therapy",
    "treatment",
    "tumor",
}

_CHEMISTRY_RELEVANCE_KEYWORDS = {
    "acid",
    "alkaloid",
    "analog",
    "analogue",
    "aspirin",
    "biological",
    "compound",
    "conjugate",
    "derivative",
    "ester",
    "extract",
    "flavonoid",
    "glycoside",
    "gentiopicrin",
    "molecule",
    "naringenin",
    "organic",
    "pesticide",
    "preparation method",
    "synthesis",
    "ursolic",
}

_INCIDENTAL_DOMAIN_KEYWORDS = {
    "adhesive layer",
    "camera support",
    "color measurement",
    "copper wire",
    "crop protection",
    "display panel",
    "electronic device",
    "electronic installation",
    "electroluminescence",
    "enameled",
    "energy storage",
    "epoxy resin",
    "etching method",
    "feature recognition",
    "flame retardant",
    "holographic",
    "interior wall",
    "liquid developer",
    "liquid-liquid extraction",
    "mask",
    "motor",
    "navigation technology",
    "optical film",
    "pattern forming",
    "putty powder",
    "resin composition",
    "robot",
    "stopper structure",
    "thermoplastic polyurethane",
    "waterproof",
    "water-soluble surfactant",
}

_STRONG_PHARMA_TITLE_KEYWORDS = {
    "analgesic",
    "antibody",
    "antipyretic",
    "clinical",
    "diagnosis",
    "disease",
    "drug",
    "medical",
    "medicine",
    "pharmaceutical",
    "suppository",
    "therapy",
    "treatment of disease",
    "tumor",
}


def _build_patent_url(patent_id: str) -> str | None:
    """
    Build a Google Patents URL from a SureChEMBL document ID.

    Google Patents generally accepts the patent number without the dash
    between the country code and numeric portion, e.g. CN-104387360-B ->
    CN104387360B.
    """
    if not patent_id or patent_id == "UNKNOWN":
        return None

    normalized = patent_id.replace("-", "")
    return f"https://patents.google.com/patent/{normalized}/en"


def _normalize_query_terms(query: str | None) -> set[str]:
    """Normalize target/disease text into lightweight entity aliases."""
    if not query:
        return set()

    normalized = " ".join(re.findall(r"[a-z0-9+-]+", query.lower()))
    if not normalized:
        return set()

    terms = {normalized}
    terms.update(term for term in normalized.replace("/", " ").split() if len(term) > 1)

    expanded = set(terms)
    for canonical, aliases in _ENTITY_ALIASES.items():
        if canonical in terms or any(alias in normalized for alias in aliases):
            expanded.update(aliases)
            expanded.add(canonical)
    return expanded


def _keyword_overlap(query: str | None, text: str) -> float:
    """
    Compute simple keyword overlap between *query* and *text*.

    Returns the fraction of query words found in the text (case-insensitive).
    """
    if not query:
        return 0.0

    query_terms = _normalize_query_terms(query)
    if not query_terms:
        return 0.0

    text_lower = text.lower()
    matches = sum(1 for term in query_terms if term in text_lower)
    return round(matches / len(query_terms), 4)


def _summarize_abstract(abstract: str | None, max_chars: int = 260) -> str | None:
    """Create a short, readable abstract preview without extra dependencies."""
    if not abstract:
        return None

    text = " ".join(abstract.split())
    if not text:
        return None

    sentence_endings = [". ", "! ", "? "]
    cut = len(text)
    for marker in sentence_endings:
        idx = text.find(marker)
        if idx != -1:
            cut = min(cut, idx + 1)

    preview = text[:cut].strip()
    if len(preview) > max_chars:
        preview = preview[: max_chars - 1].rstrip() + "…"
    return preview


def _subject_matter_relevance(patent: dict[str, Any]) -> tuple[bool, str]:
    """
    Filter incidental exact-lookup hits using patent title/abstract text.

    SureChEMBL's exact chemical lookup can return documents where the queried
    compound is merely mentioned as an additive/reagent. The live document
    payload does not include mention counts or relevance scores, so this keeps
    patents with medicinal/chemical subject matter and drops obvious robotics,
    display, motor, and materials-device hits.
    """
    title_text = str(patent.get("title") or "").lower()
    text = " ".join(
        filter(
            None,
            [
                patent.get("title"),
                patent.get("abstract_summary"),
                patent.get("abstract"),
            ],
        )
    ).lower()
    if not text:
        return (False, "missing title/abstract text")

    pharma_hits = sorted(term for term in _PHARMA_RELEVANCE_KEYWORDS if term in text)
    chemistry_hits = sorted(term for term in _CHEMISTRY_RELEVANCE_KEYWORDS if term in text)
    incidental_hits = sorted(term for term in _INCIDENTAL_DOMAIN_KEYWORDS if term in text)
    title_incidental_hits = sorted(
        term for term in _INCIDENTAL_DOMAIN_KEYWORDS if term in title_text
    )
    strong_title_hits = sorted(
        term for term in _STRONG_PHARMA_TITLE_KEYWORDS if term in title_text
    )

    if title_incidental_hits and not strong_title_hits:
        return (
            False,
            f"incidental title domain: {', '.join(title_incidental_hits[:3])}",
        )
    if pharma_hits:
        return (True, f"pharma keywords: {', '.join(pharma_hits[:3])}")
    if incidental_hits:
        return (False, f"incidental domain keywords: {', '.join(incidental_hits[:3])}")
    if len(chemistry_hits) >= 2:
        return (True, f"chemistry keywords: {', '.join(chemistry_hits[:3])}")
    return (False, "insufficient pharma/chemistry subject-matter keywords")


def _filter_subject_matter_relevance(
    patents: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    relevant: list[dict[str, Any]] = []
    for patent in patents:
        is_relevant, reason = _subject_matter_relevance(patent)
        patent["retrieval_relevance_reason"] = reason
        if is_relevant:
            relevant.append(patent)
        else:
            logger.info(
                "Filtered incidental SureChEMBL hit %s (%s): %s",
                patent.get("patent_id", "UNKNOWN"),
                patent.get("title") or "Untitled",
                reason,
            )
    return relevant


async def _enrich_patent(
    patent: dict[str, Any],
    target: str | None,
    disease: str | None,
    epo_client: EPOOPSClient,
) -> dict[str, Any]:
    patent_id = patent.get("patent_id", "UNKNOWN")
    title = patent.get("title")

    biblio_result, legal_status = await asyncio.gather(
        epo_client.get_patent_biblio(patent_id),
        epo_client.get_legal_status(patent_id),
    )
    biblio = biblio_result if isinstance(biblio_result, dict) else {}
    abstract = biblio.get("abstract")
    abstract_source = biblio.get("abstract_source")
    if not abstract and hasattr(epo_client, "get_google_patent_abstract"):
        abstract = await epo_client.get_google_patent_abstract(patent_id)
        abstract_source = "Google Patents" if abstract else abstract_source
    abstract_summary = _summarize_abstract(abstract)

    enriched_patent: dict[str, Any] = {
        "patent_id": patent_id,
        "source": patent.get("source", "SureChEMBL"),
        "title": biblio.get("title") or title,
        "patent_url": _build_patent_url(patent_id),
        "raw_similarity_score": float(patent.get("similarity_score", 0.0)),
        "abstract": abstract,
        "abstract_source": abstract_source,
        "abstract_summary": abstract_summary,
        "assignee": biblio.get("assignee"),
        "pub_date": biblio.get("pub_date"),
        "legal_status": legal_status,
        "similarity_score": float(patent.get("similarity_score", 0.0)),
    }

    searchable_text = " ".join(
        filter(None, [enriched_patent["title"], abstract_summary, abstract])
    )
    enriched_patent["target_match"] = _keyword_overlap(target, searchable_text)
    enriched_patent["disease_match"] = _keyword_overlap(disease, searchable_text)
    return enriched_patent


async def retrieve_patents(
    canonical_smiles: str,
    target: str | None,
    disease: str | None,
    threshold: float = 0.7,
    keyword_only: bool = False,
    surechembl_client: SureChEMBLClient | None = None,
    epo_client: EPOOPSClient | None = None,
) -> list[dict[str, Any]]:
    """
    Retrieve patents for *canonical_smiles*.

    Steps:
        1. Query SureChEMBL for structurally-similar compounds.
        2. Compute target_match and disease_match via keyword overlap.
        3. Return results sorted by similarity_score (descending).

    Args:
        canonical_smiles: Canonicalized SMILES of the query molecule.
        target: Optional biological target for keyword matching.
        disease: Optional disease area for keyword matching.
        threshold: Tanimoto similarity threshold for SureChEMBL query.
        surechembl_client: Injected SureChEMBL client (or creates one).

    Returns:
        List of SureChEMBL patent dicts with keyword match annotations.
    """
    if surechembl_client is None:
        surechembl_client = SureChEMBLClient()
    if epo_client is None:
        epo_client = EPOOPSClient()

    # Step 1 — SureChEMBL search
    if keyword_only and hasattr(surechembl_client, "search_by_keywords"):
        logger.info("Querying SureChEMBL keyword fallback for target/disease …")
        raw_patents = await surechembl_client.search_by_keywords(target, disease)
    else:
        logger.info(
            "Querying SureChEMBL (threshold=%.2f) for SMILES=%s …",
            threshold,
            canonical_smiles[:50],
        )
        raw_patents = await surechembl_client.search_by_similarity(
            canonical_smiles, threshold=threshold
        )
    logger.info("SureChEMBL returned %d candidate patent(s).", len(raw_patents))

    enriched = await asyncio.gather(
        *(_enrich_patent(patent, target, disease, epo_client) for patent in raw_patents)
    )

    if not keyword_only:
        before_filter = len(enriched)
        enriched = _filter_subject_matter_relevance(enriched)
        logger.info(
            "SureChEMBL subject-matter filter kept %d/%d candidate patent(s).",
            len(enriched),
            before_filter,
        )

    # Step 3 — sort by similarity descending
    enriched.sort(key=lambda p: p.get("similarity_score", 0.0), reverse=True)
    enriched = enriched[: settings.TOP_N_PATENTS]

    logger.info("Retrieval complete: %d enriched patent(s).", len(enriched))
    return enriched
