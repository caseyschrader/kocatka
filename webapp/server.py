"""The Mini App web server. It runs inside the bot process and shares its database.

Routes:
    GET  /                the page (static/index.html)
    GET  /static/...      its script and styles
    GET  /api/strings     the page's Russian text, from bot/strings.py (no login needed)
    GET  /api/me          who is logged in, whether they have a profile, the bot's username
    GET  /api/next        the next profile card, or {"card": null} when none are left
    POST /api/swipe       {"target_id", "action": "like" | "pass"}
    POST /api/report      {"target_id", "reason"}
    POST /api/block       {"target_id"}
    GET  /api/matches     pending and active matches, with whose turn it is
    GET  /api/chat/{id}   one match and its messages; ?after=<message id> for only newer ones
    POST /api/chat/{id}   {"text"}: sends a message, with the women-first rule
    GET  /api/profile     the user's own profile, for the Профиль tab
    POST /api/profile     {"bio", "age", "preference", "age_min", "age_max"}, any of them
    POST /api/profile/photos           an image as the body: adds it as a photo
    DELETE /api/profile/photos/{id}    removes a photo (not the last one)
    POST /api/profile/photos/order     {"ids": [...]}: new photo order
    GET  /api/admin/queue              admins only: profiles to review and open reports
    POST /api/admin/review             {"user_id", "decision": "approved" | "rejected", "reason"}
    POST /api/admin/report             {"report_id", "action": "dismissed" | "banned"}
    GET  /api/admin/stats              admins only: the pilot dashboard (analytics/queries)
    POST /api/premium_interest         {"feature"}: a tap on a Premium offer (fake-door test)
    GET  /api/photo/{id}  a profile photo, through a signed link from a card (no login needed)
"""

import logging
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile
from aiohttp import web
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from analytics import dashboard
from bot import strings
from bot.db.models import Photo, Profile, User, as_utc, utcnow
from bot.handlers.matches import announce_match, notify, ping_new_message
from bot.handlers.safety import tell_admins
from bot.services import browsing, chat, events, matching, moderation, profiles, safety
from webapp.auth import user_id_from_header
from webapp.photos import fetch_from_telegram, link_is_valid, photo_url

logger = logging.getLogger(__name__)

STATIC = Path(__file__).parent / "static"

BOT = web.AppKey("bot", Bot)
SESSIONMAKER = web.AppKey("sessionmaker", async_sessionmaker)
ADMIN_IDS = web.AppKey("admin_ids", list)
DEV_USER_ID = web.AppKey("dev_user_id", object)
# How photos are fetched from Telegram. Tests swap in a fake.
PHOTO_FETCHER = web.AppKey("photo_fetcher", object)
# The bot's @username without the @, for invite links.
BOT_USERNAME = web.AppKey("bot_username", str)
# The Mini App's own address, for the "open chat" button in new-message pings.
# Empty when the Mini App is not set up (on the laptop).
WEBAPP_URL = web.AppKey("webapp_url", str)
# Set on each /api/ request by the login middleware.
USER_ID = web.RequestKey("user_id", int)
SESSION = web.RequestKey("session", AsyncSession)


def _is_public(path: str) -> bool:
    """API paths that need no Telegram login. Photo links carry their own signature."""
    return path == "/api/strings" or path.startswith("/api/photo/")


def _error(status: int, code: str) -> web.Response:
    return web.json_response({"error": code}, status=status)


@web.middleware
async def login_and_session(request: web.Request, handler) -> web.StreamResponse:
    """For /api/ calls: find out who is asking, stop banned users, open a database session."""
    if not request.path.startswith("/api/") or _is_public(request.path):
        return await handler(request)

    app = request.app
    user_id = app[DEV_USER_ID]
    if user_id is None:
        header = request.headers.get("Authorization", "")
        user_id = user_id_from_header(app[BOT].token, header)
    if user_id is None:
        return _error(401, "unauthorized")

    async with app[SESSIONMAKER]() as session:
        if user_id not in app[ADMIN_IDS] and await safety.is_banned(session, user_id):
            return _error(403, "banned")
        request[USER_ID] = user_id
        request[SESSION] = session
        return await handler(request)


async def index(request: web.Request) -> web.FileResponse:
    # no-cache: Telegram's built-in browser otherwise keeps showing an old page after a deploy.
    return web.FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


async def get_strings(request: web.Request) -> web.Response:
    return web.json_response(strings.WEBAPP)


async def get_me(request: web.Request) -> web.Response:
    session = request[SESSION]
    user_id = request[USER_ID]
    user = await session.get(User, user_id)
    profile = await profiles.get_profile(session, user_id)
    return web.json_response(
        {
            "first_name": user.first_name if user else None,
            "has_profile": profile is not None,
            "bot_username": request.app[BOT_USERNAME],
            # For the badge on the Пары tab.
            "unread_chats": len(await chat.unread_counts(session, user_id)),
            # Admins get the Модерация tab, with the number of things waiting.
            "is_admin": user_id in request.app[ADMIN_IDS],
            "admin_waiting": await _admin_waiting(request) if user_id in request.app[ADMIN_IDS] else 0,
        }
    )


# --- Browsing ---


def _card(token: str, profile: Profile) -> dict:
    return {
        "user_id": profile.user_id,
        "name": profile.user.first_name,
        "age": profile.age,
        "city": profile.city,
        "bio": profile.bio,
        "photos": [photo_url(token, photo.id) for photo in profile.photos],
    }


async def _read_body(request: web.Request) -> tuple[dict, int | None]:
    """The JSON body, and its target_id if that is a whole number other than the user."""
    try:
        body = await request.json()
    except ValueError:
        return {}, None
    if not isinstance(body, dict):
        return {}, None
    target_id = body.get("target_id")
    if type(target_id) is not int or target_id == request[USER_ID]:
        return body, None
    return body, target_id


async def get_next(request: web.Request) -> web.Response:
    session = request[SESSION]
    viewer = await profiles.get_profile(session, request[USER_ID])
    if viewer is None:
        return _error(409, "no_profile")
    candidate = await browsing.next_candidate(session, viewer)
    if candidate is None:
        return web.json_response({"card": None})
    events.log_event(session, "profile_viewed", viewer.user_id, candidate.user_id, source="app")
    await session.commit()
    return web.json_response({"card": _card(request.app[BOT].token, candidate)})


async def post_swipe(request: web.Request) -> web.Response:
    session = request[SESSION]
    body, target_id = await _read_body(request)
    action = body.get("action")
    if target_id is None or action not in browsing.ACTIONS:
        return _error(400, "bad_request")
    viewer_id = request[USER_ID]
    if await profiles.get_profile(session, viewer_id) is None:
        return _error(409, "no_profile")

    # The other person may have left, been banned or blocked since the card was
    # shown, or the same card was answered twice. Then nothing is saved.
    if not await browsing.can_swipe_on(session, viewer_id, target_id):
        return web.json_response({"recorded": False, "match": None})
    if not await browsing.record_swipe(session, viewer_id, target_id, action, source="app"):
        return web.json_response({"recorded": False, "match": None})

    match = None
    if action == browsing.LIKE:
        match = await matching.create_match_if_mutual(session, viewer_id, target_id)
    if match is None:
        return web.json_response({"recorded": True, "match": None})
    # Both people get the usual match message in the bot chat, with the women-first rules.
    await announce_match(request.app[BOT], session, match)
    target = await session.get(User, target_id)
    return web.json_response(
        {"recorded": True, "match": {"match_id": match.id, "name": target.first_name}}
    )


# --- Report and block ---


async def post_report(request: web.Request) -> web.Response:
    session = request[SESSION]
    body, target_id = await _read_body(request)
    reason = body.get("reason")
    if target_id is None or reason not in safety.REPORT_REASONS:
        return _error(400, "bad_request")
    if await session.get(User, target_id) is None:
        return _error(404, "not_found")
    reporter_id = request[USER_ID]
    await safety.report(session, reporter_id, target_id, reason)
    await tell_admins(
        request.app[BOT], session, request.app[ADMIN_IDS], reporter_id, target_id, reason
    )
    return web.json_response({"ok": True})


async def post_block(request: web.Request) -> web.Response:
    session = request[SESSION]
    _, target_id = await _read_body(request)
    if target_id is None:
        return _error(400, "bad_request")
    if await session.get(User, target_id) is None:
        return _error(404, "not_found")
    await safety.block(session, request[USER_ID], target_id)
    return web.json_response({"ok": True})


# --- Matches ---


async def _match_entry(request: web.Request, match) -> dict | None:
    """One row of the Matches screen, or None if the other person has no profile."""
    session = request[SESSION]
    user_id = request[USER_ID]
    other = await profiles.get_profile(session, matching.other_user(match, user_id))
    if other is None:
        return None
    if match.status == matching.ACTIVE:
        status, expires_at = "active", None
    else:
        expires = as_utc(match.expires_at)
        if expires <= utcnow():
            return None  # the expiry job will close it within a minute
        starters = await matching.allowed_starters(session, match)
        status = "your_turn" if user_id in starters else "waiting"
        expires_at = expires.isoformat()
    photos = other.photos[:1]
    return {
        "match_id": match.id,
        "user_id": other.user_id,
        "name": other.user.first_name,
        "age": other.age,
        "photo": photo_url(request.app[BOT].token, photos[0].id) if photos else None,
        "status": status,
        "expires_at": expires_at,
    }


async def get_matches(request: web.Request) -> web.Response:
    session = request[SESSION]
    user_id = request[USER_ID]
    if await profiles.get_profile(session, user_id) is None:
        return _error(409, "no_profile")
    unread = await chat.unread_counts(session, user_id)
    entries = []
    for match in await matching.matches_for(session, user_id):
        entry = await _match_entry(request, match)
        if entry is not None:
            entry["unread"] = unread.get(match.id, 0)
            entries.append(entry)
    return web.json_response(
        {
            "matches": entries,
            # For the "who liked me" Premium offer above the list.
            "liked_me": await browsing.liked_me_count(session, user_id),
        }
    )


# --- Premium fake-door test ---

# Offers shown in the app. Nothing is sold: a tap is logged and the page says "soon".
PREMIUM_FEATURES = ("extend_match", "who_liked_me")


async def post_premium_interest(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except ValueError:
        body = None
    feature = body.get("feature") if isinstance(body, dict) else None
    if feature not in PREMIUM_FEATURES:
        return _error(400, "bad_request")
    session = request[SESSION]
    events.log_event(session, "premium_interest", request[USER_ID], feature=feature, source="app")
    await session.commit()
    return web.json_response({"ok": True})


# --- Chat ---


def _message(message_id: int, sender_id: int, text: str, sent_at, user_id: int) -> dict:
    return {
        "id": message_id,
        "mine": sender_id == user_id,
        "text": text,
        "sent_at": as_utc(sent_at).isoformat(),
    }


async def _own_open_match(request: web.Request):
    """The match in the URL, if it is the user's and still pending or active."""
    raw_id = request.match_info["match_id"]
    if not raw_id.isdecimal():
        return None
    match = await matching.get_match(request[SESSION], int(raw_id))
    if match is None or request[USER_ID] not in (match.user_a, match.user_b):
        return None
    if match.status not in (matching.PENDING, matching.ACTIVE):
        return None
    return match


async def get_chat(request: web.Request) -> web.Response:
    match = await _own_open_match(request)
    entry = match and await _match_entry(request, match)
    if not entry:
        return _error(404, "unavailable")
    after = request.query.get("after", "0")
    after_id = int(after) if after.isdecimal() else 0
    user_id = request[USER_ID]
    rows = await chat.history(request[SESSION], match.id, after_id)
    # Opening the chat, or a new message arriving while it is open, counts as read.
    await chat.mark_all_read(request[SESSION], match.id, user_id)
    return web.json_response(
        {"match": entry, "messages": [_message(*row, user_id) for row in rows]}
    )


async def post_chat(request: web.Request) -> web.Response:
    session = request[SESSION]
    user_id = request[USER_ID]
    try:
        body = await request.json()
    except ValueError:
        body = None
    text = body.get("text") if isinstance(body, dict) else None
    if not isinstance(text, str) or not text.strip() or len(text) > chat.MAX_LENGTH:
        return _error(400, "bad_request")
    match = await _own_open_match(request)
    if match is None:
        return web.json_response({"ok": False, "reason": matching.UNAVAILABLE})

    text = text.strip()
    outcome, sent = await chat.send(session, match.id, user_id, text, source="app")
    if outcome != matching.OK:
        return web.json_response({"ok": False, "reason": outcome})
    await ping_new_message(request.app[BOT], session, sent, user_id, request.app[WEBAPP_URL])
    message = sent.message
    return web.json_response(
        {"ok": True, "message": _message(message.id, user_id, text, message.created_at, user_id)}
    )


# --- Own profile ---

# Phones send photos of a few MB. Telegram itself accepts up to 10 MB.
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
EDITABLE_INTS = ("age", "age_min", "age_max")


def _own_profile(token: str, profile: Profile) -> dict:
    return {
        "name": profile.user.first_name,
        "gender": profile.gender,
        "age": profile.age,
        "city": profile.city,
        "bio": profile.bio,
        "preference": profile.preference,
        "age_min": profile.age_min,
        "age_max": profile.age_max,
        "photos": [{"id": p.id, "url": photo_url(token, p.id)} for p in profile.photos],
        "limits": {
            "min_age": profiles.MIN_AGE,
            "max_age": profiles.MAX_AGE,
            "bio_max": profiles.BIO_MAX_LENGTH,
            "max_photos": profiles.MAX_PHOTOS,
        },
    }


async def _profile_response(request: web.Request) -> web.Response:
    profile = await profiles.get_profile(request[SESSION], request[USER_ID])
    if profile is None:
        return _error(409, "no_profile")
    return web.json_response({"profile": _own_profile(request.app[BOT].token, profile)})


async def get_own_profile(request: web.Request) -> web.Response:
    return await _profile_response(request)


async def post_own_profile(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return _error(400, "bad_request")
    changes = {}
    for key in EDITABLE_INTS:
        if key in body:
            if type(body[key]) is not int:
                return _error(400, "bad_request")
            changes[key] = body[key]
    for key in ("bio", "preference"):
        if key in body:
            if not isinstance(body[key], str):
                return _error(400, "bad_request")
            changes[key] = body[key]
    try:
        await profiles.update_profile(request[SESSION], request[USER_ID], **changes)
    except profiles.ProfileError as error:
        return _error(409 if error.code == "no_profile" else 400, error.code)
    return await _profile_response(request)


async def post_photo(request: web.Request) -> web.Response:
    """Uploads the image to Telegram through the bot chat, then keeps only its file id.

    The user sees the photo arrive in their chat with the bot, with a note that
    it was added to their profile. The server never keeps the image itself.
    """
    session = request[SESSION]
    user_id = request[USER_ID]
    profile = await profiles.get_profile(session, user_id)
    if profile is None:
        return _error(409, "no_profile")
    if len(profile.photos) >= profiles.MAX_PHOTOS:
        return _error(400, "too_many_photos")
    if not request.content_type.startswith("image/"):
        return _error(400, "bad_photo")
    data = await request.read()
    if not data:
        return _error(400, "bad_photo")
    try:
        sent = await request.app[BOT].send_photo(
            user_id,
            BufferedInputFile(data, filename="photo.jpg"),
            caption=strings.PHOTO_ADDED_IN_APP,
        )
    except TelegramAPIError:
        logger.warning("Telegram refused an uploaded photo", exc_info=True)
        return _error(400, "bad_photo")
    if not sent.photo:
        return _error(400, "bad_photo")
    try:
        await profiles.add_photo(session, user_id, sent.photo[-1].file_id)
    except profiles.ProfileError as error:
        return _error(400, error.code)
    return await _profile_response(request)


async def delete_photo(request: web.Request) -> web.Response:
    raw_id = request.match_info["photo_id"]
    if not raw_id.isdecimal():
        return _error(404, "not_found")
    try:
        await profiles.remove_photo(request[SESSION], request[USER_ID], int(raw_id))
    except profiles.ProfileError as error:
        status = {"no_profile": 409, "not_found": 404}.get(error.code, 400)
        return _error(status, error.code)
    return await _profile_response(request)


async def post_photo_order(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except ValueError:
        body = None
    ids = body.get("ids") if isinstance(body, dict) else None
    if not isinstance(ids, list) or not all(type(i) is int for i in ids):
        return _error(400, "bad_request")
    try:
        await profiles.reorder_photos(request[SESSION], request[USER_ID], ids)
    except profiles.ProfileError as error:
        return _error(409 if error.code == "no_profile" else 400, error.code)
    return await _profile_response(request)


# --- Moderation (admins only) ---


async def _admin_waiting(request: web.Request) -> int:
    session = request[SESSION]
    return len(await moderation.profiles_to_review(session)) + len(
        await moderation.open_reports(session)
    )


def _admin_only(handler):
    async def wrapped(request: web.Request) -> web.StreamResponse:
        if request[USER_ID] not in request.app[ADMIN_IDS]:
            return _error(403, "not_admin")
        return await handler(request)

    return wrapped


def _review_card(token: str, profile: Profile) -> dict:
    return {
        **_card(token, profile),
        "gender": profile.gender,
        "preference": profile.preference,
        "age_min": profile.age_min,
        "age_max": profile.age_max,
    }


@_admin_only
async def get_admin_queue(request: web.Request) -> web.Response:
    session = request[SESSION]
    token = request.app[BOT].token
    to_review = [_review_card(token, p) for p in await moderation.profiles_to_review(session)]
    reports = []
    for report in await moderation.open_reports(session):
        reported = await profiles.get_profile(session, report.reported_id)
        reporter = await session.get(User, report.reporter_id)
        reports.append(
            {
                "report_id": report.id,
                "reason": report.reason,
                "created_at": as_utc(report.created_at).isoformat(),
                "reporter": reporter.first_name if reporter else None,
                # None when the reported person has since deleted their profile.
                "reported": _review_card(token, reported) if reported else None,
                "reported_id": report.reported_id,
            }
        )
    return web.json_response({"profiles": to_review, "reports": reports})


async def _json_body(request: web.Request) -> dict | None:
    try:
        body = await request.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


@_admin_only
async def post_admin_review(request: web.Request) -> web.Response:
    body = await _json_body(request)
    if body is None:
        return _error(400, "bad_request")
    user_id, decision = body.get("user_id"), body.get("decision")
    reason = body.get("reason", "")
    if (
        type(user_id) is not int
        or decision not in (moderation.APPROVED, moderation.REJECTED)
        or (decision == moderation.REJECTED and reason not in moderation.REJECT_REASONS)
    ):
        return _error(400, "bad_request")
    session = request[SESSION]
    if not await moderation.review_profile(session, user_id, request[USER_ID], decision, reason):
        return _error(404, "not_found")
    if decision == moderation.REJECTED:
        text = strings.PROFILE_REJECTED.format(reason=strings.REJECT_REASON_LABELS[reason])
        await notify(request.app[BOT], user_id, text)
    return web.json_response({"ok": True})


@_admin_only
async def post_admin_report(request: web.Request) -> web.Response:
    body = await _json_body(request)
    if body is None:
        return _error(400, "bad_request")
    report_id, action = body.get("report_id"), body.get("action")
    if type(report_id) is not int or action not in (moderation.DISMISSED, moderation.BANNED):
        return _error(400, "bad_request")
    report = await moderation.resolve_report(request[SESSION], report_id, request[USER_ID], action)
    if report is None:
        return _error(404, "not_found")
    if action == moderation.BANNED:
        await notify(request.app[BOT], report.reported_id, strings.BANNED)
    return web.json_response({"ok": True})


@_admin_only
async def get_admin_stats(request: web.Request) -> web.Response:
    session = request[SESSION]
    results = await dashboard.run_queries(session)
    return web.json_response(
        {"headlines": await dashboard.headlines(session, results), "queries": results}
    )


# --- Photos ---


async def get_photo(request: web.Request) -> web.Response:
    app = request.app
    raw_id = request.match_info["photo_id"]
    if not raw_id.isdecimal():
        return _error(404, "not_found")
    photo_id = int(raw_id)
    query = request.query
    if not link_is_valid(app[BOT].token, photo_id, query.get("exp", ""), query.get("sig", "")):
        return _error(403, "bad_link")

    async with app[SESSIONMAKER]() as session:
        photo = await session.get(Photo, photo_id)
        if photo is None or await safety.is_banned(session, photo.user_id):
            return _error(404, "not_found")
        file_id = photo.file_id
    try:
        data = await app[PHOTO_FETCHER](app[BOT], file_id)
    except Exception:
        logger.warning("could not fetch photo %s from Telegram", photo_id, exc_info=True)
        return _error(502, "photo_unavailable")
    # private: the phone may keep it for an hour, shared caches may not.
    return web.Response(
        body=data, content_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"}
    )


def build_web_app(
    bot: Bot,
    sessionmaker: async_sessionmaker[AsyncSession],
    admin_ids: list[int],
    dev_user_id: int | None = None,
    photo_fetcher=fetch_from_telegram,
    bot_username: str = "",
    webapp_url: str = "",
) -> web.Application:
    app = web.Application(middlewares=[login_and_session], client_max_size=MAX_UPLOAD_BYTES)
    app[BOT] = bot
    app[SESSIONMAKER] = sessionmaker
    app[ADMIN_IDS] = admin_ids
    app[WEBAPP_URL] = webapp_url
    app[DEV_USER_ID] = dev_user_id
    app[PHOTO_FETCHER] = photo_fetcher
    app[BOT_USERNAME] = bot_username
    app.router.add_get("/", index)
    app.router.add_static("/static", STATIC)
    app.router.add_get("/api/strings", get_strings)
    app.router.add_get("/api/me", get_me)
    app.router.add_get("/api/next", get_next)
    app.router.add_post("/api/swipe", post_swipe)
    app.router.add_post("/api/report", post_report)
    app.router.add_post("/api/block", post_block)
    app.router.add_get("/api/matches", get_matches)
    app.router.add_get("/api/chat/{match_id}", get_chat)
    app.router.add_post("/api/chat/{match_id}", post_chat)
    app.router.add_get("/api/profile", get_own_profile)
    app.router.add_post("/api/profile", post_own_profile)
    app.router.add_post("/api/profile/photos", post_photo)
    app.router.add_delete("/api/profile/photos/{photo_id}", delete_photo)
    app.router.add_post("/api/profile/photos/order", post_photo_order)
    app.router.add_get("/api/admin/queue", get_admin_queue)
    app.router.add_post("/api/admin/review", post_admin_review)
    app.router.add_post("/api/admin/report", post_admin_report)
    app.router.add_get("/api/admin/stats", get_admin_stats)
    app.router.add_post("/api/premium_interest", post_premium_interest)
    app.router.add_get("/api/photo/{photo_id}", get_photo)
    return app


async def start_web_server(app: web.Application, host: str, port: int) -> web.AppRunner:
    """Starts serving in the background. Call `cleanup()` on the result to stop."""
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    return runner
