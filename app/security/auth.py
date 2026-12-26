"""Staff Bearer JWT RBAC & HMAC-SHA256 webhook verification aligned with Shared Contract v1."""

from __future__ import annotations

import datetime
import hashlib
import hmac
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Callable

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


class StaffRole(str, Enum):
    """5 staff roles shared across Task 1 / Task 4 / Task 5 (Shared Contract v1)."""

    RECRUITER = "recruiter"
    STATION_MANAGER = "station_manager"
    OPS = "ops"
    ADMIN = "admin"
    AUDITOR = "auditor"


class AppError(Exception):
    """Unified application error serialized as `{code, message}` per Shared Contract v1."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True)
class StaffPrincipal:
    user_id: str
    role: StaffRole
    cities: frozenset[str]
    stations: frozenset[str]

    @property
    def is_global_scope(self) -> bool:
        return self.role in (StaffRole.ADMIN, StaffRole.AUDITOR) or ("*" in self.cities)

    def can_access_scope(self, city: str | None, station_id: str | None) -> bool:
        if self.is_global_scope:
            return True
        if city and "*" not in self.cities and city not in self.cities:
            return False
        if self.role == StaffRole.OPS:
            return True
        if station_id and "*" not in self.stations and station_id not in self.stations:
            return False
        return True


def create_staff_jwt(
    *,
    secret: str,
    user_id: str,
    role: StaffRole | str,
    cities: list[str] | None = None,
    stations: list[str] | None = None,
    exp_minutes: int = 240,
    algorithm: str = "HS256",
) -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    role_val = role.value if isinstance(role, StaffRole) else StaffRole(role).value
    payload = {
        "sub": user_id,
        "token_type": "staff",
        "role": role_val,
        "cities": list(cities or []),
        "stations": list(stations or []),
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + datetime.timedelta(minutes=exp_minutes)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=algorithm)


def decode_staff_jwt(token: str, secret: str, algorithm: str = "HS256") -> StaffPrincipal:
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != algorithm:
            raise AppError(401, "INVALID_TOKEN_ALG", "Unsupported or disallowed JWT algorithm.")
        claims = jwt.decode(token, secret, algorithms=[algorithm])
    except AppError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise AppError(401, "TOKEN_EXPIRED", "Authentication token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(401, "INVALID_TOKEN", "Invalid authentication token.") from exc

    if claims.get("token_type") != "staff":
        raise AppError(401, "INVALID_TOKEN_TYPE", "Staff Bearer JWT required.")

    user_id = claims.get("sub")
    role_raw = claims.get("role")
    if not user_id or not role_raw:
        raise AppError(401, "INVALID_TOKEN_CLAIMS", "Token missing required subject or role claims.")

    try:
        role = StaffRole(role_raw)
    except ValueError as exc:
        raise AppError(401, "INVALID_ROLE", f"Unknown role: {role_raw}") from exc

    cities = frozenset(str(c) for c in (claims.get("cities") or []))
    stations = frozenset(str(s) for s in (claims.get("stations") or []))
    return StaffPrincipal(user_id=str(user_id), role=role, cities=cities, stations=stations)


def compute_webhook_signature(secret: str, timestamp: str, body: bytes) -> str:
    """Compute HMAC-SHA256 signature over `timestamp + '.' + body` per Shared Contract v1."""
    msg = timestamp.encode("utf-8") + b"." + body
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_webhook_signature(secret: str, timestamp: str, body: bytes, signature_header: str) -> bool:
    """Constant-time verification of `sha256=<hex>` or raw `<hex>` HMAC-SHA256 signature."""
    provided = signature_header.strip()
    if provided.startswith("sha256="):
        provided = provided[7:]
    expected = compute_webhook_signature(secret, timestamp, body)
    return hmac.compare_digest(expected, provided)


_bearer = HTTPBearer(auto_error=False)


async def require_staff(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> StaffPrincipal:
    if credentials is None or not credentials.credentials:
        raise AppError(401, "UNAUTHORIZED", "Missing Bearer token.")
    settings = request.app.state.settings
    return decode_staff_jwt(
        credentials.credentials,
        secret=settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def require_staff_roles(*allowed_roles: StaffRole) -> Callable:
    async def _dependency(principal: StaffPrincipal = Depends(require_staff)) -> StaffPrincipal:
        if principal.role not in allowed_roles:
            allowed_str = ", ".join(r.value for r in allowed_roles)
            raise AppError(
                403,
                "FORBIDDEN_ROLE",
                f"Role '{principal.role.value}' is not permitted; required one of: {allowed_str}.",
            )
        return principal

    return _dependency
