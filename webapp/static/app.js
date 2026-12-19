// The Mini App page. Two tabs: profile cards one at a time with Like and Pass,
// and the list of matches. Tapping a match opens its chat screen.
// All visible text comes from /api/strings (bot/strings.py).
"use strict";

const tg = window.Telegram.WebApp;
tg.ready();   // tells Telegram the page has loaded, so it hides its own loader
tg.expand();  // open at full height

let text = {};
let botUsername = "";  // from /api/me, for the invite link
let busy = false;  // true while a request is running, so a double tap does nothing
let unreadChats = 0;  // chats with messages the user has not seen, for the Пары badge
let tab = "browse";  // "browse", "matches", or "chat" while a conversation is open

const screen = document.getElementById("screen");
const tabs = document.getElementById("tabs");

// --- talking to the server ---

// Every API call carries Telegram's signed login, so the server knows who is asking.
async function api(path, body) {
  const options = { headers: { Authorization: "tma " + tg.initData } };
  if (body !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const data = response.ok ? await response.json() : null;
  return { status: response.status, data };
}

// --- building the page ---

// Creates an element. Text always goes in as textContent, never as HTML:
// names and bios are typed by users.
function el(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content !== undefined) node.textContent = content;
  return node;
}

function showMessage(message) {
  hideTabs();
  screen.replaceChildren(el("p", "message", message));
}

function showSpinner() {
  screen.replaceChildren(el("div", "spinner"));
}

// A full screen with an icon, a title, a short text and buttons.
// Used when there is nothing to show, so it never looks like a blank page.
function showEmptyState({ icon, title, message, buttons }) {
  const box = el("div", "empty");
  box.append(el("div", "empty-icon", icon), el("h1", null, title), el("p", null, message));
  for (const button of buttons) {
    const node = el("button", "empty-button " + (button.style || ""), button.label);
    node.addEventListener("click", button.onClick);
    box.append(node);
  }
  screen.replaceChildren(box);
}

function showNoMore() {
  showEmptyState({
    icon: "🐋",
    title: text.no_more_title,
    message: text.no_more,
    buttons: [
      { label: text.invite, style: "primary", onClick: invite },
      { label: text.check_again, onClick: checkAgain },
    ],
  });
}

function showNoProfile() {
  hideTabs();
  showEmptyState({
    icon: "📝",
    title: text.no_profile_title,
    message: text.no_profile,
    buttons: [{ label: text.create_profile, style: "primary", onClick: () => tg.close() }],
  });
}

function showError(status) {
  if (status === 401) return showMessage(text.open_in_telegram);
  if (status === 403) return showMessage(text.banned);
  if (status === 409) return showNoProfile();
  showMessage(text.error || "⚠️");
}

function haptic(kind) {
  try { tg.HapticFeedback.impactOccurred(kind); } catch (e) { /* not in Telegram */ }
}

// A small dialog at the bottom of the screen. Resolves with the chosen button's
// value, or null for Cancel or a tap outside.
function dialog({ title, message, buttons }) {
  return new Promise((resolve) => {
    const backdrop = el("div", "backdrop");
    const sheet = el("div", "sheet");
    if (title) sheet.append(el("h3", null, title));
    if (message) sheet.append(el("p", null, message));
    const close = (value) => { backdrop.remove(); resolve(value); };
    for (const button of buttons) {
      const node = el("button", "sheet-button " + (button.style || ""), button.label);
      node.addEventListener("click", () => close(button.value));
      sheet.append(node);
    }
    backdrop.addEventListener("click", (event) => { if (event.target === backdrop) close(null); });
    backdrop.append(sheet);
    document.body.append(backdrop);
  });
}

// The photo area: tap the right half for the next photo, the left half to go back.
function photoArea(urls) {
  if (!urls.length) return el("div", "photo photo-placeholder", text.no_photo);

  const area = el("div", "photo");
  const img = el("img");
  img.alt = "";
  const dots = el("div", "dots");
  let index = 0;

  function show(i) {
    index = i;
    img.src = urls[i];
    dots.querySelectorAll("span").forEach((dot, n) => dot.classList.toggle("active", n === i));
  }

  urls.forEach(() => dots.append(el("span")));
  area.append(img);
  if (urls.length > 1) {
    area.append(dots);
    area.addEventListener("click", (event) => {
      const right = event.offsetX > area.clientWidth / 2;
      show((index + (right ? 1 : urls.length - 1)) % urls.length);
    });
  }
  // Load the other photos in the background, so tapping through is instant.
  urls.slice(1).forEach((url) => { new Image().src = url; });
  show(0);
  return area;
}

function showCard(card) {
  const info = el("div", "info");
  info.append(el("h2", null, `${card.name}, ${card.age}`));
  info.append(el("div", "city", card.city));
  if (card.bio) info.append(el("p", "bio", card.bio));

  const safety = el("div", "safety");
  const report = el("button", "link", text.report);
  const block = el("button", "link", text.block);
  report.addEventListener("click", () => reportPerson(card));
  block.addEventListener("click", () => blockPerson(card));
  safety.append(report, block);
  info.append(safety);

  const cardNode = el("div", "card");
  cardNode.append(photoArea(card.photos), info);

  const actions = el("div", "actions");
  const pass = el("button", "action pass", text.pass);
  const like = el("button", "action like", text.like);
  pass.addEventListener("click", () => swipe(card, "pass"));
  like.addEventListener("click", () => swipe(card, "like"));
  actions.append(pass, like);

  screen.replaceChildren(cardNode, actions);
  window.scrollTo(0, 0);
}

// --- what the buttons do ---

async function loadNext() {
  const { status, data } = await api("/api/next");
  if (tab !== "browse") return;  // the user switched tabs while this was loading
  if (status !== 200) return showError(status);
  if (data.card === null) return showNoMore();
  showCard(data.card);
}

// Opens Telegram's share sheet with a link to the bot.
function invite() {
  haptic("light");
  const botLink = "https://t.me/" + botUsername;
  const share = "https://t.me/share/url?url=" + encodeURIComponent(botLink) +
    "&text=" + encodeURIComponent(text.invite_text);
  try {
    tg.openTelegramLink(share);
  } catch (e) {
    window.open(share, "_blank");  // an ordinary browser, when testing locally
  }
}

async function checkAgain() {
  if (busy) return;
  busy = true;
  try {
    haptic("light");
    showSpinner();
    await loadNext();
  } finally {
    busy = false;
  }
}

async function swipe(card, action) {
  if (busy) return;
  busy = true;
  try {
    haptic(action === "like" ? "medium" : "light");
    const { status, data } = await api("/api/swipe", { target_id: card.user_id, action });
    if (status !== 200) return showError(status);
    if (data.match) {
      const choice = await dialog({
        title: text.match_title,
        message: text.match.replace("{name}", data.match.name),
        buttons: [
          { label: text.match_to_chat, value: "chat", style: "primary" },
          { label: text.match_keep_browsing, value: "browse" },
        ],
      });
      if (choice === "chat") return showChat(data.match.match_id);
    }
    await loadNext();
  } finally {
    busy = false;
  }
}

// Report and Block work on a card or a match: both have user_id and name.
// Afterwards the current tab reloads, so that person disappears from it.
async function reportPerson(person) {
  if (busy) return;
  const reasons = Object.entries(text.report_reasons).map(([value, label]) => ({ label, value }));
  const reason = await dialog({
    title: text.report_title,
    buttons: [...reasons, { label: text.cancel, value: null, style: "cancel" }],
  });
  if (!reason) return;
  busy = true;
  try {
    const { status } = await api("/api/report", { target_id: person.user_id, reason });
    if (status !== 200) return showError(status);
    await dialog({ message: text.report_sent, buttons: [{ label: text.ok, value: true, style: "primary" }] });
    await reloadTab();
  } finally {
    busy = false;
  }
}

async function blockPerson(person) {
  if (busy) return;
  const sure = await dialog({
    message: text.block_confirm.replace("{name}", person.name),
    buttons: [
      { label: text.block, value: true, style: "danger" },
      { label: text.cancel, value: null, style: "cancel" },
    ],
  });
  if (!sure) return;
  busy = true;
  try {
    const { status } = await api("/api/block", { target_id: person.user_id });
    if (status !== 200) return showError(status);
    await reloadTab();
  } finally {
    busy = false;
  }
}

// --- tabs ---

function renderTabs() {
  const buttons = [["browse", text.tab_browse], ["matches", text.tab_matches]].map(([name, label]) => {
    const button = el("button", "tab" + (name === tab ? " active" : ""), label);
    if (name === "matches" && unreadChats > 0) button.append(el("span", "badge", String(unreadChats)));
    button.addEventListener("click", () => switchTab(name));
    return button;
  });
  tabs.replaceChildren(...buttons);
  tabs.hidden = false;
}

function hideTabs() {
  tabs.hidden = true;
}

function setUnread(count) {
  if (count === unreadChats) return;
  unreadChats = count;
  if (!tabs.hidden) renderTabs();
}

// Keeps the Пары badge current while the app is open on another screen.
const UNREAD_POLL_MS = 15000;

async function refreshUnread() {
  if (document.hidden || tab === "chat") return;
  const { status, data } = await api("/api/me");
  if (status === 200) setUnread(data.unread_chats);
}

async function switchTab(name) {
  if (busy || name === tab) return;
  haptic("light");
  tab = name;
  renderTabs();
  showSpinner();
  await reloadTab();
}

function reloadTab() {
  if (tab === "chat") return leaveChat();
  return tab === "browse" ? loadNext() : loadMatches();
}

// --- matches ---

function hoursLeft(expiresAt) {
  return Math.max(1, Math.ceil((Date.parse(expiresAt) - Date.now()) / 3600000));
}

function matchStatus(match) {
  if (match.status === "active") return text.match_active;
  const template = match.status === "your_turn" ? text.match_your_turn : text.match_waiting;
  return template.replace("{hours}", hoursLeft(match.expires_at));
}

function matchRow(match) {
  const row = el("div", "match");
  const avatar = el("div", "avatar");
  if (match.photo) {
    const img = el("img");
    img.alt = "";
    img.src = match.photo;
    avatar.append(img);
  }
  const about = el("div", "match-info");
  const title = el("h3", null, `${match.name}, ${match.age}`);
  if (match.unread > 0) {
    row.classList.add("has-unread");
    title.append(el("span", "badge", String(match.unread)));
  }
  about.append(title);
  about.append(el("p", "match-status " + match.status, matchStatus(match)));
  row.append(avatar, about);

  if (match.status !== "waiting") {
    const label = match.status === "active" ? text.open_chat : text.write;
    const write = el("button", "match-write", label);
    about.append(write);
  }
  // The whole row opens the chat, the ⋯ button only its menu.
  row.addEventListener("click", () => showChat(match.match_id));
  const more = el("button", "match-more", "⋯");
  more.setAttribute("aria-label", text.more);
  more.addEventListener("click", (event) => {
    event.stopPropagation();
    matchMenu(match);
  });
  row.append(more);
  return row;
}

async function loadMatches() {
  const { status, data } = await api("/api/matches");
  if (tab !== "matches") return;  // the user switched tabs while this was loading
  if (status !== 200) return showError(status);
  setUnread(data.matches.filter((match) => match.unread > 0).length);
  if (data.matches.length === 0) {
    return showEmptyState({
      icon: "💞",
      title: text.no_matches_title,
      message: text.no_matches,
      buttons: [{ label: text.to_browse, style: "primary", onClick: () => switchTab("browse") }],
    });
  }
  const list = el("div", "matches");
  data.matches.forEach((match) => list.append(matchRow(match)));
  screen.replaceChildren(list);
  window.scrollTo(0, 0);
}

async function matchMenu(match) {
  if (busy) return;
  const choice = await dialog({
    title: match.name,
    buttons: [
      { label: text.report, value: "report" },
      { label: text.block, value: "block", style: "danger" },
      { label: text.cancel, value: null, style: "cancel" },
    ],
  });
  if (choice === "report") await reportPerson(match);
  if (choice === "block") await blockPerson(match);
}

// --- chat ---

const POLL_MS = 3000;  // how often an open chat asks for new messages
let chatState = null;  // { matchId, match, lastId, timer } while a chat is open

function chatTime(iso) {
  return new Date(iso).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
}

function bubble(message) {
  const node = el("div", "bubble" + (message.mine ? " mine" : ""));
  node.append(el("div", "bubble-text", message.text), el("div", "bubble-time", chatTime(message.sent_at)));
  return node;
}

function canWrite(match) {
  return match.status === "active" || match.status === "your_turn";
}

// The line shown when there are no messages yet.
function chatHint(match) {
  if (match.status === "your_turn") return text.chat_start.replace("{hours}", hoursLeft(match.expires_at));
  if (match.status === "waiting") return matchStatus(match);
  return text.chat_no_messages;
}

function scrollToBottom() {
  window.scrollTo(0, document.body.scrollHeight);
}

function setBackButton(visible) {
  try {
    if (visible) {
      tg.BackButton.onClick(leaveChat);
      tg.BackButton.show();
    } else {
      tg.BackButton.offClick(leaveChat);
      tg.BackButton.hide();
    }
  } catch (e) { /* not in Telegram: the page has its own back button */ }
}

function renderChat(messages) {
  const { match } = chatState;
  const header = el("div", "chat-header");
  const back = el("button", "chat-back", "‹");
  back.setAttribute("aria-label", text.back);
  back.addEventListener("click", leaveChat);
  const avatar = el("div", "avatar small");
  if (match.photo) {
    const img = el("img");
    img.alt = "";
    img.src = match.photo;
    avatar.append(img);
  }
  const more = el("button", "match-more", "⋯");
  more.setAttribute("aria-label", text.more);
  more.addEventListener("click", () => matchMenu(match));
  header.append(back, avatar, el("h3", null, `${match.name}, ${match.age}`), more);

  const list = el("div", "messages");
  if (messages.length === 0) list.append(el("p", "chat-hint", chatHint(match)));
  messages.forEach((message) => list.append(bubble(message)));

  const nodes = [header, list];
  if (canWrite(match)) {
    const composer = el("form", "composer");
    const input = el("textarea");
    input.rows = 1;
    input.maxLength = 1000;
    input.placeholder = text.message_placeholder;
    // Grow with the text, up to a few lines.
    input.addEventListener("input", () => {
      input.style.height = "auto";
      input.style.height = Math.min(input.scrollHeight, 120) + "px";
    });
    const send = el("button", "send", "➤");
    send.type = "submit";
    send.setAttribute("aria-label", text.send);
    composer.append(input, send);
    composer.addEventListener("submit", (event) => {
      event.preventDefault();
      sendMessage(input, send);
    });
    nodes.push(composer);
  } else if (messages.length > 0) {
    list.append(el("p", "chat-hint", chatHint(match)));
  }
  screen.classList.add("chat-mode");
  screen.replaceChildren(...nodes);
  scrollToBottom();
}

async function showChat(matchId) {
  stopPolling();
  tab = "chat";
  hideTabs();
  showSpinner();
  const { status, data } = await api(`/api/chat/${matchId}`);
  if (tab !== "chat") return;
  if (status === 404) {
    await dialog({
      message: text.cannot_write.unavailable,
      buttons: [{ label: text.ok, value: true, style: "primary" }],
    });
    return leaveChat();
  }
  if (status !== 200) return showError(status);
  chatState = { matchId, match: data.match, lastId: 0, timer: null };
  updateLastId(data.messages);
  renderChat(data.messages);
  setBackButton(true);
  chatState.timer = setInterval(pollChat, POLL_MS);
}

function updateLastId(messages) {
  for (const message of messages) chatState.lastId = Math.max(chatState.lastId, message.id);
}

// Adds messages to the open chat, skipping any already shown.
function appendMessages(messages) {
  const fresh = messages.filter((message) => message.id > chatState.lastId);
  if (fresh.length === 0) return;
  const list = screen.querySelector(".messages");
  list.querySelectorAll(".chat-hint").forEach((hint) => hint.remove());
  fresh.forEach((message) => list.append(bubble(message)));
  updateLastId(fresh);
  scrollToBottom();
}

async function pollChat() {
  if (!chatState || document.hidden) return;
  const { matchId, lastId } = chatState;
  const { status, data } = await api(`/api/chat/${matchId}?after=${lastId}`);
  if (!chatState || chatState.matchId !== matchId) return;  // left the chat meanwhile
  if (status === 404) return showChat(matchId);  // blocked or ended: shows the notice
  if (status !== 200) return;
  if (data.match.status !== chatState.match.status) {
    // For example she wrote first, so now he can reply: show the input box.
    return showChat(matchId);
  }
  appendMessages(data.messages);
}

async function sendMessage(input, send) {
  const body = input.value.trim();
  if (!body || send.disabled) return;
  if (body.length > 1000) {
    return dialog({ message: text.too_long, buttons: [{ label: text.ok, value: true, style: "primary" }] });
  }
  send.disabled = true;
  try {
    const { status, data } = await api(`/api/chat/${chatState.matchId}`, { text: body });
    if (status !== 200) return showError(status);
    if (!data.ok) {
      await dialog({
        message: text.cannot_write[data.reason] || text.error,
        buttons: [{ label: text.ok, value: true, style: "primary" }],
      });
      return showChat(chatState.matchId);
    }
    haptic("light");
    input.value = "";
    input.style.height = "auto";
    if (chatState.match.status !== "active") return showChat(chatState.matchId);
    appendMessages([data.message]);
  } finally {
    send.disabled = false;
  }
}

function stopPolling() {
  if (chatState && chatState.timer) clearInterval(chatState.timer);
  chatState = null;
}

async function leaveChat() {
  stopPolling();
  setBackButton(false);
  screen.classList.remove("chat-mode");
  tab = "matches";
  renderTabs();
  showSpinner();
  await loadMatches();
}

async function main() {
  text = await (await fetch("/api/strings")).json();
  const me = await api("/api/me");
  if (me.status !== 200) return showError(me.status);
  botUsername = me.data.bot_username;
  if (!me.data.has_profile) return showNoProfile();
  unreadChats = me.data.unread_chats;
  setInterval(refreshUnread, UNREAD_POLL_MS);
  // A new-message ping in the bot opens the app with ?chat=<match id>.
  const chatId = new URLSearchParams(location.search).get("chat");
  if (chatId && /^\d+$/.test(chatId)) return showChat(Number(chatId));
  renderTabs();
  await loadNext();
}

main().catch(() => showError(0));
