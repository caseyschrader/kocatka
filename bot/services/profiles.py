"""Profile rules and storage. No Telegram code here, so it is easy to test."""

import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from bot.db.models import (
    Block,
    ChatMessage,
    ChatRead,
    Match,
    MatchReminder,
    Photo,
    Profile,
    ProfileReview,
    Report,
    ReportResolution,
    Swipe,
    User,
)
from bot.services import chat, moderation
from bot.services.events import anonymise_user, log_event

MIN_AGE = 18
MAX_AGE = 99
BIO_MAX_LENGTH = 500
MAX_PHOTOS = 3

GENDERS = ("female", "male")
PREFERENCES = ("women", "men", "everyone")
CITY_SPB = "Санкт-Петербург"


@dataclass
class NewProfile:
    user_id: int
    first_name: str
    adult_confirmed_at: datetime
    consented_at: datetime
    gender: str
    preference: str
    age: int
    age_min: int
    age_max: int
    city: str
    bio: str
    photo_file_ids: list[str]


def parse_age(text: str) -> int | None:
    """Returns the age as a number, or None if the text is not a plausible age.

    Ages below MIN_AGE are returned as is, so the caller can tell
    "too young" apart from "not a number".
    """
    text = text.strip()
    if not text.isdecimal():
        return None
    age = int(text)
    if age < 1 or age > MAX_AGE:
        return None
    return age


def parse_age_range(text: str) -> tuple[int, int] | None:
    """Reads a range such as "25-35" or "от 25 до 35".

    Returns (min, max), or None unless the text holds exactly two numbers,
    both between MIN_AGE and MAX_AGE. The order does not matter.
    """
    numbers = [int(n) for n in re.findall(r"\d+", text)]
    if len(numbers) != 2:
        return None
    low, high = sorted(numbers)
    if low < MIN_AGE or high > MAX_AGE:
        return None
    return low, high


def clean_bio(text: str) -> str | None:
    """Returns the trimmed bio, or None if it is empty or too long."""
    text = text.strip()
    if not text or len(text) > BIO_MAX_LENGTH:
        return None
    return text


async def get_profile(session: AsyncSession, user_id: int) -> Profile | None:
    result = await session.execute(
        select(Profile)
        .where(Profile.user_id == user_id)
        .options(joinedload(Profile.user), selectinload(Profile.photos))
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def delete_user_data(session: AsyncSession, user_id: int) -> None:
    """Removes every row we hold about a user. Does not commit.

    Two things are kept: a ban, if there is one (see models.Ban), and the
    user's analytics events, anonymised so they no longer point to the person.
    """
    pseudonym = await anonymise_user(session, user_id)
    log_event(session, "account_deleted", pseudonym)
    their_matches = select(Match.id).where(
        or_(Match.user_a == user_id, Match.user_b == user_id)
    )
    await chat.delete_texts(session, or_(Match.user_a == user_id, Match.user_b == user_id))
    await session.execute(
        delete(ChatRead).where(or_(ChatRead.user_id == user_id, ChatRead.match_id.in_(their_matches)))
    )
    await session.execute(delete(MatchReminder).where(MatchReminder.match_id.in_(their_matches)))
    await session.execute(delete(ChatMessage).where(ChatMessage.match_id.in_(their_matches)))
    await session.execute(
        delete(Match).where(or_(Match.user_a == user_id, Match.user_b == user_id))
    )
    await session.execute(
        delete(Block).where(or_(Block.blocker_id == user_id, Block.blocked_id == user_id))
    )
    their_reports = select(Report.id).where(
        or_(Report.reporter_id == user_id, Report.reported_id == user_id)
    )
    await session.execute(
        delete(ReportResolution).where(ReportResolution.report_id.in_(their_reports))
    )
    await session.execute(
        delete(Report).where(or_(Report.reporter_id == user_id, Report.reported_id == user_id))
    )
    await session.execute(delete(ProfileReview).where(ProfileReview.user_id == user_id))
    await session.execute(
        delete(Swipe).where(or_(Swipe.viewer_id == user_id, Swipe.target_id == user_id))
    )
    await session.execute(delete(Photo).where(Photo.user_id == user_id))
    await session.execute(delete(Profile).where(Profile.user_id == user_id))
    await session.execute(delete(User).where(User.id == user_id))


async def save_profile(session: AsyncSession, new: NewProfile) -> Profile:
    """Stores user, profile and photos in one transaction, replacing the old profile."""
    if new.gender not in GENDERS:
        raise ValueError(f"unknown gender: {new.gender}")
    if new.preference not in PREFERENCES:
        raise ValueError(f"unknown preference: {new.preference}")
    if not MIN_AGE <= new.age <= MAX_AGE:
        raise ValueError(f"age out of range: {new.age}")
    if not MIN_AGE <= new.age_min <= new.age_max <= MAX_AGE:
        raise ValueError(f"bad age range: {new.age_min} to {new.age_max}")
    if not 1 <= len(new.photo_file_ids) <= MAX_PHOTOS:
        raise ValueError(f"expected 1 to {MAX_PHOTOS} photos")

    is_update = await session.get(Profile, new.user_id) is not None
    log_event(
        session,
        "profile_updated" if is_update else "signup_completed",
        new.user_id,
        gender=new.gender,
        age=new.age,
        photos=len(new.photo_file_ids),
    )

    # Insert or update in place. Swipes are kept, so a redone profile still
    # never sees the same people twice and earlier likes still count.
    await session.execute(delete(Photo).where(Photo.user_id == new.user_id))
    await moderation.needs_review_again(session, new.user_id)
    await session.merge(
        User(
            id=new.user_id,
            first_name=new.first_name[:64],
            adult_confirmed_at=new.adult_confirmed_at,
            consented_at=new.consented_at,
        )
    )
    await session.merge(
        Profile(
            user_id=new.user_id,
            gender=new.gender,
            preference=new.preference,
            age=new.age,
            age_min=new.age_min,
            age_max=new.age_max,
            city=new.city,
            bio=new.bio,
        )
    )
    await session.flush()
    session.add_all(
        Photo(user_id=new.user_id, file_id=file_id, position=position)
        for position, file_id in enumerate(new.photo_file_ids)
    )
    await session.commit()

    profile = await get_profile(session, new.user_id)
    assert profile is not None
    return profile


# --- Editing a saved profile (the Mini App's Профиль tab) ---


class ProfileError(ValueError):
    """A change that breaks a profile rule. `code` says which, for the page."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def update_profile(
    session: AsyncSession,
    user_id: int,
    *,
    bio: str | None = None,
    age: int | None = None,
    preference: str | None = None,
    age_min: int | None = None,
    age_max: int | None = None,
    source: str = "app",
) -> Profile:
    """Changes the given fields of a saved profile and commits.

    Raises ProfileError for a missing profile or a value outside the rules.
    Gender is not editable here: it decides who writes first in existing matches.
    """
    profile = await get_profile(session, user_id)
    if profile is None:
        raise ProfileError("no_profile")
    changed = []
    if bio is not None:
        cleaned = clean_bio(bio)
        if cleaned is None:
            raise ProfileError("bad_bio")
        if cleaned != profile.bio:
            profile.bio = cleaned
            changed.append("bio")
    if age is not None:
        if not MIN_AGE <= age <= MAX_AGE:
            raise ProfileError("bad_age")
        if age != profile.age:
            profile.age = age
            changed.append("age")
    if preference is not None:
        if preference not in PREFERENCES:
            raise ProfileError("bad_preference")
        if preference != profile.preference:
            profile.preference = preference
            changed.append("preference")
    if age_min is not None or age_max is not None:
        low = profile.age_min if age_min is None else age_min
        high = profile.age_max if age_max is None else age_max
        if not MIN_AGE <= low <= high <= MAX_AGE:
            raise ProfileError("bad_age_range")
        if (low, high) != (profile.age_min, profile.age_max):
            profile.age_min, profile.age_max = low, high
            changed.append("age_range")
    if changed:
        log_event(session, "profile_updated", user_id, fields=changed, source=source)
        if set(changed) & {"bio", "age"}:
            await moderation.needs_review_again(session, user_id)
    await session.commit()
    return await get_profile(session, user_id)


async def add_photo(session: AsyncSession, user_id: int, file_id: str, source: str = "app") -> Photo:
    """Adds a photo at the end. Raises ProfileError when there are already MAX_PHOTOS."""
    profile = await get_profile(session, user_id)
    if profile is None:
        raise ProfileError("no_profile")
    if len(profile.photos) >= MAX_PHOTOS:
        raise ProfileError("too_many_photos")
    position = max((photo.position for photo in profile.photos), default=-1) + 1
    photo = Photo(user_id=user_id, file_id=file_id, position=position)
    session.add(photo)
    await moderation.needs_review_again(session, user_id)
    log_event(session, "profile_updated", user_id, fields=["photos"], source=source)
    await session.commit()
    return photo


async def remove_photo(session: AsyncSession, user_id: int, photo_id: int, source: str = "app") -> None:
    """Removes one of the user's photos. The last one cannot be removed."""
    profile = await get_profile(session, user_id)
    if profile is None:
        raise ProfileError("no_profile")
    photo = next((p for p in profile.photos if p.id == photo_id), None)
    if photo is None:
        raise ProfileError("not_found")
    if len(profile.photos) == 1:
        raise ProfileError("last_photo")
    await session.delete(photo)
    log_event(session, "profile_updated", user_id, fields=["photos"], source=source)
    await session.commit()


async def reorder_photos(
    session: AsyncSession, user_id: int, photo_ids: list[int], source: str = "app"
) -> None:
    """Puts the user's photos in this order. The list must name each of them once."""
    profile = await get_profile(session, user_id)
    if profile is None:
        raise ProfileError("no_profile")
    by_id = {photo.id: photo for photo in profile.photos}
    if sorted(photo_ids) != sorted(by_id):
        raise ProfileError("bad_order")
    for position, photo_id in enumerate(photo_ids):
        by_id[photo_id].position = position
    log_event(session, "profile_updated", user_id, fields=["photos"], source=source)
    await session.commit()
