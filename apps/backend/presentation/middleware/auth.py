"""FastAPI auth dependencies — extract user from JWT."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from domain.entities import Role
from infrastructure.security import JWTService, TokenInvalidError, require_role


bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    """Authenticated user extracted from JWT."""

    id: int
    email: str
    role: Role

    def has_role(self, min_role: Role) -> bool:
        return require_role(self.role, min_role)


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> CurrentUser:
    """Decode JWT and return current user."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    jwt_service = JWTService()
    try:
        claims = jwt_service.verify(credentials.credentials, expected_type="access")
    except TokenInvalidError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {e}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e

    current = CurrentUser(
        id=int(claims["sub"]),
        email=claims.get("email", ""),
        role=Role(claims.get("role", "viewer")),
    )
    request.state.user_id = current.id
    request.state.user_email = current.email
    return current


def require_min_role(min_role: Role) -> object:
    """Dependency factory: enforce minimum role."""

    async def _checker(
        user: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> CurrentUser:
        if not user.has_role(min_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role: {min_role.value} or higher",
            )
        return user

    return _checker
