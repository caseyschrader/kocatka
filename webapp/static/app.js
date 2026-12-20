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
let unreadChats = 0;
let isAdmin = false;
let adminWaiting = 0;  // profiles and reports in the moderation queue  // chats with messages the user has not seen, for the Пары badge
let tab = "browse";  // "browse", "matches", or "chat" while a conversation is open

const screen = document.getElementById("screen");
const tabs = document.getElementById("tabs");

// --- talking to the server ---

// Every API call carries Telegram's signed login, so the server knows who is asking.
async function api(path, body, method) {
  const options = { headers: { Authorization: "tma " + tg.initData } };
  if (body instanceof Blob) {
    options.method = method || "POST";
    options.headers["Content-Type"] = body.type;
    options.body = body;
  } else if (body !== undefined) {
    options.method = method || "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  } else if (method) {
    options.method = method;
  }
  const response = await fetch(path, options);
  // Error answers carry {"error": code}, which the profile screen explains.
  const data = await response.json().catch(() => null);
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
  const names = [["browse", text.tab_browse], ["matches", text.tab_matches], ["profile", text.tab_profile]];
  if (isAdmin) names.push(["admin", text.tab_admin]);
  const buttons = names.map(([name, label]) => {
    const button = el("button", "tab" + (name === tab ? " active" : ""), label);
    if (name === "matches" && unreadChats > 0) button.append(el("span", "badge", String(unreadChats)));
    if (name === "admin" && adminWaiting > 0) button.append(el("span", "badge", String(adminWaiting)));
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
  if (status !== 200) return;
  if (data.admin_waiting !== adminWaiting) {
    adminWaiting = data.admin_waiting;
    if (!tabs.hidden) renderTabs();
  }
  setUnread(data.unread_chats);
}

async function switchTab(name) {
  if (busy || profileBusy || adminBusy || name === tab) return;
  haptic("light");
  tab = name;
  screen.classList.remove("top");
  renderTabs();
  showSpinner();
  await reloadTab();
}

function reloadTab() {
  if (tab === "chat") return leaveChat();
  if (tab === "profile") return loadProfile();
  if (tab === "admin") return loadAdmin();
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
    const buttons = el("div", "match-buttons");
    buttons.append(el("button", "match-write", label));
    if (match.status === "your_turn") {
      const extend = el("button", "premium-chip", text.premium_extend);
      extend.addEventListener("click", (event) => {
        event.stopPropagation();
        premiumTap("extend_match");
      });
      buttons.append(extend);
    }
    about.append(buttons);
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
      buttons: [
        { label: text.to_browse, style: "primary", onClick: () => switchTab("browse") },
        ...(data.liked_me > 0
          ? [{ label: text.premium_who_liked.replace("{count}", data.liked_me), onClick: () => premiumTap("who_liked_me") }]
          : []),
      ],
    });
  }
  const list = el("div", "matches");
  if (data.liked_me > 0) {
    const banner = el("button", "premium-banner", text.premium_who_liked.replace("{count}", data.liked_me));
    banner.addEventListener("click", () => premiumTap("who_liked_me"));
    list.append(banner);
  }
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

// --- own profile ---

let profileBusy = false;  // true while a save or photo request runs

function showProfileError(data) {
  const code = data && data.error;
  const message = (code && text.profile_errors[code]) || text.error;
  return dialog({ message, buttons: [{ label: text.ok, value: true, style: "primary" }] });
}

async function loadProfile() {
  const { status, data } = await api("/api/profile");
  if (tab !== "profile") return;
  if (status !== 200) return showError(status);
  renderProfile(data.profile);
}

function section(title, ...children) {
  const node = el("section", "edit-section");
  node.append(el("h4", null, title), ...children);
  return node;
}

function numberInput(value, limits) {
  const input = el("input", "edit-number");
  input.type = "number";
  input.inputMode = "numeric";
  input.min = limits.min_age;
  input.max = limits.max_age;
  input.value = value;
  return input;
}

function photoTiles(profile) {
  const row = el("div", "photo-tiles");
  profile.photos.forEach((photo, index) => {
    const tile = el("button", "photo-tile");
    const img = el("img");
    img.alt = "";
    img.src = photo.url;
    tile.append(img);
    if (index === 0) tile.append(el("span", "photo-main", text.photo_main));
    tile.addEventListener("click", () => photoMenu(profile, photo, index));
    row.append(tile);
  });
  if (profile.photos.length < profile.limits.max_photos) {
    const add = el("label", "photo-tile photo-add");
    const input = el("input");
    input.type = "file";
    input.accept = "image/*";
    input.hidden = true;
    input.addEventListener("change", () => {
      if (input.files.length) uploadPhoto(input.files[0]);
    });
    add.append(el("span", "photo-add-plus", "+"), el("span", null, text.photo_add), input);
    row.append(add);
  }
  return row;
}

function renderProfile(profile) {
  const { limits } = profile;

  // How others see the card: main photo, name, age, city, bio.
  const preview = el("div", "card");
  const info = el("div", "info");
  info.append(el("h2", null, `${profile.name}, ${profile.age}`), el("div", "city", profile.city));
  if (profile.bio) info.append(el("p", "bio", profile.bio));
  preview.append(photoArea(profile.photos.map((photo) => photo.url)), info);

  const bio = el("textarea", "edit-bio");
  bio.maxLength = limits.bio_max;
  bio.rows = 4;
  bio.value = profile.bio;
  const counter = el("div", "edit-counter", `${bio.value.length}/${limits.bio_max}`);
  bio.addEventListener("input", () => { counter.textContent = `${bio.value.length}/${limits.bio_max}`; });

  const age = numberInput(profile.age, limits);

  let preference = profile.preference;
  const prefButtons = el("div", "segmented");
  for (const [value, label] of Object.entries(text.preferences)) {
    const button = el("button", "segment" + (value === preference ? " active" : ""), label);
    button.type = "button";
    button.addEventListener("click", () => {
      preference = value;
      prefButtons.querySelectorAll(".segment").forEach((node) => node.classList.toggle("active", node === button));
    });
    prefButtons.append(button);
  }

  const ageMin = numberInput(profile.age_min, limits);
  const ageMax = numberInput(profile.age_max, limits);
  const range = el("div", "edit-range");
  range.append(el("span", null, text.age_from), ageMin, el("span", null, text.age_to), ageMax);

  const save = el("button", "empty-button primary edit-save", text.save);
  save.addEventListener("click", async () => {
    if (profileBusy) return;
    profileBusy = true;
    save.disabled = true;
    try {
      const body = {
        bio: bio.value,
        age: Number(age.value),
        preference,
        age_min: Number(ageMin.value),
        age_max: Number(ageMax.value),
      };
      if (![body.age, body.age_min, body.age_max].every(Number.isInteger)) {
        return showProfileError({ error: "bad_age_range" });
      }
      const { status, data } = await api("/api/profile", body);
      if (status === 400) return showProfileError(data);
      if (status !== 200) return showError(status);
      haptic("light");
      renderProfile(data.profile);
      const saved = screen.querySelector(".edit-save");
      saved.textContent = text.saved;
      setTimeout(() => { saved.textContent = text.save; }, 2000);
    } finally {
      profileBusy = false;
      save.disabled = false;
    }
  });

  const form = el("div", "edit");
  form.append(
    section(text.photos_title, photoTiles(profile)),
    section(text.bio_title, bio, counter),
    section(text.age_title, age),
    section(text.preference_title, prefButtons),
    section(text.age_range_title, range),
    save,
    el("p", "edit-note", text.profile_note),
  );
  screen.classList.add("top");
  screen.replaceChildren(preview, form);
}

async function photoMenu(profile, photo, index) {
  if (profileBusy) return;
  const buttons = [];
  if (index > 0) buttons.push({ label: text.photo_make_main, value: "main" });
  if (profile.photos.length > 1) buttons.push({ label: text.photo_remove, value: "remove", style: "danger" });
  if (buttons.length === 0) return;
  buttons.push({ label: text.cancel, value: null, style: "cancel" });
  const choice = await dialog({ buttons });
  if (!choice) return;
  profileBusy = true;
  try {
    let result;
    if (choice === "main") {
      const ids = profile.photos.map((p) => p.id).filter((id) => id !== photo.id);
      result = await api("/api/profile/photos/order", { ids: [photo.id, ...ids] });
    } else {
      result = await api(`/api/profile/photos/${photo.id}`, undefined, "DELETE");
    }
    if (result.status === 400) return showProfileError(result.data);
    if (result.status !== 200) return showError(result.status);
    renderProfile(result.data.profile);
  } finally {
    profileBusy = false;
  }
}

// Phone photos can be 5 MB or more. Shrink to at most 1600 px as JPEG first.
async function shrink(file) {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
  } catch (e) {
    return file;  // the browser cannot read it: let Telegram decide
  }
}

async function uploadPhoto(file) {
  if (profileBusy) return;
  profileBusy = true;
  try {
    const tiles = screen.querySelector(".photo-add");
    if (tiles) tiles.replaceChildren(el("span", "photo-uploading", text.photo_uploading));
    const blob = await shrink(file);
    const { status, data } = await api("/api/profile/photos", blob);
    if (status === 400) {
      await showProfileError(data);
      return loadProfile();
    }
    if (status !== 200) return showError(status);
    haptic("light");
    renderProfile(data.profile);
  } finally {
    profileBusy = false;
  }
}

// --- moderation (admins only) ---

let adminBusy = false;  // true while a decision is being sent
let adminView = "queue";  // "queue" or "stats"

function adminSwitch() {
  const row = el("div", "segmented admin-switch");
  for (const [view, label] of [["queue", text.admin_view_queue], ["stats", text.admin_view_stats]]) {
    const button = el("button", "segment" + (view === adminView ? " active" : ""), label);
    button.addEventListener("click", () => {
      if (view === adminView || adminBusy) return;
      adminView = view;
      showSpinner();
      loadAdmin();
    });
    row.append(button);
  }
  return row;
}

// Percentages come as numbers like 66.7; null means there is nothing to count yet.
function statValue(key, value) {
  if (value === null || value === undefined) return "–";
  return key.endsWith("_pct") ? `${value}%` : String(value);
}

function statsTable(query) {
  const box = el("section", "stats-query");
  box.append(el("h4", null, query.title));
  if (query.rows.length === 0) {
    box.append(el("p", "stats-empty", text.stats_no_data));
    return box;
  }
  const scroll = el("div", "stats-scroll");
  const table = el("table", "stats-table");
  const head = el("tr");
  query.columns.forEach((column) => head.append(el("th", null, column)));
  table.append(head);
  for (const row of query.rows) {
    const tr = el("tr");
    row.forEach((cell) => tr.append(el("td", null, cell === null ? "" : String(cell))));
    table.append(tr);
  }
  scroll.append(table);
  box.append(scroll);
  return box;
}

async function loadStats() {
  const { status, data } = await api("/api/admin/stats");
  if (tab !== "admin" || adminView !== "stats") return;
  if (status !== 200) return showError(status);
  const tiles = el("div", "stat-tiles");
  for (const [key, label] of Object.entries(text.stats_headlines)) {
    const tile = el("div", "stat-tile");
    tile.append(el("div", "stat-label", label), el("div", "stat-value", statValue(key, data.headlines[key])));
    tiles.append(tile);
  }
  screen.classList.add("top");
  screen.replaceChildren(adminSwitch(), tiles, ...data.queries.map(statsTable), el("p", "edit-note", text.stats_note));
}

function reviewCard(profile, buttons) {
  const node = el("div", "review");
  const photos = el("div", "review-photos");
  for (const url of profile.photos) {
    const img = el("img");
    img.alt = "";
    img.src = url;
    photos.append(img);
  }
  if (!profile.photos.length) photos.append(el("div", "review-nophoto", text.no_photo));
  const facts = [
    text.gender_labels[profile.gender],
    text.preference_labels[profile.preference],
    `${profile.age_min}–${profile.age_max}`,
  ].join(" · ");
  const actions = el("div", "review-actions");
  for (const button of buttons) {
    const node = el("button", "review-button " + (button.style || ""), button.label);
    node.addEventListener("click", button.onClick);
    actions.append(node);
  }
  node.append(
    photos,
    el("h3", null, `${profile.name}, ${profile.age}`),
    el("div", "review-facts", facts),
    el("p", "bio", profile.bio),
    actions,
  );
  return node;
}

async function adminAction(path, body) {
  if (adminBusy) return;
  adminBusy = true;
  try {
    haptic("light");
    const { status } = await api(path, body);
    if (status !== 200 && status !== 404) return showError(status);
    await loadAdmin();
  } finally {
    adminBusy = false;
  }
}

async function rejectProfile(profile) {
  const reasons = Object.entries(text.reject_reasons).map(([value, label]) => ({ label, value }));
  const reason = await dialog({
    title: text.reject_title,
    buttons: [...reasons, { label: text.cancel, value: null, style: "cancel" }],
  });
  if (reason) await adminAction("/api/admin/review", { user_id: profile.user_id, decision: "rejected", reason });
}

async function banFromReport(report) {
  const sure = await dialog({
    message: text.ban_confirm.replace("{name}", report.reported.name),
    buttons: [
      { label: text.ban, value: true, style: "danger" },
      { label: text.cancel, value: null, style: "cancel" },
    ],
  });
  if (sure) await adminAction("/api/admin/report", { report_id: report.report_id, action: "banned" });
}

async function loadAdmin() {
  if (adminView === "stats") return loadStats();
  const { status, data } = await api("/api/admin/queue");
  if (tab !== "admin" || adminView !== "queue") return;
  if (status !== 200) return showError(status);
  adminWaiting = data.profiles.length + data.reports.length;
  renderTabs();
  screen.classList.add("top");
  const nodes = [adminSwitch()];
  if (adminWaiting === 0) {
    const empty = el("div", "empty admin-empty");
    empty.append(el("div", "empty-icon", "✅"), el("h1", null, text.admin_empty_title), el("p", null, text.admin_empty));
    nodes.push(empty);
  }
  if (data.reports.length) {
    nodes.push(el("h2", "admin-title", text.admin_reports));
    for (const report of data.reports) {
      const line = el("p", "report-line", text.report_line
        .replace("{reporter}", report.reporter || "?")
        .replace("{reason}", text.report_reasons[report.reason]));
      const buttons = [{ label: text.dismiss, onClick: () => adminAction("/api/admin/report", { report_id: report.report_id, action: "dismissed" }) }];
      if (report.reported) {
        buttons.push({ label: text.ban, style: "danger", onClick: () => banFromReport(report) });
        const card = reviewCard(report.reported, buttons);
        card.prepend(line);
        nodes.push(card);
      } else {
        // The reported person deleted their profile: only dismissing is left.
        const card = el("div", "review");
        const actions = el("div", "review-actions");
        const dismiss = el("button", "review-button", text.dismiss);
        dismiss.addEventListener("click", buttons[0].onClick);
        actions.append(dismiss);
        card.append(line, actions);
        nodes.push(card);
      }
    }
  }
  if (data.profiles.length) {
    nodes.push(el("h2", "admin-title", text.admin_profiles));
    for (const profile of data.profiles) {
      nodes.push(reviewCard(profile, [
        { label: text.approve, style: "primary", onClick: () => adminAction("/api/admin/review", { user_id: profile.user_id, decision: "approved" }) },
        { label: text.reject, onClick: () => rejectProfile(profile) },
      ]));
    }
  }
  screen.replaceChildren(...nodes);
}

// --- Premium fake-door test ---

// Nothing is sold yet: the tap is counted, so we learn which offer people want.
async function premiumTap(feature) {
  haptic("light");
  api("/api/premium_interest", { feature });  // no need to wait for it
  await dialog({
    title: text.premium_soon_title,
    message: text.premium_soon,
    buttons: [{ label: text.ok, value: true, style: "primary" }],
  });
}

async function main() {
  text = await (await fetch("/api/strings")).json();
  const me = await api("/api/me");
  if (me.status !== 200) return showError(me.status);
  botUsername = me.data.bot_username;
  if (!me.data.has_profile) return showNoProfile();
  unreadChats = me.data.unread_chats;
  isAdmin = me.data.is_admin;
  adminWaiting = me.data.admin_waiting;
  setInterval(refreshUnread, UNREAD_POLL_MS);
  // A new-message ping in the bot opens the app with ?chat=<match id>.
  const chatId = new URLSearchParams(location.search).get("chat");
  if (chatId && /^\d+$/.test(chatId)) return showChat(Number(chatId));
  renderTabs();
  await loadNext();
}

main().catch(() => showError(0));
