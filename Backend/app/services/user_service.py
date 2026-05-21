"""
User Service — registration, authentication, and progress initialisation.
"""
from passlib.context import CryptContext

from app.core.exceptions import UserNotFoundException
from app.models.schemas import UserCreate, UserRead
from app.models.sql_models import User
from app.repositories.graph_repository import GraphRepository
from app.repositories.progress_repository import ProgressRepository

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class UserService:
    def __init__(
        self,
        progress_repo: ProgressRepository,
        graph_repo: GraphRepository,
    ) -> None:
        self._progress = progress_repo
        self._graph = graph_repo

    def hash_password(self, plain: str) -> str:
        return pwd_context.hash(plain)

    def verify_password(self, plain: str, hashed: str) -> bool:
        return pwd_context.verify(plain, hashed)

    async def register_user(self, data: UserCreate) -> UserRead:
        """
        Create a new user and seed their progress with root (prerequisite-free) skills.
        """
        hashed = self.hash_password(data.password)
        user: User = await self._progress.create_user(
            username=data.username,
            email=data.email,
            hashed_password=hashed,
        )

        # Seed progress: mark all root skills as AVAILABLE
        root_skills = await self._graph.get_root_skills()
        if root_skills:
            await self._progress.initialise_user_progress(
                user_id=user.id,
                available_skill_ids=[s.id for s in root_skills],
            )

        return UserRead.model_validate(user)

    async def get_user(self, user_id: int) -> UserRead:
        user = await self._progress.get_user_by_id(user_id)
        if user is None:
            raise UserNotFoundException(user_id)
        return UserRead.model_validate(user)
