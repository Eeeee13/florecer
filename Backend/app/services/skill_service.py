"""
Skill Service — the orchestration layer.

This is the "bridge" between the two persistence stores.
All business logic lives here; repositories are pure data-access.

Design principles applied:
  - Services accept repository instances (constructor injection → easy to test).
  - No HTTP concerns (no Request, no Response, no status codes).
  - Raises domain exceptions from core.exceptions.
  - The `complete_skill` method is structured to be hook-friendly for
    future background tasks (post-completion hooks section clearly marked).
"""
from __future__ import annotations

from app.core.exceptions import (
    PrerequisitesNotMetException,
    SkillAlreadyCompletedException,
    SkillLockedException,
    SkillNotFoundException,
    UserNotFoundException,
)
from app.models.schemas import (
    BranchStats,
    CompleteSkillResponse,
    SkillDetail,
    SkillNode,
    SkillTreeResponse,
    UserStatsResponse,
)
from app.models.sql_models import SkillStatus
from app.repositories.graph_repository import GraphRepository
from app.repositories.progress_repository import ProgressRepository


class SkillService:
    """
    Orchestrates reads/writes across GraphRepository (Neo4j)
    and ProgressRepository (SQLite).
    """

    def __init__(
        self,
        graph_repo: GraphRepository,
        progress_repo: ProgressRepository,
    ) -> None:
        self._graph = graph_repo
        self._progress = progress_repo

    # ------------------------------------------------------------------
    # GET /api/v1/tree
    # ------------------------------------------------------------------

    async def get_skill_tree(self, user_id: int) -> SkillTreeResponse:
        """
        Merge the full Neo4j graph with per-user progress from SQLite.

        Steps:
          1. Fetch all Skill nodes from Neo4j.
          2. Fetch all REQUIRES edges from Neo4j.
          3. Fetch user's progress map {skill_id: status} from SQLite.
          4. Enrich each node with its status and relation lists.
        """
        # Parallel-style: these are independent queries.
        all_skills = await self._graph.get_all_skills()
        all_edges = await self._graph.get_all_edges()
        progress_map = await self._progress.get_progress_map(user_id)

        # Build adjacency helpers from edges
        prereqs_map: dict[str, list[str]] = {}   # skill_id -> [prereq_ids]
        unlocks_map: dict[str, list[str]] = {}   # skill_id -> [unlocks_ids]

        for edge in all_edges:
            unlocks_map.setdefault(edge.from_skill_id, []).append(edge.to_skill_id)
            prereqs_map.setdefault(edge.to_skill_id, []).append(edge.from_skill_id)

        enriched_nodes: list[SkillDetail] = []
        for skill in all_skills:
            status = progress_map.get(skill.id, SkillStatus.LOCKED)
            enriched_nodes.append(
                SkillDetail(
                    **skill.model_dump(),
                    status=status,
                    prerequisites=prereqs_map.get(skill.id, []),
                    unlocks=unlocks_map.get(skill.id, []),
                )
            )

        return SkillTreeResponse(nodes=enriched_nodes, edges=all_edges)

    # ------------------------------------------------------------------
    # GET /api/v1/skills/{skill_id}
    # ------------------------------------------------------------------

    async def get_skill_detail(self, skill_id: str, user_id: int) -> SkillDetail:
        """
        Return a single enriched skill detail.
        Raises SkillNotFoundException if the node doesn't exist in Neo4j.
        """
        skill, prereq_ids, unlocks_ids = await self._graph.get_skill_detail_with_relations(
            skill_id
        )
        if skill is None:
            raise SkillNotFoundException(skill_id)

        progress_map = await self._progress.get_progress_map(user_id)
        status = progress_map.get(skill_id, SkillStatus.LOCKED)

        return SkillDetail(
            **skill.model_dump(),
            status=status,
            prerequisites=prereq_ids,
            unlocks=unlocks_ids,
        )

    # ------------------------------------------------------------------
    # POST /api/v1/skills/{skill_id}/complete
    # ------------------------------------------------------------------

    async def complete_skill(
        self, skill_id: str, user_id: int
    ) -> CompleteSkillResponse:
        """
        Core game mechanic. Steps:
          1. Validate the skill exists in Neo4j.
          2. Validate current user status (not already COMPLETED, not LOCKED).
          3. Fetch all prerequisites from Neo4j.
          4. Verify every prerequisite is COMPLETED in SQLite.
          5. Mark the skill COMPLETED in SQLite.
          6. Determine newly AVAILABLE skills via Neo4j Cypher traversal.
          7. Update newly available skills in SQLite.
          8. [Hook point] Fire post-completion side-effects (background tasks).
          9. Return the response.
        """
        # --- 1. Validate skill exists ---
        skill = await self._graph.get_skill_by_id(skill_id)
        if skill is None:
            raise SkillNotFoundException(skill_id)

        # --- 2. Validate current status ---
        current_progress = await self._progress.get_progress(user_id, skill_id)
        current_status = current_progress.status if current_progress else SkillStatus.LOCKED

        if current_status == SkillStatus.COMPLETED:
            raise SkillAlreadyCompletedException(skill_id)

        if current_status == SkillStatus.LOCKED:
            raise SkillLockedException(skill_id)

        # --- 3. Fetch prerequisites from Neo4j ---
        prerequisites: list[SkillNode] = await self._graph.get_prerequisites(skill_id)

        # --- 4. Verify all prerequisites are COMPLETED in SQLite ---
        if prerequisites:
            prereq_ids = [p.id for p in prerequisites]
            completed_ids_set = set(await self._progress.get_completed_skill_ids(user_id))
            missing = [pid for pid in prereq_ids if pid not in completed_ids_set]

            if missing:
                raise PrerequisitesNotMetException(skill_id, missing)

        # --- 5. Mark this skill as COMPLETED ---
        await self._progress.upsert_progress(user_id, skill_id, SkillStatus.COMPLETED)

        # --- 6. Find newly AVAILABLE skills ---
        # Re-fetch the full completed set (now includes the skill we just finished)
        all_completed_ids = await self._progress.get_completed_skill_ids(user_id)
        newly_unlockable = await self._graph.get_newly_unlockable_skills(all_completed_ids)

        # Filter to skills that were previously LOCKED / not yet AVAILABLE
        progress_map = await self._progress.get_progress_map(user_id)
        truly_new_skills = [
            s for s in newly_unlockable
            if progress_map.get(s.id, SkillStatus.LOCKED) == SkillStatus.LOCKED
        ]

        # --- 7. Persist newly AVAILABLE skills ---
        if truly_new_skills:
            await self._progress.bulk_upsert_progress(
                user_id,
                [s.id for s in truly_new_skills],
                SkillStatus.AVAILABLE,
            )

        # --- 8. Post-completion hook point ---
        # Future: await self._trigger_post_completion_hooks(skill_id, user_id)
        # This is where you'd enqueue background tasks, award XP, send webhooks, etc.

        # --- 9. Return ---
        return CompleteSkillResponse(
            completed_skill_id=skill_id,
            newly_available_skills=truly_new_skills,
        )

    # ------------------------------------------------------------------
    # GET /api/v1/user/stats
    # ------------------------------------------------------------------

    async def get_user_stats(self, user_id: int) -> UserStatsResponse:
        """
        Aggregate progress statistics, broken down by branch.

        Steps:
          1. Fetch branch -> [skill_ids] mapping from Neo4j.
          2. Fetch user's progress map from SQLite.
          3. Compute totals and per-branch percentages.
        """
        from app.repositories.progress_repository import ProgressRepository  # avoid circular

        user = await self._progress.get_user_by_id(user_id)
        if user is None:
            raise UserNotFoundException(user_id)

        # Branch map: {branch_id: [skill_id, ...]}
        branch_skill_map = await self._graph.get_skills_by_branch()
        progress_map = await self._progress.get_progress_map(user_id)

        total_skills = sum(len(ids) for ids in branch_skill_map.values())
        completed_count = sum(1 for s in progress_map.values() if s == SkillStatus.COMPLETED)
        available_count = sum(1 for s in progress_map.values() if s == SkillStatus.AVAILABLE)

        # Skills with no row yet are LOCKED by default
        locked_count = total_skills - len(progress_map)
        # Also count explicitly stored LOCKED rows
        locked_count += sum(1 for s in progress_map.values() if s == SkillStatus.LOCKED)

        branch_stats: list[BranchStats] = []
        for branch_id, skill_ids in branch_skill_map.items():
            branch_total = len(skill_ids)
            branch_completed = sum(
                1
                for sid in skill_ids
                if progress_map.get(sid) == SkillStatus.COMPLETED
            )
            branch_stats.append(
                BranchStats(
                    branch_id=branch_id,
                    total_skills=branch_total,
                    completed_skills=branch_completed,
                    completion_percentage=(
                        round(branch_completed / branch_total * 100, 1)
                        if branch_total > 0
                        else 0.0
                    ),
                )
            )

        return UserStatsResponse(
            user_id=user_id,
            username=user.username,
            total_skills=total_skills,
            completed_skills=completed_count,
            available_skills=available_count,
            locked_skills=locked_count,
            overall_completion_percentage=(
                round(completed_count / total_skills * 100, 1) if total_skills > 0 else 0.0
            ),
            branch_stats=sorted(branch_stats, key=lambda b: b.branch_id),
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _trigger_post_completion_hooks(
        self, skill_id: str, user_id: int
    ) -> None:
        """
        Hook point for future extensibility.

        Examples of what could go here:
          - background_tasks.add_task(award_xp, user_id, skill_id)
          - await webhook_service.notify(user_id, event="SKILL_COMPLETED", skill_id=skill_id)
          - await achievement_service.check_achievements(user_id)
          - await external_api_verifier.queue_verification(skill_id, user_id)
        """
        pass
