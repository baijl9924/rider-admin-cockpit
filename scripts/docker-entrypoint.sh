#!/usr/bin/env bash
set -euo pipefail

if [ "${SEED_SYNTHETIC_ON_BOOT:-true}" = "true" ]; then
  echo "[entrypoint] Ensuring synthetic baseline (>=12,500 events) is seeded if DB is empty..."
  python - <<'PY'
import asyncio
from sqlalchemy import func, select
from app.config import get_settings
from app.db.models import RecruitmentEvent
from app.db.session import create_engine_and_sessionmaker, init_db
from scripts.generate_synthetic_events import generate_synthetic_dataset

async def main():
    settings = get_settings()
    engine, factory = create_engine_and_sessionmaker(settings.database_url)
    await init_db(engine)
    async with factory() as session:
        cnt = (await session.execute(select(func.count()).select_from(RecruitmentEvent))).scalar_one()
        if cnt == 0:
            stats = await generate_synthetic_dataset(session, target_events=12500, seed=20261226)
            print(f"[entrypoint] Seeded {stats['recruitment_events']} recruitment + {stats['qa_events']} QA events.")
        else:
            print(f"[entrypoint] Existing {cnt} events detected; skipping synthetic seed.")
    await engine.dispose()

asyncio.run(main())
PY
fi

exec uvicorn app.main:app --host 0.0.0.0 --port 8000
