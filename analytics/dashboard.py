"""The pilot dashboard: the same queries as `python -m analytics.report`, for the Mini App.

Runs every file in analytics/queries through the app's own database session
and adds a few headline numbers on top. Admins only (see webapp/server.py).
"""

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from analytics.report import query_files, title
from bot.db.models import Profile


async def run_queries(session: AsyncSession) -> list[dict]:
    """[{"name", "title", "columns", "rows"}] for every query file, in file order."""
    results = []
    for sql_file in query_files():
        result = await session.execute(text(sql_file.read_text(encoding="utf-8")))
        results.append(
            {
                "name": sql_file.stem,
                "title": title(sql_file),
                "columns": list(result.keys()),
                "rows": [list(row) for row in result.all()],
            }
        )
    return results


def _rows(results: list[dict], name: str) -> list[dict]:
    for result in results:
        if result["name"] == name:
            return [dict(zip(result["columns"], row)) for row in result["rows"]]
    return []


def _pct(part: float, whole: float) -> float | None:
    return round(100.0 * part / whole, 1) if whole else None


async def headlines(session: AsyncSession, results: list[dict]) -> dict:
    """The pilot's three questions in a few numbers. None means no data yet."""
    retention = _rows(results, "04_retention")
    signups = sum(r["signups"] for r in retention)
    came_back = sum(r["came_back_ever"] for r in retention)

    first = {r["pair"]: r for r in _rows(results, "06_first_message_rate")}
    woman_and_man = first.get("woman and man", {})

    conversations = _rows(results, "07_conversations")
    conversation = conversations[0] if conversations else {}

    rate = _rows(results, "05_match_rate")
    return {
        "profiles": await session.scalar(select(func.count()).select_from(Profile)),
        "came_back_pct": _pct(came_back, signups),
        "matches": sum(r["matches"] for r in rate),
        "first_message_pct": woman_and_man.get("first_message_pct"),
        "reply_pct": conversation.get("reply_pct"),
    }
