"""The Mini App web server, called the way Telegram's built-in browser calls it."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import pytest
from aiohttp.test_utils import TestClient, TestServer
from pydantic import ValidationError

from sqlalchemy import select

from bot import strings
from bot.config import Settings
from bot.db.models import Block, Event, Report
from webapp.auth import user_id_from_init_data
from webapp.photos import link_is_valid, photo_url
from analytics.report import query_files
from webapp.server import build_web_app
from scripts.seed_demo_profiles import DEMO_IDS, seed_demo_profiles
from tests.test_matching import like_each_other, write_button

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)


def signed_init_data(
    token: str, user_id: int, first_name: str = "Аня", auth_date: datetime | None = None
) -> str:
    """initData as Telegram would sign it for this user."""
    when = auth_date or datetime.now(timezone.utc)
    fields = {
        "auth_date": str(int(when.timestamp())),
        "query_id": "AAHtest",
        "user": json.dumps({"id": user_id, "first_name": first_name}, ensure_ascii=False),
    }
    check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


async def fake_fetch(bot, file_id: str) -> bytes:
    """Stands in for downloading a photo from Telegram."""
    return f"image:{file_id}".encode()


@pytest.fixture
async def web(sessionmaker, bot, admins):
    """Factory for a test client of the web server: `await web()`."""
    clients = []

    async def make(dev_user_id: int | None = None, webapp_url: str = "") -> TestClient:
        app = build_web_app(
            bot,
            sessionmaker,
            admins,
            dev_user_id=dev_user_id,
            photo_fetcher=fake_fetch,
            bot_username="KocatkaTestBot",
            webapp_url=webapp_url,
        )
        client = TestClient(TestServer(app))
        await client.start_server()
        clients.append(client)
        return client

    yield make
    for client in clients:
        await client.close()


def login(bot, user_id: int, **kwargs) -> dict:
    return {"Authorization": "tma " + signed_init_data(bot.token, user_id, **kwargs)}


# --- signature check ---


def test_valid_init_data_gives_user_id(bot):
    init_data = signed_init_data(bot.token, 42, auth_date=NOW - timedelta(hours=1))

    assert user_id_from_init_data(bot.token, init_data, now=NOW) == 42


def test_init_data_signed_with_another_token_is_rejected(bot):
    init_data = signed_init_data("999:OTHER", 42, auth_date=NOW)

    assert user_id_from_init_data(bot.token, init_data, now=NOW) is None


def test_changed_init_data_is_rejected(bot):
    init_data = signed_init_data(bot.token, 42, auth_date=NOW)
    forged = init_data.replace("%22id%22%3A+42", "%22id%22%3A+43")
    assert forged != init_data

    assert user_id_from_init_data(bot.token, forged, now=NOW) is None


def test_old_init_data_is_rejected(bot):
    init_data = signed_init_data(bot.token, 42, auth_date=NOW - timedelta(hours=25))

    assert user_id_from_init_data(bot.token, init_data, now=NOW) is None


def test_empty_init_data_is_rejected(bot):
    assert user_id_from_init_data(bot.token, "", now=NOW) is None


# --- endpoints ---


async def test_page_is_served_without_cache(web):
    client = await web()

    response = await client.get("/")

    assert response.status == 200
    assert response.headers["Cache-Control"] == "no-cache"
    assert "telegram-web-app.js" in await response.text()


async def test_script_is_served(web):
    client = await web()

    response = await client.get("/static/app.js")

    assert response.status == 200


async def test_strings_need_no_login(web):
    client = await web()

    response = await client.get("/api/strings")

    assert response.status == 200
    assert await response.json() == strings.WEBAPP


async def test_me_without_login_is_refused(web):
    client = await web()

    response = await client.get("/api/me")

    assert response.status == 401


async def test_me_with_forged_login_is_refused(web):
    client = await web()
    headers = {"Authorization": "tma " + signed_init_data("999:OTHER", 42)}

    response = await client.get("/api/me", headers=headers)

    assert response.status == 401


async def test_me_for_registered_user(web, bot, chat):
    await chat.register()
    client = await web()

    response = await client.get("/api/me", headers=login(bot, chat.user_id))

    assert response.status == 200
    assert await response.json() == {
        "first_name": "Аня",
        "has_profile": True,
        "bot_username": "KocatkaTestBot",
        "unread_chats": 0,
        "is_admin": False,
        "admin_waiting": 0,
    }


async def test_me_for_user_without_profile(web, bot):
    client = await web()

    response = await client.get("/api/me", headers=login(bot, 777))

    assert await response.json() == {
        "first_name": None,
        "has_profile": False,
        "bot_username": "KocatkaTestBot",
        "unread_chats": 0,
        "is_admin": False,
        "admin_waiting": 0,
    }


async def test_banned_user_is_refused(web, bot, chat, admin):
    await chat.register()
    await admin.send_text(f"/ban {chat.user_id}")
    client = await web()

    response = await client.get("/api/me", headers=login(bot, chat.user_id))

    assert response.status == 403
    assert await response.json() == {"error": "banned"}


async def test_dev_mode_acts_as_dev_user_without_login(web, chat):
    await chat.register()
    client = await web(dev_user_id=chat.user_id)

    response = await client.get("/api/me")

    assert (await response.json())["has_profile"] is True


# --- settings ---


def test_settings_refuse_dev_mode_off_localhost():
    with pytest.raises(ValidationError, match="DEV_USER_ID"):
        Settings(_env_file=None, bot_token="x", dev_user_id=1, web_host="0.0.0.0")


def test_settings_allow_dev_mode_on_localhost():
    settings = Settings(_env_file=None, bot_token="x", dev_user_id=1)

    assert settings.dev_user_id == 1


def test_settings_require_https_webapp_url():
    with pytest.raises(ValidationError, match="https"):
        Settings(_env_file=None, bot_token="x", webapp_url="http://example.com")


def test_settings_strip_trailing_slash_from_webapp_url():
    settings = Settings(_env_file=None, bot_token="x", webapp_url="https://example.com/")

    assert settings.webapp_url == "https://example.com"


# --- browsing ---


@pytest.fixture
async def anya(chat):
    await chat.register(gender="female", pref="men")
    return chat


@pytest.fixture
async def oleg(new_chat):
    man = new_chat("Олег")
    await man.register(gender="male", pref="women", photos=2)
    return man


async def test_next_needs_a_profile(web, bot):
    client = await web()

    response = await client.get("/api/next", headers=login(bot, 777))

    assert response.status == 409
    assert await response.json() == {"error": "no_profile"}


async def test_next_shows_a_matching_card(web, bot, anya, oleg, sessionmaker):
    client = await web()

    response = await client.get("/api/next", headers=login(bot, anya.user_id))

    card = (await response.json())["card"]
    assert card["user_id"] == oleg.user_id
    assert card["name"] == "Олег"
    assert card["age"] == 27
    assert card["bio"] == "О себе: Олег"
    assert len(card["photos"]) == 2
    assert all(url.startswith("/api/photo/") and "sig=" in url for url in card["photos"])
    async with sessionmaker() as session:
        viewed = await session.scalar(
            select(Event).where(Event.event_type == "profile_viewed", Event.user_id == anya.user_id)
        )
    assert viewed.target_id == oleg.user_id
    assert viewed.properties == {"source": "app"}


async def test_next_shows_seeded_profile_without_photos(web, bot, anya, sessionmaker):
    await seed_demo_profiles(sessionmaker)
    client = await web()

    response = await client.get("/api/next", headers=login(bot, anya.user_id))

    card = (await response.json())["card"]
    assert card["user_id"] in DEMO_IDS[4:]
    assert card["photos"] == []


async def test_next_is_empty_when_nobody_is_left(web, bot, anya):
    client = await web()

    response = await client.get("/api/next", headers=login(bot, anya.user_id))

    assert await response.json() == {"card": None}


async def test_like_without_match(web, bot, anya, oleg, sessionmaker):
    client = await web()

    response = await client.post(
        "/api/swipe",
        json={"target_id": oleg.user_id, "action": "like"},
        headers=login(bot, anya.user_id),
    )

    assert await response.json() == {"recorded": True, "match": None}
    async with sessionmaker() as session:
        like = await session.scalar(select(Event).where(Event.event_type == "like"))
    assert (like.user_id, like.target_id, like.properties) == (
        anya.user_id,
        oleg.user_id,
        {"source": "app"},
    )


async def test_mutual_like_in_app_creates_match_and_tells_both_in_chat(web, bot, anya, oleg):
    await oleg.send_text("/browse")
    await oleg.press(f"swipe:like:{anya.user_id}")
    client = await web()

    response = await client.post(
        "/api/swipe",
        json={"target_id": oleg.user_id, "action": "like"},
        headers=login(bot, anya.user_id),
    )

    result = await response.json()
    assert result["recorded"] is True
    assert result["match"]["name"] == "Олег"
    assert type(result["match"]["match_id"]) is int
    assert strings.MATCH_YOU_WRITE_FIRST.format(name="Олег") in anya.texts
    assert strings.MATCH_SHE_WRITES_FIRST.format(name="Аня") in oleg.texts


async def test_same_card_answered_twice_is_saved_once(web, bot, anya, oleg):
    client = await web()
    body = {"target_id": oleg.user_id, "action": "pass"}

    await client.post("/api/swipe", json=body, headers=login(bot, anya.user_id))
    response = await client.post("/api/swipe", json=body, headers=login(bot, anya.user_id))

    assert await response.json() == {"recorded": False, "match": None}


@pytest.mark.parametrize(
    "body",
    [
        {"target_id": 5, "action": "superlike"},
        {"target_id": "5", "action": "like"},
        {"target_id": True, "action": "like"},
        {"action": "like"},
        [],
    ],
)
async def test_swipe_rejects_bad_requests(web, bot, anya, body):
    client = await web()

    response = await client.post("/api/swipe", json=body, headers=login(bot, anya.user_id))

    assert response.status == 400


async def test_swipe_on_yourself_is_rejected(web, bot, anya):
    client = await web()

    response = await client.post(
        "/api/swipe",
        json={"target_id": anya.user_id, "action": "like"},
        headers=login(bot, anya.user_id),
    )

    assert response.status == 400


async def test_swipe_after_being_blocked_is_not_saved(web, bot, anya, oleg):
    await oleg.press(f"blockyes:{anya.user_id}")
    client = await web()

    response = await client.post(
        "/api/swipe",
        json={"target_id": oleg.user_id, "action": "like"},
        headers=login(bot, anya.user_id),
    )

    assert await response.json() == {"recorded": False, "match": None}


# --- report and block ---


async def test_report_saves_blocks_and_tells_admins(web, bot, anya, oleg, admin, sessionmaker):
    client = await web()

    response = await client.post(
        "/api/report",
        json={"target_id": oleg.user_id, "reason": "fake"},
        headers=login(bot, anya.user_id),
    )

    assert await response.json() == {"ok": True}
    async with sessionmaker() as session:
        report = await session.scalar(select(Report))
        block = await session.scalar(select(Block))
    assert (report.reporter_id, report.reported_id, report.reason) == (
        anya.user_id,
        oleg.user_id,
        "fake",
    )
    assert (block.blocker_id, block.blocked_id) == (anya.user_id, oleg.user_id)
    assert any("Жалоба" in text for text in admin.texts)
    assert f"ban:{oleg.user_id}" in admin.buttons


async def test_report_rejects_unknown_reason(web, bot, anya, oleg):
    client = await web()

    response = await client.post(
        "/api/report",
        json={"target_id": oleg.user_id, "reason": "boring"},
        headers=login(bot, anya.user_id),
    )

    assert response.status == 400


async def test_report_of_unknown_user_is_not_found(web, bot, anya):
    client = await web()

    response = await client.post(
        "/api/report",
        json={"target_id": 999999, "reason": "fake"},
        headers=login(bot, anya.user_id),
    )

    assert response.status == 404


async def test_blocked_profile_is_not_shown_again(web, bot, anya, oleg):
    client = await web()

    response = await client.post(
        "/api/block", json={"target_id": oleg.user_id}, headers=login(bot, anya.user_id)
    )
    after = await client.get("/api/next", headers=login(bot, anya.user_id))

    assert await response.json() == {"ok": True}
    assert await after.json() == {"card": None}


# --- photos ---


async def _first_card(client, bot, viewer) -> dict:
    response = await client.get("/api/next", headers=login(bot, viewer.user_id))
    return (await response.json())["card"]


async def test_photo_link_from_card_serves_the_image(web, bot, anya, oleg):
    client = await web()
    card = await _first_card(client, bot, anya)

    response = await client.get(card["photos"][1])

    assert response.status == 200
    assert response.content_type == "image/jpeg"
    assert await response.read() == "image:Олег-photo-1".encode()
    assert response.headers["Cache-Control"] == "private, max-age=3600"


async def test_photo_with_changed_signature_is_refused(web, bot, anya, oleg):
    client = await web()
    card = await _first_card(client, bot, anya)

    response = await client.get(card["photos"][0][:-4] + "0000")

    assert response.status == 403


async def test_photo_link_cannot_be_moved_to_another_photo(web, bot):
    client = await web()
    url = photo_url(bot.token, 1)

    response = await client.get(url.replace("/api/photo/1?", "/api/photo/2?"))

    assert response.status == 403


async def test_photo_of_banned_user_is_not_served(web, bot, anya, oleg, admin):
    client = await web()
    card = await _first_card(client, bot, anya)
    await admin.send_text(f"/ban {oleg.user_id}")

    response = await client.get(card["photos"][0])

    assert response.status == 404


def test_photo_link_expires_after_an_hour(bot):
    url = photo_url(bot.token, 7, now=NOW)
    expires = url.split("exp=")[1].split("&")[0]
    signature = url.split("sig=")[1]

    assert link_is_valid(bot.token, 7, expires, signature, now=NOW + timedelta(minutes=59))
    assert not link_is_valid(bot.token, 7, expires, signature, now=NOW + timedelta(minutes=61))


# --- /browse offers the app ---


async def test_browse_offers_the_app_when_it_is_set_up(anya, oleg):
    anya.webapp_url = "https://example.com"

    await anya.send_text("/browse")

    assert anya.last_text == strings.BROWSE_IN_APP
    assert anya.shown_ids == []
    assert "browse:chat" in anya.buttons


async def test_browse_in_chat_button_shows_a_card(anya, oleg):
    anya.webapp_url = "https://example.com"
    await anya.send_text("/browse")

    await anya.press("browse:chat")

    assert anya.shown_ids == [oleg.user_id]


# --- matches ---


async def _matches(client, bot, user) -> list[dict]:
    response = await client.get("/api/matches", headers=login(bot, user.user_id))
    assert response.status == 200
    return (await response.json())["matches"]


async def test_matches_need_a_profile(web, bot):
    client = await web()

    response = await client.get("/api/matches", headers=login(bot, 777))

    assert response.status == 409


async def test_matches_are_empty_before_any_match(web, bot, anya, oleg):
    client = await web()

    assert await _matches(client, bot, anya) == []


async def test_pending_match_shows_whose_turn_it_is(web, bot, anya, oleg):
    await like_each_other(oleg, anya)
    client = await web()

    [hers] = await _matches(client, bot, anya)
    [his] = await _matches(client, bot, oleg)

    assert hers["user_id"] == oleg.user_id
    assert (hers["name"], hers["age"], hers["status"]) == ("Олег", 27, "your_turn")
    assert hers["photo"].startswith("/api/photo/") and "sig=" in hers["photo"]
    expires = datetime.fromisoformat(hers["expires_at"])
    assert timedelta(hours=23) < expires - datetime.now(timezone.utc) <= timedelta(hours=24)
    assert (his["name"], his["status"]) == ("Аня", "waiting")
    assert his["match_id"] == hers["match_id"]


async def test_started_conversation_shows_as_active(web, bot, anya, oleg):
    await like_each_other(oleg, anya)
    await anya.press(write_button(anya))
    await anya.send_text("Привет!")
    client = await web()

    [his] = await _matches(client, bot, oleg)

    assert (his["status"], his["expires_at"]) == ("active", None)


async def test_blocked_match_disappears(web, bot, anya, oleg):
    await like_each_other(oleg, anya)
    client = await web()

    await client.post("/api/block", json={"target_id": oleg.user_id}, headers=login(bot, anya.user_id))

    assert await _matches(client, bot, anya) == []
    assert await _matches(client, bot, oleg) == []




# --- chat in the app ---


async def _chat(client, bot, user, match_id, after=None):
    query = f"?after={after}" if after is not None else ""
    return await client.get(f"/api/chat/{match_id}{query}", headers=login(bot, user.user_id))


async def _send(client, bot, user, match_id, text) -> dict:
    response = await client.post(
        f"/api/chat/{match_id}", json={"text": text}, headers=login(bot, user.user_id)
    )
    assert response.status == 200
    return await response.json()


@pytest.fixture
async def pair(anya, oleg):
    """Аня and Олег with a pending match. Returns its id."""
    await like_each_other(oleg, anya)
    return int(write_button(anya).split(":")[1])


def web_app_urls(user) -> list[str]:
    return [
        button.web_app.url
        for call in user.calls
        if getattr(call, "reply_markup", None) is not None
        for row in call.reply_markup.inline_keyboard
        for button in row
        if button.web_app
    ]


async def test_she_writes_first_in_the_app(web, bot, anya, oleg, pair, sessionmaker):
    client = await web(webapp_url="https://app.example")

    result = await _send(client, bot, anya, pair, "  Привет из приложения!  ")

    assert result["ok"] is True
    assert result["message"]["text"] == "Привет из приложения!"
    assert result["message"]["mine"] is True
    # Олег gets a ping that opens this chat in the app. The text is not in the bot chat.
    assert oleg.last_text == strings.PING_FIRST_MESSAGE.format(name="Аня")
    assert "Привет из приложения!" not in " ".join(oleg.texts)
    assert web_app_urls(oleg)[-1] == f"https://app.example/?chat={pair}"
    async with sessionmaker() as session:
        sent = await session.scalar(select(Event).where(Event.event_type == "message_sent"))
    assert sent.properties["source"] == "app"


async def test_both_see_the_conversation(web, bot, anya, oleg, pair):
    client = await web()
    await _send(client, bot, anya, pair, "Привет!")
    await _send(client, bot, oleg, pair, "Привет, Аня!")

    hers = await (await _chat(client, bot, anya, pair)).json()
    his = await (await _chat(client, bot, oleg, pair)).json()

    assert [(m["text"], m["mine"]) for m in hers["messages"]] == [
        ("Привет!", True),
        ("Привет, Аня!", False),
    ]
    assert [m["mine"] for m in his["messages"]] == [False, True]
    assert hers["match"]["status"] == "active"
    assert hers["match"]["name"] == "Олег"
    assert anya.last_text == strings.PING_NEW_MESSAGE.format(name="Олег")


async def test_after_returns_only_newer_messages(web, bot, anya, oleg, pair):
    client = await web()
    first = (await _send(client, bot, anya, pair, "Раз"))["message"]
    await _send(client, bot, anya, pair, "Два")

    newer = await (await _chat(client, bot, oleg, pair, after=first["id"])).json()

    assert [m["text"] for m in newer["messages"]] == ["Два"]


async def test_messages_sent_in_the_bot_show_in_the_app(web, bot, anya, oleg, pair):
    await anya.press(write_button(anya))
    await anya.send_text("Из бота")
    client = await web()

    his = await (await _chat(client, bot, oleg, pair)).json()

    assert [m["text"] for m in his["messages"]] == ["Из бота"]


async def test_he_cannot_write_first_in_the_app(web, bot, anya, oleg, pair, sessionmaker):
    client = await web()

    result = await _send(client, bot, oleg, pair, "Привет")
    his = await (await _chat(client, bot, oleg, pair)).json()

    assert result == {"ok": False, "reason": "not_allowed"}
    assert his["messages"] == []
    assert his["match"]["status"] == "waiting"


async def test_strangers_cannot_read_or_write(web, bot, anya, oleg, pair, new_chat):
    stranger = new_chat("Ира")
    await stranger.register()
    client = await web()
    await _send(client, bot, anya, pair, "Привет!")

    response = await _chat(client, bot, stranger, pair)
    result = await _send(client, bot, stranger, pair, "Привет")

    assert response.status == 404
    assert result == {"ok": False, "reason": "unavailable"}


async def test_blocked_chat_is_gone(web, bot, anya, oleg, pair):
    client = await web()
    await _send(client, bot, anya, pair, "Привет!")

    await client.post("/api/block", json={"target_id": anya.user_id}, headers=login(bot, oleg.user_id))
    response = await _chat(client, bot, anya, pair)
    result = await _send(client, bot, anya, pair, "Ты где?")

    assert response.status == 404
    assert result == {"ok": False, "reason": "unavailable"}


@pytest.mark.parametrize("body", [{}, {"text": ""}, {"text": "   "}, {"text": 5}, {"text": "я" * 1001}, []])
async def test_send_rejects_bad_requests(web, bot, anya, pair, body):
    client = await web()

    response = await client.post(f"/api/chat/{pair}", json=body, headers=login(bot, anya.user_id))

    assert response.status == 400


async def test_unknown_chat_id_is_not_found(web, bot, anya):
    client = await web()

    response = await client.get("/api/chat/abc", headers=login(bot, anya.user_id))

    assert response.status == 404


# --- unread counts ---


async def test_unread_counts_until_the_chat_is_opened(web, bot, anya, oleg, pair):
    client = await web()
    await _send(client, bot, anya, pair, "Привет!")
    await _send(client, bot, anya, pair, "Как дела?")

    [his] = await _matches(client, bot, oleg)
    [hers] = await _matches(client, bot, anya)
    me = await (await client.get("/api/me", headers=login(bot, oleg.user_id))).json()
    assert (his["unread"], hers["unread"], me["unread_chats"]) == (2, 0, 1)

    await _chat(client, bot, oleg, pair)

    [his] = await _matches(client, bot, oleg)
    me = await (await client.get("/api/me", headers=login(bot, oleg.user_id))).json()
    assert (his["unread"], me["unread_chats"]) == (0, 0)


async def test_replying_in_the_bot_counts_as_read(web, bot, anya, oleg, pair):
    client = await web()
    await _send(client, bot, anya, pair, "Привет!")

    await oleg.press(f"write:{pair}")
    await oleg.send_text("Привет, Аня!")

    [his] = await _matches(client, bot, oleg)
    [hers] = await _matches(client, bot, anya)
    assert (his["unread"], hers["unread"]) == (0, 1)


# --- own profile ---


async def _profile(client, bot, user) -> dict:
    response = await client.get("/api/profile", headers=login(bot, user.user_id))
    assert response.status == 200
    return (await response.json())["profile"]


async def _edit(client, bot, user, body):
    return await client.post("/api/profile", json=body, headers=login(bot, user.user_id))


async def _upload(client, bot, user, data=b"\xff\xd8jpeg", content_type="image/jpeg"):
    headers = {**login(bot, user.user_id), "Content-Type": content_type}
    return await client.post("/api/profile/photos", data=data, headers=headers)


async def test_profile_shows_own_details(web, bot, oleg):
    client = await web()

    profile = await _profile(client, bot, oleg)

    assert (profile["name"], profile["age"], profile["bio"]) == ("Олег", 27, "О себе: Олег")
    assert (profile["preference"], profile["age_min"], profile["age_max"]) == ("women", 18, 99)
    assert len(profile["photos"]) == 2
    assert profile["limits"]["max_photos"] == 3


async def test_profile_needs_a_profile(web, bot):
    client = await web()

    response = await client.get("/api/profile", headers=login(bot, 777))

    assert response.status == 409


async def test_edit_profile_saves_and_logs_which_fields(web, bot, anya, sessionmaker):
    client = await web()

    response = await _edit(
        client, bot, anya, {"bio": "  Люблю кофе  ", "age": 30, "age_min": 25, "age_max": 40}
    )

    profile = (await response.json())["profile"]
    assert (profile["bio"], profile["age"], profile["age_min"], profile["age_max"]) == (
        "Люблю кофе", 30, 25, 40,
    )
    async with sessionmaker() as session:
        event = (
            await session.scalars(
                select(Event).where(Event.event_type == "profile_updated").order_by(Event.event_id)
            )
        ).all()[-1]
    assert event.properties == {"fields": ["bio", "age", "age_range"], "source": "app"}


async def test_changed_preference_changes_who_is_shown(web, bot, anya, oleg):
    client = await web()

    await _edit(client, bot, anya, {"preference": "women"})
    response = await client.get("/api/next", headers=login(bot, anya.user_id))

    assert await response.json() == {"card": None}


@pytest.mark.parametrize(
    "body, code",
    [
        ({"bio": ""}, "bad_bio"),
        ({"bio": "я" * 501}, "bad_bio"),
        ({"age": 17}, "bad_age"),
        ({"age_min": 40, "age_max": 30}, "bad_age_range"),
        ({"age_min": 17}, "bad_age_range"),
        ({"preference": "cats"}, "bad_preference"),
        ({"age": "30"}, "bad_request"),
        ({"bio": 5}, "bad_request"),
    ],
)
async def test_edit_profile_rejects_bad_values(web, bot, anya, body, code):
    client = await web()

    response = await _edit(client, bot, anya, body)

    assert response.status == 400
    assert await response.json() == {"error": code}


async def test_upload_adds_a_photo_through_the_bot_chat(web, bot, anya):
    client = await web()

    response = await _upload(client, bot, anya)

    profile = (await response.json())["profile"]
    assert len(profile["photos"]) == 2
    upload = anya.photos[-1]
    assert upload.caption == strings.PHOTO_ADDED_IN_APP
    assert profile["photos"][-1]["url"].startswith("/api/photo/")


async def test_upload_stops_at_three_photos(web, bot, oleg):
    client = await web()
    await _upload(client, bot, oleg)

    response = await _upload(client, bot, oleg)

    assert response.status == 400
    assert await response.json() == {"error": "too_many_photos"}


async def test_upload_must_be_an_image(web, bot, anya):
    client = await web()

    response = await _upload(client, bot, anya, data=b"hello", content_type="text/plain")

    assert response.status == 400


async def test_remove_photo_but_never_the_last(web, bot, oleg, anya):
    client = await web()
    first, second = (await _profile(client, bot, oleg))["photos"]

    response = await client.delete(
        f"/api/profile/photos/{first['id']}", headers=login(bot, oleg.user_id)
    )
    assert [p["id"] for p in (await response.json())["profile"]["photos"]] == [second["id"]]

    response = await client.delete(
        f"/api/profile/photos/{second['id']}", headers=login(bot, oleg.user_id)
    )
    assert await response.json() == {"error": "last_photo"}

    response = await client.delete(
        f"/api/profile/photos/{second['id']}", headers=login(bot, anya.user_id)
    )
    assert response.status == 404


async def test_reorder_photos(web, bot, oleg):
    client = await web()
    first, second = (await _profile(client, bot, oleg))["photos"]
    headers = login(bot, oleg.user_id)

    response = await client.post(
        "/api/profile/photos/order", json={"ids": [second["id"], first["id"]]}, headers=headers
    )
    assert [p["id"] for p in (await response.json())["profile"]["photos"]] == [
        second["id"], first["id"],
    ]

    response = await client.post(
        "/api/profile/photos/order", json={"ids": [second["id"]]}, headers=headers
    )
    assert await response.json() == {"error": "bad_order"}


# --- moderation ---


async def test_queue_is_for_admins_only(web, bot, anya):
    client = await web()

    response = await client.get("/api/admin/queue", headers=login(bot, anya.user_id))

    assert response.status == 403


async def test_new_profiles_wait_for_review(web, bot, anya, oleg, admin):
    client = await web()

    queue = await (await client.get("/api/admin/queue", headers=login(bot, admin.user_id))).json()
    me = await (await client.get("/api/me", headers=login(bot, admin.user_id))).json()

    assert [p["name"] for p in queue["profiles"]] == ["Аня", "Олег"]
    assert queue["profiles"][1]["gender"] == "male"
    assert (me["is_admin"], me["admin_waiting"]) == (True, 2)


async def test_approved_profile_leaves_the_queue(web, bot, anya, oleg, admin, sessionmaker):
    client = await web()
    headers = login(bot, admin.user_id)

    response = await client.post(
        "/api/admin/review", json={"user_id": oleg.user_id, "decision": "approved"}, headers=headers
    )

    assert await response.json() == {"ok": True}
    queue = await (await client.get("/api/admin/queue", headers=headers)).json()
    assert [p["name"] for p in queue["profiles"]] == ["Аня"]
    async with sessionmaker() as session:
        event = await session.scalar(select(Event).where(Event.event_type == "profile_reviewed"))
    assert (event.user_id, event.target_id, event.properties) == (
        admin.user_id, oleg.user_id, {"decision": "approved"},
    )


async def test_rejected_profile_is_hidden_and_told_until_fixed(web, bot, anya, oleg, admin):
    client = await web()

    await client.post(
        "/api/admin/review",
        json={"user_id": oleg.user_id, "decision": "rejected", "reason": "photo"},
        headers=login(bot, admin.user_id),
    )

    assert oleg.last_text == strings.PROFILE_REJECTED.format(
        reason=strings.REJECT_REASON_LABELS["photo"]
    )
    hidden = await client.get("/api/next", headers=login(bot, anya.user_id))
    assert await hidden.json() == {"card": None}

    # Олег adds a photo: the profile is shown again and back in the queue.
    await _upload(client, bot, oleg)
    shown = await (await client.get("/api/next", headers=login(bot, anya.user_id))).json()
    assert shown["card"]["user_id"] == oleg.user_id
    queue = await (await client.get("/api/admin/queue", headers=login(bot, admin.user_id))).json()
    assert oleg.user_id in [p["user_id"] for p in queue["profiles"]]


async def test_editing_bio_sends_profile_back_for_review(web, bot, anya, admin):
    client = await web()
    headers = login(bot, admin.user_id)
    await client.post(
        "/api/admin/review", json={"user_id": anya.user_id, "decision": "approved"}, headers=headers
    )

    await _edit(client, bot, anya, {"bio": "Новый текст"})

    queue = await (await client.get("/api/admin/queue", headers=headers)).json()
    assert [p["user_id"] for p in queue["profiles"]] == [anya.user_id]


@pytest.mark.parametrize(
    "body",
    [
        {"user_id": 1, "decision": "maybe"},
        {"user_id": 1, "decision": "rejected"},
        {"user_id": 1, "decision": "rejected", "reason": "ugly"},
        {"user_id": "1", "decision": "approved"},
    ],
)
async def test_review_rejects_bad_requests(web, bot, admin, body):
    client = await web()

    response = await client.post("/api/admin/review", json=body, headers=login(bot, admin.user_id))

    assert response.status == 400


async def _report(client, bot, reporter, target, reason="rude"):
    await client.post(
        "/api/report", json={"target_id": target.user_id, "reason": reason},
        headers=login(bot, reporter.user_id),
    )


async def test_reports_show_until_dismissed(web, bot, anya, oleg, admin):
    client = await web()
    headers = login(bot, admin.user_id)
    await _report(client, bot, anya, oleg)

    [report] = (await (await client.get("/api/admin/queue", headers=headers)).json())["reports"]
    assert (report["reason"], report["reporter"], report["reported"]["name"]) == (
        "rude", "Аня", "Олег",
    )

    response = await client.post(
        "/api/admin/report", json={"report_id": report["report_id"], "action": "dismissed"},
        headers=headers,
    )
    assert await response.json() == {"ok": True}
    queue = await (await client.get("/api/admin/queue", headers=headers)).json()
    assert queue["reports"] == []


async def test_ban_from_a_report_bans_and_clears_their_reports(
    web, bot, anya, oleg, admin, new_chat
):
    lena = new_chat("Лена")
    await lena.register(gender="female", pref="men")
    client = await web()
    headers = login(bot, admin.user_id)
    await _report(client, bot, anya, oleg)
    await _report(client, bot, lena, oleg, "fake")
    first = (await (await client.get("/api/admin/queue", headers=headers)).json())["reports"][0]

    await client.post(
        "/api/admin/report", json={"report_id": first["report_id"], "action": "banned"},
        headers=headers,
    )

    assert oleg.last_text == strings.BANNED
    queue = await (await client.get("/api/admin/queue", headers=headers)).json()
    assert queue["reports"] == []
    assert oleg.user_id not in [p["user_id"] for p in queue["profiles"]]
    response = await client.get("/api/me", headers=login(bot, oleg.user_id))
    assert response.status == 403


async def test_resolving_twice_is_not_found(web, bot, anya, oleg, admin):
    client = await web()
    headers = login(bot, admin.user_id)
    await _report(client, bot, anya, oleg)
    [report] = (await (await client.get("/api/admin/queue", headers=headers)).json())["reports"]
    body = {"report_id": report["report_id"], "action": "dismissed"}

    await client.post("/api/admin/report", json=body, headers=headers)
    response = await client.post("/api/admin/report", json=body, headers=headers)

    assert response.status == 404


# --- pilot dashboard ---


async def test_stats_are_for_admins_only(web, bot, anya):
    client = await web()

    response = await client.get("/api/admin/stats", headers=login(bot, anya.user_id))

    assert response.status == 403


async def test_stats_run_every_query_with_headlines(web, bot, anya, oleg, admin):
    await like_each_other(oleg, anya)
    await anya.press(write_button(anya))
    await anya.send_text("Привет!")
    await oleg.press(write_button(oleg))
    await oleg.send_text("Привет, Аня!")
    client = await web()

    response = await client.get("/api/admin/stats", headers=login(bot, admin.user_id))

    stats = await response.json()
    assert [q["name"] for q in stats["queries"]] == [f.stem for f in query_files()]
    assert stats["headlines"] == {
        "profiles": 2,
        # Both signed up today, so nobody can have come back on a later day yet.
        "came_back_pct": 0.0,
        "matches": 1,
        "first_message_pct": 100.0,
        "reply_pct": 100.0,
    }
    conversations = next(q for q in stats["queries"] if q["name"] == "07_conversations")
    assert conversations["columns"][0] == "conversations"
    assert conversations["rows"][0][0] == 1


async def test_stats_with_no_data(web, bot, admin):
    client = await web()

    stats = await (await client.get("/api/admin/stats", headers=login(bot, admin.user_id))).json()

    assert stats["headlines"] == {
        "profiles": 0,
        "came_back_pct": None,
        "matches": 0,
        "first_message_pct": None,
        "reply_pct": None,
    }


# --- Premium fake-door test ---


async def test_premium_tap_is_logged(web, bot, anya, sessionmaker):
    client = await web()

    response = await client.post(
        "/api/premium_interest", json={"feature": "extend_match"}, headers=login(bot, anya.user_id)
    )

    assert await response.json() == {"ok": True}
    async with sessionmaker() as session:
        event = await session.scalar(select(Event).where(Event.event_type == "premium_interest"))
    assert (event.user_id, event.properties) == (
        anya.user_id, {"feature": "extend_match", "source": "app"},
    )


@pytest.mark.parametrize("body", [{}, {"feature": "free_money"}, []])
async def test_premium_tap_rejects_unknown_features(web, bot, anya, body):
    client = await web()

    response = await client.post("/api/premium_interest", json=body, headers=login(bot, anya.user_id))

    assert response.status == 400


async def test_liked_me_counts_unanswered_likes(web, bot, anya, oleg, new_chat):
    ivan = new_chat("Иван")
    await ivan.register(gender="male", pref="women")
    await oleg.send_text("/browse")
    await oleg.press(f"swipe:like:{anya.user_id}")
    await ivan.send_text("/browse")
    await ivan.press(f"swipe:like:{anya.user_id}")
    client = await web()

    before = await (await client.get("/api/matches", headers=login(bot, anya.user_id))).json()
    await client.post(
        "/api/swipe", json={"target_id": ivan.user_id, "action": "pass"},
        headers=login(bot, anya.user_id),
    )
    after = await (await client.get("/api/matches", headers=login(bot, anya.user_id))).json()

    assert (before["liked_me"], after["liked_me"]) == (2, 1)
