# AGENTIC AI MASTER GUIDE — ATLAS MULTI-AGENT ORCHESTRATOR

This document is the authoritative technical reference for **Atlas — Multi-Agent Research Orchestrator**. It details system design decisions, multi-agent state graph mechanics, security boundaries, loop control algorithms, dependency injection patterns, web layer architecture, evidence grounding invariants, failure/partial state modeling, Render deployment, and technical interview preparation.

---

## 1. ARCHITECTURE OVERVIEW

Atlas implements a **Stateful Centralized Supervisor Topology** using **LangGraph**.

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

### Architectural Principles & Core Controls
1. **Centralized Decision Making & Invariant Routing**: The Supervisor Agent governs graph routing. Strict architectural invariants prevent cyclic agent loops:
   - `researcher` → **MUST ROUTE TO `validator`** (no direct jumps to `search` or `writer`).
   - `search` (with unvisited URLs) → **MUST ROUTE TO `scraper`**.
   - `scraper` → `data_processor` → `researcher` → `validator`.
2. **Dependency Injection**: Services (`LLMProvider`, `SearchProvider`, `ScraperProvider`) are injected at graph construction time. In mock mode (`LLM_PROVIDER=mock`), `MockWebScraper` operates 100% offline in memory with zero HTTP calls or socket connections.
3. **Shared Orchestrator Engine**: CLI (`app/main.py`) and FastAPI (`app/web.py` / `app/api/routes.py`) invoke the exact same core orchestrator engine (`app/services/orchestrator.py`).
4. **Gap-Driven Query Generation & Refinement**: When validation fails (`validation_passed == False`), `ValidatorAgent` generates targeted **NEW search queries** from identified gaps. If no new queries can be generated or score is stagnant across 2 turns, refinement terminates safely and routes to `WriterAgent`.
5. **Evidence Preservation & PARTIAL_EVIDENCE Status**: LoopGuard termination or incomplete validation DOES NOT wipe state. If valid grounded evidence exists when refinement halts, Writer generates a report with status **`PARTIAL_EVIDENCE`**, preserving all findings, evidence claims, and cited sources. Status **`INSUFFICIENT_EVIDENCE`** is used ONLY when zero grounded evidence exists.
6. **Deterministic Timing**: `execution_time_seconds` measures real elapsed workflow time using high-resolution timestamps.

---

## 2. WEB ARCHITECTURE & FASTAPI INTEGRATION

### Architecture Layers
- `app/web.py`: FastAPI application entrypoint serving static UI template at `GET /` and mounting API router.
- `app/api/routes.py`: Endpoint handlers for `GET /health` and `POST /api/research`.
- `app/api/schemas.py`: Pydantic request/response validation schemas (`ResearchRequest`, `ResearchResponse`, `HealthResponse`).
- `app/services/orchestrator.py`: Reusable, thread-safe workflow wrapper (`run_atlas_workflow`) consumed by both FastAPI and CLI.

### Request Lifecycle (`POST /api/research`)
1. **Input Validation**: Rejects empty strings, whitespace-only queries, or inputs exceeding 1000 characters (returns HTTP 400).
2. **Concurrency Control**: Enforces server-side concurrency limits via `asyncio.Semaphore(3)`. Returns HTTP 503 ("System busy") if maximum capacity is reached.
3. **Orchestrator Execution**: Launches `run_atlas_workflow`, executing LangGraph state transitions.
4. **Response Assembly**: Maps `AgentState` and `FinalReport` into a standardized response schema containing task, status, validation score, executive summary, findings, grounded evidence, cited sources, gaps, and execution metrics.
5. **Error Isolation**: Catches unhandled exceptions, logs detailed tracebacks server-side, and returns a clean HTTP 500 error without exposing stack traces, environment variables, or API keys.

---

## 3. AGENT SYSTEM BREAKDOWN & LIFECYCLE

| Agent | Responsibility | Implementation | Output Schema |
|---|---|---|---|
| **Supervisor Agent** | Inspects state & enforces pipeline invariants to route next action | LLM / Invariant Overrides | `SupervisorDecision` |
| **Planner Agent** | Formulates objective, steps, and targeted search queries | LLM Structured | `ResearchPlan` |
| **Search Agent** | Executes web searches and deduplicates queries/URLs | `SearchProvider` | State `search_results` |
| **Scraper Agent** | Fetches page text safely with SSRF protections | `ScraperProvider` | State `scraped_documents` |
| **Data Processor Agent** | Cleans text boilerplate and sets `usable` flags | Deterministic Python | State `scraped_documents` |
| **Research Agent** | Extracts claims, direct quotes, and source citations | LLM Structured | `ResearchOutput` |
| **Validator Agent** | Evaluates completeness score, generates gap queries, tracks progress | LLM + Gates | `ValidationResult` |
| **Writer Agent** | Synthesizes verified evidence into final report (`COMPLETED` / `PARTIAL_EVIDENCE`) | LLM Structured | `FinalReport` |

---

## 4. REAL VS. MOCK EXECUTION & DEPENDENCY INJECTION

Atlas uses clean abstraction protocols to separate application orchestration from underlying network services:

### 1. ScraperProvider Protocol
```python
@runtime_checkable
class ScraperProvider(Protocol):
    async def scrape(self, url: str) -> ScrapedDocument: ...
```
- `RealWebScraper`: Uses `httpx` and `trafilatura` to perform streaming HTTP GET requests with SSRF pre-flight validation and size caps.
- `MockWebScraper`: Conforms to `ScraperProvider`. Resolves `mock://` scheme URLs in memory without triggering network sockets, DNS resolution, or HTTP calls.

### 2. SearchProvider Protocol
```python
@runtime_checkable
class SearchProvider(Protocol):
    async def search(self, query: str, limit: int = 5) -> list[SearchResult]: ...
```
- `DuckDuckGoSearchProvider`: Uses live DuckDuckGo web search API.
- `MockSearchProvider`: Returns query-relevant `mock://` search targets.

---

## 5. TECHNICAL INTERVIEW QUESTIONS & ANSWERS

### Q1: What is an AI agent and what makes this system "agentic"?
**Answer**: An AI agent is an autonomous software system that perceives state, reasons about actions using an LLM, calls external tools, and iterates towards a goal based on execution feedback. Atlas is agentic because it dynamically formulates research plans, evaluates evidence completeness via a Validator Agent, re-routes state using a Supervisor Agent when gaps exist, executes multi-round refinement, and halts when validation bounds or safety guardrails are satisfied.

### Q2: How did you fix the repeated search/researcher cyclic loop in production?
**Answer**: In early runs, the LLM routed `researcher` directly back to `search` when gaps were identified, skipping `validator`, `scraper`, and `data_processor`. We fixed this by enforcing strict architectural pipeline invariants in the Supervisor:
1. `researcher` MUST route to `validator`.
2. `search` with unvisited URLs MUST route to `scraper`.
3. `validator` generates targeted NEW gap-specific search queries and checks measurable progress.
4. If no new queries exist or score is stagnant across 2 turns, Supervisor routes directly to `writer`.

### Q3: What happens when LoopGuard terminates execution? Is evidence lost?
**Answer**: No evidence is lost. LoopGuard termination means "stop autonomous refinement and synthesize the best supported report available." In `WriterAgent`, if `validation_passed == False` but valid grounded evidence exists (e.g. 10 findings and 4 usable sources), Writer synthesizes a report with status **`PARTIAL_EVIDENCE`**, preserving all findings, evidence claims, and cited sources while explicitly stating remaining limitations. Status `INSUFFICIENT_EVIDENCE` is reserved strictly for cases where zero grounded evidence exists.

### Q4: How do you prevent ungrounded evidence or hallucinated source URLs?
**Answer**: Atlas enforces three grounding invariants:
1. `ResearchAgent` verifies that every extracted `EvidenceItem.source_url` exists in the set of successfully scraped, usable documents (`usable=True`).
2. `ValidatorAgent` runs deterministic validation gates requiring that 100% of evidence URLs originate from scraped documents.
3. `WriterAgent` filters out any un-scraped search URLs or failed HTTP pages from the final report sources list.

### Q5: How do you guarantee that mock testing performs ZERO network calls?
**Answer**: Atlas uses dependency injection via `ScraperProvider` and `SearchProvider`. In mock mode, `get_web_scraper()` injects `MockWebScraper`, which resolves `mock://` scheme URLs purely in memory. Automated unit tests verify that end-to-end graph execution performs zero socket or DNS operations.

### Q6: How does LoopGuard prevent infinite loops?
**Answer**: LoopGuard enforces a multi-layered defense-in-depth strategy:
1. Hard iteration cap (`MAX_ITERATIONS = 15`).
2. Budget bounds (`max_llm_calls = 25`, `max_search_queries = 10`, `max_scraped_pages = 20`).
3. Action fingerprinting via SHA256 hashes (`sha256(f"{agent}:{action}:{input}".encode())`) to catch repeated identical operations.
4. Sequence pattern analysis to detect cyclic transitions (e.g. A->B->A->B).
5. Validation score stagnation tracking to halt when extra turns yield no improvement.
6. Hard wall-clock timeout of 180 seconds.

### Q7: How do you protect internal infrastructure against SSRF attacks?
**Answer**: `RealWebScraper` enforces strict pre-flight and post-redirect URL safety checks: blocking loopback addresses (`127.0.0.1`, `::1`), private IP subnets (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), and metadata endpoints (`169.254.169.254`). It performs DNS resolution before connecting to prevent DNS rebinding attacks and caps response body streaming at 2 MB.

---

## 6. HOW TO DEMO ATLAS TO AN INTERVIEWER OR MANAGER

Use this concise 2-3 minute script when presenting the project:

1. **The Core Problem (30 seconds)**:
   *"Standard single-prompt LLMs struggle with deep research because they hallucinate citations, lack web retrieval, and cannot self-evaluate completeness. Naive agent loops (`while True`) often get stuck in infinite retry cycles or burn API budgets."*

2. **The Atlas Solution & Architecture (60 seconds)**:
   *"Atlas solves this using a stateful LangGraph orchestrator with 8 specialized agents governed by a central Supervisor. Instead of agents blindly invoking one another, the Supervisor inspects state and enforces pipeline invariants. The system formulates a research plan, executes targeted web searches, scrapes real web pages with SSRF safety, extracts grounded claims, and passes evidence to a Validator Agent."*

3. **Validation & LoopGuard (40 seconds)**:
   *"If validation fails, the Validator identifies specific information gaps and generates new gap-specific queries to initiate another targeted research loop. To prevent runaway costs or infinite loops, LoopGuard enforces execution budgets, duplicate action hashing, stagnation checks, and wall-clock deadlines. If refinement stops early, evidence is never lost—Atlas generates a best-effort PARTIAL_EVIDENCE report."*

4. **Live Interface & API Demo (30 seconds)**:
   *"We built a production FastAPI web layer and single-page dashboard. Let me show you: when we submit a query like 'Compare PostgreSQL and MongoDB for a real-time chat application', we see real-time pipeline visualizer state, grounded evidence claims with direct source links, validation completeness scores, and execution resource metrics."*

---

## 7. COMMAND REFERENCE & DEPLOYMENT

### Run Unit & Integration Tests (49 Offline Tests)
```bash
pytest -v
```

### Run FastAPI Web Server
```bash
uvicorn app.web:app --reload --port 8000
```

### Run CLI Execution (Live Gemini + DuckDuckGo)
```bash
python -m app.main --verbose "Compare PostgreSQL and MongoDB for a real-time chat application"
```

### Render Production Deployment
1. Connect Git repository in Render Dashboard.
2. Select Blueprint using `render.yaml`.
3. Set environment secret `LLM_API_KEY` in Render environment variables.
4. Deploy and verify `/health`.
