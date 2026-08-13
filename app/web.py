"""FastAPI Web Application Entrypoint for Atlas Multi-Agent Research Orchestrator."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from app.api.routes import router

BASE_DIR = Path(__file__).resolve().parent
INDEX_HTML_PATH = BASE_DIR / "templates" / "index.html"

app = FastAPI(
    title="Atlas Multi-Agent Research Orchestrator",
    description="Production web interface and API for Atlas autonomous multi-agent research graph.",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.include_router(router)


@app.get("/", response_class=HTMLResponse, tags=["Web Interface"])
async def serve_index() -> HTMLResponse:
    """Serves the polished single-page research dashboard UI."""
    if INDEX_HTML_PATH.exists():
        content = INDEX_HTML_PATH.read_text(encoding="utf-8")
        return HTMLResponse(content=content, status_code=200)
    return HTMLResponse(
        content="<h1>Atlas Web Interface</h1><p>Index template not found.</p>",
        status_code=444,
    )
