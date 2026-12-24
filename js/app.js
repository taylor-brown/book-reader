(() => {
  const STORE_KEY = "folio:v1";
  const LEGACY_STORE_KEY = "epic-shelf:v1";
  const main = document.getElementById("main");
  const topActions = document.getElementById("top-actions");
  const drawer = document.getElementById("drawer");
  const backdrop = document.getElementById("backdrop");
  const toastEl = document.getElementById("toast");

  const SESSION_KEY = "folio:unlock";
  const CHECK_PLAINTEXT = "folio-lock-v1";
  const bookCache = new Map();
  let catalog = [];
  let saveTimer = 0;
  let toastTimer = 0;
  let activeBook = null;
  let activeChapter = null;
  let shelfQuery = "";
  let lockInfo = null;
  let lockReady = false;
  let libraryKey = null;
  let lockedHash = "";

  const SITE_SWAP_SEED = {
    asshole: "jerk",
    arsehole: "jerk",
    bastard: "baseborn",
    bastards: "baseborn",
    bullshit: "nonsense",
    crap: "rubbish",
    damn: "darn",
    damned: "darned",
    dammit: "darn it",
    damnation: "condemnation",
    damnit: "darn it",
    fuck: "frick",
    fucked: "ruined",
    fucker: "fool",
    fuckers: "fools",
    fucking: "freaking",
    goddamn: "goshdarn",
    goddamned: "goshdarned",
    piss: "pee",
    pissed: "annoyed",
    shit: "crap",
    shite: "crap",
    slut: "minx",
    sluts: "minxes",
  };

  const defaultSwaps = () => ({
    seeded: true,
    site: { ...SITE_SWAP_SEED },
    books: {},
  });

  const defaultState = () => ({
    prefs: { theme: "paper", fontSize: 18, leading: 1.7 },
    books: {},
    last: null,
    swaps: defaultSwaps(),
  });

  function cleanSwapMap(map) {
    const next = {};
    if (!map || typeof map !== "object") return next;
    for (const [from, to] of Object.entries(map)) {
      const key = normalizeSwapWord(from);
      const replacement = String(to || "").trim();
      if (key && replacement) next[key] = replacement;
    }
    return next;
  }

  function ensureSwaps(target = state) {
    const current = target.swaps && typeof target.swaps === "object" ? target.swaps : {};
    const site = cleanSwapMap(current.site);
    const books = {};
    if (current.books && typeof current.books === "object") {
      for (const [id, map] of Object.entries(current.books)) {
        const cleaned = cleanSwapMap(map);
        if (Object.keys(cleaned).length) books[id] = cleaned;
      }
    }
    if (!current.seeded) {
      for (const [from, to] of Object.entries(SITE_SWAP_SEED)) {
        if (!(from in site)) site[from] = to;
      }
    }
    target.swaps = { seeded: true, site, books };
  }

  function loadState() {
    try {
      const raw = localStorage.getItem(STORE_KEY) || localStorage.getItem(LEGACY_STORE_KEY);
      if (!raw) return defaultState();
      const parsed = JSON.parse(raw);
      const next = {
        ...defaultState(),
        ...parsed,
        prefs: { ...defaultState().prefs, ...(parsed.prefs || {}) },
        books: parsed.books || {},
      };
      ensureSwaps(next);
      return next;
    } catch {
      return defaultState();
    }
  }

  let state = loadState();
  ensureSwaps();
  saveState();

  function saveState() {
    localStorage.setItem(STORE_KEY, JSON.stringify(state));
    localStorage.removeItem(LEGACY_STORE_KEY);
  }

  function applyPrefs() {
    const theme = state.prefs.theme === "paper" ? "" : state.prefs.theme;
    if (theme) document.documentElement.dataset.theme = theme;
    else document.documentElement.removeAttribute("data-theme");
    document.documentElement.style.setProperty("--font-size", `${state.prefs.fontSize}px`);
    document.documentElement.style.setProperty("--leading", String(state.prefs.leading));
  }

  function toast(message) {
    toastEl.hidden = false;
    toastEl.textContent = message;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastEl.hidden = true;
    }, 1800);
  }

  function parseRoute() {
    const hash = location.hash.replace(/^#/, "") || "/";
    const parts = hash.split("/").filter(Boolean);
    if (parts[0] === "book" && parts[1]) return { name: "book", id: parts[1] };
    if (parts[0] === "read" && parts[1]) {
      return { name: "read", id: parts[1], chapter: parts[2] || "1", hit: parts[3] || "" };
    }
    return { name: "shelf" };
  }

  function go(path) {
    location.hash = path;
  }

  function bytesToB64(bytes) {
    let binary = "";
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
    }
    return btoa(binary);
  }

  function b64ToBytes(value) {
    const binary = atob(value);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return bytes;
  }

  function isEnvelope(payload) {
    return Boolean(payload && typeof payload === "object" && payload.enc === 1 && payload.iv && payload.data);
  }

  async function loadLock() {
    if (lockReady) return lockInfo;
    const response = await fetch("books/lock.json", { cache: "no-store" });
    if (response.status === 404) {
      lockInfo = null;
      lockReady = true;
      return lockInfo;
    }
    if (!response.ok) throw new Error("The library lock could not be loaded.");
    lockInfo = await response.json();
    lockReady = true;
    return lockInfo;
  }

  async function importLibraryKey(raw) {
    return crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, true, ["decrypt"]);
  }

  async function deriveLibraryKey(password, lock) {
    const base = await crypto.subtle.importKey(
      "raw",
      new TextEncoder().encode(password),
      "PBKDF2",
      false,
      ["deriveKey"]
    );
    return crypto.subtle.deriveKey(
      {
        name: "PBKDF2",
        salt: b64ToBytes(lock.salt),
        iterations: Number(lock.iterations),
        hash: "SHA-256",
      },
      base,
      { name: "AES-GCM", length: 256 },
      true,
      ["decrypt"]
    );
  }

  async function decryptBytes(key, envelope) {
    if (!isEnvelope(envelope)) throw new Error("That file is not locked ciphertext.");
    return crypto.subtle.decrypt(
      { name: "AES-GCM", iv: b64ToBytes(envelope.iv) },
      key,
      b64ToBytes(envelope.data)
    );
  }

  async function decryptJson(key, envelope) {
    const plain = await decryptBytes(key, envelope);
    return JSON.parse(new TextDecoder().decode(plain));
  }

  async function keyMatchesLock(key, lock) {
    const plain = await decryptBytes(key, lock.check);
    return new TextDecoder().decode(plain) === CHECK_PLAINTEXT;
  }

  async function restoreSession(lock) {
    try {
      const raw = sessionStorage.getItem(SESSION_KEY);
      if (!raw) return false;
      const saved = JSON.parse(raw);
      if (!saved || saved.salt !== lock.salt || Number(saved.iterations) !== Number(lock.iterations) || !saved.key) {
        sessionStorage.removeItem(SESSION_KEY);
        return false;
      }
      const key = await importLibraryKey(b64ToBytes(saved.key));
      if (!(await keyMatchesLock(key, lock))) {
        sessionStorage.removeItem(SESSION_KEY);
        return false;
      }
      libraryKey = key;
      return true;
    } catch {
      sessionStorage.removeItem(SESSION_KEY);
      return false;
    }
  }

  async function saveSession(lock, key) {
    const raw = await crypto.subtle.exportKey("raw", key);
    sessionStorage.setItem(
      SESSION_KEY,
      JSON.stringify({
        salt: lock.salt,
        iterations: lock.iterations,
        key: bytesToB64(new Uint8Array(raw)),
      })
    );
  }

  function clearUnlock() {
    libraryKey = null;
    catalog = [];
    bookCache.clear();
    sessionStorage.removeItem(SESSION_KEY);
  }

  async function libraryIsOpen() {
    const lock = await loadLock();
    if (!lock) return true;
    if (libraryKey) return true;
    return restoreSession(lock);
  }

  async function getCatalog() {
    if (catalog.length) return catalog;
    const response = await fetch("books/catalog.json", { cache: "no-store" });
    if (!response.ok) throw new Error("The shelf list could not be loaded.");
    const payload = await response.json();
    if (lockInfo) {
      if (!libraryKey) throw new Error("The library is locked.");
      if (!isEnvelope(payload)) throw new Error("The locked catalog is not ciphertext.");
      catalog = await decryptJson(libraryKey, payload);
    } else {
      if (isEnvelope(payload)) throw new Error("The shelf list could not be loaded.");
      catalog = payload;
    }
    return catalog;
  }

  async function getBook(id) {
    if (bookCache.has(id)) return bookCache.get(id);
    const books = await getCatalog();
    const entry = books.find((item) => item.id === id);
    if (!entry) throw new Error("That book could not be opened.");
    const file = lockInfo ? entry.file : id;
    if (!file) throw new Error("That book could not be opened.");
    const response = await fetch(`books/${file}.json`, { cache: "no-store" });
    if (!response.ok) throw new Error("That book could not be opened.");
    const payload = await response.json();
    const book = lockInfo ? await decryptJson(libraryKey, payload) : payload;
    if (lockInfo && !isEnvelope(payload)) throw new Error("That book is not locked ciphertext.");
    bookCache.set(id, book);
    return book;
  }

  function bookProgress(id, chapterCount) {
    const place = state.books[id];
    if (!place || !chapterCount) return 0;
    const index = Math.max(0, Number(place.chapter) - 1);
    const ratio = Math.min(1, Math.max(0, Number(place.ratio) || 0));
    return Math.min(1, (index + ratio) / chapterCount);
  }

  function formatPercent(value) {
    return `${Math.round(value * 100)}%`;
  }

  function readingMinutes(words) {
    return Math.max(1, Math.round(words / 230));
  }

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
      else if (value !== undefined && value !== null) node.setAttribute(key, value);
    }
    for (const child of children) {
      if (child) node.append(child);
    }
    return node;
  }

  function setShelfChrome(isShelf) {
    document.body.classList.toggle("shelf-mode", isShelf);
    document.documentElement.classList.toggle("shelf-mode", isShelf);
  }

  function closeDrawer() {
    drawer.hidden = true;
    backdrop.hidden = true;
    drawer.replaceChildren();
  }

  function openDrawer(title, build) {
    drawer.hidden = false;
    backdrop.hidden = false;
    drawer.replaceChildren();
    const close = el("button", { type: "button", text: "Close", onclick: closeDrawer });
    drawer.append(el("div", { class: "contents-actions" }, [close]), el("h2", { text: title }));
    build(drawer);
    close.focus();
  }

  function renderStatus(message, kind = "status") {
    main.replaceChildren(el("p", { class: kind, text: message }));
  }

  function chapterLabel(book, chapter) {
    return chapter.subtitle ? `${chapter.title} · ${sentence(chapter.subtitle)}` : chapter.title;
  }

  function sentence(text) {
    if (!text) return "";
    const letters = text.replace(/[^A-Za-z]/g, "");
    if (!(letters && letters === letters.toUpperCase() && letters.length > 8)) return text;
    const small = new Set(["a", "an", "the", "and", "of", "to", "in", "on", "for", "from", "with", "by", "or"]);
    return text.toLowerCase().replace(/[a-z]+(?:['’][a-z]+)?/g, (word, offset) => {
      if (offset > 0 && small.has(word)) return word;
      return word.charAt(0).toUpperCase() + word.slice(1);
    });
  }

  function sameText(a, b) {
    return (a || "").replace(/\s+/g, " ").trim().toLowerCase() === (b || "").replace(/\s+/g, " ").trim().toLowerCase();
  }

  function normalizeSwapWord(value) {
    return String(value || "")
      .trim()
      .replace(/[’]/g, "'")
      .toLowerCase();
  }

  function isSwapWord(value) {
    return /^[a-z]+(?:'[a-z]+)?$/.test(value);
  }

  function escapeRegExp(value) {
    return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function matchSwapCase(sample, replacement) {
    if (!sample || !replacement) return replacement;
    if (sample === sample.toUpperCase() && sample !== sample.toLowerCase()) return replacement.toUpperCase();
    if (sample[0] === sample[0].toUpperCase() && sample.slice(1) === sample.slice(1).toLowerCase()) {
      return replacement.charAt(0).toUpperCase() + replacement.slice(1);
    }
    return replacement;
  }

  function swapsForBook(bookId) {
    const site = (state.swaps && state.swaps.site) || {};
    const book = (state.swaps && state.swaps.books && state.swaps.books[bookId]) || {};
    return { ...site, ...book };
  }

  function applySwaps(text, bookId) {
    if (!text || !bookId) return text;
    const map = swapsForBook(bookId);
    const keys = Object.keys(map).sort((a, b) => b.length - a.length);
    if (!keys.length) return text;
    const pattern = new RegExp(`\\b(${keys.map(escapeRegExp).join("|")})\\b`, "gi");
    return text.replace(pattern, (match) => matchSwapCase(match, map[normalizeSwapWord(match)] || match));
  }

  function displayText(text, bookId) {
    return applySwaps(text, bookId);
  }

  function titleMatches(title, query) {
    const needle = (query || "").replace(/\s+/g, " ").trim().toLowerCase();
    if (!needle) return true;
    return (title || "").replace(/\s+/g, " ").trim().toLowerCase().includes(needle);
  }

  function applyShelfSearch() {
    const query = shelfQuery.replace(/\s+/g, " ").trim();
    let visible = 0;
    for (const item of main.querySelectorAll(".shelf-item")) {
      const match = titleMatches(item.dataset.title, query);
      item.hidden = !match;
      if (match) visible += 1;
    }
    for (const heading of main.querySelectorAll(".shelf-group")) {
      const grid = heading.nextElementSibling;
      const any = Boolean(grid && [...grid.querySelectorAll(".shelf-item")].some((item) => !item.hidden));
      heading.hidden = !any;
      if (grid) grid.hidden = !any;
    }
    const status = main.querySelector(".shelf-search-status");
    const empty = main.querySelector(".shelf-search-empty");
    if (status) {
      if (!query || !visible) status.textContent = "";
      else status.textContent = visible === 1 ? "1 title" : `${visible} titles`;
    }
    if (empty) {
      empty.hidden = !query || visible > 0;
      empty.textContent = query && !visible ? `No titles matched “${query}”.` : "";
    }
    const cont = main.querySelector(".continue");
    if (cont) cont.hidden = Boolean(query);
  }

  async function renderShelf() {
    setShelfChrome(true);
    document.title = "Folio";
    const actions = [
      el("button", { type: "button", text: "Places", onclick: openPlaces }),
      el("button", { type: "button", text: "Words", onclick: () => openWordSwaps("site") }),
    ];
    if (lockInfo) actions.push(el("button", { type: "button", text: "Lock", onclick: lockLibrary }));
    topActions.replaceChildren(...actions);
    renderStatus("Opening the shelf…");
    const books = await getCatalog();
    const last = state.last && state.books[state.last] ? books.find((book) => book.id === state.last) : null;

    const hero = el("section", { class: "shelf-hero" }, [
      el("h1", { text: "Epics and Tacitus, one shelf." }),
      el("p", {
        text: "Read the epics, then the surviving works of Tacitus in the Church and Brodribb translation, with older public-domain editions beside them. Your place is kept in this browser, and every chapter has its own address so you can jump back.",
      }),
    ]);

    const searchInput = el("input", {
      type: "search",
      id: "shelf-search",
      placeholder: "Search titles",
      "aria-label": "Search book titles",
      autocomplete: "off",
    });
    searchInput.value = shelfQuery;
    searchInput.addEventListener("input", () => {
      shelfQuery = searchInput.value;
      applyShelfSearch();
    });
    const nodes = [
      hero,
      el("section", { class: "shelf-search" }, [
        searchInput,
        el("p", { class: "shelf-search-status", "aria-live": "polite" }),
      ]),
    ];
    if (last) {
      const place = state.books[last.id];
      const pct = bookProgress(last.id, last.chapters);
      nodes.push(
        el("section", { class: "continue" }, [
          el("div", {}, [
            el("strong", { text: `Continue ${last.title}` }),
            el("span", {
              text: `${place.chapterTitle || "Chapter " + place.chapter} · ${formatPercent(pct)} through`,
            }),
          ]),
          el("a", { class: "button", href: `#/read/${last.id}/${place.chapter}`, text: "Resume" }),
        ])
      );
    }

    const groups = [];
    for (const book of books) {
      const name = book.group || "Books";
      let group = groups.find((item) => item.name === name);
      if (!group) {
        group = { name, books: [] };
        groups.push(group);
      }
      group.books.push(book);
    }

    for (const group of groups) {
      nodes.push(el("h2", { class: "shelf-group", text: group.name }));
      const grid = el("section", { class: "shelf-grid", "aria-label": group.name });
      for (const book of group.books) {
        const pct = bookProgress(book.id, book.chapters);
        const place = state.books[book.id];
        const unit = book.unit || "sections";
        const cover = el("a", {
          class: "book-card",
          href: place ? `#/read/${book.id}/${place.chapter}` : `#/book/${book.id}`,
        }, [
          el("div", { class: "cover", style: `--accent:${book.accent}` }, [
            el("div", {}, [
              el("h2", { text: book.title }),
              el("p", {
                class: "byline",
                text: book.byline || (book.translator ? `${book.author}, translated by ${book.translator}` : book.author),
              }),
            ]),
            el("div", { class: "progress-track", "aria-hidden": "true" }, [
              el("span", { style: `width:${Math.round(pct * 100)}%` }),
            ]),
          ]),
          el("div", { class: "book-meta" }, [
            el("div", { text: book.blurb }),
            el("div", {
              text: place
                ? `${formatPercent(pct)} · stopped at ${place.chapterTitle || "chapter " + place.chapter}`
                : `${book.chapters} ${unit} · about ${readingMinutes(book.words)} min`,
            }),
          ]),
        ]);
        const contents = el("a", { class: "button", href: `#/book/${book.id}`, text: "Contents" });
        grid.append(el("div", { class: "shelf-item", "data-title": book.title }, [cover, contents]));
      }
      nodes.push(grid);
    }
    nodes.push(el("p", { class: "shelf-search-empty empty", hidden: "true" }));
    main.replaceChildren(...nodes);
    applyShelfSearch();
  }

  async function renderBook(id) {
    setShelfChrome(false);
    renderStatus("Opening the contents…");
    const book = await getBook(id);
    document.title = `${book.title} · Folio`;
    const place = state.books[id];
    const contentsActions = [
      el("a", { class: "button", href: "#/", text: "Shelf" }),
      el("button", { type: "button", text: "Search", onclick: () => openSearch(book) }),
      el("button", { type: "button", text: "Words", onclick: () => openWordSwaps("book", book) }),
    ];
    if (lockInfo) contentsActions.push(el("button", { type: "button", text: "Lock", onclick: lockLibrary }));
    topActions.replaceChildren(...contentsActions);

    const startHref = place ? `#/read/${id}/${place.chapter}` : `#/read/${id}/1`;
    const list = el("ol", { class: "chapter-list" });
    for (const chapter of book.chapters) {
      list.append(
        el("li", {}, [
          el("a", { href: `#/read/${id}/${chapter.id}` }, [
            el("span", { text: displayText(chapter.title, id) }),
            chapter.subtitle ? el("small", { text: displayText(sentence(chapter.subtitle), id) }) : null,
          ]),
        ])
      );
    }

    main.replaceChildren(
      el("section", { class: "contents" }, [
        el("p", { class: "lede", text: book.translator ? `${book.author} · ${book.translator}` : book.author }),
        el("h1", { text: displayText(book.title, id) }),
        el("p", { class: "lede", text: displayText(book.blurb, id) }),
        el("div", { class: "contents-actions" }, [
          el("a", { class: "button", href: startHref, text: place ? "Continue reading" : "Start reading" }),
          book.sourceUrl
            ? el("a", { class: "button", href: book.sourceUrl, text: book.source, target: "_blank", rel: "noreferrer" })
            : el("span", { class: "lede", text: book.source }),
        ]),
        list,
      ])
    );
  }

  function currentRatio() {
    const doc = document.documentElement;
    const max = doc.scrollHeight - window.innerHeight;
    if (max <= 0) return 0;
    return Math.min(1, Math.max(0, window.scrollY / max));
  }

  function rememberPlace() {
    if (!activeBook || !activeChapter) return;
    const chapter = activeBook.chapters.find((item) => item.id === activeChapter);
    const ratio = currentRatio();
    state.books[activeBook.id] = {
      chapter: activeChapter,
      chapterTitle: chapter ? chapter.title : `Chapter ${activeChapter}`,
      ratio,
      updated: Date.now(),
    };
    if (ratio > 0.02 || Number(activeChapter) > 1) state.last = activeBook.id;
    saveState();
  }

  function scheduleSave() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(rememberPlace, 180);
  }

  async function renderReader(id, chapterId, hit) {
    setShelfChrome(false);
    renderStatus("Opening the book…");
    const book = await getBook(id);
    const chapter = book.chapters.find((item) => item.id === String(chapterId)) || book.chapters[0];
    activeBook = book;
    activeChapter = chapter.id;
    document.title = `${displayText(chapter.title, id)} · ${book.title}`;

    const index = book.chapters.findIndex((item) => item.id === chapter.id);
    const prev = book.chapters[index - 1];
    const next = book.chapters[index + 1];

    const readerActions = [
      el("a", { class: "button", href: "#/", text: "Shelf" }),
      el("a", { class: "button", href: `#/book/${id}`, text: "Contents" }),
      el("button", { type: "button", text: "Search", onclick: () => openSearch(book) }),
      el("button", { type: "button", text: "Words", onclick: () => openWordSwaps("book", book) }),
      el("button", { type: "button", text: "Aa", "aria-label": "Reading look", onclick: openLook }),
    ];
    if (lockInfo) readerActions.push(el("button", { type: "button", text: "Lock", onclick: lockLibrary }));
    topActions.replaceChildren(...readerActions);

    const article = el("article", { class: "reader" });
    article.append(el("p", { class: "lede", text: displayText(book.title, id) }));
    article.append(el("h1", { class: "reader-title", text: displayText(chapter.title, id) }));
    if (chapter.subtitle) {
      article.append(el("p", { class: "subtitle", text: displayText(sentence(chapter.subtitle), id) }));
    }

    chapter.blocks.forEach((block, blockIndex) => {
      if (block.type === "note" && sameText(block.text, chapter.subtitle)) return;
      if (block.type === "verse") {
        const verse = el("div", { class: "verse", id: `b${blockIndex}` });
        for (const line of block.lines) verse.append(el("p", { text: displayText(line, id) }));
        article.append(verse);
      } else if (block.type === "h") {
        article.append(el("h2", { class: "section-head", id: `b${blockIndex}`, text: displayText(block.text, id) }));
      } else {
        article.append(
          el("p", {
            class: block.type === "note" ? "note" : "",
            id: `b${blockIndex}`,
            text: displayText(block.text, id),
          })
        );
      }
    });

    const nav = el("nav", { class: "reader-nav", "aria-label": "Chapter" }, [
      prev
        ? el("button", { type: "button", text: "Previous", onclick: () => go(`/read/${id}/${prev.id}`) })
        : el("button", { type: "button", text: "Previous", disabled: "true" }),
      el("div", {
        class: "place",
        text: `${index + 1} / ${book.chapters.length}`,
      }),
      next
        ? el("button", { type: "button", text: "Next", onclick: () => go(`/read/${id}/${next.id}`) })
        : el("a", { class: "button", href: `#/book/${id}`, text: "Finished" }),
    ]);

    main.replaceChildren(el("section", { class: "reader-wrap" }, [article]), nav);

    const place = state.books[id];
    requestAnimationFrame(() => {
      if (hit) {
        const target = document.getElementById(hit);
        if (target) {
          target.classList.add("mark");
          target.scrollIntoView({ block: "center" });
        }
      } else if (place && place.chapter === chapter.id && place.ratio > 0.02) {
        const max = document.documentElement.scrollHeight - window.innerHeight;
        window.scrollTo(0, Math.round(max * place.ratio));
      } else {
        window.scrollTo(0, 0);
      }
      rememberPlace();
    });
  }

  function openLook() {
    openDrawer("Reading look", (root) => {
      const theme = el("select", { id: "theme" });
      for (const [value, label] of [
        ["paper", "Paper"],
        ["sepia", "Sepia"],
        ["night", "Night"],
      ]) {
        const option = el("option", { value, text: label });
        if (state.prefs.theme === value) option.selected = true;
        theme.append(option);
      }
      theme.addEventListener("change", () => {
        state.prefs.theme = theme.value;
        applyPrefs();
        saveState();
      });

      const font = el("input", {
        type: "range",
        min: "16",
        max: "26",
        step: "1",
        value: String(state.prefs.fontSize),
      });
      font.addEventListener("input", () => {
        state.prefs.fontSize = Number(font.value);
        applyPrefs();
        saveState();
      });

      const leading = el("input", {
        type: "range",
        min: "1.4",
        max: "2",
        step: "0.05",
        value: String(state.prefs.leading),
      });
      leading.addEventListener("input", () => {
        state.prefs.leading = Number(leading.value);
        applyPrefs();
        saveState();
      });

      root.append(
        el("label", {}, [el("span", { text: "Theme" }), theme]),
        el("label", {}, [el("span", { text: "Type size" }), font]),
        el("label", {}, [el("span", { text: "Line spacing" }), leading]),
        el("p", {
          class: "lede",
          text: "Keys: N and P change chapter, / searches, T opens contents, Esc closes a panel.",
        })
      );
    });
  }

  function blockText(block) {
    return block.type === "verse" ? block.lines.join(" ") : block.text;
  }

  function refreshAfterSwap() {
    const current = parseRoute();
    if (current.name === "read" && activeBook) {
      renderReader(activeBook.id, activeChapter, current.hit);
    } else if (current.name === "book") {
      renderBook(current.id);
    }
  }

  function swapEntries(map) {
    return Object.entries(map || {}).sort((a, b) => a[0].localeCompare(b[0]));
  }

  function saveSwap(scope, bookId, from, to) {
    ensureSwaps();
    if (scope === "site") state.swaps.site[from] = to;
    else {
      if (!state.swaps.books[bookId]) state.swaps.books[bookId] = {};
      state.swaps.books[bookId][from] = to;
    }
    saveState();
  }

  function removeSwap(scope, bookId, from) {
    ensureSwaps();
    if (scope === "site") delete state.swaps.site[from];
    else if (state.swaps.books[bookId]) {
      delete state.swaps.books[bookId][from];
      if (!Object.keys(state.swaps.books[bookId]).length) delete state.swaps.books[bookId];
    }
    saveState();
  }

  function openWordSwaps(scope, book) {
    const bookId = book && book.id;
    const title = scope === "site" ? "Word swaps for every book" : `Word swaps for ${book.title}`;
    openDrawer(title, (root) => {
      const intro = el("p", {
        class: "lede",
        text:
          scope === "site"
            ? "These replacements appear in every book. A swap saved for one book wins for that word in that book. The stored book files stay unchanged."
            : "These replacements appear only in this book, and they override a site-wide swap for the same word. Open Words on the shelf to edit the list used in every book.",
      });
      const fromInput = el("input", {
        type: "text",
        placeholder: "Word in the book",
        "aria-label": "Word to replace",
        autocomplete: "off",
      });
      const toInput = el("input", {
        type: "text",
        placeholder: "Show this instead",
        "aria-label": "Replacement word",
        autocomplete: "off",
      });
      const addBtn = el("button", { type: "button", text: "Save swap" });
      const list = el("div", { class: "swap-list" });

      function currentMap() {
        ensureSwaps();
        return scope === "site" ? state.swaps.site : state.swaps.books[bookId] || {};
      }

      function renderList() {
        const entries = swapEntries(currentMap());
        list.replaceChildren();
        if (!entries.length) {
          list.append(
            el("p", {
              class: "lede",
              text: scope === "site" ? "No site-wide swaps yet." : "No swaps saved for this book yet.",
            })
          );
          return;
        }
        for (const [from, to] of entries) {
          const next = el("input", {
            type: "text",
            value: to,
            "aria-label": `Replacement for ${from}`,
          });
          next.addEventListener("change", () => {
            const replacement = next.value.trim();
            if (!replacement) {
              next.value = to;
              toast("A replacement cannot be empty");
              return;
            }
            saveSwap(scope, bookId, from, replacement);
            toast("Swap saved");
            refreshAfterSwap();
            renderList();
          });
          const remove = el("button", {
            type: "button",
            text: "Remove",
            onclick: () => {
              removeSwap(scope, bookId, from);
              toast("Swap removed");
              refreshAfterSwap();
              renderList();
            },
          });
          list.append(
            el("div", { class: "swap-row" }, [
              el("strong", { text: from }),
              el("span", { class: "swap-arrow", text: "→" }),
              next,
              remove,
            ])
          );
        }
      }

      function addSwap() {
        const from = normalizeSwapWord(fromInput.value);
        const to = toInput.value.trim();
        if (!isSwapWord(from)) {
          toast("Enter a single word to replace");
          fromInput.focus();
          return;
        }
        if (!to) {
          toast("Enter the replacement");
          toInput.focus();
          return;
        }
        saveSwap(scope, bookId, from, to);
        fromInput.value = "";
        toInput.value = "";
        toast("Swap saved");
        refreshAfterSwap();
        renderList();
        fromInput.focus();
      }

      addBtn.addEventListener("click", addSwap);
      fromInput.addEventListener("keydown", (event) => {
        if (event.key === "Enter") addSwap();
      });
      toInput.addEventListener("keydown", (event) => {
        if (event.key === "Enter") addSwap();
      });

      root.append(
        intro,
        el("div", { class: "swap-form" }, [fromInput, toInput, addBtn]),
        list
      );

      if (scope === "site") {
        root.append(
          el("div", { class: "contents-actions" }, [
            el("button", {
              type: "button",
              text: "Restore starter swaps",
              onclick: () => {
                state.swaps.site = { ...SITE_SWAP_SEED };
                state.swaps.seeded = true;
                saveState();
                toast("Starter swaps restored");
                refreshAfterSwap();
                renderList();
              },
            }),
          ])
        );
      }

      renderList();
      fromInput.focus();
    });
  }

  function openSearch(book) {
    openDrawer(`Search ${book.title}`, (root) => {
      const input = el("input", {
        type: "search",
        placeholder: "A name, a place, a line",
        "aria-label": "Search this book",
      });
      const hits = el("div", { class: "hits" });
      const summary = el("p", { class: "lede", text: "Type at least two letters." });
      input.addEventListener("input", () => {
        const query = input.value.trim().toLowerCase();
        hits.replaceChildren();
        if (query.length < 2) {
          summary.textContent = "Type at least two letters.";
          return;
        }
        let count = 0;
        for (const chapter of book.chapters) {
          chapter.blocks.forEach((block, blockIndex) => {
            const original = blockText(block);
            const text = displayText(original, book.id);
            const haystack = text.toLowerCase();
            const originalHaystack = original.toLowerCase();
            let at = haystack.indexOf(query);
            if (at === -1) at = originalHaystack.indexOf(query);
            if (at === -1 || count >= 40) return;
            const source = haystack.indexOf(query) === -1 ? original : text;
            count += 1;
            const start = Math.max(0, at - 42);
            const snippet = source.slice(start, at + query.length + 72);
            hits.append(
              el("a", {
                class: "hit",
                href: `#/read/${book.id}/${chapter.id}/b${blockIndex}`,
                onclick: closeDrawer,
              }, [
                el("span", { text: displayText(chapter.title, book.id) }),
                el("small", { text: `${start > 0 ? "…" : ""}${snippet}${at + query.length + 72 < source.length ? "…" : ""}` }),
              ])
            );
          });
        }
        summary.textContent = count ? `${count} passages` : "No passages matched.";
      });
      root.append(input, summary, hits);
      input.focus();
    });
  }

  function openPlaces() {
    openDrawer("Saved places", (root) => {
      const entries = Object.entries(state.books);
      if (!entries.length) {
        root.append(el("p", { class: "lede", text: "No places saved yet. Open a book and the shelf will keep your spot." }));
      } else {
        const list = el("div", { class: "chapter-list" });
        for (const [id, place] of entries) {
          const book = catalog.find((item) => item.id === id);
          list.append(
            el("a", { href: `#/read/${id}/${place.chapter}`, onclick: closeDrawer }, [
              el("span", { text: book ? book.title : id }),
              el("small", { text: place.chapterTitle || `Chapter ${place.chapter}` }),
            ])
          );
        }
        root.append(list);
      }

      const exportBtn = el("button", {
        type: "button",
        text: "Download places",
        onclick: () => {
          const blob = new Blob([JSON.stringify(state, null, 2)], { type: "application/json" });
          const url = URL.createObjectURL(blob);
          const link = el("a", { href: url, download: "folio-places.json" });
          link.click();
          URL.revokeObjectURL(url);
        },
      });
      const file = el("input", { type: "file", accept: "application/json", hidden: "true" });
      file.addEventListener("change", async () => {
        const chosen = file.files && file.files[0];
        if (!chosen) return;
        try {
          const parsed = JSON.parse(await chosen.text());
          if (!parsed || typeof parsed !== "object" || !parsed.books) throw new Error("bad file");
          state = {
            ...defaultState(),
            ...parsed,
            prefs: { ...defaultState().prefs, ...(parsed.prefs || {}) },
            books: parsed.books || {},
          };
          ensureSwaps();
          saveState();
          applyPrefs();
          closeDrawer();
          toast("Places restored");
          route();
        } catch {
          toast("That file is not a places backup");
        }
      });
      const importBtn = el("button", { type: "button", text: "Restore places", onclick: () => file.click() });
      root.append(el("div", { class: "contents-actions" }, [exportBtn, importBtn, file]));
    });
  }

  function hideLockedRoute() {
    const hash = location.hash.replace(/^#/, "") || "/";
    if (hash !== "/") lockedHash = hash;
    if (location.hash && location.hash !== "#/" && location.hash !== "#") {
      history.replaceState(null, "", "#/");
    }
  }

  function lockLibrary() {
    clearUnlock();
    hideLockedRoute();
    renderLock();
  }

  function renderLock(message) {
    setShelfChrome(true);
    document.title = "Folio";
    topActions.replaceChildren();
    closeDrawer();
    activeBook = null;
    activeChapter = null;

    const password = el("input", {
      id: "library-password",
      type: "password",
      name: "password",
      autocomplete: "current-password",
      "aria-label": "Library password",
    });
    const error = el("p", { class: "error lock-error", text: message || "", hidden: message ? null : "true" });
    if (!message) error.hidden = true;
    const submit = el("button", { type: "submit", text: "Unlock" });
    const form = el("form", { class: "lock-form" }, [
      el("label", { for: "library-password", text: "Password" }),
      password,
      error,
      submit,
    ]);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      submit.disabled = true;
      submit.textContent = "Unlocking…";
      error.hidden = true;
      try {
        const lock = await loadLock();
        const key = await deriveLibraryKey(password.value, lock);
        if (!(await keyMatchesLock(key, lock))) throw new Error("bad password");
        libraryKey = key;
        await saveSession(lock, key);
        password.value = "";
        if (lockedHash) {
          const next = lockedHash;
          lockedHash = "";
          location.hash = `#${next}`;
          return;
        }
        await route();
      } catch {
        libraryKey = null;
        sessionStorage.removeItem(SESSION_KEY);
        password.value = "";
        renderLock("That password did not unlock the library.");
      }
    });

    main.replaceChildren(
      el("section", { class: "lock-panel" }, [
        el("h1", { text: "This library is locked." }),
        el("p", {
          text: "Enter the library password to read. Decryption happens in this browser. The password is not sent anywhere.",
        }),
        form,
      ])
    );
    password.focus();
  }

  async function route() {
    closeDrawer();
    activeBook = null;
    activeChapter = null;
    const current = parseRoute();
    try {
      if (!(await libraryIsOpen())) {
        hideLockedRoute();
        renderLock();
        return;
      }
      if (current.name === "book") await renderBook(current.id);
      else if (current.name === "read") await renderReader(current.id, current.chapter, current.hit);
      else await renderShelf();
    } catch (error) {
      setShelfChrome(current.name === "shelf");
      renderStatus(error.message || "Something went wrong.", "error");
    }
  }

  backdrop.addEventListener("click", closeDrawer);

  window.addEventListener("hashchange", route);
  window.addEventListener("scroll", () => {
    if (parseRoute().name === "read") scheduleSave();
  }, { passive: true });
  window.addEventListener("pagehide", rememberPlace);

  window.addEventListener("keydown", (event) => {
    if (event.target instanceof HTMLInputElement || event.target instanceof HTMLSelectElement || event.target instanceof HTMLTextAreaElement) {
      if (event.key === "Escape") closeDrawer();
      return;
    }
    const current = parseRoute();
    if (event.key === "Escape") closeDrawer();
    if (current.name === "shelf" && event.key === "/") {
      const search = document.getElementById("shelf-search");
      if (search) {
        event.preventDefault();
        search.focus();
      }
      return;
    }
    if (current.name !== "read" || !activeBook) return;
    const index = activeBook.chapters.findIndex((chapter) => chapter.id === activeChapter);
    if (event.key === "n" || event.key === "ArrowRight") {
      const next = activeBook.chapters[index + 1];
      if (next) go(`/read/${activeBook.id}/${next.id}`);
    } else if (event.key === "p" || event.key === "ArrowLeft") {
      const prev = activeBook.chapters[index - 1];
      if (prev) go(`/read/${activeBook.id}/${prev.id}`);
    } else if (event.key === "/") {
      event.preventDefault();
      openSearch(activeBook);
    } else if (event.key === "t") {
      go(`/book/${activeBook.id}`);
    }
  });

  let touchX = 0;
  let touchY = 0;
  window.addEventListener("touchstart", (event) => {
    const touch = event.changedTouches[0];
    touchX = touch.clientX;
    touchY = touch.clientY;
  }, { passive: true });
  window.addEventListener("touchend", (event) => {
    if (parseRoute().name !== "read" || !activeBook) return;
    const touch = event.changedTouches[0];
    const dx = touch.clientX - touchX;
    const dy = touch.clientY - touchY;
    if (Math.abs(dx) < 70 || Math.abs(dx) < Math.abs(dy) * 1.4) return;
    const index = activeBook.chapters.findIndex((chapter) => chapter.id === activeChapter);
    if (dx < 0 && activeBook.chapters[index + 1]) go(`/read/${activeBook.id}/${activeBook.chapters[index + 1].id}`);
    if (dx > 0 && activeBook.chapters[index - 1]) go(`/read/${activeBook.id}/${activeBook.chapters[index - 1].id}`);
  }, { passive: true });

  applyPrefs();
  if (!location.hash) location.hash = "#/";
  else route();
})();
