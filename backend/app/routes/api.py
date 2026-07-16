"""
PatentPilot API Routes.

Defines the REST endpoints for patent analysis.
"""

import logging
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response

from app.models.schemas import (
    AnalysisRequest,
    AnalysisResponse,
    AnalysisListItem,
    PatentReviewUpdate,
)
from app.agents import coordinator, history, jobs

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")


def _analysis_to_markdown(analysis: dict[str, Any]) -> str:
    report = analysis.get("report", {})
    patents = analysis.get("patents", [])
    lines = [
        "# PatentPilot Patentability Report",
        "",
        f"- SMILES: `{analysis.get('canonical_smiles') or analysis.get('submitted_smiles', '')}`",
        f"- Target: {analysis.get('target') or 'Not specified'}",
        f"- Disease: {analysis.get('disease') or 'Not specified'}",
        f"- Overall recommendation: {analysis.get('overall_recommendation', 'N/A')}",
        f"- Evidence sufficient: {analysis.get('evidence_sufficient', False)}",
        "",
        "## Executive Summary",
        "",
        report.get("executive_summary") or "No executive summary available.",
        "",
        "## Recommendation Reasoning",
        "",
        analysis.get("recommendation_reasoning") or "No reasoning available.",
        "",
        "## Key Similar Patents",
        "",
    ]

    key_patents = report.get("key_patents") or []
    if key_patents:
        lines.extend(f"- {patent_id}" for patent_id in key_patents)
    else:
        lines.append("- None identified.")

    lines.extend(["", "## Potential Novelty Concerns", ""])
    concerns = report.get("novelty_concerns") or []
    if concerns:
        lines.extend(f"- {concern}" for concern in concerns)
    else:
        lines.append("- None identified.")

    lines.extend(["", "## Patents Requiring Manual Review", ""])
    manual_review = report.get("manual_review_list") or []
    if manual_review:
        lines.extend(f"- {patent_id}" for patent_id in manual_review)
    else:
        lines.append("- None identified.")

    lines.extend(["", "## Patent Evidence", ""])
    for patent in patents:
        inputs = patent.get("score_inputs", {})
        weights = patent.get("scoring_weights", {})
        lines.extend(
            [
                f"### {patent.get('patent_id', 'Unknown patent')}",
                "",
                f"- Title: {patent.get('title') or 'Not available'}",
                f"- Publication date: {patent.get('pub_date') or 'Not available'}",
                f"- Assignee: {patent.get('assignee') or 'Not available'}",
                f"- Legal status: {patent.get('legal_status') or 'Not available'}",
                f"- Raw structural similarity: {inputs.get('structural_similarity', patent.get('raw_similarity_score', 0.0))}",
                f"- Target overlap: {inputs.get('target_overlap', patent.get('target_match', 0.0))}",
                f"- Disease overlap: {inputs.get('disease_overlap', patent.get('disease_match', 0.0))}",
                f"- Legal status factor: {inputs.get('legal_status_factor', patent.get('legal_status_factor', 0.0))}",
                f"- Weights: {weights or 'Not available'}",
                f"- PRD risk score: {patent.get('risk_score', 0.0)}",
                f"- Confidence: {patent.get('confidence_label', 'Low')}",
                f"- Abstract Summary: {patent.get('abstract_summary') or patent.get('abstract') or 'Not available'}",
                "",
            ]
        )
    return "\n".join(lines).strip() + "\n"


def _analysis_to_styled_pdf(analysis: dict[str, Any]) -> bytes:
    """Render a styled PDF report without adding a late-stage dependency."""

    page_width = 612
    page_height = 792
    margin = 46
    content_width = page_width - (2 * margin)
    pages: list[list[str]] = [[]]
    y = 746.0

    def clean_text(text: Any) -> str:
        return " ".join(str(text or "").replace("\r", " ").replace("\n", " ").split())

    def pdf_text(text: Any) -> str:
        clean = " ".join(str(text or "").replace("\r", " ").replace("\n", " ").split())
        return clean.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    def color(hex_color: str) -> tuple[float, float, float]:
        value = hex_color.lstrip("#")
        return (
            int(value[0:2], 16) / 255,
            int(value[2:4], 16) / 255,
            int(value[4:6], 16) / 255,
        )

    def wrap(text: Any, max_chars: int) -> list[str]:
        words = clean_text(text).split()
        if not words:
            return []
        lines: list[str] = []
        current = words[0]
        for word in words[1:]:
            if len(current) + len(word) + 1 <= max_chars:
                current += f" {word}"
            else:
                lines.append(current)
                current = word
        lines.append(current)
        return lines

    def cmd(command: str) -> None:
        pages[-1].append(command)

    def new_page() -> None:
        nonlocal y
        pages.append([])
        y = 746.0

    def ensure_space(height: float) -> None:
        if y - height < 64:
            new_page()

    def text(
        value: Any,
        x: float,
        y_pos: float,
        size: int = 10,
        font: str = "F1",
        fill: str = "#111827",
    ) -> None:
        r, g, b = color(fill)
        cmd(f"BT /{font} {size} Tf {r:.3f} {g:.3f} {b:.3f} rg {x:.1f} {y_pos:.1f} Td ({pdf_text(value)}) Tj ET")

    def rect(
        x: float,
        y_pos: float,
        width: float,
        height: float,
        fill: str | None = None,
        stroke: str | None = None,
        line_width: float = 1.0,
    ) -> None:
        ops = ["q"]
        if fill:
            r, g, b = color(fill)
            ops.append(f"{r:.3f} {g:.3f} {b:.3f} rg")
        if stroke:
            r, g, b = color(stroke)
            ops.append(f"{r:.3f} {g:.3f} {b:.3f} RG {line_width:.1f} w")
        ops.append(f"{x:.1f} {y_pos:.1f} {width:.1f} {height:.1f} re")
        ops.append("B" if fill and stroke else "f" if fill else "S")
        ops.append("Q")
        cmd(" ".join(ops))

    def line(x1: float, y1: float, x2: float, y2: float, stroke: str = "#16A34A") -> None:
        r, g, b = color(stroke)
        cmd(f"q {r:.3f} {g:.3f} {b:.3f} RG 1.2 w {x1:.1f} {y1:.1f} m {x2:.1f} {y2:.1f} l S Q")

    def paragraph(value: Any, x: float, max_chars: int, size: int = 10, leading: int = 13) -> None:
        nonlocal y
        for wrapped in wrap(value, max_chars):
            ensure_space(leading + 2)
            text(wrapped, x, y, size=size, fill="#374151")
            y -= leading

    def section(title: str) -> None:
        nonlocal y
        ensure_space(34)
        y -= 8
        text(title, margin, y, size=14, font="F2", fill="#064E3B")
        y -= 5
        line(margin, y, margin + 180, y)
        y -= 18

    def bullet_list(items: list[Any], empty: str = "None identified.") -> None:
        nonlocal y
        values = items or [empty]
        for item in values:
            ensure_space(18)
            text("•", margin + 6, y, size=10, font="F2", fill="#16A34A")
            paragraph(item, margin + 22, 78, size=10, leading=12)
            y -= 2

    def recommendation_style(value: str) -> tuple[str, str, str]:
        if value == "High Patent Risk":
            return ("#FEE2E2", "#B91C1C", "#7F1D1D")
        if value == "Low Patent Risk":
            return ("#DCFCE7", "#15803D", "#064E3B")
        return ("#FEF3C7", "#D97706", "#78350F")

    report = analysis.get("report", {})
    patents = analysis.get("patents", [])
    smiles = analysis.get("canonical_smiles") or analysis.get("submitted_smiles") or "N/A"
    created_at = analysis.get("created_at") or "Unknown date"
    recommendation = analysis.get("overall_recommendation") or "Requires Expert Review"
    badge_fill, badge_stroke, badge_text = recommendation_style(recommendation)

    # Header
    rect(0, 720, page_width, 72, fill="#ECFDF5")
    text("PatentPilot — Patentability Report", margin, 758, size=20, font="F2", fill="#064E3B")
    text(f"Generated: {created_at}", margin, 738, size=9, fill="#4B5563")
    y = 706
    paragraph(f"Canonical SMILES: {smiles}", margin, 86, size=9, leading=12)
    if analysis.get("target"):
        paragraph(f"Target: {analysis.get('target')}", margin, 86, size=9, leading=12)
    if analysis.get("disease"):
        paragraph(f"Disease / Indication: {analysis.get('disease')}", margin, 86, size=9, leading=12)

    # Recommendation badge
    ensure_space(74)
    rect(margin, y - 52, content_width, 52, fill=badge_fill, stroke=badge_stroke, line_width=1.4)
    text("OVERALL RECOMMENDATION", margin + 18, y - 18, size=9, font="F2", fill=badge_text)
    text(recommendation, margin + 18, y - 39, size=17, font="F2", fill=badge_text)
    y -= 78

    section("Executive Summary")
    paragraph(report.get("executive_summary") or "No executive summary available.", margin, 88)

    section("Recommendation Reasoning")
    paragraph(analysis.get("recommendation_reasoning") or "No reasoning available.", margin, 88)

    section("Key Similar Patents")
    bullet_list(report.get("key_patents") or [])

    section("Potential Novelty Concerns")
    bullet_list(report.get("novelty_concerns") or [])

    section("Patents Requiring Manual Review")
    bullet_list(report.get("manual_review_list") or [])

    section("Patent Evidence")
    for patent in patents:
        inputs = patent.get("score_inputs", {})
        weights = patent.get("scoring_weights", {})
        title_lines = wrap(patent.get("title") or "Title not available", 74)[:3]
        summary_text = patent.get("abstract_summary") or patent.get("abstract") or "Not available"
        summary_lines = wrap(f"Abstract Summary: {summary_text}", 82)
        card_height = max(174, 142 + (len(title_lines) * 12) + (len(summary_lines) * 10))
        ensure_space(card_height + 18)
        card_top = y
        rect(margin, card_top - card_height, content_width, card_height, fill="#F9FAFB", stroke="#D1D5DB")
        text(patent.get("patent_id", "Unknown patent"), margin + 14, card_top - 20, size=12, font="F2", fill="#064E3B")
        title_y = card_top - 38
        for title_line in title_lines:
            text(title_line, margin + 14, title_y, size=10, font="F2", fill="#111827")
            title_y -= 12
        meta_y = title_y - 8
        text(f"Publication: {patent.get('pub_date') or 'Not available'}", margin + 14, meta_y, size=8, fill="#4B5563")
        text(f"Assignee: {patent.get('assignee') or 'Not available'}", margin + 190, meta_y, size=8, fill="#4B5563")
        text(f"Legal: {patent.get('legal_status') or 'Not available'}", margin + 390, meta_y, size=8, fill="#4B5563")

        table_y = meta_y - 26
        labels = [
            ("Similarity", inputs.get("structural_similarity", patent.get("raw_similarity_score", 0.0)), weights.get("similarity", 0.0)),
            ("Target", inputs.get("target_overlap", patent.get("target_match", 0.0)), weights.get("target", 0.0)),
            ("Disease", inputs.get("disease_overlap", patent.get("disease_match", 0.0)), weights.get("disease", 0.0)),
            ("Legal", inputs.get("legal_status_factor", patent.get("legal_status_factor", 0.0)), weights.get("legal", 0.0)),
        ]
        text("Factor", margin + 14, table_y, size=8, font="F2", fill="#374151")
        text("Input", margin + 110, table_y, size=8, font="F2", fill="#374151")
        text("Weight", margin + 170, table_y, size=8, font="F2", fill="#374151")
        for idx, (label, input_value, weight) in enumerate(labels, start=1):
            row_y = table_y - (idx * 13)
            text(label, margin + 14, row_y, size=8, fill="#374151")
            text(f"{input_value}", margin + 110, row_y, size=8, fill="#374151")
            text(f"{weight}", margin + 170, row_y, size=8, fill="#374151")
        text(f"PRD Risk Score: {patent.get('risk_score', 0.0)}", margin + 265, table_y - 13, size=9, font="F2", fill="#111827")
        text(f"Confidence: {patent.get('confidence_label', 'Low')}", margin + 265, table_y - 28, size=9, font="F2", fill="#111827")

        summary_y = table_y - 68
        for line_text in summary_lines:
            text(line_text, margin + 14, summary_y, size=8, fill="#4B5563")
            summary_y -= 10
        y = card_top - card_height - 18

    # Add footers after total page count is known.
    total_pages = len(pages)
    for index, page in enumerate(pages, start=1):
        page.append("q 0.902 0.906 0.922 RG 0.8 w 46 42 m 566 42 l S Q")
        page.append(
            f"BT /F1 8 Tf 0.420 0.447 0.502 rg 46 28 Td "
            f"(PatentPilot automated FTO triage report - not a legal opinion) Tj ET"
        )
        page.append(
            f"BT /F1 8 Tf 0.420 0.447 0.502 rg 512 28 Td "
            f"(Page {index} of {total_pages}) Tj ET"
        )

    content_streams = [
        "\n".join(page).encode("cp1252", errors="replace") for page in pages
    ]
    page_count = len(content_streams)
    first_page_obj = 4
    first_content_obj = first_page_obj + page_count
    font_regular_obj = first_content_obj + page_count
    font_bold_obj = font_regular_obj + 1

    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (
            b"<< /Type /Pages /Kids ["
            + b" ".join(f"{first_page_obj + i} 0 R".encode() for i in range(page_count))
            + f"] /Count {page_count} >>".encode()
        ),
        b"<< /Producer (PatentPilot) >>",
    ]
    for i in range(page_count):
        content_obj = first_content_obj + i
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_width} {page_height}] "
                f"/Resources << /Font << /F1 {font_regular_obj} 0 R /F2 {font_bold_obj} 0 R >> >> "
                f"/Contents {content_obj} 0 R >>"
            ).encode()
        )
    for stream in content_streams:
        objects.append(
            b"<< /Length "
            + str(len(stream)).encode()
            + b" >>\nstream\n"
            + stream
            + b"\nendstream"
        )
    objects.extend(
        [
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
        ]
    )

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{idx} 0 obj\n".encode())
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")
    xref_start = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R /Info 3 0 R >>\n"
        f"startxref\n{xref_start}\n%%EOF\n".encode()
    )
    return bytes(pdf)


async def _background_analysis(job_id: str, request: AnalysisRequest) -> None:
    try:
        result = await coordinator.run_pipeline(request)
        if result is None or not isinstance(result, dict):
            raise RuntimeError("Analysis pipeline returned an unexpected value")
        analysis_id = result.get("id")
        if not analysis_id:
            raise RuntimeError("Analysis pipeline did not persist result id")
        await jobs.update_job_status(job_id, "completed", analysis_id)
    except Exception as exc:
        logger.exception("Job %s failed during processing: %s", job_id, exc)
        await jobs.update_job_status(job_id, "failed", str(exc))


@router.post("/analyze", status_code=202)
async def analyze_molecule(
    request: AnalysisRequest,
    background_tasks: BackgroundTasks,
) -> dict[str, str]:
    """
    Accept a new analysis request and enqueue it for asynchronous processing.

    Returns a job ID immediately so the frontend can poll for completion.
    """
    logger.info(
        "POST /api/analyze — SMILES=%s, target=%s, disease=%s",
        request.smiles[:50],
        request.target,
        request.disease,
    )
    job_id = await jobs.create_job(request.dict())
    background_tasks.add_task(_background_analysis, job_id, request)
    return {"job_id": job_id}


@router.get("/job-status/{job_id}")
async def get_job_status(job_id: str) -> dict[str, Any]:
    job = await jobs.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    return {
        "id": job["id"],
        "status": job["status"],
        "analysis_id": job.get("analysis_id"),
        "error": job["error"],
    }


@router.get("/analyses", response_model=list[AnalysisListItem])
async def list_analyses() -> list[dict[str, Any]]:
    """Return a summary list of all past analyses, newest first."""
    try:
        return await history.list_analyses()
    except Exception as exc:
        logger.exception("Failed to list analyses: %s", exc)
        raise HTTPException(
            status_code=500,
            detail=f"Could not retrieve analyses: {exc}",
        )


@router.get("/analyses/{analysis_id}", response_model=AnalysisResponse)
async def get_analysis(analysis_id: str) -> dict[str, Any]:
    """Retrieve a single analysis by its ID."""
    try:
        result = await history.get_analysis(analysis_id)
    except Exception as exc:
        logger.exception("Failed to fetch analysis %s: %s", analysis_id, exc)
        raise HTTPException(
            status_code=500,
            detail=f"Could not retrieve analysis: {exc}",
        )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Analysis with id '{analysis_id}' not found.",
        )
    return result


@router.get("/analyses/{analysis_id}/export")
async def export_analysis(
    analysis_id: str,
    format: str = "markdown",
) -> Response:
    """Download a saved report as Markdown or a text-only PDF."""
    result = await history.get_analysis(analysis_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Analysis with id '{analysis_id}' not found.",
        )

    normalized_format = format.lower()
    filename_base = f"patentpilot-{analysis_id}"

    if normalized_format in ("markdown", "md"):
        markdown = _analysis_to_markdown(result)
        return Response(
            content=markdown,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename_base}.md"'
            },
        )
    if normalized_format == "pdf":
        return Response(
            content=_analysis_to_styled_pdf(result),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename_base}.pdf"'
            },
        )

    raise HTTPException(status_code=400, detail="format must be 'markdown' or 'pdf'")


@router.patch(
    "/analyses/{analysis_id}/patents/{patent_id}/review",
    response_model=AnalysisResponse,
)
async def update_patent_review(
    analysis_id: str,
    patent_id: str,
    update: PatentReviewUpdate,
) -> dict[str, Any]:
    """Persist analyst review metadata for a patent."""
    result = await history.update_patent_review(
        analysis_id,
        patent_id,
        update.reviewed,
        update.analyst_notes,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Analysis or patent not found.",
        )
    return result
