"""The admins' review queue: new or changed profiles, and open reports. No Telegram code here.

Profiles are shown in browsing while they wait. A rejected profile is hidden
until its owner changes it, which puts it back in the queue.
"""

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from bot.db.models import Ban, Profile, ProfileReview, Report, ReportResolution, utcnow
from bot.services import safety
from bot.services.events import log_event

APPROVED = "approved"
REJECTED = "rejected"
REJECT_REASONS = ("photo", "bio", "fake", "other")

DISMISSED = "dismissed"
BANNED = "banned"


async def profiles_to_review(session: AsyncSession, limit: int = 50) -> list[Profile]:
    """Profiles with no decision yet, oldest first. Banned people are left out."""
    reviewed = select(ProfileReview.user_id)
    banned = select(Ban.user_id)
    result = await session.scalars(
        select(Profile)
        .where(Profile.user_id.not_in(reviewed), Profile.user_id.not_in(banned))
        .order_by(Profile.created_at)
        .limit(limit)
        .options(joinedload(Profile.user), selectinload(Profile.photos))
    )
    return list(result.all())


async def review_profile(
    session: AsyncSession,
    user_id: int,
    admin_id: int,
    decision: str,
    reason: str = "",
    now: datetime | None = None,
) -> bool:
    """Approves or rejects a profile. Returns False if there is no such profile."""
    if decision not in (APPROVED, REJECTED):
        raise ValueError(f"unknown decision: {decision}")
    if decision == REJECTED and reason not in REJECT_REASONS:
        raise ValueError(f"unknown reason: {reason}")
    if await session.get(Profile, user_id) is None:
        return False
    await session.merge(
        ProfileReview(
            user_id=user_id,
            status=decision,
            reason=reason if decision == REJECTED else "",
            reviewed_by=admin_id,
            reviewed_at=now or utcnow(),
        )
    )
    props = {"decision": decision}
    if decision == REJECTED:
        props["reason"] = reason
    log_event(session, "profile_reviewed", admin_id, user_id, now, **props)
    await session.commit()
    return True


async def needs_review_again(session: AsyncSession, user_id: int) -> None:
    """Puts a changed profile back in the queue. Does not commit."""
    await session.execute(delete(ProfileReview).where(ProfileReview.user_id == user_id))


def rejected_user_ids():
    """A subquery of everyone whose profile is rejected, for browsing to leave out."""
    return select(ProfileReview.user_id).where(ProfileReview.status == REJECTED)


async def open_reports(session: AsyncSession, limit: int = 50) -> list[Report]:
    """Reports nobody has handled yet, oldest first. Reports on banned people are left out."""
    resolved = select(ReportResolution.report_id)
    banned = select(Ban.user_id)
    result = await session.scalars(
        select(Report)
        .where(Report.id.not_in(resolved), Report.reported_id.not_in(banned))
        .order_by(Report.created_at)
        .limit(limit)
    )
    return list(result.all())


async def resolve_report(
    session: AsyncSession, report_id: int, admin_id: int, action: str, now: datetime | None = None
) -> Report | None:
    """Dismisses a report, or bans the reported person. Returns the report, or None.

    A ban also resolves every other open report about the same person.
    """
    if action not in (DISMISSED, BANNED):
        raise ValueError(f"unknown action: {action}")
    report = await session.get(Report, report_id)
    if report is None or await session.get(ReportResolution, report_id) is not None:
        return None
    if action == BANNED:
        await safety.ban(session, report.reported_id, admin_id, f"report {report_id}")
        same_person = await session.scalars(
            select(Report.id).where(
                Report.reported_id == report.reported_id,
                Report.id.not_in(select(ReportResolution.report_id)),
            )
        )
        report_ids = list(same_person.all())
    else:
        report_ids = [report_id]
    for rid in report_ids:
        session.add(
            ReportResolution(
                report_id=rid, action=action, resolved_by=admin_id, resolved_at=now or utcnow()
            )
        )
    log_event(
        session, "report_resolved", admin_id, report.reported_id, now,
        report_id=report_id, action=action,
    )
    await session.commit()
    return report
