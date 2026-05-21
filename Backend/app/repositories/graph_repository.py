"""
Neo4j Graph Repository.

Owns ALL Cypher queries. Zero business logic — pure data access.
The service layer decides *what* to do; this layer decides *how* to query.
"""
from neo4j import AsyncSession

from app.models.schemas import SkillEdge, SkillNode


class GraphRepository:
    """Repository for the Neo4j skill graph."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------
    # Read: single skill
    # ------------------------------------------------------------------

    async def get_skill_by_id(self, skill_id: str) -> SkillNode | None:
        """Return a single skill node, or None if it doesn't exist."""
        result = await self._session.run(
            """
            MATCH (s:Skill {id: $skill_id})
            RETURN s { .id, .name, .description, .branch_id, .difficulty } AS skill
            """,
            skill_id=skill_id,
        )
        record = await result.single()
        if record is None:
            return None
        return SkillNode(**record["skill"])

    # ------------------------------------------------------------------
    # Read: full graph
    # ------------------------------------------------------------------

    async def get_all_skills(self) -> list[SkillNode]:
        """Return every Skill node in the graph."""
        result = await self._session.run(
            """
            MATCH (s:Skill)
            RETURN s { .id, .name, .description, .branch_id, .difficulty } AS skill
            ORDER BY s.branch_id, s.name
            """
        )
        records = await result.data()
        return [SkillNode(**r["skill"]) for r in records]

    async def get_all_edges(self) -> list[SkillEdge]:
        """Return every REQUIRES relationship as a directed edge."""
        result = await self._session.run(
            """
            MATCH (prereq:Skill)-[:REQUIRES]->(skill:Skill)
            RETURN prereq.id AS from_skill_id, skill.id AS to_skill_id
            """
        )
        records = await result.data()
        return [SkillEdge(**r) for r in records]

    # ------------------------------------------------------------------
    # Read: prerequisites & dependants
    # ------------------------------------------------------------------

    async def get_prerequisites(self, skill_id: str) -> list[SkillNode]:
        """
        Return all skills that must be COMPLETED before `skill_id` can be started.

        Pattern: (prerequisite)-[:REQUIRES]->(skill_id)
        """
        result = await self._session.run(
            """
            MATCH (prereq:Skill)-[:REQUIRES]->(s:Skill {id: $skill_id})
            RETURN prereq { .id, .name, .description, .branch_id, .difficulty } AS skill
            """,
            skill_id=skill_id,
        )
        records = await result.data()
        return [SkillNode(**r["skill"]) for r in records]

    async def get_direct_dependants(self, skill_id: str) -> list[SkillNode]:
        """
        Return skills that have `skill_id` as a direct prerequisite.

        Pattern: (skill_id)-[:REQUIRES]->(dependant)
        """
        result = await self._session.run(
            """
            MATCH (s:Skill {id: $skill_id})-[:REQUIRES]->(dep:Skill)
            RETURN dep { .id, .name, .description, .branch_id, .difficulty } AS skill
            """,
            skill_id=skill_id,
        )
        records = await result.data()
        return [SkillNode(**r["skill"]) for r in records]

    async def get_skill_detail_with_relations(
        self, skill_id: str
    ) -> tuple[SkillNode | None, list[str], list[str]]:
        """
        Single round-trip to fetch:
          - the skill node
          - its prerequisite IDs
          - the IDs of skills it unlocks
        """
        result = await self._session.run(
            """
            MATCH (s:Skill {id: $skill_id})
            OPTIONAL MATCH (prereq:Skill)-[:REQUIRES]->(s)
            OPTIONAL MATCH (s)-[:REQUIRES]->(unlocks:Skill)
            RETURN
              s { .id, .name, .description, .branch_id, .difficulty } AS skill,
              collect(DISTINCT prereq.id)    AS prerequisite_ids,
              collect(DISTINCT unlocks.id)   AS unlocks_ids
            """,
            skill_id=skill_id,
        )
        record = await result.single()
        if record is None or record["skill"] is None:
            return None, [], []

        node = SkillNode(**record["skill"])
        prereqs: list[str] = [pid for pid in record["prerequisite_ids"] if pid]
        unlocks: list[str] = [uid for uid in record["unlocks_ids"] if uid]
        return node, prereqs, unlocks

    # ------------------------------------------------------------------
    # Read: unlock candidates (Cypher-driven unlock logic)
    # ------------------------------------------------------------------

    async def get_newly_unlockable_skills(
        self,
        completed_skill_ids: list[str],
    ) -> list[SkillNode]:
        """
        Find skills where ALL incoming [:REQUIRES] relationships are satisfied
        by the provided set of completed skill IDs.

        A skill is "newly unlockable" when:
          - It is not already in `completed_skill_ids`
          - Every one of its prerequisites is in `completed_skill_ids`
          - It has at least one prerequisite (root nodes are always available)

        This Cypher query is the core of the unlock mechanic.
        """
        result = await self._session.run(
            """
            MATCH (candidate:Skill)
            WHERE NOT candidate.id IN $completed_ids
              AND EXISTS {
                  MATCH (prereq:Skill)-[:REQUIRES]->(candidate)
              }
              AND ALL(
                  prereq IN [(prereq2:Skill)-[:REQUIRES]->(candidate) | prereq2]
                  WHERE prereq.id IN $completed_ids
              )
            RETURN candidate { .id, .name, .description, .branch_id, .difficulty } AS skill
            """,
            completed_ids=completed_skill_ids,
        )
        records = await result.data()
        return [SkillNode(**r["skill"]) for r in records]

    async def get_root_skills(self) -> list[SkillNode]:
        """
        Return skills with no prerequisites (entry points of the tree).
        These should be set to AVAILABLE for new users.
        """
        result = await self._session.run(
            """
            MATCH (s:Skill)
            WHERE NOT EXISTS { MATCH (:Skill)-[:REQUIRES]->(s) }
            RETURN s { .id, .name, .description, .branch_id, .difficulty } AS skill
            """
        )
        records = await result.data()
        return [SkillNode(**r["skill"]) for r in records]

    # ------------------------------------------------------------------
    # Read: branch / stats support
    # ------------------------------------------------------------------

    async def get_skills_by_branch(self) -> dict[str, list[str]]:
        """Return a mapping of branch_id -> [skill_id, ...] for all branches."""
        result = await self._session.run(
            """
            MATCH (s:Skill)
            RETURN s.branch_id AS branch_id, collect(s.id) AS skill_ids
            ORDER BY branch_id
            """
        )
        records = await result.data()
        return {r["branch_id"]: r["skill_ids"] for r in records}

    async def get_skills_by_ids(self, skill_ids: list[str]) -> list[SkillNode]:
        """Bulk-fetch skill nodes by a list of IDs."""
        if not skill_ids:
            return []
        result = await self._session.run(
            """
            MATCH (s:Skill)
            WHERE s.id IN $skill_ids
            RETURN s { .id, .name, .description, .branch_id, .difficulty } AS skill
            """,
            skill_ids=skill_ids,
        )
        records = await result.data()
        return [SkillNode(**r["skill"]) for r in records]

    # ------------------------------------------------------------------
    # Write: Skill & Branch management (admin / seeding)
    # ------------------------------------------------------------------

    async def upsert_skill(self, skill: SkillNode) -> SkillNode:
        """Create or update a Skill node."""
        result = await self._session.run(
            """
            MERGE (s:Skill {id: $id})
            SET s.name        = $name,
                s.description = $description,
                s.branch_id   = $branch_id,
                s.difficulty  = $difficulty
            RETURN s { .id, .name, .description, .branch_id, .difficulty } AS skill
            """,
            **skill.model_dump(),
        )
        record = await result.single()
        return SkillNode(**record["skill"])

    async def create_requires_relationship(
        self, prerequisite_id: str, skill_id: str
    ) -> bool:
        """Create a REQUIRES edge: (prerequisite)-[:REQUIRES]->(skill)."""
        result = await self._session.run(
            """
            MATCH (prereq:Skill {id: $prereq_id}), (s:Skill {id: $skill_id})
            MERGE (prereq)-[r:REQUIRES]->(s)
            RETURN count(r) AS created
            """,
            prereq_id=prerequisite_id,
            skill_id=skill_id,
        )
        record = await result.single()
        return bool(record and record["created"] > 0)
