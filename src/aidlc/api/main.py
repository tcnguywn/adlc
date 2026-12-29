"""FastAPI Platform API application factory with unified error envelope and all /api/v1 routers."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from aidlc.api.deps import TemporalWorkflowBridge, WorkflowBridge
from aidlc.api.routers import auth, projects, workflows
from aidlc.artifacts import ArtifactStore, LocalFSBlobStorage
from aidlc.core.config import PlatformSettings
from aidlc.core.exceptions import AiDlcError
from aidlc.core.logging import configure_logging
from aidlc.db.session import create_engine_for_url, create_session_factory, init_db_schema
from aidlc.definitions import DefinitionRegistry


def create_app(
    settings: PlatformSettings | None = None,
    *,
    workflow_bridge: WorkflowBridge | None = None,
) -> FastAPI:
    cfg = settings or PlatformSettings()
    configure_logging()

    engine = create_engine_for_url(cfg.database_url)
    session_factory = create_session_factory(engine)
    registry = DefinitionRegistry.load()
    blob_storage = LocalFSBlobStorage(cfg.blobs_root)
    artifact_store = ArtifactStore(registry, blob_storage)
    bridge: WorkflowBridge = workflow_bridge or TemporalWorkflowBridge(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await init_db_schema(engine)
        yield
        await engine.dispose()

    app = FastAPI(
        title="AI-DLC Platform API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.registry = registry
    app.state.blob_storage = blob_storage
    app.state.artifact_store = artifact_store
    app.state.workflow_bridge = bridge

    @app.exception_handler(AiDlcError)
    async def _handle_aidlc_error(_request: Request, exc: AiDlcError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.to_envelope())

    @app.exception_handler(HTTPException)
    async def _handle_http_error(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": f"HTTP_{exc.status_code}", "message": str(exc.detail), "details": None}},
        )

    @app.get("/health")
    async def health() -> dict[str, Any]:
        db_ok = False
        try:
            async with session_factory() as session:
                await session.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        return {
            "status": "ok" if db_ok else "degraded",
            "db": "ok" if db_ok else "error",
            "definition_revision": registry.definition_revision,
            "agents_count": len(registry.agents),
            "artifacts_count": len(registry.artifacts),
            "phases_count": len(registry.phases),
        }

    app.include_router(auth.router)
    app.include_router(projects.router)
    app.include_router(workflows.router)

    return app


app = create_app()
