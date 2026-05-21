"""
SQL Progress Repository.

Owns ALL SQLAlchemy queries for User and UserProgress tables.
No business logic — pure persistence.
"""
from sqlalchemy import select, update, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.sql_models import SkillStatus, User, UserProgress


class ProgressRepository:
    """Repository for User and UserProgress relational data."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------
    # User CRUD
    # ------------------------------------------------------------------

    async def get_user_by_id(self, user_id: int) -> User | None:
        result = await self._session.execute(
            select(User)
            .options(selectinload(User.progress))
            .where(User.id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_user_by_username(self, username: str) -> User | None:
        result = await self._session.execute(
            select(User).where(User.username == username)
        )
        return result.scalar_one_or_none()

    async def get_user_by_email(self, email: str) -> User | None:
        result = await self._session.execute(
            select(User).where(User.email == email)
        )
        return result.scalar_one_or_none()

    async def create_user(
        self, username: str, email: str, hashed_password: str
    ) -> User:
        user = User(username=username, email=email, hashed_password=hashed_password)
        self._session.add(user)
        await self._session.flush()  # get the generated PK without committing
        await self._session.refresh(user)
        return user

    # ------------------------------------------------------------------
    # Progress reads
    # ------------------------------------------------------------------

    async def get_progress(
        self, user_id: int, skill_id: str
    ) -> UserProgress | None:
        """Return a single progress row, or None."""
        result = await self._session.execute(
            select(UserProgress).where(
                and_(
                    UserProgress.user_id == user_id,
                    UserProgress.skill_id == skill_id,
                )
            )
        )
        return result.scalar_one_or_none()

    async def get_all_progress(self, user_id: int) -> list[UserProgress]:
        """Return every progress row for a user."""
        result = await self._session.execute(
            select(UserProgress).where(UserProgress.user_id == user_id)
        )
        return list(result.scalars().all())

    async def get_completed_skill_ids(self, user_id: int) -> list[str]:
        """Fast query — returns only the IDs of COMPLETED skills."""
        result = await self._session.execute(
            select(UserProgress.skill_id).where(
                and_(
                    UserProgress.user_id == user_id,
                    UserProgress.status == SkillStatus.COMPLETED,
                )
            )
        )
        return list(result.scalars().all())

    async def get_progress_map(self, user_id: int) -> dict[str, SkillStatus]:
        """Return {skill_id: status} for all tracked skills of a user."""
        result = await self._session.execute(
            select(UserProgress.skill_id, UserProgress.status).where(
                UserProgress.user_id == user_id
            )
        )
        return {row.skill_id: row.status for row in result}

    async def get_progress_counts(self, user_id: int) -> dict[str, int]:
        """Return counts grouped by status in one query."""
        result = await self._session.execute(
            select(UserProgress.status, func.count(UserProgress.id).label("cnt"))
            .where(UserProgress.user_id == user_id)
            .group_by(UserProgress.status)
        )
        return {row.status: row.cnt for row in result}

    # ------------------------------------------------------------------
    # Progress writes
    # ------------------------------------------------------------------

    async def upsert_progress(
        self, user_id: int, skill_id: str, status: SkillStatus
    ) -> UserProgress:
        """
        Insert a progress row or update its status if it already exists.
        Returns the final persisted row.
        """
        existing = await self.get_progress(user_id, skill_id)

        if existing is None:
            row = UserProgress(user_id=user_id, skill_id=skill_id, status=status)
            self._session.add(row)
            await self._session.flush()
            await self._session.refresh(row)
            return row

        # Use a targeted UPDATE to avoid loading the full object unnecessarily
        await self._session.execute(
            update(UserProgress)
            .where(
                and_(
                    UserProgress.user_id == user_id,
                    UserProgress.skill_id == skill_id,
                )
            )
            .values(status=status)
        )
        existing.status = status
        return existing

    async def bulk_upsert_progress(
        self, user_id: int, skill_ids: list[str], status: SkillStatus
    ) -> list[UserProgress]:
        """Set the same status for multiple skills at once (e.g. initial AVAILABLE)."""
        rows: list[UserProgress] = []
        for skill_id in skill_ids:
            row = await self.upsert_progress(user_id, skill_id, status)
            rows.append(row)
        return rows

    async def initialise_user_progress(
        self, user_id: int, available_skill_ids: list[str]
    ) -> None:
        """
        Called when a new user is created.
        Marks root skills (no prerequisites) as AVAILABLE; all others remain LOCKED.
        We only create rows for AVAILABLE skills to keep the table lean.
        """
        await self.bulk_upsert_progress(user_id, available_skill_ids, SkillStatus.AVAILABLE)
