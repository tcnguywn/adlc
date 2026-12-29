"""Projects REST router (`/api/v1/projects`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from aidlc.api.deps import get_current_user, get_db_session
from aidlc.core.exceptions import NotFoundError
from aidlc.db import ProjectModel, UserModel

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


class ProjectCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    idea: str = Field(min_length=1)
    constraints: list[str] = Field(default_factory=list)
    preferred_stack: str | None = None
    project_language: str = "vi"
    repo_url: str | None = None


class ProjectResponse(BaseModel):
    id: str
    owner_id: str
    name: str
    description: str
    initial_input: dict[str, Any]
    repo_url: str | None


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreateRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectResponse:
    project = ProjectModel(
        owner_id=user.id,
        name=payload.name,
        description=payload.description,
        initial_input={
            "idea": payload.idea,
            "constraints": payload.constraints,
            "preferred_stack": payload.preferred_stack,
            "project_language": payload.project_language,
        },
        repo_url=payload.repo_url,
    )
    session.add(project)
    await session.commit()
    return ProjectResponse(
        id=project.id,
        owner_id=project.owner_id,
        name=project.name,
        description=project.description,
        initial_input=project.initial_input,
        repo_url=project.repo_url,
    )


@router.get("", response_model=list[ProjectResponse])
async def list_projects(
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[ProjectResponse]:
    rows = (
        await session.execute(
            select(ProjectModel).where(ProjectModel.owner_id == user.id).order_by(desc(ProjectModel.created_at))
        )
    ).scalars().all()
    return [
        ProjectResponse(
            id=p.id,
            owner_id=p.owner_id,
            name=p.name,
            description=p.description,
            initial_input=p.initial_input,
            repo_url=p.repo_url,
        )
        for p in rows
    ]


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectResponse:
    project = await session.get(ProjectModel, project_id)
    if project is None or project.owner_id != user.id:
        raise NotFoundError("Project", project_id)
    return ProjectResponse(
        id=project.id,
        owner_id=project.owner_id,
        name=project.name,
        description=project.description,
        initial_input=project.initial_input,
        repo_url=project.repo_url,
    )
