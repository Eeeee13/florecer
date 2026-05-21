"""
Skill Tree endpoints.

Thin layer: validate input → delegate to service → return response.
No business logic lives here.
"""
from fastapi import APIRouter, BackgroundTasks

from app.api.dependencies import SkillServiceDep
from app.models.schemas import (
    CompleteSkillResponse,
    SkillDetail,
    SkillTreeResponse,
    UserStatsResponse,
)

router = APIRouter(prefix="/skills", tags=["Skills"])

# ---------------------------------------------------------------------------
# Temporary stub: in a real app this would come from JWT auth middleware.
# Replace with: user_id: int = Depends(get_current_user)
# ---------------------------------------------------------------------------
STUB_USER_ID = 1


@router.get(
    "/tree",
    response_model=SkillTreeResponse,
    summary="Get full skill tree with user progress",
)
async def get_skill_tree(service: SkillServiceDep) -> SkillTreeResponse:
    """
    Returns the complete skill graph (all nodes + edges) merged with
    the authenticated user's current progress status.
    """
    return await service.get_skill_tree(user_id=STUB_USER_ID)


@router.get(
    "/{skill_id}",
    response_model=SkillDetail,
    summary="Get detailed info for a single skill",
)
async def get_skill_detail(skill_id: str, service: SkillServiceDep) -> SkillDetail:
    """
    Returns full details about a skill: its metadata, prerequisite IDs,
    unlock IDs, and the current user's status for that skill.

    Raises 404 if the skill doesn't exist in Neo4j.
    """
    return await service.get_skill_detail(skill_id=skill_id, user_id=STUB_USER_ID)


@router.post(
    "/{skill_id}/complete",
    response_model=CompleteSkillResponse,
    summary="Mark a skill as completed",
)
async def complete_skill(
    skill_id: str,
    service: SkillServiceDep,
    background_tasks: BackgroundTasks,
) -> CompleteSkillResponse:
    """
    Attempts to mark a skill as COMPLETED for the authenticated user.

    Business rules enforced by the service layer:
    - The skill must exist in Neo4j.
    - The skill must be in AVAILABLE status (not LOCKED, not already COMPLETED).
    - All prerequisite skills must be COMPLETED.

    On success, returns the list of newly AVAILABLE skills unlocked by this completion.

    **Error responses:**
    - `404` Skill not found
    - `403` Skill is locked
    - `409` Skill already completed
    - `422` Prerequisites not met (includes list of missing prerequisite IDs)
    """
    response = await service.complete_skill(skill_id=skill_id, user_id=STUB_USER_ID)

    # Hook: register background tasks post-completion
    # background_tasks.add_task(award_xp_task, STUB_USER_ID, skill_id)
    # background_tasks.add_task(check_achievements_task, STUB_USER_ID)

    return response


@router.get(
    "/user/stats",
    response_model=UserStatsResponse,
    summary="Get aggregated user progress statistics",
)
async def get_user_stats(service: SkillServiceDep) -> UserStatsResponse:
    """
    Returns aggregate statistics for the authenticated user, including:
    - Overall completion percentage
    - Counts of COMPLETED / AVAILABLE / LOCKED skills
    - Per-branch completion breakdown
    """
    return await service.get_user_stats(user_id=STUB_USER_ID)
