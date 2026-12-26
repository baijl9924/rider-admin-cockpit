"""Shared pytest fixtures for Rider Admin Cockpit test suite."""

from __future__ import annotations

from pathlib import Path
from typing import AsyncGenerator

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.main import create_app
from app.security.auth import create_staff_jwt
from scripts.generate_synthetic_events import generate_synthetic_dataset


def make_auth_headers(
    settings: Settings,
    *,
    user_id: str = "admin_alice",
    role: str = "admin",
    cities: list[str] | None = None,
    stations: list[str] | None = None,
) -> dict[str, str]:
    token = create_staff_jwt(
        secret=settings.jwt_secret,
        user_id=user_id,
        role=role,
        cities=cities if cities is not None else ["*"],
        stations=stations if stations is not None else ["*"],
    )
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def app_env(tmp_path: Path) -> AsyncGenerator[tuple[httpx.AsyncClient, Settings, object], None]:
    db_path = tmp_path / "test_cockpit.db"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        auto_seed_on_empty=True,
        allow_demo_login=True,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client, settings, app


@pytest_asyncio.fixture(scope="module")
async def seeded_12k_env(tmp_path_factory: pytest.TempPathFactory):
    """Module-scoped fixture preloaded with >=12,500 synthetic recruitment events + QA events."""
    tmp_dir = tmp_path_factory.mktemp("cockpit_12k")
    db_path = tmp_dir / "cockpit_12k.db"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        auto_seed_on_empty=True,
        allow_demo_login=True,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with app.state.session_factory() as session:
            stats = await generate_synthetic_dataset(
                session,
                target_events=12500,
                seed=20261226,
                days=14,
                reset=True,
            )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client, settings, app, stats, db_path
