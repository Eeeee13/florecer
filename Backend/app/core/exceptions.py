"""
Domain exceptions + FastAPI exception handlers.

Keeps HTTP concerns out of the service/repository layers.
"""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


# ---------------------------------------------------------------------------
# Domain Exceptions
# ---------------------------------------------------------------------------

class RPGBaseException(Exception):
    """Root for all domain exceptions."""


class SkillNotFoundException(RPGBaseException):
    def __init__(self, skill_id: str) -> None:
        self.skill_id = skill_id
        super().__init__(f"Skill '{skill_id}' not found.")


class PrerequisitesNotMetException(RPGBaseException):
    def __init__(self, skill_id: str, missing: list[str]) -> None:
        self.skill_id = skill_id
        self.missing = missing
        super().__init__(
            f"Cannot complete '{skill_id}'. "
            f"Incomplete prerequisites: {missing}"
        )


class SkillAlreadyCompletedException(RPGBaseException):
    def __init__(self, skill_id: str) -> None:
        self.skill_id = skill_id
        super().__init__(f"Skill '{skill_id}' is already completed.")


class SkillLockedException(RPGBaseException):
    def __init__(self, skill_id: str) -> None:
        self.skill_id = skill_id
        super().__init__(f"Skill '{skill_id}' is locked and cannot be completed yet.")


class UserNotFoundException(RPGBaseException):
    def __init__(self, user_id: int) -> None:
        self.user_id = user_id
        super().__init__(f"User '{user_id}' not found.")


# ---------------------------------------------------------------------------
# FastAPI Exception Handlers
# ---------------------------------------------------------------------------

def _error_body(code: str, message: str, detail: dict | None = None) -> dict:
    payload: dict = {"error": {"code": code, "message": message}}
    if detail:
        payload["error"]["detail"] = detail
    return payload


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(SkillNotFoundException)
    async def skill_not_found_handler(request: Request, exc: SkillNotFoundException):
        return JSONResponse(
            status_code=404,
            content=_error_body("SKILL_NOT_FOUND", str(exc), {"skill_id": exc.skill_id}),
        )

    @app.exception_handler(PrerequisitesNotMetException)
    async def prerequisites_not_met_handler(request: Request, exc: PrerequisitesNotMetException):
        return JSONResponse(
            status_code=422,
            content=_error_body(
                "PREREQUISITES_NOT_MET",
                str(exc),
                {"skill_id": exc.skill_id, "missing_prerequisites": exc.missing},
            ),
        )

    @app.exception_handler(SkillAlreadyCompletedException)
    async def skill_already_completed_handler(request: Request, exc: SkillAlreadyCompletedException):
        return JSONResponse(
            status_code=409,
            content=_error_body("SKILL_ALREADY_COMPLETED", str(exc), {"skill_id": exc.skill_id}),
        )

    @app.exception_handler(SkillLockedException)
    async def skill_locked_handler(request: Request, exc: SkillLockedException):
        return JSONResponse(
            status_code=403,
            content=_error_body("SKILL_LOCKED", str(exc), {"skill_id": exc.skill_id}),
        )

    @app.exception_handler(UserNotFoundException)
    async def user_not_found_handler(request: Request, exc: UserNotFoundException):
        return JSONResponse(
            status_code=404,
            content=_error_body("USER_NOT_FOUND", str(exc), {"user_id": exc.user_id}),
        )
