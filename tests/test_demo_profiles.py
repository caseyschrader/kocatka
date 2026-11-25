from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from bot.db.models import Profile, User
from scripts.seed_demo_profiles import (
    DEMO_IDS,
    NAME_PREFIX,
    remove_demo_profiles,
    run,
    seed_demo_profiles,
)


async def test_seed_is_repeatable_and_removable(sessionmaker):
    await seed_demo_profiles(sessionmaker)
    await seed_demo_profiles(sessionmaker)

    async with sessionmaker() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == len(DEMO_IDS)
        assert await session.scalar(select(func.count()).select_from(Profile)) == len(DEMO_IDS)
        profiles = list(
            await session.scalars(select(Profile).options(selectinload(Profile.photos)))
        )
        names = await session.scalars(select(User.first_name))
        assert all(name.startswith(NAME_PREFIX) for name in names)
        assert all(not profile.photos for profile in profiles)

    await remove_demo_profiles(sessionmaker)

    async with sessionmaker() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 0
        assert await session.scalar(select(func.count()).select_from(Profile)) == 0


async def test_seed_refuses_to_overwrite_an_unmarked_account(sessionmaker):
    async with sessionmaker() as session:
        session.add(
            User(
                id=DEMO_IDS[0],
                first_name="Не тестовый аккаунт",
                adult_confirmed_at=datetime.now(timezone.utc),
                consented_at=datetime.now(timezone.utc),
            )
        )
        await session.commit()

    with pytest.raises(ValueError, match="Refusing to overwrite"):
        await seed_demo_profiles(sessionmaker)

    async with sessionmaker() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 1
        assert await session.scalar(select(func.count()).select_from(Profile)) == 0


@pytest.mark.parametrize(
    "database_url",
    ["postgresql+asyncpg://localhost/test", "sqlite+aiosqlite:///:memory:"],
)
async def test_cli_rejects_non_file_sqlite_databases(database_url):
    with pytest.raises(ValueError, match="file-based SQLite"):
        await run(database_url, remove=False)
