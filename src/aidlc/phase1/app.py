"""Lightweight FastAPI web server for the Phase 1 Product Agent (BA + HITL) Workbench."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from aidlc.core.config import PlatformSettings
from aidlc.phase1.session import Phase1SessionService

_STATIC_DIR = Path(__file__).resolve().parent / "static"


class CreateSessionRequest(BaseModel):
    title: str | None = None
    language: Literal["vi", "en"] = "vi"


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)


class GenerateRequest(BaseModel):
    extra_instructions: str = ""


def create_phase1_app(
    *,
    settings: PlatformSettings | None = None,
    service: Phase1SessionService | None = None,
) -> FastAPI:
    svc = service or Phase1SessionService(settings=settings)
    app = FastAPI(title="AI-DLC Phase 1 — Product Agent (BA + HITL) Workbench", version="0.1.0")
    app.state.phase1_service = svc

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html_path = _STATIC_DIR / "index.html"
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))

    @app.get("/api/phase1/status")
    async def get_status() -> dict[str, Any]:
        return svc.get_status_info()

    @app.get("/api/phase1/sessions")
    async def list_sessions() -> dict[str, Any]:
        return {"sessions": svc.list_sessions()}

    @app.post("/api/phase1/sessions")
    async def create_session(payload: CreateSessionRequest) -> dict[str, Any]:
        session = svc.create_session(title=payload.title, language=payload.language)
        return session.model_dump(mode="json")

    @app.get("/api/phase1/sessions/{session_id}")
    async def get_session(session_id: str) -> dict[str, Any]:
        try:
            session = svc.get_session(session_id)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return session.model_dump(mode="json")

    @app.delete("/api/phase1/sessions/{session_id}")
    async def delete_session(session_id: str) -> dict[str, Any]:
        try:
            svc.delete_session(session_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True}

    @app.post("/api/phase1/sessions/{session_id}/chat")
    async def chat_turn(session_id: str, payload: ChatRequest) -> dict[str, Any]:
        try:
            session = await svc.send_message(session_id, payload.message)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return session.model_dump(mode="json")

    @app.post("/api/phase1/sessions/{session_id}/generate")
    async def generate_artifacts(session_id: str, payload: GenerateRequest) -> dict[str, Any]:
        try:
            session = await svc.generate_artifacts(session_id, extra_instructions=payload.extra_instructions)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return session.model_dump(mode="json")

    @app.get("/api/phase1/sessions/{session_id}/artifacts/{filename}")
    async def download_artifact(session_id: str, filename: str) -> Response:
        try:
            session = svc.get_session(session_id)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        art = session.artifacts.get(filename)
        if art is None:
            raise HTTPException(status_code=404, detail=f"Artifact '{filename}' not found.")
        return Response(
            content=art.content,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/api/phase1/sessions/{session_id}/download.zip")
    async def download_zip(session_id: str) -> Response:
        try:
            data = svc.build_artifacts_zip(session_id)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return Response(
            content=data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="ba-artifacts-{session_id}.zip"'},
        )

    return app
