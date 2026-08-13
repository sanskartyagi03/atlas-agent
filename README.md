# Atlas — Multi-Agent Research Orchestrator

**Atlas** is a production-grade autonomous multi-agent research orchestration framework built with **Python 3.12+**, **LangGraph**, **FastAPI**, **Pydantic v2**, and **Gemini API**. It accepts natural language research objectives, formulates execution plans, gathers grounded web evidence, rigorously validates research completeness, and synthesizes structured executive reports.

Unlike uncontrolled `while True` agent loops, Atlas enforces strict deterministic state management, central supervisor routing, dependency injection for offline/online execution, SSRF security guards, prompt injection boundaries, and multi-layered loop prevention.

It features both a **Rich CLI interface** and a **FastAPI-powered Web Demo UI** ready for public cloud deployment.

---

## Core Architecture

Atlas utilizes a **Stateful Centralized Supervisor Topology**. Specialist agents do **NOT** invoke one another directly; all state transitions pass through the **Supervisor Agent** or deterministic graph routing rules.

```text
                     ┌──────────────────┐
                     │    USER TASK     │
                     └────────┬─────────┘
                              │
                              ▼
                     ┌──────────────────┐
                     │ SUPERVISOR AGENT │
                     └────────┬─────────┘
                              │
         ┌────────────────────┼────────────────────┐
         │                    │                    │
         ▼                    ▼                    ▼
   PLANNER AGENT        SEARCH AGENT         SCRAPER AGENT
         │                    │                    │
         └────────────────────┼────────────────────┘
                              │
                              ▼
                     DATA PROCESSOR AGENT
                              │
                              ▼
                        RESEARCH AGENT
                              │
                              ▼
                       VALIDATOR AGENT  ◄── MUST EXECUTE BEFORE WRITER!
                        ┌─────┴─────┐
                        │           │
                     Failed      Passed
                        │           │
                        ▼           ▼
                    SUPERVISOR    WRITER AGENT
                        │           │
                    Re-search       ▼
                        │      FINAL REPORT
                        └───────────┘
```

---

## Real vs. Mock Execution Architecture & Dependency Injection

Atlas features clean **Dependency Injection** for all external tools and services:

| Component | Protocol / Abstract Base | Production Real Provider | Offline Mock Provider (`mock://`) |
|---|---|---|---|
| **LLM Engine** | `LLMProvider` | `GeminiLLMProvider` (`google-genai` SDK) | `MockLLMProvider` |
| **Web Search** | `SearchProvider` | `DuckDuckGoSearchProvider` / Tavily | `MockSearchProvider` (`mock://` URLs) |
| **Web Scraper** | `ScraperProvider` | `RealWebScraper` (`httpx` + `trafilatura`) | `MockWebScraper` (Zero HTTP calls) |

When `LLM_PROVIDER=mock` or `SEARCH_PROVIDER=mock`:
- Factory helpers (`get_llm_provider()`, `get_search_provider()`, `get_web_scraper()`) automatically inject `MockLLMProvider`, `MockSearchProvider`, and `MockWebScraper`.
- **Zero Network Calls**: `MockWebScraper` operates completely offline in memory using local `mock://` scheme fixtures. No HTTP requests or DNS resolution occur.

---

## FastAPI Web Layer & Browser UI

Atlas includes a production-ready FastAPI application (`app.web:app`) providing a clean REST API and a lightweight single-page browser interface.

### Endpoints
- `GET /`: Interactive web demo dashboard (HTML/CSS/Vanilla JS).
- `GET /health`: Health check endpoint returning `{"status": "ok", "service": "atlas-agent"}`.
- `POST /api/research`: Accepts `{"query": "..."}` and executes the exact same underlying Atlas LangGraph research graph.

### Response Schema (`POST /api/research`)
```json
{
  "task": "Compare PostgreSQL and MongoDB for a real-time chat application",
  "research_status": "COMPLETED",
  "validation_passed": true,
  "validation_score": 0.85,
  "summary": "...",
  "findings": [...],
  "evidence": [
    {
      "claim": "...",
      "source_url": "...",
      "source_title": "...",
      "quote_or_excerpt": "...",
      "confidence": 0.85
    }
  ],
  "sources": [...],
  "limitations": [...],
  "execution": {
    "iterations": 3,
    "llm_calls": 4,
    "search_queries": 1,
    "pages_scraped": 1,
    "execution_time_seconds": 16.42,
    "termination_reason": "VALIDATED"
  }
}
```

---

## The Agentic Refinement Loop (Gap-Driven Query Generation)

Atlas prevents cyclic agent loops by enforcing strict pipeline invariants and progress tracking:

### Pipeline Invariants:
1. `researcher` → **MUST ROUTE TO `validator`** (no direct jumping to `search` or `writer`).
2. `search` (with unvisited URLs) → **MUST ROUTE TO `scraper`**.
3. `scraper` → `data_processor` → `researcher` → `validator`.

### Refinement Mechanics:
1. **Researcher** extracts findings, claims, and identifies information gaps.
2. **Validator** evaluates coverage against the objective. If `validation_passed == False`:
   - Generates targeted **NEW gap-specific search queries** from `missing_info` / `gaps`.
   - Appends queries to `search_queries`.
   - Checks **Measurable Progress**: tracks new queries, new URLs, new scraped docs, new evidence, and score progress.
3. If no new queries can be generated, score is stagnant for 2 cycles, or budgets expire:
   - Validator sets `recommended_next_action = "finish"`.
   - Supervisor routes to **Writer Agent** to synthesize the best supported answer available without discarding evidence.

---

## Evidence Grounding & Report Invariants

Atlas enforces strict evidence-grounding invariants:
1. **Redefined Scrape Success**: A `ScrapedDocument` is marked `usable = True` and `success = True` **ONLY** if HTTP status is 200 AND text extraction produces non-empty text (`http_success and extraction_success and text.strip()`).
2. **Never Invent Evidence**: Every `EvidenceItem.source_url` MUST match a successfully scraped document's URL. Ungrounded or fabricated URLs are rejected by `ResearchAgent` and `ValidatorAgent`.
3. **Evidence Preservation on Termination**: If validation is incomplete (`validation_passed == False`) but grounded evidence exists (e.g., 10 findings and 4 usable sources), Writer generates a report with status **`PARTIAL_EVIDENCE`**, preserving all findings, evidence claims, and cited sources while explicitly noting remaining gaps.
4. **Zero-Evidence Invariant**: Status **`INSUFFICIENT_EVIDENCE`** is used **ONLY** when `len(evidence) == 0` or `len(valid_sources) == 0`.

---

## Report Status Definitions

- `COMPLETED`: Research passed all deterministic validation gates with verified grounded evidence (`validation_passed=True`, `termination_reason="VALIDATED"`).
- `PARTIAL_EVIDENCE`: Refinement terminated due to loop guard, stagnation, or budget cap while valid grounded evidence was accumulated (`validation_passed=False`, `termination_reason="PARTIAL_VALIDATION_BUDGET_EXHAUSTED"`). All evidence preserved.
- `INSUFFICIENT_EVIDENCE`: Research budget or search queries were exhausted before any usable grounded evidence could be retrieved (`len(evidence)==0`).
- `BUDGET_EXHAUSTED` / `LOOP_DETECTED`: LoopGuard termination triggers.

---

## LoopGuard — Multi-Layered Safeguards

Agent looping is governed by the deterministic `LoopGuard` service:
- **Max Graph Iterations (`MAX_ITERATIONS = 15`)**: Halts runaway execution loops.
- **Resource Budget Caps**: Enforces bounds on max LLM calls (`25`), search queries (`10`), and scraped pages (`20`).
- **Action Hashing**: Computes SHA256 hashes of `f"{agent}:{action}:{input}"`. Halts execution if identical actions repeat (`STATUS_LOOP_DETECTED`).
- **Sequence Pattern Detection**: Catches cyclic sequence patterns (e.g. `A -> B -> A -> B`).
- **Stagnation Guard**: Tracks validation score progress across turns. If score remains stagnant for 2 consecutive cycles, execution terminates gracefully and routes to Writer with `PARTIAL_EVIDENCE`.
- **Wall-Clock Deadline**: Enforces hard limit of 180 seconds on total workflow runtime. `execution_time_seconds` measures real elapsed workflow time.

---

## Running the Web Server & CLI

### 1. Environment Setup
```bash
cd atlas-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### 2. Start Web Application Locally
```bash
uvicorn app.web:app --reload --port 8000
```
Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.

### 3. Run CLI Mode
```bash
python -m app.main --verbose "Compare PostgreSQL and MongoDB for a real-time chat application"
```

---

## Running Tests

Run the full automated test suite using pytest (49 tests, 100% offline using mock providers):

```bash
pytest -v
```

Output:
```text
tests/test_grounding_and_integrity.py ....................               [ 40%]
tests/test_loop_guard.py .......                                         [ 55%]
tests/test_routing.py ....                                               [ 63%]
tests/test_scraper.py .....                                              [ 73%]
tests/test_state.py .                                                    [ 75%]
tests/test_supervisor.py ..                                              [ 79%]
tests/test_validator.py .                                                [ 81%]
tests/test_web.py ........                                               [ 97%]
tests/test_workflow.py .                                                 [100%]

======================== 49 passed in 1.31s =========================
```

---

## Docker Deployment

Build and run using Docker:
```bash
docker build -t atlas-agent .
docker run -p 8000:8000 --env-file .env atlas-agent
```

---

## Deployment to Render

The repository includes a production `render.yaml` configuration.

### Render Setup Instructions:
1. Push this repository to GitHub/GitLab.
2. Sign into [Render Dashboard](https://dashboard.render.com).
3. Click **New +** → **Blueprints** and connect your repository.
4. Render auto-detects `render.yaml`.
5. Configure the secret environment variables in Render's environment dashboard:
   - `LLM_API_KEY`: Your Gemini API key.
   - `LLM_PROVIDER`: `gemini`
   - `LLM_MODEL`: `gemini-3.1-flash-lite`
   - `SEARCH_PROVIDER`: `duckduckgo`
   - `APP_ENV`: `production`
6. Click **Deploy**. Render will build and deploy the web service with `/health` check path.

---

## Master Architecture Guide

For an in-depth technical breakdown, interview Q&A guide, and architectural reference, see [AGENTIC_AI_MASTER_GUIDE.md](file:///Users/sanskartyagi/Desktop/agenticai/atlas-agent/AGENTIC_AI_MASTER_GUIDE.md).
