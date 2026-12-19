"""Chat messages: sending with the women-first rule, history, and deleting old text.

No Telegram code here. Both the bot chat and the Mini App send through `send`.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import ChatMessage, ChatRead, Match, MessageText, utcnow
from bot.services import matching
from bot.services.events import log_event

MAX_LENGTH = 1000
# Message text is deleted this long after it was sent, at the latest.
TEXT_RETENTION = timedelta(days=30)


@dataclass
class Sent:
    message: ChatMessage
    recipient_id: int
    is_first: bool


async def send(
    session: AsyncSession,
    match_id: int,
    sender_id: int,
    text: str,
    source: str = "bot",
    now: datetime | None = None,
) -> tuple[str, Sent | None]:
    """Saves a message if the sender may write. Returns matching.OK and what was sent,
    or the reason it was refused. The caller delivers it."""
    now = now or utcnow()
    outcome, match = await matching.check_can_chat(session, match_id, sender_id, now)
    if outcome != matching.OK:
        return outcome, None

    is_first = match.status == matching.PENDING
    if is_first:
        outcome = await matching.start_conversation(session, match_id, sender_id, now)
        if outcome == matching.ALREADY_STARTED:
            # Same-gender pair and the other person was a moment faster.
            # The conversation is running now, so this goes through as a reply.
            is_first = False
        elif outcome != matching.OK:
            return outcome, None

    recipient_id = matching.other_user(match, sender_id)
    message = ChatMessage(match_id=match_id, sender_id=sender_id, length=len(text), created_at=now)
    session.add(message)
    await session.flush()  # assigns message.id
    session.add(MessageText(message_id=message.id, text=text))
    # Replying means the sender has seen everything before it.
    await mark_read(session, match_id, sender_id, message.id)
    log_event(
        session, "message_sent", sender_id, recipient_id, now,
        match_id=match_id, length=len(text), source=source,
    )
    await session.commit()
    return matching.OK, Sent(message, recipient_id, is_first)


async def history(
    session: AsyncSession, match_id: int, after_id: int = 0, limit: int = 200
) -> list[tuple[int, int, str, datetime]]:
    """(id, sender_id, text, created_at) of messages whose text is still kept, oldest first.

    With after_id, only newer messages: the Mini App asks for those every few seconds.
    """
    rows = await session.execute(
        select(ChatMessage.id, ChatMessage.sender_id, MessageText.text, ChatMessage.created_at)
        .join(MessageText, MessageText.message_id == ChatMessage.id)
        .where(ChatMessage.match_id == match_id, ChatMessage.id > after_id)
        .order_by(ChatMessage.id.desc())
        .limit(limit)
    )
    return list(reversed(rows.all()))


async def delete_texts(session: AsyncSession, *match_conditions) -> None:
    """Deletes the text of every message in the matches that fit. Does not commit."""
    matches = select(Match.id).where(*match_conditions)
    messages = select(ChatMessage.id).where(ChatMessage.match_id.in_(matches))
    await session.execute(delete(MessageText).where(MessageText.message_id.in_(messages)))


async def purge_old_texts(session: AsyncSession, now: datetime | None = None) -> int:
    """Deletes text older than TEXT_RETENTION. Returns how many were deleted."""
    cutoff = (now or utcnow()) - TEXT_RETENTION
    old = select(ChatMessage.id).where(ChatMessage.created_at < cutoff)
    result = await session.execute(
        delete(MessageText)
        .where(MessageText.message_id.in_(old))
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return result.rowcount


async def mark_read(session: AsyncSession, match_id: int, user_id: int, message_id: int) -> None:
    """Notes that the user has seen the chat up to this message. Does not commit."""
    read = await session.get(ChatRead, (match_id, user_id))
    if read is None:
        session.add(ChatRead(match_id=match_id, user_id=user_id, last_read_id=message_id))
    elif message_id > read.last_read_id:
        read.last_read_id = message_id


async def unread_counts(session: AsyncSession, user_id: int) -> dict[int, int]:
    """{match id: messages from the other person the user has not seen}, open matches only."""
    rows = await session.execute(
        select(ChatMessage.match_id, func.count())
        .join(Match, Match.id == ChatMessage.match_id)
        .outerjoin(
            ChatRead, (ChatRead.match_id == ChatMessage.match_id) & (ChatRead.user_id == user_id)
        )
        .where(
            or_(Match.user_a == user_id, Match.user_b == user_id),
            Match.status.in_((matching.PENDING, matching.ACTIVE)),
            ChatMessage.sender_id != user_id,
            ChatMessage.id > func.coalesce(ChatRead.last_read_id, 0),
        )
        .group_by(ChatMessage.match_id)
    )
    return dict(rows.all())


async def mark_all_read(session: AsyncSession, match_id: int, user_id: int) -> None:
    """Notes that the user has seen every message in the chat so far, and commits."""
    newest = await session.scalar(
        select(func.max(ChatMessage.id)).where(ChatMessage.match_id == match_id)
    )
    if newest is not None:
        await mark_read(session, match_id, user_id, newest)
        await session.commit()
