"""Add or remove synthetic profiles in a local SQLite database.

Run with: python -m scripts.seed_demo_profiles
"""

import argparse
import asyncio
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.db.models import Profile, User
from bot.db.session import init_db, make_engine, make_sessionmaker
from bot.services.profiles import CITY_SPB, delete_user_data

NAME_PREFIX = "[ТЕСТ] "
DEMO_IDS = tuple(8_000_000_000_000_001 + n for n in range(8))
DEMO_PROFILES = (
    ("Анна", "female", 23, "Люблю долгие прогулки и маленькие кофейни."),
    ("Мария", "female", 28, "В выходные выбираюсь за город, в будни читаю."),
    ("Елена", "female", 34, "Ценю чувство юмора и новые места в городе."),
    ("Нина", "female", 41, "Люблю театр, море и спокойные разговоры."),
    ("Илья", "male", 24, "Играю на гитаре и ищу хорошие маршруты для прогулок."),
    ("Алексей", "male", 29, "Работаю в IT, по вечерам бегаю и готовлю."),
    ("Дмитрий", "male", 33, "Интересуюсь архитектурой и иногда хожу в походы."),
    ("Павел", "male", 40, "Люблю джаз, книги и неспешные завтраки."),
)


async def seed_demo_profiles(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """Insert or refresh only the profiles in this script's reserved ID range."""
    async with sessionmaker() as session, session.begin():
        existing_users = await session.scalars(select(User).where(User.id.in_(DEMO_IDS)))
        for user in existing_users:
            if not user.first_name.startswith(NAME_PREFIX):
                raise ValueError(f"Refusing to overwrite non-demo account {user.id}")

        now = datetime.now(timezone.utc)
        for user_id, (name, gender, age, bio) in zip(DEMO_IDS, DEMO_PROFILES):
            user = await session.get(User, user_id)
            if user is None:
                session.add(
                    User(
                        id=user_id,
                        first_name=f"{NAME_PREFIX}{name}",
                        adult_confirmed_at=now,
                        consented_at=now,
                    )
                )
            else:
                user.first_name = f"{NAME_PREFIX}{name}"

            profile = await session.get(Profile, user_id)
            values = {
                "gender": gender,
                "preference": "everyone",
                "age": age,
                "age_min": 18,
                "age_max": 99,
                "city": CITY_SPB,
                "bio": bio,
            }
            if profile is None:
                session.add(Profile(user_id=user_id, **values))
            else:
                for field, value in values.items():
                    setattr(profile, field, value)


async def remove_demo_profiles(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """Remove only the marked synthetic users and their associated data."""
    async with sessionmaker() as session:
        users = list(
            await session.scalars(select(User).where(User.id.in_(DEMO_IDS)))
        )
        for user in users:
            if not user.first_name.startswith(NAME_PREFIX):
                raise ValueError(f"Refusing to remove non-demo account {user.id}")
        for user in users:
            await delete_user_data(session, user.id)
        await session.commit()


async def run(database_url: str, remove: bool) -> int:
    parsed_url = make_url(database_url)
    if (
        parsed_url.drivername != "sqlite+aiosqlite"
        or not parsed_url.database
        or parsed_url.database == ":memory:"
    ):
        raise ValueError("Demo profiles can only be used with a file-based SQLite database.")

    engine = make_engine(database_url)
    try:
        await init_db(engine)
        sessionmaker = make_sessionmaker(engine)
        if remove:
            await remove_demo_profiles(sessionmaker)
            return 0
        await seed_demo_profiles(sessionmaker)
        return len(DEMO_PROFILES)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed or remove local synthetic profiles.")
    parser.add_argument(
        "--database-url",
        default="sqlite+aiosqlite:///kocatka.db",
        help="file-based SQLite URL (default: sqlite+aiosqlite:///kocatka.db)",
    )
    parser.add_argument(
        "--remove", action="store_true", help="remove the synthetic profiles instead of seeding"
    )
    args = parser.parse_args()
    count = asyncio.run(run(args.database_url, args.remove))
    if args.remove:
        print("Removed synthetic demo profiles.")
    else:
        print(f"Added or refreshed {count} synthetic demo profiles.")


if __name__ == "__main__":
    main()
