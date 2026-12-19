"""Background work that runs alongside polling."""

import asyncio
import logging
from datetime import datetime

from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.db.models import utcnow
from bot.handlers.matches import announce_expiry, announce_match, send_expiry_reminder
from bot.services import chat, matching

logger = logging.getLogger(__name__)

EXPIRY_CHECK_SECONDS = 60


async def expire_matches_once(
    bot: Bot, sessionmaker: async_sessionmaker[AsyncSession], now: datetime | None = None
) -> int:
    """Expires overdue matches, tells both people, returns how many expired."""
    async with sessionmaker() as session:
        expired = await matching.expire_due(session, now)
        for match in expired:
            await announce_expiry(bot, session, match)
    if expired:
        logger.info("expired %d matches", len(expired))
    return len(expired)


async def create_missing_matches_once(
    bot: Bot, sessionmaker: async_sessionmaker[AsyncSession]
) -> int:
    """Startup catch-up: matches for mutual likes that never got one."""
    async with sessionmaker() as session:
        created = await matching.create_missing_matches(session)
        for match in created:
            await announce_match(bot, session, match)
    if created:
        logger.info("created %d missing matches", len(created))
    return len(created)


async def remind_expiring_once(
    bot: Bot,
    sessionmaker: async_sessionmaker[AsyncSession],
    webapp_url: str = "",
    now: datetime | None = None,
) -> int:
    """Reminds people who may write first that their match expires soon. Once per match."""
    now = now or utcnow()
    async with sessionmaker() as session:
        due = await matching.due_reminders(session, now)
        for match in due:
            # Marked first: if sending fails halfway, nobody gets the reminder twice.
            await matching.mark_reminded(session, match, now)
            await send_expiry_reminder(bot, session, match, webapp_url, now)
    if due:
        logger.info("sent expiry reminders for %d matches", len(due))
    return len(due)


async def purge_old_texts_once(
    sessionmaker: async_sessionmaker[AsyncSession], now: datetime | None = None
) -> int:
    """Deletes chat text older than chat.TEXT_RETENTION."""
    async with sessionmaker() as session:
        deleted = await chat.purge_old_texts(session, now)
    if deleted:
        logger.info("deleted the text of %d old messages", deleted)
    return deleted


async def run_expiry_loop(
    bot: Bot, sessionmaker: async_sessionmaker[AsyncSession], webapp_url: str = ""
) -> None:
    """Checks once a minute. Also catches up on anything that expired while the bot was off."""
    while True:
        try:
            await expire_matches_once(bot, sessionmaker)
            await remind_expiring_once(bot, sessionmaker, webapp_url)
            await purge_old_texts_once(sessionmaker)
        except Exception:
            logger.exception("expiry check failed, will retry")
        await asyncio.sleep(EXPIRY_CHECK_SECONDS)
