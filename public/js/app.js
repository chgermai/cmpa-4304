// Network Operations Runbook
// All data comes from the runbook API (base URL in js/config.js): the
// procedure list, search results, category chips and each procedure view.
// Must be served over HTTP from the same origin as the API.

const API_BASE_URL =
  (typeof window !== "undefined" && window.RUNBOOK_CONFIG && window.RUNBOOK_CONFIG.API_BASE_URL) || "/api/v1";

// The UI shows every match on one page. The API caps a page at 100, which
// covers the current content; more than that would need paging in the UI.
const PAGE_LIMIT = 100;
const SEARCH_DELAY_MS = 200;

/* ---------- Pure helpers (no DOM) ---------- */

// A field counts as "not defined yet" if it is missing, blank, "TBD",
// or a list whose entries are all blank/"TBD".
function isTBD(value) {
  if (Array.isArray(value)) return value.length === 0 || value.every(isTBD);
  if (value === undefined || value === null) return true;
  const text = String(value).trim();
  return text === "" || text.toUpperCase() === "TBD";
}

/* ---------- API ---------- */

// An API error carrying the HTTP status and the API's error code/message.
class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

// GET a path under API_BASE_URL and return the parsed JSON. Errors use the
// API's {"error": {"code", "message"}} body when there is one. Pass an
// AbortSignal so a newer request can cancel this one.
async function apiGet(path, params, signal) {
  const query = new URLSearchParams();
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") query.set(key, value);
  });
  const qs = query.toString();
  let res;
  try {
    res = await fetch(API_BASE_URL + path + (qs ? "?" + qs : ""), {
      signal,
      headers: { Accept: "application/json" },
    });
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new ApiError(0, "network_error", "Could not reach the runbook API. Check your connection and try again.");
  }
  let body = null;
  try {
    body = await res.json();
  } catch (_) {
    // Not JSON (e.g. a proxy error page); handled below.
  }
  if (!res.ok) {
    const e = body && body.error;
    throw new ApiError(res.status, e ? e.code : "http_error", e ? e.message : "The runbook API returned HTTP " + res.status + ".");
  }
  if (body === null) throw new ApiError(res.status, "bad_response", "The runbook API returned an unreadable response.");
  return body;
}

/* ---------- DOM helpers ---------- */

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  // textContent (never innerHTML) so data can't inject markup.
  if (text !== undefined) node.textContent = text;
  return node;
}

function listItems(items, ordered) {
  const list = el(ordered ? "ol" : "ul");
  items.forEach((text) => list.appendChild(el("li", null, text)));
  return list;
}

function section(title, content) {
  const wrap = el("section", "proc-section");
  wrap.append(el("h2", null, title), content);
  return wrap;
}

function notDefined() {
  return el("span", "not-defined", "Not defined yet");
}

function severityTag(p) {
  return isTBD(p.severity)
    ? el("span", "tag tag-unset", "Severity: not set")
    : el("span", "tag", "Severity: " + p.severity);
}

function backLink() {
  const back = el("a", "back-link", "← Back to all procedures");
  back.href = "#";
  return back;
}

/* ---------- App (browser only) ---------- */

function startApp() {
  // total: number of procedures overall (sum of category counts), for "X of Y".
  const state = { categories: [], total: 0, query: "", category: "All", loaded: false };
  let listRequest = null; // AbortController for the in-flight list/search request
  let procRequest = null; // AbortController for the in-flight procedure request
  let searchTimer = null;

  const browseView = document.getElementById("browse-view");
  const procView = document.getElementById("procedure-view");
  const searchInput = document.getElementById("search");
  const chipsBox = document.getElementById("category-chips");
  const list = document.getElementById("procedure-list");
  const count = document.getElementById("result-count");
  const noResults = document.getElementById("no-results");
  const noResultsQuery = document.getElementById("no-results-query");

  function showListError(message) {
    count.textContent = "";
    noResults.hidden = true;
    list.replaceChildren(el("p", "status error", "Could not load procedures. " + message));
  }

  /* Browse */

  function renderCard(p) {
    const card = el("article", "card");
    const h = el("h2", "card-title");
    const link = el("a", null, p.title);
    link.href = "#" + encodeURIComponent(p.id);
    h.appendChild(link);

    const meta = el("div", "meta");
    meta.append(el("span", "tag", p.category), severityTag(p));

    card.append(h, meta, el("p", "symptom", p.symptom));
    return card;
  }

  function renderChips() {
    chipsBox.replaceChildren();
    ["All", ...state.categories.map((c) => c.name)].forEach((cat) => {
      const chip = el("button", "chip", cat);
      chip.type = "button";
      chip.dataset.category = cat;
      chip.setAttribute("aria-pressed", String(cat === state.category));
      chip.addEventListener("click", () => {
        state.category = cat;
        chipsBox.querySelectorAll(".chip").forEach((c) =>
          c.setAttribute("aria-pressed", String(c.dataset.category === cat))
        );
        loadList();
      });
      chipsBox.appendChild(chip);
    });
  }

  // `page` is a ProcedurePage from the API; `query`/`category` are the
  // filters that produced it (not the live input, which may have moved on).
  function renderList(page, query, category) {
    const results = page.items;
    list.replaceChildren(...results.map(renderCard));

    count.textContent =
      results.length === state.total
        ? `Showing all ${state.total} procedures`
        : `Showing ${results.length} of ${state.total} procedures`;

    noResults.hidden = results.length > 0;
    if (results.length === 0) {
      const parts = [];
      if (query.trim()) parts.push(`"${query.trim()}"`);
      if (category !== "All") parts.push(`in ${category}`);
      noResultsQuery.textContent = parts.join(" ") || "these filters";
    }
  }

  // Ask the API for the current search + category. A newer call cancels the
  // older one, so a slow reply can never overwrite newer results.
  async function loadList() {
    clearTimeout(searchTimer);
    if (listRequest) listRequest.abort();
    const controller = new AbortController();
    listRequest = controller;

    const query = state.query;
    const category = state.category;
    if (state.loaded) count.textContent = "Searching…";

    try {
      const page = await apiGet(
        "/procedures",
        { q: query.trim(), category: category === "All" ? "" : category, limit: PAGE_LIMIT },
        controller.signal
      );
      renderList(page, query, category);
    } catch (err) {
      if (err.name !== "AbortError") showListError(err.message);
    } finally {
      if (listRequest === controller) listRequest = null;
    }
  }

  // Typing waits for a short pause before asking the API.
  function scheduleSearch() {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadList, SEARCH_DELAY_MS);
  }

  /* Procedure view */

  function renderProcedure(p) {
    procView.replaceChildren();

    const title = el("h1", null, p.title);
    title.tabIndex = -1;

    const meta = el("div", "meta");
    meta.append(el("span", "tag", p.category), severityTag(p));

    const main = el("div", "proc-main");
    main.append(
      section("Symptom", el("p", null, p.symptom)),
      section("Checks", listItems(p.checks || [], true)),
      section("Resolution", listItems(p.resolution || [], true))
    );

    const panel = el("aside", "escalate-panel");
    panel.setAttribute("aria-labelledby", "escalate-heading");
    const ph = el("h2", null, "Escalate if…");
    ph.id = "escalate-heading";
    panel.appendChild(ph);
    panel.appendChild(isTBD(p.escalate_if) ? notDefined() : listItems(p.escalate_if));
    const to = el("p", "escalate-to");
    to.append(el("strong", null, "Escalate to: "));
    to.append(isTBD(p.escalate_to) ? notDefined() : document.createTextNode(p.escalate_to));
    panel.appendChild(to);

    const layout = el("div", "proc-layout");
    layout.append(main, panel);

    procView.append(backLink(), title, meta, layout);
    return title;
  }

  function renderMessage(heading, message, isError) {
    procView.replaceChildren();
    const title = el("h1", null, heading);
    title.tabIndex = -1;
    procView.append(backLink(), title, el("p", isError ? "status error" : null, message));
    return title;
  }

  function showView(heading, pageTitle) {
    browseView.hidden = true;
    procView.hidden = false;
    document.title = pageTitle + " · Network Operations Runbook";
    window.scrollTo(0, 0);
    heading.focus(); // keyboard / screen-reader users land on the new view
  }

  async function loadProcedure(id) {
    if (procRequest) procRequest.abort();
    const controller = new AbortController();
    procRequest = controller;

    procView.replaceChildren(el("p", "status", "Loading…"));
    browseView.hidden = true;
    procView.hidden = false;

    try {
      const p = await apiGet("/procedures/" + encodeURIComponent(id), null, controller.signal);
      showView(renderProcedure(p), p.title);
    } catch (err) {
      if (err.name === "AbortError") return;
      if (err.status === 404) {
        showView(renderMessage("Procedure not found", `No procedure has the id "${id}".`), "Not found");
      } else {
        showView(renderMessage("Could not load procedure", err.message, true), "Error");
      }
    } finally {
      if (procRequest === controller) procRequest = null;
    }
  }

  /* Routing: "#rb-01" shows that procedure, an empty hash shows Browse.
     Browse is hidden, not destroyed, so search text and the chosen chip
     survive a round trip through a procedure. */

  function route() {
    const id = decodeURIComponent(location.hash.slice(1));
    if (!id) {
      if (procRequest) procRequest.abort();
      const wasOnProcedure = !procView.hidden;
      procView.hidden = true;
      browseView.hidden = false;
      document.title = "Network Operations Runbook";
      if (wasOnProcedure) document.getElementById("browse-heading").focus();
      return;
    }
    loadProcedure(id);
  }

  /* Events */

  searchInput.addEventListener("input", () => {
    state.query = searchInput.value;
    scheduleSearch();
  });

  document.addEventListener("keydown", (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
    if (e.key === "/" && !typing) {
      e.preventDefault();
      if (location.hash) {
        location.hash = "";
        route(); // show Browse now; hashchange fires later and is harmless
      }
      searchInput.focus();
    } else if (e.key === "Escape" && e.target === searchInput) {
      searchInput.value = "";
      state.query = "";
      loadList();
    }
  });

  window.addEventListener("hashchange", route);

  /* Initial load: categories (chips + overall total) and the full list. */

  async function init() {
    try {
      const [categories, page] = await Promise.all([
        apiGet("/categories"),
        apiGet("/procedures", { limit: PAGE_LIMIT }),
      ]);
      state.categories = categories;
      state.total = categories.reduce((sum, c) => sum + c.count, 0);
      state.loaded = true;
      renderChips();
      // Typing may have started while loading; honor it.
      if (state.query.trim()) loadList();
      else renderList(page, "", "All");
    } catch (err) {
      showListError(err.message);
    }
  }

  route(); // a direct link to #rb-NN loads that procedure in parallel
  init();
}

if (typeof document !== "undefined") startApp();

// Lets a Node script test the pure helpers; ignored in the browser.
if (typeof module !== "undefined") module.exports = { isTBD };
