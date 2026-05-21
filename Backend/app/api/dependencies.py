"""
Dependency injection factories.

All FastAPI `Depends(...)` targets live here.
Keeps endpoint files thin and makes the dependency graph explicit.
"""
from typing import Annotated

from fastapi import Depends
from neo4j import AsyncSession as Neo4jSession
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_neo4j_session, get_sql_session
from app.repositories.graph_repository import GraphRepository
from app.repositories.progress_repository import ProgressRepository
from app.services.skill_service import SkillService
from app.services.user_service import UserService


# ---------------------------------------------------------------------------
# Repository dependencies
# ---------------------------------------------------------------------------

def get_graph_repo(
    neo4j_session: Annotated[Neo4jSession, Depends(get_neo4j_session)],
) -> GraphRepository:
    return GraphRepository(session=neo4j_session)


def get_progress_repo(
    sql_session: Annotated[AsyncSession, Depends(get_sql_session)],
) -> ProgressRepository:
    return ProgressRepository(session=sql_session)


# ---------------------------------------------------------------------------
# Service dependencies
# ---------------------------------------------------------------------------

def get_skill_service(
    graph_repo: Annotated[GraphRepository, Depends(get_graph_repo)],
    progress_repo: Annotated[ProgressRepository, Depends(get_progress_repo)],
) -> SkillService:
    return SkillService(graph_repo=graph_repo, progress_repo=progress_repo)


def get_user_service(
    progress_repo: Annotated[ProgressRepository, Depends(get_progress_repo)],
    graph_repo: Annotated[GraphRepository, Depends(get_graph_repo)],
) -> UserService:
    return UserService(progress_repo=progress_repo, graph_repo=graph_repo)


# ---------------------------------------------------------------------------
# Type aliases (for cleaner endpoint signatures)
# ---------------------------------------------------------------------------

GraphRepoDep = Annotated[GraphRepository, Depends(get_graph_repo)]
ProgressRepoDep = Annotated[ProgressRepository, Depends(get_progress_repo)]
SkillServiceDep = Annotated[SkillService, Depends(get_skill_service)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
