import asyncio
import json
import os
import uuid
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

load_dotenv(Path(__file__).with_name(".env"))

app = FastAPI(title="AI Research Assistant")

DEFAULT_ORIGINS = [
    "https://ai-agent-sooty-eight.vercel.app",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def get_allowed_origins() -> list[str]:
    """Builds a deduplicated CORS origin list from ALLOWED_ORIGINS and required defaults."""
    raw = os.getenv("ALLOWED_ORIGINS", "")
    configured = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
    if "*" in configured:
        return ["*"]
    return list(dict.fromkeys([*DEFAULT_ORIGINS, *configured]))


allowed_origins = get_allowed_origins()
allowed_origin_regex = (
    None
    if allowed_origins == ["*"]
    else os.getenv("ALLOWED_ORIGIN_REGEX", r"https://.*\.onrender\.com")
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=allowed_origin_regex,
    allow_methods=["*"],
    allow_headers=["*"],
)

jobs: dict[str, asyncio.Queue] = {}


class ResearchRequest(BaseModel):
    topic: str


def get_openrouter_key() -> str:
    """Returns the configured OpenRouter API key without surrounding whitespace."""
    return os.getenv("OPENROUTER_API_KEY", "").strip()


async def ask_llm(role: str, prompt: str) -> str:
    """Calls OpenRouter's free model router if a key is set; otherwise returns a demo response."""
    openrouter_key = get_openrouter_key()

    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0)) as client:
        if openrouter_key:
            r = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {openrouter_key}",
                    "HTTP-Referer": os.getenv("OPENROUTER_REFERER", "https://ai-agent-sooty-eight.vercel.app"),
                    "X-Title": "AI Research Assistant",
                },
                json={
                    "model": "openrouter/free",
                    "messages": [
                        {"role": "system", "content": f"You are a {role}."},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            if r.is_error:
                try:
                    detail = r.json().get("error", {}).get("message", r.text)
                except ValueError:
                    detail = r.text
                raise RuntimeError(f"OpenRouter API returned HTTP {r.status_code}: {detail[:1000]}")
            choices = r.json().get("choices") or []
            answer = choices[0].get("message", {}).get("content") if choices else None
            if not answer:
                raise RuntimeError(f"OpenRouter returned no text for the {role} response.")
            return answer

    await asyncio.sleep(1.2)
    return f"[Demo {role}] Summary for: {prompt[:80]}..."


async def run_agents(job_id: str, topic: str) -> None:
    q = jobs[job_id]

    async def send(event: str, data: dict) -> None:
        await q.put(f"event: {event}\ndata: {json.dumps(data)}\n\n")

    try:
        # 1. Researcher Agent
        await send("agent_update", {"id": "researcher", "status": "running"})
        notes = await ask_llm("Researcher", f"List key facts and trends about: {topic}")
        await send("agent_update", {"id": "researcher", "status": "done"})

        # 2. Analyst Agent
        await send("agent_update", {"id": "analyst", "status": "running"})
        analysis = await ask_llm("Analyst", f"Analyze opportunities and risks from:\n{notes}")
        await send("agent_update", {"id": "analyst", "status": "done"})

        # 3. Writer Agent
        await send("agent_update", {"id": "writer", "status": "running"})
        if get_openrouter_key():
            report = await ask_llm(
                "Report Writer",
                f"Write a clean Markdown report on '{topic}' using:\n{notes}\n\n{analysis}",
            )
        else:
            report = (
                f"# {topic}\n\n"
                f"> *Demo Mode (add `OPENROUTER_API_KEY` in `backend/.env` for live AI)*\n\n"
                f"## Key Findings\n- Rapid adoption and innovation in **{topic}**.\n"
                f"- Multi-agent workflows break complex tasks into Research, Analysis, and Writing.\n\n"
                f"## Conclusion\n**{topic}** benefits from clear structure and real-time observability."
            )
        await send("agent_update", {"id": "writer", "status": "done"})
        await send("completed", {"report": report})
    except Exception as e:
        await send("error_event", {"message": str(e) or "Research failed. Check the backend logs."})
    finally:
        await q.put(None)


@app.get("/")
async def root():
    return {
        "service": "AI Research Assistant",
        "status": "ok",
        "health": "/health",
    }


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "mode": "live" if get_openrouter_key() else "demo",
    }


@app.post("/api/research")
async def start_research(req: ResearchRequest):
    topic = req.topic.strip()
    if not topic:
        raise HTTPException(status_code=400, detail="Topic is required")
    job_id = str(uuid.uuid4())
    jobs[job_id] = asyncio.Queue()
    asyncio.create_task(run_agents(job_id, topic))
    return {"job_id": job_id}


@app.get("/api/research/{job_id}/stream")
async def stream_research(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    async def event_stream():
        q = jobs[job_id]
        try:
            while (msg := await q.get()) is not None:
                yield msg
        finally:
            jobs.pop(job_id, None)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
