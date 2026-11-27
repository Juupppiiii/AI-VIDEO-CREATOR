"""
Dashboard — FastAPI server for the AI Content Crew.
Provides real-time visibility into the pipeline, bot status,
jobs, analytics, and Chief's command interface.
"""

from __future__ import annotations

import json
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader

from core.config import settings
from core.database import db, JobStatus
from core.logger import get_logger
from bots.manager.manager import ManagerBot
from bots.manager.monitor import health_report

log = get_logger("dashboard")

DASHBOARD_DIR = Path(__file__).parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database on startup."""
    db.initialize()
    log.info("Dashboard started at http://%s:%d", settings.dashboard.host, settings.dashboard.port)
    yield
    db.close()


app = FastAPI(title="AI Content Crew", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(DASHBOARD_DIR / "static")), name="static")

# Jinja2 environment — cache disabled for Python 3.14 compat (LRU key bug)
_jinja_env = Environment(
    loader=FileSystemLoader(str(DASHBOARD_DIR / "templates")),
    autoescape=True,
    cache_size=0,
)
templates = Jinja2Templates(env=_jinja_env)

manager = ManagerBot()


def _render(request: Request, template: str, context: dict) -> HTMLResponse:
    """Render a Jinja2 template, compatible with Starlette 1.x+."""
    tmpl = _jinja_env.get_template(template)
    context["request"] = request
    html = tmpl.render(context)
    return HTMLResponse(html)


# ── Pages ───────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def dashboard_home(request: Request):
    summary = db.get_dashboard_summary()
    health = health_report()
    recent_jobs = db.conn.execute(
        "SELECT * FROM jobs ORDER BY created_at DESC LIMIT 15"
    ).fetchall()

    return _render(request, "index.html", {
        "summary": summary,
        "health": health,
        "jobs": [dict(r) for r in recent_jobs],
    })


@app.get("/jobs", response_class=HTMLResponse)
async def jobs_page(request: Request, status: str = ""):
    if status:
        jobs = db.get_jobs_by_status(status)
    else:
        jobs = db.conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 50").fetchall()
        jobs = [dict(r) for r in jobs]

    return _render(request, "jobs.html", {
        "jobs": jobs,
        "current_status": status,
        "statuses": [s.value for s in JobStatus],
    })


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
async def job_detail(request: Request, job_id: int):
    job = db.get_job(job_id)
    if not job:
        return HTMLResponse("Job not found", status_code=404)

    logs = db.conn.execute(
        "SELECT * FROM job_logs WHERE job_id = ? ORDER BY created_at ASC", (job_id,)
    ).fetchall()

    scores = db.conn.execute(
        "SELECT * FROM quality_scores WHERE job_id = ? ORDER BY review_round ASC", (job_id,)
    ).fetchall()

    metadata = db.conn.execute(
        "SELECT * FROM content_metadata WHERE job_id = ? ORDER BY platform, variation_index", (job_id,)
    ).fetchall()

    publishes = db.get_publish_records(job_id)
    timing = db.get_pipeline_stats(job_id)

    return _render(request, "job_detail.html", {
        "job": job,
        "logs": [dict(r) for r in logs],
        "scores": [dict(r) for r in scores],
        "metadata": [dict(r) for r in metadata],
        "publishes": publishes,
        "timing": timing,
    })


@app.get("/bots", response_class=HTMLResponse)
async def bots_page(request: Request):
    health = health_report()
    return _render(request, "bots.html", {
        "health": health,
        "bots": health["bots"],
    })


@app.get("/analytics", response_class=HTMLResponse)
async def analytics_page(request: Request):
    rows = db.conn.execute("""
        SELECT pr.platform, cm.title, ad.views, ad.likes, ad.comments,
               ad.shares, ad.avg_view_duration, ad.snapshot_at, pr.publish_url
        FROM analytics_data ad
        JOIN publish_records pr ON ad.publish_record_id = pr.id
        LEFT JOIN content_metadata cm ON pr.metadata_id = cm.id
        ORDER BY ad.views DESC LIMIT 50
    """).fetchall()

    insights = db.get_recent_insights(limit=10)

    return _render(request, "analytics.html", {
        "analytics": [dict(r) for r in rows],
        "insights": insights,
    })


@app.get("/reports", response_class=HTMLResponse)
async def reports_page(request: Request):
    rows = db.conn.execute(
        "SELECT * FROM reports ORDER BY created_at DESC LIMIT 20"
    ).fetchall()

    return _render(request, "reports.html", {
        "reports": [dict(r) for r in rows],
    })


# ── Actions ─────────────────────────────────────────────────────

@app.post("/command")
async def run_command(command: str = Form(...)):
    result = manager.handle_command(command)
    return JSONResponse({"output": result})


@app.post("/jobs/{job_id}/approve")
async def approve_job(job_id: int):
    try:
        result = manager.publish_approved_job(job_id)
        return JSONResponse({"status": "ok", "result": result})
    except Exception as e:
        return JSONResponse({"status": "error", "message": str(e)}, status_code=400)


@app.post("/jobs/{job_id}/reject")
async def reject_job(job_id: int):
    db.update_job_status(job_id, JobStatus.QUEUED, "chief", "Rejected via dashboard")
    return JSONResponse({"status": "ok"})


@app.post("/jobs/{job_id}/retry")
async def retry_job(job_id: int):
    db.update_job_status(job_id, JobStatus.QUEUED, "chief", "Retried via dashboard")
    return JSONResponse({"status": "ok"})


# ── API Endpoints ───────────────────────────────────────────────

@app.get("/api/status")
async def api_status():
    return db.get_dashboard_summary()


@app.get("/api/health")
async def api_health():
    return health_report()


@app.get("/api/jobs")
async def api_jobs(status: str = "", limit: int = 50):
    if status:
        return db.get_jobs_by_status(status)
    rows = db.conn.execute(
        "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/insights")
async def api_insights():
    return db.get_recent_insights(limit=20)


def main():
    import uvicorn
    db.initialize()
    uvicorn.run(
        "dashboard.app:app",
        host=settings.dashboard.host,
        port=settings.dashboard.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
