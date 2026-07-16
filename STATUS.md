# PatentPilot Status

Last updated: 2026-07-14

This file is the project snapshot for "what is done, what is partial, and what remains."
It reflects the current codebase plus live smoke checks against the running app.

## Summary

- MVP backbone: implemented
- End-to-end app flow: working
- Mock/demo patent fallback: removed
- Backend tests: passing
- Frontend build/lint: passing
- Remaining work: live credentialed smoke checks and product polish

## Verified Working

### Backend

- SMILES validation and canonicalization via RDKit
- `/api/analyze` endpoint
- Deterministic scoring and recommendation logic
- Evidence sufficiency check with threshold retry and keyword fallback
- EPO OPS enrichment for bibliographic/legal metadata when credentials are configured
- PDF/Markdown report export
- Manual review notes and reviewed flags
- MongoDB persistence for analyses
- History list and analysis detail retrieval

### Frontend

- Landing page and molecule submission form
- History page
- Analysis detail page
- Patent table and patent cards
- Report view
- Risk and confidence badges

### Live checks performed

- `GET /health` returns `healthy`
- `POST /api/analyze` returns real analysis IDs
- Saved analyses can be reopened with `GET /api/analyses/{id}`
- Frontend production build succeeds
- Frontend lint succeeds
- Backend tests pass: `30 passed`

## Current Functional Scope

### 1. Molecule Submission

Status: Done

- Accepts required SMILES input
- Accepts optional target and disease fields
- Invalid SMILES returns `400`
- Valid SMILES are canonicalized before retrieval

Evidence:

- [backend/app/services/rdkit_service.py](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/backend/app/services/rdkit_service.py)
- [frontend/components/MoleculeForm.js](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/frontend/components/MoleculeForm.js)

### 2. Patent Retrieval

Status: Done, with nullable enrichment caveats

- Uses SureChEMBL for discovery and EPO OPS for metadata/legal-status enrichment
- No mock/demo patents are generated
- Live retrieval currently resolves a chemical ID from the query SMILES and fetches associated documents
- EPO OPS fields are nullable and missing values are surfaced as lower confidence/manual review
- If SureChEMBL returns nothing, the app now returns an honest empty result

Evidence:

- [backend/app/services/surechembl.py](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/backend/app/services/surechembl.py)
- [backend/app/agents/retrieval.py](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/backend/app/agents/retrieval.py)

### 3. Evidence Validation

Status: Done

- Retry loop exists
- It lowers thresholds and re-runs retrieval
- Keyword-only fallback is attempted when structural retrieval remains too narrow and target/disease context exists

Evidence:

- [backend/app/agents/validation.py](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/backend/app/agents/validation.py)

### 4. Risk Scoring

Status: Done

- PRD deterministic score formula is implemented
- Weight redistribution is implemented when target and/or disease are missing
- Overall recommendation uses the maximum patent score
- Low-evidence safety rule is enforced
- Legal-status factor consumes EPO OPS status when available

Evidence:

- [backend/app/agents/scoring.py](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/backend/app/agents/scoring.py)

### 5. AI Analysis

Status: Done, with fallback behavior

- Patent explanations are generated through Gemini when available
- Template fallback exists when Gemini is unavailable
- Prompts are grounded in retrieved fields

Evidence:

- [backend/app/services/gemini_service.py](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/backend/app/services/gemini_service.py)
- [backend/app/agents/analysis.py](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/backend/app/agents/analysis.py)

### 6. Report Generation

Status: Done

- Executive summary
- Key patents
- Novelty concerns
- Manual review list
- Markdown/PDF export endpoint and frontend download buttons

Evidence:

- [backend/app/agents/report.py](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/backend/app/agents/report.py)
- [frontend/components/ReportView.js](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/frontend/components/ReportView.js)

### 7. History

Status: Done

- Analyses are saved to MongoDB
- Past analyses can be listed and reopened

Evidence:

- [backend/app/agents/history.py](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/backend/app/agents/history.py)
- [frontend/app/history/page.js](C:/Users/T.S.L.Asritha/OneDrive/Desktop/PatentPilot/frontend/app/history/page.js)

## Partial / Needs Work

### PRD alignment gaps

- Live credentialed SureChEMBL + EPO OPS smoke checks should be repeated before submission
- `TOP_N_PATENTS` is defined, but the full PRD intent around "top 5-10" should be validated against the current UI behavior

### Product gaps

- Batch submission
- Semantic reranking
- Markush/genus support
- Team/workspace sharing

### Documentation gaps

- Keep README/STATUS synchronized as final smoke checks are completed

## Not Started

- Multi-molecule batch runs
- Embedding-based reranking
- Markush/genus parsing
- Collaboration and permissions

## Current Known Behavior

- If SureChEMBL returns no matching records, the app now returns zero patents instead of synthesizing demo data.
- Historical analyses already saved in MongoDB may still contain older demo records.
- The current live backend is working with SureChEMBL real data paths.
- Aspirin is a good positive test molecule:
  - SMILES: `CC(=O)Oc1ccccc1C(=O)O`
  - Target: `COX-2`
  - Disease: `Rheumatoid Arthritis`

## Recommended Next Steps

### Immediate

1. Repeat a live credentialed smoke check for SureChEMBL + EPO OPS retrieval.
2. Decide whether to keep or delete old demo analyses from MongoDB.
3. Tighten the validation agent fallback strategy.
4. Review confidence-label behavior against the PRD and adjust if needed.

### Near term

1. Add manual review controls.
2. Add report export.
3. Improve retrieval robustness with better fallback logic.
4. Add a smoke test script for the live backend path.

### Later

1. Semantic reranking
2. Markush/genus support
3. Batch submission
4. Team workspaces

## Test Status

- Backend unit tests: passing
- Frontend lint: passing
- Frontend production build: passing
- Live backend health check: passing
- Live analysis request: passing

## Notes

- The repository now prefers real SureChEMBL data over mock/demo data.
- The app is functional for end-to-end demos, but it is still not a legal FTO tool.
- Keep using the PRD as the source of truth for launch criteria.
