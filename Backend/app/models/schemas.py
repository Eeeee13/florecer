"""
Pydantic v2 schemas — the public contract of the API.

Deliberately kept separate from SQLAlchemy models to allow independent evolution.
"""
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.sql_models import SkillStatus


# ---------------------------------------------------------------------------
# Shared / base
# ---------------------------------------------------------------------------

class OrmBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Skill schemas (sourced from Neo4j)
# ---------------------------------------------------------------------------

class SkillNode(BaseModel):
    """Raw Neo4j skill node representation."""
    id: str
    name: str
    description: str
    branch_id: str
    difficulty: int = Field(ge=1, le=10)

    model_config = ConfigDict(from_attributes=True)


class SkillEdge(BaseModel):
    """A directed REQUIRES relationship between two skills."""
    from_skill_id: str
    to_skill_id: str


class SkillDetail(SkillNode):
    """Skill node enriched with user progress status."""
    status: SkillStatus = SkillStatus.LOCKED
    prerequisites: list[str] = Field(default_factory=list, description="IDs of prerequisite skills")
    unlocks: list[str] = Field(default_factory=list, description="IDs of skills this unlocks")


class SkillTreeResponse(BaseModel):
    """Full graph response: nodes + edges + per-user status."""
    nodes: list[SkillDetail]
    edges: list[SkillEdge]


# ---------------------------------------------------------------------------
# Completion
# ---------------------------------------------------------------------------

class CompleteSkillResponse(BaseModel):
    completed_skill_id: str
    newly_available_skills: list[SkillNode] = Field(
        default_factory=list,
        description="Skills that just became AVAILABLE after this completion",
    )
    message: str = "Skill completed successfully."


# ---------------------------------------------------------------------------
# User schemas
# ---------------------------------------------------------------------------

class UserCreate(BaseModel):
    username: Annotated[str, Field(min_length=3, max_length=64)]
    email: EmailStr
    password: Annotated[str, Field(min_length=8)]

    @field_validator("username")
    @classmethod
    def username_alphanumeric(cls, v: str) -> str:
        if not v.replace("_", "").replace("-", "").isalnum():
            raise ValueError("Username may only contain letters, numbers, hyphens and underscores.")
        return v


class UserRead(OrmBase):
    id: int
    username: str
    email: str


# ---------------------------------------------------------------------------
# Progress schemas
# ---------------------------------------------------------------------------

class UserProgressRead(OrmBase):
    id: int
    user_id: int
    skill_id: str
    status: SkillStatus
    updated_at: datetime


# ---------------------------------------------------------------------------
# Stats schemas
# ---------------------------------------------------------------------------

class BranchStats(BaseModel):
    branch_id: str
    total_skills: int
    completed_skills: int
    completion_percentage: float


class UserStatsResponse(BaseModel):
    user_id: int
    username: str
    total_skills: int
    completed_skills: int
    available_skills: int
    locked_skills: int
    overall_completion_percentage: float
    branch_stats: list[BranchStats]
