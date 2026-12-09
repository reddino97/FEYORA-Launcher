// FEYORA Launcher - Obsidian Kinetic Engine
// Full Gamepad & Keyboard Spatial Navigation, Marquee Horizontal Text Scroller,
// Dual-Layer Cinematic Backdrop with Opacity Crossfade,
// WinRT Spotify Media Sync, PC Telemetry.

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const CATS = [
  ['all', 'tab.games', 'sports_esports'],
  ['emu', 'tab.emu', 'sports_esports'],
  ['fav', 'tab.fav', 'favorite'],
  ['custom', 'tab.apps', 'widgets'],
  ['store', 'tab.store', 'shopping_bag']
];

let allGames = [];
let currentCat = 'all';
let selectedIndex = 0;
let modalOpen = null;          // null | 'cover' | 'details' | 'settings' | 'launch' | 'owned' | 'steam-setup' | 'emu-folder'
let focusEl = null;            // Element with current controller focus
let activeSelectId = null;      // Settings selector explicitly activated for editing
let prevFocus = null;          // Focus restoration element upon modal close
let toastTimer = null;
let launchTimers = [];
let launchAccepted = false;
let launchReturnTimer = null;
let steamSetupPollTimer = null;
let steamSetupSuccessTimer = null;
let discordSocialPollTimer = null;
let modalCloseTimer = null;
let idleTimer = null;
let idle = false;
let totalHours = 0;
let settings = { sfx: true, rumble: true, nick: 'Giocatore 1', platforms: { steam: true, epic: true }, theme: 'nexus', sgdb_enabled: false };

// Dual-layer backdrop crossfade tracker
let currentBackdropUrl = '';
let activeBackdropLayer = 'a';
let backdropSelectTimer = null;

// Track last focus positions inside zones for seamless return
let lastActionBtn = 'btn-play';
let lastWidgetBtn = 'sp-play';


// ---------------------------------------------------------------- Marquee Scroller Engine
function setMarqueeText(containerEl, text, shouldScroll = true) {
  if (!containerEl) return;
  containerEl.classList.add('marquee-box');

  let inner = containerEl.querySelector('.marquee-content');
  if (!inner) {
    inner = document.createElement('span');
    inner.className = 'marquee-content';
    containerEl.innerHTML = '';
    containerEl.appendChild(inner);
  } else {
    inner.classList.remove('scrolling');
    inner.style.removeProperty('--mq-distance');
    inner.style.removeProperty('--mq-duration');
  }

  inner.textContent = text || '';
  inner.title = text || '';

  requestAnimationFrame(() => {
    const cWidth = containerEl.clientWidth;
    const sWidth = inner.scrollWidth;
    const diff = sWidth - cWidth;

    if (diff > 8 && shouldScroll) {
      containerEl.classList.add('is-masked');
      const dist = diff + 20;
      const duration = Math.min(16, Math.max(5, Math.round(dist / 32) + 3));
      inner.style.setProperty('--mq-distance', `-${dist}px`);
      inner.style.setProperty('--mq-duration', `${duration}s`);
      inner.classList.add('scrolling');
    } else {
      containerEl.classList.remove('is-masked');
      inner.classList.remove('scrolling');
    }
  });
}

// ---------------------------------------------------------------- Dual-Layer Backdrop Crossfade
let backdropToken = 0;

// Sfondo del gioco: hero orizzontale se c'è; altrimenti il poster sfocato; altrimenti niente
function backdropFor(g) {
  if (!g) return { url: null };
  if (g.banner_url) return { url: g.banner_url };
  if (g.poster_url) return { url: g.poster_url, blur: true };
  return { url: null };
}

function cachedImageUrl(url, preset = 'cover') {
  if (!url) return url;
  if (/^\/covers\//i.test(String(url))) {
    const filename = String(url).slice('/covers/'.length).split(/[?#]/, 1)[0];
    return `/api/cache/user-image?preset=${encodeURIComponent(preset)}&filename=${encodeURIComponent(filename)}`;
  }
  if (!/^https?:\/\//i.test(String(url))) return url;
  return `/api/cache/image?preset=${encodeURIComponent(preset)}&url=${encodeURIComponent(url)}`;
}

function applyBackdrop(g) {
  const b = backdropFor(g);
  setBackdrop(b.url, { blur: !!b.blur });
}

function setBackdrop(url, opts = {}) {
  const key = url ? `${url}${opts.blur ? '|blur' : ''}` : '';
  if (key === currentBackdropUrl) return;
  currentBackdropUrl = key;

  const layerA = $('backdrop-layer-a');
  const layerB = $('backdrop-layer-b');
  if (!layerA || !layerB) return;
  const token = ++backdropToken;

  if (!url) {
    layerA.classList.remove('active');
    layerB.classList.remove('active');
    setTimeout(() => {
      if (token === backdropToken) {
        layerA.style.backgroundImage = 'none';
        layerB.style.backgroundImage = 'none';
      }
    }, 700);
    return;
  }

  const targetLayer = activeBackdropLayer === 'a' ? layerB : layerA;
  const oldLayer = activeBackdropLayer === 'a' ? layerA : layerB;

  const img = new Image();
  img.onload = () => {
    if (token !== backdropToken) return;   // nel frattempo hai cambiato gioco
    targetLayer.style.backgroundImage = `url("${img.src.replace(/"/g, '%22')}")`;
    targetLayer.classList.toggle('poster', !!opts.blur);
    targetLayer.classList.add('active');
    oldLayer.classList.remove('active');
    activeBackdropLayer = activeBackdropLayer === 'a' ? 'b' : 'a';
    // Rilascia il backdrop precedente dopo il crossfade per ridurre le immagini decodificate trattenute.
    setTimeout(() => {
      if (token === backdropToken && !oldLayer.classList.contains('active')) {
        oldLayer.style.backgroundImage = 'none';
      }
    }, 700);
  };
  img.dataset.cacheFallback = 'false';
  img.onerror = () => {
    if (token !== backdropToken) return;
    if (img.dataset.cacheFallback === 'false') {
      img.dataset.cacheFallback = 'true';
      img.src = url;
      return;
    }
    // immagine non disponibile: meglio nessuno sfondo che quello del gioco precedente
    layerA.classList.remove('active');
    layerB.classList.remove('active');
  };
  img.src = cachedImageUrl(url, 'background');
}

// ---------------------------------------------------------------- Utilities
const fmtSize = (b) => (!b ? t('hero.na') : `${(b / 1073741824).toFixed(1)} GB`);
const fmtHours = (h) => (!h ? t('time.new') : `${Number.isInteger(h) ? h : h.toFixed(1)}h`);
const fmtMMSS = (s) => { s = Math.max(0, Math.floor(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
function fmtLast(ts) {
  if (!ts) return t('time.never_launched');
  const d = Math.floor((Date.now() / 1000 - ts) / 86400);
  if (d <= 0) return t('time.today');
  if (d === 1) return t('time.yesterday');
  if (d < 30) return t('time.days_ago', { n: d });
  return t('time.months_ago', { n: Math.floor(d / 30) });
}

const sfx = (name) => { try { window.SFX && SFX[name] && SFX[name](); } catch (e) { /* audio off */ } };
const rumble = (kind) => { try { GamepadManager && GamepadManager[kind] && GamepadManager[kind](); } catch (e) { /* no gamepad */ } };
const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

const activeDownloads = new Map();
function downloadPost(url, body, title) {
  const operation = `${url}:${body?.platform || ''}`;
  if (activeDownloads.has(operation)) return activeDownloads.get(operation).then(response => response.clone());
  let tray = document.getElementById('download-tray');
  if (!tray) {
    tray = document.createElement('section');
    tray.id = 'download-tray';
    tray.setAttribute('aria-label', 'Download e installazioni');
    document.body.appendChild(tray);
  }
  const card = document.createElement('article');
  card.className = 'download-card';
  card.innerHTML = '<div class="download-heading"><span class="material-symbols-outlined">download</span><strong></strong><button type="button" aria-label="Chiudi notifica" hidden>×</button></div><div class="download-phase" role="status" aria-live="polite"></div><div class="download-track" role="progressbar" aria-valuemin="0" aria-valuemax="100"><div class="download-fill"></div></div><div class="download-detail"></div>';
  card.querySelector('strong').textContent = title;
  const phase = card.querySelector('.download-phase');
  const track = card.querySelector('.download-track');
  const fill = card.querySelector('.download-fill');
  const detail = card.querySelector('.download-detail');
  const close = card.querySelector('button');
  track.setAttribute('aria-label', title);
  close.onclick = () => card.remove();
  tray.appendChild(card);
  const phases = { preparing: 'Preparazione…', downloading: 'Download in corso', installing: 'Verifica / installazione…', complete: 'Operazione completata', error: 'Operazione non riuscita' };
  const bytes = value => `${(value / 1048576).toFixed(1)} MB`;
  function render(state) {
    const label = phases[state.phase] || phases.preparing;
    if (phase.textContent !== label) phase.textContent = label;
    const known = state.phase === 'downloading' && state.total > 0;
    const done = state.phase === 'complete';
    const percent = done ? 100 : known ? Math.min(100, Math.floor(state.received * 100 / state.total)) : null;
    card.classList.toggle('indeterminate', percent === null && state.phase !== 'error');
    card.classList.toggle('failed', state.phase === 'error');
    card.classList.toggle('complete', done);
    if (percent !== null) {
      track.setAttribute('aria-valuenow', String(percent));
      fill.style.width = `${percent}%`;
    } else {
      track.removeAttribute('aria-valuenow');
      fill.style.width = '';
    }
    detail.textContent = known ? `${percent}% · ${bytes(state.received)} / ${bytes(state.total)}`
      : state.phase === 'downloading' ? `${bytes(state.received)} scaricati` : '';
  }
  render({ phase: 'preparing' });
  const id = crypto.randomUUID();
  let finished = false;
  let timer;
  const poll = async () => {
    try {
      const response = await fetch(`/api/downloads/${id}`, { cache: 'no-store', signal: AbortSignal.timeout(3000) });
      if (response.ok && !finished) {
        const state = await response.json();
        if (!finished) render(state);
      }
    } catch (_) { /* The actual operation request remains the source of success/failure. */ }
    if (!finished) timer = setTimeout(poll, 500);
  };
  const pending = (async () => {
    timer = setTimeout(poll, 250);
    try {
      const response = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Feyora-Download': id }, body: JSON.stringify(body || {}) });
      finished = true;
      render({ phase: response.ok ? 'complete' : 'error' });
      if (!response.ok) {
        const error = await response.clone().json().catch(() => ({}));
        detail.textContent = error.detail || 'Riprova dall’azione originale.';
      } else setTimeout(() => card.remove(), 6000);
      return response;
    } catch (error) {
      finished = true;
      render({ phase: 'error' });
      detail.textContent = 'Connessione interrotta. Verifica lo stato prima di riprovare.';
      throw error;
    } finally {
      finished = true;
      clearTimeout(timer);
      close.hidden = false;
      activeDownloads.delete(operation);
    }
  })();
  activeDownloads.set(operation, pending);
  return pending.then(response => response.clone());
}

function openOnScreenKeyboard() {
  try {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.open_keyboard) {
      window.pywebview.api.open_keyboard();
    } else if (navigator.virtualKeyboard && navigator.virtualKeyboard.show) {
      navigator.virtualKeyboard.show();
    }
  } catch (e) { /* tastiera non disponibile fuori dall'app nativa */ }
}

function focusTextInput(input) {
  if (!input) return;
  input.focus();
  if (input.id === 'store-q') {
    showStoreKeyboard(true);
    return;
  }
  openOnScreenKeyboard();
}

let storeKeyboardOpen = false;
function showStoreKeyboard(open) {
  const keyboard = $('store-virtual-keyboard');
  if (!keyboard) return;
  storeKeyboardOpen = !!open;
  keyboard.classList.toggle('hidden', !storeKeyboardOpen);
  if (storeKeyboardOpen) {
    const first = keyboard.querySelector('.vk-key');
    if (first) setFocus(first);
  } else if (focusEl && focusEl.closest('#store-virtual-keyboard')) {
    setFocus($('store-q'));
  }
}

function initStoreKeyboard() {
  const keyboard = $('store-virtual-keyboard');
  if (!keyboard) return;
  const rows = [
    ['q','w','e','r','t','y','u','i','o','p'],
    ['a','s','d','f','g','h','j','k','l'],
    ['z','x','c','v','b','n','m'],
  ];
  rows.forEach((values, rowIndex) => {
    const row = keyboard.querySelector(`[data-vk-row="${rowIndex}"]`);
    values.forEach((value, colIndex) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'vk-key';
      button.dataset.row = String(rowIndex);
      button.dataset.col = String(colIndex);
      button.dataset.value = value;
      button.textContent = value;
      button.onclick = () => insertStoreKey(button.dataset.value);
      row.appendChild(button);
    });
  });
  const backspace = document.createElement('button');
  backspace.type = 'button';
  backspace.className = 'vk-key';
  backspace.dataset.row = '2';
  backspace.dataset.col = '7';
  backspace.dataset.action = 'backspace';
  backspace.textContent = '⌫';
  backspace.setAttribute('aria-label', 'Cancella carattere');
  backspace.onclick = () => insertStoreKey('', 'backspace');
  keyboard.querySelector('[data-vk-row="2"]').appendChild(backspace);

  const actions = keyboard.querySelector('[data-vk-row="3"]');
  [['123','toggle'], ['Spazio','space'], ['Pulisci','clear'], ['Cerca','search'], ['Chiudi','close']].forEach(([label, action], colIndex) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'vk-key';
    button.dataset.row = '3';
    button.dataset.col = String(colIndex);
    button.dataset.action = action;
    button.textContent = label;
    button.onclick = () => {
      if (action === 'toggle') {
        const numeric = keyboard.classList.toggle('vk-numbers');
        button.textContent = numeric ? 'ABC' : '123';
        const values = numeric
          ? ['1','2','3','4','5','6','7','8','9','0','-','_','=','+','(',')','[',']','{','}','!','?','.',',',';',':','/']
          : ['q','w','e','r','t','y','u','i','o','p','a','s','d','f','g','h','j','k','l','z','x','c','v','b','n','m'];
        keyboard.querySelectorAll('.vk-key[data-value]').forEach((key, i) => {
          if (values[i]) { key.dataset.value = values[i]; key.textContent = values[i]; }
        });
      } else if (action === 'search') {
        submitStoreSearch();
      } else if (action === 'close') showStoreKeyboard(false);
      else insertStoreKey('', action);
    };
    actions.appendChild(button);
  });
}

function insertStoreKey(value, action = '') {
  const input = $('store-q');
  if (action === 'clear') input.value = '';
  else if (action === 'space') input.value += ' ';
  else if (action === 'backspace') input.value = input.value.slice(0, -1);
  else input.value += value;
  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.focus();
}

function submitStoreSearch() {
  showStoreKeyboard(false);
  loadStore().then(() => {
    if (currentCat !== 'store' || storeKeyboardOpen) return;
    const first = document.querySelector('#store-grid .store-card');
    const open = $('sh-open');
    setFocus(first || (open.offsetParent !== null ? open : $('store-q')));
  });
}

function showToast(msg, icon = 'info', duration = 2500) {
  const t = $('toast');
  if (!t) return;
  t.innerHTML = `<span class="material-symbols-outlined text-[18px] text-primary-container">${icon}</span><span>${esc(msg)}</span>`;
  t.classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('on'), duration);
}

// ---------------------------------------------------------------- Artwork Loader
const artUrl = (g) => (g.is_custom_cover ? g.poster_url : (g.poster_url || g.banner_url));
const procArt = (g) => generateProceduralArt(g.art_style || 'waves', g.palette);

function setArt(el, g, url, position = null, preset = 'cover') {
  if (!el) return;
  if (getComputedStyle(el).position === 'static') el.style.position = 'relative';
  let h = el.querySelector(':scope > .art-holder');
  if (!h) {
    h = document.createElement('div');
    h.className = 'art-holder';
    h.style.cssText = 'position:absolute;inset:0';
    el.insertBefore(h, el.firstChild);
  }
  const loadToken = (h._loadToken || 0) + 1;
  h._loadToken = loadToken;
  h.innerHTML = '';
  if (!url) { h.innerHTML = procArt(g); return; }
  const img = new Image();
  img.alt = '';
  img.decoding = 'async';
  img.loading = el.closest('.game-card') ? 'lazy' : 'eager';
  img.style.objectFit = 'cover';
  const pos = position || g.cover_position || { x: 50, y: 50 };
  img.style.objectPosition = `${Number(pos.x ?? 50)}% ${Number(pos.y ?? 25)}%`;
  img.dataset.cacheFallback = 'false';
  img.onerror = () => {
    if (h._loadToken !== loadToken) return;
    if (img.dataset.cacheFallback === 'false') {
      img.dataset.cacheFallback = 'true';
      img.src = url;
      return;
    }
    h.innerHTML = procArt(g);
  };
  img.src = cachedImageUrl(url, preset);
  h.appendChild(img);
}

// ---------------------------------------------------------------- Filters & Carousel
const srcName = (g) => (g.source === 'Custom' ? t('hero.app') : (g.source === 'Emulator' ? (EMU_SYSTEMS[g.platform]?.[0] || g.platform_label || 'Emulatore') : g.source));
const isAppEntry = (g) => g.source === 'Custom' || g.source === 'Launcher';
const gameLibraryCount = () => allGames.filter((g) => !isAppEntry(g)).length;
const hasAddTile = () => currentCat === 'all' || currentCat === 'custom';
const hasLibraryTile = () => currentCat === 'all';

// Ordine: ultimo aperto per primo (mai alfabetico). A parita': aggiunti/installati piu' di recente, poi ordine di scansione.
function sortGames(list) {
  const mode = settings.sort || 'recent';
  const order = new Map(allGames.map((g, i) => [g.id, i]));
  const keyOf = (g) => (mode === 'hours' ? (g.hours || 0) : mode === 'added' ? (g.added_at || 0) : (g.last_played || 0));
  return list.slice().sort((a, b) => {
    let d = keyOf(b) - keyOf(a);
    if (d) return d;
    d = (b.added_at || 0) - (a.added_at || 0);
    if (d) return d;
    return order.get(a.id) - order.get(b.id);
  });
}

function getFilteredGames() {
  if (currentCat === 'store') return [];
  return sortGames(allGames.filter((g) => {
    if (g.source === 'Steam' && settings.platforms.steam === false) return false;
    if (g.source === 'Epic Games' && settings.platforms.epic === false) return false;
    if (currentCat === 'emu') return g.category === 'emu' || g.source === 'Emulator';
    if (currentCat === 'fav') return g.is_fav;
    if (currentCat === 'custom') return isAppEntry(g);
    if (currentCat === 'all' && isAppEntry(g)) return false;
    return true;
  }));
}
const curGame = () => currentCat === 'emu' ? (emuGames[emuSelectedIndex] || null) : (getFilteredGames()[selectedIndex] || null);

function renderCategories() {
  const nav = $('cats-nav');
  if (!nav) return;
  nav.innerHTML = '';
  CATS.filter(([id]) => id !== 'emu' || settings.show_emu !== false).forEach(([id, label, icon]) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.cat = id;
    const on = id === currentCat;
    b.className = 'tab px-space-lg py-space-xs rounded-full font-headline-sm text-headline-sm flex items-center gap-1.5 transition-all cursor-pointer ' +
      (on ? 'bg-primary-container text-on-primary-container shadow-[0_0_24px_rgb(var(--c-primary-container)/0.4)]' : 'text-on-surface-variant hover:text-on-surface');
    b.title = t(label);
    b.innerHTML = `<span class="material-symbols-outlined text-[18px]">${icon}</span><span class="${on ? '' : 'hidden min-[1500px]:inline'}">${t(label)}</span>`;
    b.onclick = () => setCategory(id);
    nav.appendChild(b);
  });
}

function setCategory(id) {
  if (id === 'emu' && settings.show_emu === false) id = 'all';
  if (id === currentCat) return;
  const wasStore = currentCat === 'store';
  const wasEmu = currentCat === 'emu';
  currentCat = id;
  syncBackgroundTasks();
  syncMusicScene();
  selectedIndex = 0;
  renderCategories();
  sfx('playTab');
  rumble('rumbleSoft');
  if (id === 'store') {
    if (wasEmu) showEmuPage(false);
    const search = $('store-q');
    if (search) search.value = '';
    storeState.tiles = [];
    showStorePage(true);
    loadStore();
    setFocus(document.querySelector('#cats-nav .tab[data-cat="store"]'));   // "giù" per entrare nella pagina
    return;
  }
  if (id === 'emu') {
    if (wasStore) { showStoreKeyboard(false); showStorePage(false); }
    showEmuPage(true);
    $('emu-config').classList.add('hidden');
    $('emu-grid').classList.remove('hidden');
    $('emu-manager-overview').classList.remove('hidden');
    Promise.all([refreshEmuStatus(), refreshEmuGames()]).then(() => focusEmuCard());
    return;
  }
  if (wasStore) {
    showStoreKeyboard(false);
    showStorePage(false);
  }
  if (wasEmu) {
    showEmuPage(false);
  }
  renderCarousel();
  focusCard();
}

function cycleCategory(delta) {
  const cats = CATS.filter(([id]) => id !== 'emu' || settings.show_emu !== false);
  const i = cats.findIndex((c) => c[0] === currentCat);
  setCategory(cats[(i + delta + cats.length) % cats.length][0]);
}

let carouselArtObserver = null;
const carouselArtReleaseTimers = new Map();

function ensureCarouselArt(card, game) {
  if (!card || !game || card.dataset.artLoaded === 'true') return;
  clearTimeout(carouselArtReleaseTimers.get(card));
  carouselArtReleaseTimers.delete(card);
  setArt(card.querySelector('.art'), game, artUrl(game));
  card.dataset.artLoaded = 'true';
}

function renderCarousel() {
  const games = getFilteredGames();
  const rail = $('carousel-rail');
  if (!rail) return;
  carouselArtObserver?.disconnect();
  carouselArtReleaseTimers.forEach(clearTimeout);
  carouselArtReleaseTimers.clear();
  rail.innerHTML = '';
  // Keep the track geometry stable; virtualize artwork rather than replacing
  // the entire row when the selection crosses a small mounted window.
  carouselArtObserver = new IntersectionObserver((entries) => {
    entries.forEach(({ target: card, isIntersecting }) => {
      clearTimeout(carouselArtReleaseTimers.get(card));
      carouselArtReleaseTimers.delete(card);
      const game = games[Number(card.dataset.index)];
      if (isIntersecting) {
        ensureCarouselArt(card, game);
      } else if (card.dataset.artLoaded === 'true') {
        carouselArtReleaseTimers.set(card, setTimeout(() => {
          carouselArtReleaseTimers.delete(card);
          if (!card.isConnected || card.classList.contains('sel')) return;
          card.querySelector('.art-holder')?.remove();
          card.dataset.artLoaded = 'false';
        }, 30000));
      }
    });
  }, { root: rail, rootMargin: '0px 100% 0px 100%' });

  const isEmpty = games.length === 0 && !hasAddTile() && !hasLibraryTile();
  $('carousel-empty').classList.toggle('hidden', !isEmpty);
  $('sort-label').textContent = t('sort.' + (settings.sort || 'recent'));
  const gamesCount = gameLibraryCount();
  $('header-games-count').textContent = `${gamesCount}`;
  $('lib-count-pill').textContent = `${gamesCount} ${t('lib.games')}`.toUpperCase();

  const lastIdx = games.length - (hasAddTile() ? 0 : 1) + (hasLibraryTile() ? 1 : 0);
  if (selectedIndex > lastIdx) selectedIndex = Math.max(0, lastIdx);

  const totalSlots = Math.max(0, lastIdx + 1);
  for (let idx = 0; idx < totalSlots; idx += 1) {
    if (idx >= games.length) {
      if (hasAddTile() && idx === games.length) rail.appendChild(buildAddTile());
      else if (hasLibraryTile()) rail.appendChild(buildLibraryTile());
      continue;
    }
    const g = games[idx];
    const c = document.createElement('div');
    c.className = 'game-card group rounded-lg';
    c.setAttribute('role', 'option');
    c.dataset.index = idx;
    c.innerHTML = `
      <div class="art flex-1 min-h-[180px]">
        ${g.is_fav ? '<span class="absolute top-2 right-2 z-10 w-7 h-7 rounded-full bg-surface-container-lowest/80 flex items-center justify-center text-error"><span class="material-symbols-outlined fill text-[16px]">favorite</span></span>' : ''}
      </div>`;

    // Mouse click and hover integration
    c.onclick = () => {
      if (idx === selectedIndex) openLaunch();
      else { selectGame(idx); setFocus(c, false); }
    };
    c.onmouseenter = () => {
      if (idx !== selectedIndex) {
        selectGame(idx, false);
      }
    };

    rail.appendChild(c);
    carouselArtObserver.observe(c);
  }

  selectGame(selectedIndex, false);
  rail.querySelector('.game-card.sel')?.scrollIntoView({ behavior: 'auto', inline: 'nearest', block: 'nearest' });
}

function selectGame(idx, announce = true) {
  const games = getFilteredGames();
  const maxIdx = games.length - (hasAddTile() ? 0 : 1) + (hasLibraryTile() ? 1 : 0);
  if (maxIdx < 0) {
    updateHero(null);
    return;
  }
  selectedIndex = Math.max(0, Math.min(maxIdx, idx));
  const isAdd = hasAddTile() && selectedIndex === games.length;
  const isLibrary = hasLibraryTile() && selectedIndex === games.length + (hasAddTile() ? 1 : 0);
  const g = games[selectedIndex] || null;

  let card = document.querySelector(`#carousel-rail .game-card[data-index="${selectedIndex}"]`);
  if (!card) return;
  ensureCarouselArt(card, g);
  const cards = document.querySelectorAll('#carousel-rail .game-card');
  cards.forEach((el) => {
    const i = Number(el.dataset.index);
    const isSel = i === selectedIndex;
    el.classList.toggle('sel', isSel);
    const ttlBox = el.querySelector('.card-title-box');
    if (ttlBox && games[i]) {
      // Marquee auto-scroll active ONLY for the selected card
      setMarqueeText(ttlBox, games[i].name, isSel);
    }
  });

  card = document.querySelector(`#carousel-rail .game-card[data-index="${selectedIndex}"]`);
  if (card) {
    if (focusEl && focusEl.classList.contains('game-card')) {
      setFocus(card, false);
    }
    // Hover selection must not move the track underneath the pointer.
    if (announce) {
      const rail = $('carousel-rail');
      const bounds = rail.getBoundingClientRect();
      const tile = card.getBoundingClientRect();
      rail.scrollTo({
        left: rail.scrollLeft + tile.left + tile.width / 2 - bounds.left - rail.clientWidth / 2,
        behavior: settings.reduce_motion || window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
      });
    }
  }

  if (announce) {
    sfx('playMove');
    rumble('rumbleSoft');
  }

  updateHero(g, isAdd, isLibrary, 160);
}

function updateHero(g, addMode = false, libraryMode = false, backdropDelay = 0) {
  const none = !g;
  const emuSetup = currentCat === 'emu' && addMode;

  // Horizontal scrolling marquee for Hero Title and Subtitle
  const titleBox = $('hero-title-box');
  const titleText = emuSetup ? 'AGGIUNGI EMULATORE' : (libraryMode ? t('owned.title').toUpperCase() : (addMode ? t('hero.add_title').toUpperCase() : (none ? t('hero.none').toUpperCase() : g.name)));
  setMarqueeText(titleBox, titleText, true);

  const subBox = $('hero-subtitle-box');
  const subText = emuSetup ? 'INSTALLA UN EMULATORE E AGGIUNGI LA CARTELLA DEI GIOCHI' : (libraryMode ? t('owned.tile_desc').toUpperCase() : (addMode ? t('hero.add_sub').toUpperCase() : (none ? t('hero.none_sub').toUpperCase() : `${srcName(g)}${g.is_fav ? ' · ' + t('hero.favorite').toUpperCase() : ''}`)));
  setMarqueeText(subBox, subText, true);

  const emuSpec = g && EMU_SYSTEMS[g.platform];
  const heroCategory = emuSetup ? 'EMU' : (currentCat === 'emu' && g ? (emuSpec?.[1] || g.platform_label || 'EMU') : (libraryMode ? t('owned.steam') : (addMode ? t('hero.add') : (none ? t('hero.empty') : (g.is_fav ? t('hero.favorite') : t('hero.installed'))))));
  $('hero-category-label').textContent = heroCategory.toUpperCase();
  $('hero-status-text').textContent = (addMode ? t('hero.new') : (none ? t('hero.na') : t('hero.ready'))).toUpperCase();
  $('hero-platform-text').textContent = currentCat === 'emu' ? (emuSpec?.[2] || (emuSetup ? 'EMULATORI' : '--')).toUpperCase() : (addMode ? t('hero.app').toUpperCase() : (none ? '--' : srcName(g).toUpperCase()));
  const customArtBadge = $('hero-custom-art-badge');
  if (addMode) {
    // Keep its previous layout footprint, but don't show a game's badge on an add tile.
    if (!customArtBadge.classList.contains('hidden')) customArtBadge.style.visibility = 'hidden';
    $('hero-specs').style.visibility = 'hidden';
  } else {
    customArtBadge.style.removeProperty('visibility');
    customArtBadge.classList.toggle('hidden', none || !g.is_custom_cover);
    $('hero-specs').style.removeProperty('visibility');
    $('hero-size-pill').lastElementChild.textContent = none ? '--' : fmtSize(g.size_bytes);
    $('hero-hours-pill').lastElementChild.textContent = none ? '--' : (g.hours ? t('time.played', { h: fmtHours(g.hours) }) : t('time.never_played'));
    $('hero-last-pill').lastElementChild.textContent = none ? '--' : fmtLast(g.last_played);
  }

  if (!addMode) {
    $('card-playtime').textContent = none ? '0h' : (g.hours ? fmtHours(g.hours) : '0h');
    const pct = !none && totalHours > 0 ? Math.min(100, Math.round((g.hours || 0) / totalHours * 100)) : 0;
    $('card-trophies-pct').textContent = `${pct}%`;
    $('card-trophies-bar').style.width = `${pct}%`;
    $('card-last-played').lastChild.textContent = ' ' + t('stats.last', { x: none ? '--' : fmtLast(g.last_played) });
    $('card-path-text').textContent = none ? '--' : (g.install_path || t('stats.managed'));
  }
  $('fav-icon').textContent = g && g.is_fav ? 'favorite' : 'favorite_border';
  $('fav-label').textContent = g && g.is_fav ? t('btn.unfav') : t('btn.fav');

  // Sfondo a tutto schermo che cambia col gioco (crossfade) + alone colorato dalla palette
  ['btn-cover', 'btn-fav', 'btn-details'].forEach((id) => {
    $(id).classList.toggle('hero-action-placeholder', addMode);
  });
  // Mantieni il riepilogo nel flusso anche sul tile "+": evita che la barra
  // della libreria salga quando il riepilogo non è disponibile.
  $('hero-stats').classList.toggle('is-add-placeholder', addMode);
  $('btn-play-label').textContent = currentCat === 'emu' ? (g ? 'AVVIA GIOCO' : 'GESTISCI EMULATORI') : (libraryMode ? t('owned.open').toUpperCase() : (addMode ? t('btn.add_app').toUpperCase() : (g && g.launcher_missing ? 'DOWNLOAD' : t('btn.play').toUpperCase())));
  clearTimeout(backdropSelectTimer);
  if (backdropDelay > 0) backdropSelectTimer = setTimeout(() => applyBackdrop(g), backdropDelay);
  else applyBackdrop(g);
  const glow = $('ambient-glow');
  if (glow) glow.style.backgroundColor = (g && g.palette && g.palette[2]) ? `${g.palette[2]}38` : '';
}

// ---------------------------------------------------------------- Favorites & Rescan
async function toggleFavorite() {
  const g = curGame();
  if (!g) return;
  g.is_fav = !g.is_fav;
  try {
    const r = await post('/api/favorite', { id: g.id, favorite: g.is_fav });
    if (!r.ok) throw new Error();
    sfx(g.is_fav ? 'playFavorite' : 'playBack');
    if (g.is_fav) rumble('rumbleSoft');
    showToast(t(g.is_fav ? 'toast.fav_on' : 'toast.fav_off', { name: g.name }), 'favorite');
    const keepId = g.id;
    if (currentCat === 'emu') {
      const i = emuGames.findIndex((game) => game.id === keepId);
      if (i >= 0) emuSelectedIndex = i;
      renderEmuGames();
      return;
    }
    renderCarousel();
    const i = getFilteredGames().findIndex((x) => x.id === keepId);
    if (i >= 0) selectGame(i, false);
  } catch (e) {
    g.is_fav = !g.is_fav;
    showToast(t('toast.fav_err'), 'error');
  }
}

async function rescanLibrary() {
  showToast(t('toast.scan'), 'refresh');
  sfx('playMove');
  try {
    const r = await post('/api/rescan');
    const d = await r.json();
    if (r.ok) {
      allGames = d.games || [];
      renderCarousel();
      showToast(t('toast.scan_done', { n: allGames.length }), 'check_circle');
      sfx('playSelect');
      rumble('rumbleHeavy');
    }
  } catch (e) {
    showToast(t('toast.scan_err'), 'error');
  }
}

// ---------------------------------------------------------------- Modals
const MODALS = {
  cover: 'm-cover', details: 'm-details', settings: 'm-settings', launch: 'launch', owned: 'owned-page', 'steam-setup': 'm-steam-setup', 'emu-folder': 'm-emu-folder', 'discord-social': 'm-discord-social', onboarding: 'first-run-onboarding'
};

const ONBOARDING_VERSION_KEY = 'feyora.first-run.version';
const ONBOARDING_COPY = {
  it: {
    eyebrow: 'PRIMA CONFIGURAZIONE', title: 'La tua esperienza, pronta al meglio.',
    intro: 'Installa il widget FEYORA per aprire i controlli rapidi mentre giochi, senza interrompere la partita.',
    widgetTitle: 'FEYORA su Game Bar', widgetDesc: 'Apri il Control Center mentre giochi, senza interrompere la partita.',
    install: 'Installa estensione Game Bar', installed: 'Estensione già installata', continue: 'Continua a FEYORA',
    hint: 'Potrai installarla o riprovare in seguito dalle Impostazioni di FEYORA.',
    ready: 'FEYORA è già pronta. Premi A per continuare.',
    waiting: 'Si è aperta la procedura di installazione. Completa i passaggi nella nuova finestra; controllo lo stato…',
    done: 'Installazione completata. FEYORA è pronta per Game Bar.',
    statusError: 'Non riesco a controllare lo stato adesso. Puoi comunque avviare l’installazione.',
    startError: 'Impossibile avviare l’installazione: '
  },
  en: {
    eyebrow: 'FIRST-TIME SETUP', title: 'Your gaming setup, ready to go.',
    intro: 'Install the FEYORA widget to open quick controls while you play without leaving your game.',
    widgetTitle: 'FEYORA on Game Bar', widgetDesc: 'Open Control Center while you play, without leaving your game.',
    install: 'Install Game Bar widget', installed: 'Widget already installed', continue: 'Continue to FEYORA',
    hint: 'You can install or retry later from FEYORA Settings.',
    ready: 'FEYORA is ready. Press A to continue.',
    waiting: 'The installer is open. Complete its steps in the new window; checking status…',
    done: 'Installation complete. FEYORA is ready for Game Bar.',
    statusError: 'Unable to check status right now. You can still start the installer.',
    startError: 'Unable to start the installer: '
  }
};

function onboardingText(key) {
  const lang = String(settings.lang || 'it').toLowerCase().startsWith('it') ? 'it' : 'en';
  return ONBOARDING_COPY[lang][key];
}

function setOnboardingLanguage() {
  const fields = {
    'first-run-eyebrow': 'eyebrow', 'first-run-title': 'title', 'first-run-desc': 'intro',
    'first-run-widget-title': 'widgetTitle', 'first-run-widget-desc': 'widgetDesc',
    'first-run-continue-label': 'continue', 'first-run-hint': 'hint'
  };
  Object.entries(fields).forEach(([id, key]) => { if ($(id)) $(id).textContent = onboardingText(key); });
  $('first-run-status').textContent = '';
}

async function refreshGamebarInstallStatus() {
  try {
    const response = await fetch('/api/system/gamebar-status');
    if (!response.ok) throw new Error('status');
    const status = await response.json();
    const widgetCard = $('first-run-widget-check')?.closest('.first-run-feature');
    widgetCard?.classList.toggle('installed', !!status.widget_installed);
    const allInstalled = !!status.widget_installed;
    const justInstalled = allInstalled && gamebarInstallStarted;
    if (allInstalled) gamebarInstallStarted = false;
    $('first-run-install').disabled = allInstalled || gamebarInstallStarted;
    $('first-run-install-label').textContent = allInstalled ? onboardingText('installed') : onboardingText('install');
    $('first-run-status').textContent = allInstalled ? onboardingText(justInstalled ? 'done' : 'ready') : gamebarInstallStarted ? onboardingText('waiting') : '';
    $('first-run-status').classList.remove('error');
    if (allInstalled && modalOpen === 'onboarding' && focusEl === $('first-run-install')) setFocus($('first-run-continue'));
    if (allInstalled && gamebarStatusTimer) { clearInterval(gamebarStatusTimer); gamebarStatusTimer = null; }
    return allInstalled;
  } catch (error) {
    $('first-run-status').textContent = onboardingText('statusError');
    $('first-run-status').classList.add('error');
    return false;
  }
}

function finishBootSequence(minimumDelay) {
  return new Promise((resolve) => {
    Promise.resolve(minimumDelay).then(() => {
      const screen = $('boot-screen');
      screen?.classList.add('boot-exit');
      setTimeout(() => {
        if (screen) screen.hidden = true;
        document.querySelectorAll('#carousel-rail .game-card').forEach((card, index) => {
          card.style.setProperty('--train-index', Math.min(index, 12));
          card.classList.add('train-arrive');
          setTimeout(() => card.classList.remove('train-arrive'), 1600);
        });
        resolve();
      }, 740);
    });
  });
}

function syncMusicScene() {
  if (!window.SFX) return;
  // Internal launcher views keep the ambience barely audible, while the
  // launch overlay is silent so it cannot compete with the game startup.
  const scene = modalOpen === 'launch'
    ? 'silent'
    : (modalOpen || currentCat === 'store' ? 'settings' : 'home');
  SFX.setMusicScene(scene);
}

function markActivity() {
  if (idle) {
    idle = false;
    document.documentElement.classList.remove('idle');
    if (window.SFX) SFX.setIdle(false);
  }
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => {
    idle = true;
    document.documentElement.classList.add('idle');
    if (window.SFX) SFX.setIdle(true);
  }, 45000);
}

function openModal(name) {
  clearTimeout(modalCloseTimer);
  modalCloseTimer = null;
  if (modalOpen) $(MODALS[modalOpen])?.classList.remove('closing');
  if (name === 'settings') renderSettings();
  if (name === 'discord-social') refreshDiscordSocial();
  prevFocus = focusEl;
  modalOpen = name;
  syncMusicScene();
  syncBackgroundTasks();
  $(MODALS[name]).classList.add('on');
  if (name === 'onboarding') {
    $('first-run-onboarding').setAttribute('aria-hidden', 'false');
    setOnboardingLanguage();
    refreshGamebarInstallStatus();
    if (gamebarStatusTimer) clearInterval(gamebarStatusTimer);
    gamebarStatusTimer = setInterval(refreshGamebarInstallStatus, 3500);
  }
  if (name === 'owned') $('owned-page').setAttribute('aria-hidden', 'false');
  const focusables = modalFocusables();
  setFocus(focusables[0] || null);
}

function closeModal(afterAnimation = false) {
  if (!modalOpen) return;
  if (modalOpen === 'owned' && $('owned-grid').contains(focusEl)) {
    ownedLibrarySelection = focusEl.dataset.store + ':' + focusEl.dataset.appid;
  }
  if (modalOpen === 'owned' && !afterAnimation) {
    if (modalCloseTimer) return;
    const page = $(MODALS[modalOpen]);
    page.classList.add('closing');
    modalCloseTimer = setTimeout(() => {
      modalCloseTimer = null;
      closeModal(true);
    }, 220);
    return;
  }
  if (modalOpen === 'steam-setup' && !afterAnimation) {
    if (modalCloseTimer) return;
    const overlay = $(MODALS[modalOpen]);
    overlay.classList.add('closing');
    modalCloseTimer = setTimeout(() => {
      modalCloseTimer = null;
      closeModal(true);
    }, 260);
    return;
  }
  clearTimeout(modalCloseTimer);
  modalCloseTimer = null;
  if (modalOpen === 'steam-setup') {
    clearTimeout(steamSetupSuccessTimer);
    steamSetupSuccessTimer = null;
    clearTimeout(steamSetupPollTimer);
    steamSetupPollTimer = null;
    post('/api/steam/setup/stop', {}).catch(() => {});
  }
  if (modalOpen === 'cover') {
    coverRequestToken++;
    coverArtworkData = null;
  }
  if (modalOpen === 'onboarding') {
    try { localStorage.setItem(ONBOARDING_VERSION_KEY, String(sysInfo?.version || 'unknown')); } catch (error) { /* storage can be disabled */ }
    if (gamebarStatusTimer) { clearInterval(gamebarStatusTimer); gamebarStatusTimer = null; }
    gamebarInstallStarted = false;
  }
  $(MODALS[modalOpen]).classList.remove('on', 'closing');
  if (modalOpen === 'owned') $('owned-page').setAttribute('aria-hidden', 'true');
  if (modalOpen === 'onboarding') $('first-run-onboarding').setAttribute('aria-hidden', 'true');
  if (modalOpen === 'launch') {
    launchTimers.forEach(clearTimeout);
    launchTimers = [];
    if (launchReturnTimer) {
      clearTimeout(launchReturnTimer);
      launchReturnTimer = null;
    }
  }
  const closed = modalOpen;
  if (closed === 'discord-social') {
    clearTimeout(discordSocialPollTimer);
    discordSocialPollTimer = null;
  }
  modalOpen = null;
  syncMusicScene();
  syncBackgroundTasks();
  sfx('playBack');
  rumble('rumbleSoft');

  if (prevFocus && document.body.contains(prevFocus) && prevFocus.offsetParent !== null) {
    setFocus(prevFocus);
  } else {
    focusCard();
  }
}

function returnToHome(foreground = true) {
  if (modalOpen) closeModal();
  if (currentCat !== 'all') setCategory('all');
  else focusCard();
  if (window.SFX) SFX.setForeground(foreground);
  syncMusicScene();
}

function closeLaunchAfterFocusLoss() {
  if (!launchAccepted || modalOpen !== 'launch' || launchReturnTimer) return;
  launchReturnTimer = setTimeout(() => {
    launchReturnTimer = null;
    if (launchAccepted && modalOpen === 'launch') {
      launchAccepted = false;
      returnToHome(false);
    }
  }, 30000);
}

function modalFocusables() {
  if (!modalOpen) return [];
  if (modalOpen === 'onboarding') return [$('first-run-install'), $('first-run-continue')].filter((e) => e && !e.disabled && e.offsetParent !== null);
  if (modalOpen === 'emu-folder') return [$('emu-folder-up'), ...Array.from(document.querySelectorAll('#emu-folder-list .emu-folder-entry')), $('emu-folder-use'), $('emu-folder-cancel')].filter((e) => e && !e.disabled && e.offsetParent !== null);
  if (modalOpen === 'steam-setup') return [$('steam-setup-key'), $('steam-setup-submit'), $('steam-setup-close')].filter((e) => e && e.offsetParent !== null);
  if (modalOpen === 'discord-social') return [$('discord-social-connect'), $('discord-social-refresh'), $('discord-social-open-app'), $('discord-social-close'), ...document.querySelectorAll('#discord-social-friends .discord-friend')].filter((e) => e && !e.disabled && e.offsetParent !== null);
  if (modalOpen === 'owned') return [$('owned-connect-accounts'), $('owned-close'), ...Array.from(document.querySelectorAll('#owned-grid .owned-game'))].filter((e) => e && e.offsetParent !== null);
  if (modalOpen === 'settings') {
    const cats = Array.from($('set-cats').children);
    const act = cats.find((b) => b.classList.contains('active')) || cats[0];
    return [act, ...cats.filter((b) => b !== act), ...setPrims(), $('st-close-top')].filter(e => e && !e.disabled && e.offsetParent !== null);
  }
  if (modalOpen === 'details') {
    return [
      $('md-play'), $('md-cover-btn'), $('md-dlc'), $('md-remove'), $('md-close'), $('md-close-top')
    ].filter((e) => e && e.offsetParent !== null);
  }

  if (modalOpen === 'cover') {
    return [
      $('cp-mode-cover'), $('cp-mode-background'),
      $('cp-browse-btn'), $('cp-reset-btn'),
      $('cp-position-x'), $('cp-position-y'),
      ...document.querySelectorAll('#cp-suggestions .cover-opt'),
      $('cp-url-in'), $('cp-apply-url-btn'), $('cp-close-btn')
    ].filter((e) => e && e.offsetParent !== null);
  }
  if (modalOpen === 'launch') {
    const c = $('lcancel');
    return [c.classList.contains('hidden') ? null : c].filter(Boolean);
  }
  return [];
}

// ---- Details Modal
function openDetails() {
  const g = curGame();
  if (!g) return;
  $('md-src').textContent = srcName(g).toUpperCase();
  setMarqueeText($('md-title-box'), g.name, true);
  $('md-id').textContent = g.id;
  $('md-size').textContent = fmtSize(g.size_bytes);
  $('md-last').textContent = fmtLast(g.last_played);
  $('md-hours').textContent = g.hours ? fmtHours(g.hours) : t('time.never_played');
  $('md-path').textContent = g.install_path || g.launch_cmd || '-';
  $('md-remove').classList.toggle('hidden', g.source !== 'Custom');
  $('md-dlc').classList.toggle('hidden', currentCat !== 'emu' || !g.id);
  $('md-dlc').textContent = 'Segna come DLC e nascondi';
  openModal('details');
  sfx('playSelect');
}

// ---- Artwork Modal (cover + background)
let coverMode = 'cover';
let coverPosition = { x: 50, y: 25 };
let coverPositionTimer = null;
let coverArtworkData = null;
let coverRequestToken = 0;

function renderCoverPosition() {
  const g = curGame();
  if (!g) return;
  g.cover_position = { x: Number(coverPosition.x), y: Number(coverPosition.y) };
  const x = $('cp-position-x');
  const y = $('cp-position-y');
  const xv = $('cp-position-x-value');
  const yv = $('cp-position-y-value');
  if (x) x.value = coverPosition.x;
  if (y) y.value = coverPosition.y;
  if (xv) xv.textContent = `${Math.round(coverPosition.x)}%`;
  if (yv) yv.textContent = `${Math.round(coverPosition.y)}%`;
  setArt($('cp-art'), g, g.poster_url, coverPosition);
  setArt($('cp-tile-art'), g, g.poster_url, coverPosition);
}

function scheduleCoverPositionSave() {
  renderCoverPosition();
  clearTimeout(coverPositionTimer);
  coverPositionTimer = setTimeout(async () => {
    const g = curGame();
    if (!g) return;
    try { await post('/api/game/cover/position', { id: g.id, x: coverPosition.x, y: coverPosition.y }); }
    catch (e) { /* la posizione resta visibile nella sessione */ }
    refreshKeepSelection();
  }, 220);
}

function nudgeCoverPosition(axis, delta) {
  if (coverMode !== 'cover') return;
  const key = axis === 'y' ? 'y' : 'x';
  coverPosition[key] = Math.max(0, Math.min(100, Number(coverPosition[key] || 0) + delta));
  scheduleCoverPositionSave();
  sfx('playMove');
}

function setCoverMode(mode, suggestions = null) {
  coverMode = mode === 'background' ? 'background' : 'cover';
  const bg = coverMode === 'background';
  $('cp-mode-cover').classList.toggle('active', !bg);
  $('cp-mode-background').classList.toggle('active', bg);
  $('cp-mode-cover').setAttribute('aria-selected', String(!bg));
  $('cp-mode-background').setAttribute('aria-selected', String(bg));
  $('cp-box').classList.toggle('background-mode', bg);
  $('cp-position-controls').classList.toggle('hidden', bg);
  $('cp-tile-preview-wrap').classList.toggle('hidden', bg);
  $('cp-format').textContent = bg ? 'Sfondo selezionato' : 'Copertina selezionata';
  $('cp-suggested-label').textContent = bg ? 'Sfondi suggeriti e ufficiali' : 'Copertine suggerite e ufficiali';
  $('cp-mode-help').textContent = bg
    ? 'Scegli un’immagine panoramica per lo sfondo del gioco. La scelta si salva subito.'
    : 'Scegli una copertina: la miniatura accanto mostra il ritaglio usato nella libreria. La scelta si salva subito.';
  if (suggestions) coverArtworkData = suggestions;
  const g = curGame();
  if (g) {
    setArt($('cp-art'), g, bg ? (g.banner_url || artUrl(g)) : g.poster_url, bg ? null : coverPosition, bg ? 'background' : 'cover');
    if (bg) setArt($('cp-tile-art'), g, g.poster_url, coverPosition);
    $('cp-status').textContent = bg
      ? (g.is_custom_background ? 'SFONDO PERSONALIZZATO' : 'SFONDO ATTUALE')
      : t(g.is_custom_cover ? 'cover.st_custom' : 'cover.st_default').toUpperCase();
  }
  if (coverArtworkData) renderArtworkSuggestions(coverArtworkData);
}

function renderArtworkSuggestions(data) {
  const grid = $('cp-suggestions');
  const focusedIndex = Array.from(grid.children).indexOf(focusEl);
  const list = coverMode === 'background' ? (data.background_suggestions || []) : (data.suggestions || []);
  const g = curGame();
  const activeUrl = g && (coverMode === 'background' ? (g.banner_url || artUrl(g)) : (g.poster_url || artUrl(g)));
  grid.setAttribute('aria-busy', 'false');
  grid.innerHTML = '';
  if (!list.length) {
    grid.innerHTML = '<div class="col-span-full p-3 text-on-surface-variant font-body-sm">' + esc(t('cover.none')) + '</div>';
    return;
  }
  list.forEach((s) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'cover-opt';
    const isCurrent = !!activeUrl && s.url === activeUrl;
    b.classList.toggle('is-current', isCurrent);
    b.title = s.title || '';
    b.setAttribute('aria-pressed', String(isCurrent));
    b.setAttribute('aria-label', `${s.title || 'Artwork'}${isCurrent ? ' · in uso' : ''}`);
    b.innerHTML = `<img src="${esc(cachedImageUrl(s.url, 'thumbnail'))}" alt="" loading="lazy"><span class="cover-opt-label">${esc(s.title || 'Artwork')}</span>`;
    const image = b.querySelector('img');
    image.dataset.originalSrc = s.url;
    image.dataset.cacheFallback = 'false';
    image.onerror = () => {
      if (image.dataset.cacheFallback === 'false') {
        image.dataset.cacheFallback = 'true';
        image.src = image.dataset.originalSrc;
      } else b.remove();
    };
    b.onclick = () => applyArtwork((curGame() || {}).id, s.url, coverMode);
    grid.appendChild(b);
  });
  if (focusedIndex >= 0) setFocus(grid.children[Math.min(focusedIndex, grid.children.length - 1)] || $('cp-browse-btn'));
}

async function openCoverModal() {
  const g = curGame();
  if (!g) return;
  const requestToken = ++coverRequestToken;
  coverArtworkData = null;
  coverMode = 'cover';
  const savedPosition = g.cover_position || { x: 50, y: 25 };
  coverPosition = { x: Number(savedPosition.x ?? 50), y: Number(savedPosition.y ?? 25) };
  setMarqueeText($('cp-title-box'), `${t('btn.cover')}: ${g.name}`, true);
  $('cp-status').textContent = t(g.is_custom_cover ? 'cover.st_custom' : 'cover.st_default').toUpperCase();
  $('cp-badge').textContent = srcName(g).toUpperCase();
  $('cp-label').textContent = g.name;
  $('cp-url-in').value = '';
  renderCoverPosition();
  setCoverMode('cover');

  const grid = $('cp-suggestions');
  grid.setAttribute('aria-busy', 'true');
  grid.innerHTML = '<div class="col-span-full p-3 text-on-surface-variant font-body-sm">' + esc(t('cover.loading')) + '</div>';
  $('cp-mode-cover').onclick = () => setCoverMode('cover', coverArtworkData);
  $('cp-mode-background').onclick = () => setCoverMode('background', coverArtworkData);
  openModal('cover');
  sfx('playSelect');

  try {
    const r = await fetch(`/api/game/covers?id=${encodeURIComponent(g.id)}`);
    const d = await r.json();
    if (requestToken !== coverRequestToken || modalOpen !== 'cover') return;
    coverArtworkData = d;
    renderArtworkSuggestions(d);
  } catch (e) {
    if (requestToken !== coverRequestToken || modalOpen !== 'cover') return;
    grid.setAttribute('aria-busy', 'false');
    grid.innerHTML = '<div class="col-span-full p-3 text-error font-body-sm">' + esc(t('cover.error')) + '</div>';
  }
}

async function applyArtwork(id, url, mode = coverMode) {
  if (!url) return;
  const background = mode === 'background';
  try {
    const r = await post(background ? '/api/game/background' : '/api/game/cover', background
      ? { id, background_url: url }
      : { id, cover_url: url });
    if (!r.ok) throw new Error();
    const g = allGames.find((x) => x.id === id) || emuGames.find((x) => x.id === id);
    if (g) {
      if (background) {
        g.banner_url = url;
        g.is_custom_background = true;
        updateHero(g);
      } else {
        g.poster_url = url;
        g.is_custom_cover = true;
        g.cover_position = { ...coverPosition };
      }
      setArt($('cp-art'), g, url, background ? null : coverPosition, background ? 'background' : 'cover');
      if (!background) setArt($('cp-tile-art'), g, url, coverPosition);
      if (currentCat === 'emu') {
        updateEmuCardArt(g);
        if (curGame() && curGame().id === id) updateHero(g);
      }
    }
    if (coverArtworkData) renderArtworkSuggestions(coverArtworkData);
    $('cp-status').textContent = background ? 'SFONDO PERSONALIZZATO' : t('cover.st_custom').toUpperCase();
    refreshKeepSelection();
    showToast(background ? 'Sfondo aggiornato' : t('toast.cover_ok'), 'check_circle');
    sfx('playSelect');
  } catch (e) {
    showToast(background ? 'Errore salvataggio sfondo' : t('toast.cover_err'), 'error');
  }
}

function applyCover(id, url) { return applyArtwork(id, url, 'cover'); }

async function browseArtwork() {
  const g = curGame();
  if (!g) return;
  const background = coverMode === 'background';
  showToast(t('toast.file_open'), 'folder_open');
  try {
    const r = await post('/api/game/cover/browse', { id: g.id, kind: background ? 'background' : 'cover' });
    const d = await r.json();
    const url = background ? d.background_url : d.cover_url;
    if (r.ok && d.status === 'ok' && url) {
      if (background) { g.banner_url = url; g.is_custom_background = true; updateHero(g); }
      else { g.poster_url = url; g.is_custom_cover = true; }
      setArt($('cp-art'), g, url, background ? null : coverPosition, background ? 'background' : 'cover');
      if (!background) setArt($('cp-tile-art'), g, url, coverPosition);
      if (currentCat === 'emu') {
        updateEmuCardArt(g);
        if (curGame() && curGame().id === g.id) updateHero(g);
      }
      if (coverArtworkData) renderArtworkSuggestions(coverArtworkData);
      $('cp-status').textContent = background ? 'SFONDO PERSONALIZZATO' : t('cover.st_custom').toUpperCase();
      refreshKeepSelection();
      showToast(t('toast.file_ok'), 'check_circle');
      sfx('playSelect');
    }
  } catch (e) {
    showToast(t('toast.file_err'), 'error');
  }
}

function browseCover() { return browseArtwork(); }

async function resetArtwork() {
  const g = curGame();
  if (!g) return;
  const background = coverMode === 'background';
  try {
    const r = await post(background ? '/api/game/background/reset' : '/api/game/cover/reset', { id: g.id });
    const d = await r.json();
    if (!r.ok) throw new Error();
    if (background) {
      g.is_custom_background = false;
      g.banner_url = d.default_background || null;
      updateHero(g);
      setArt($('cp-art'), g, g.banner_url || artUrl(g), null, 'background');
      $('cp-status').textContent = 'SFONDO ATTUALE';
    } else {
      g.is_custom_cover = false;
      g.cover_position = { x: 50, y: 25 };
      g.poster_url = d.default_cover || (g.appid ? `https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/${g.appid}/library_600x900.jpg` : null);
      coverPosition = { x: 50, y: 25 };
      renderCoverPosition();
      setArt($('cp-art'), g, g.poster_url, coverPosition);
      setArt($('cp-tile-art'), g, g.poster_url, coverPosition);
      $('cp-status').textContent = t('cover.st_default').toUpperCase();
    }
    if (currentCat === 'emu') {
      updateEmuCardArt(g);
      if (curGame() && curGame().id === g.id) updateHero(g);
    }
    if (coverArtworkData) renderArtworkSuggestions(coverArtworkData);
    refreshKeepSelection();
    showToast(background ? 'Sfondo predefinito ripristinato' : t('toast.cover_reset'), 'refresh');
    sfx('playSelect');
  } catch (e) {
    showToast(background ? 'Errore ripristino sfondo' : t('toast.cover_reset_err'), 'error');
  }
}

function resetCover() { return resetArtwork(); }

function refreshKeepSelection() {
  const cur = curGame();
  const id = cur ? cur.id : null;
  const keepFocus = focusEl;
  if (currentCat === 'emu') {
    const index = emuGames.findIndex((game) => game.id === id);
    if (index >= 0) emuSelectedIndex = index;
    renderEmuGames();
    if (keepFocus && document.body.contains(keepFocus)) setFocus(keepFocus);
    return;
  }
  renderCarousel();
  const i = getFilteredGames().findIndex((x) => x.id === id);
  if (i >= 0) selectGame(i, false);
  if (keepFocus && document.body.contains(keepFocus)) setFocus(keepFocus);
}

// ---- Launch Game Modal
async function openLaunch() {
  if (currentCat !== 'store' && hasAddTile() && selectedIndex === getFilteredGames().length) { addCustomApp(); return; }
  const g = curGame();
  if (!g || modalOpen === 'launch') return;
  launchAccepted = false;
  if (modalOpen) {
    $(MODALS[modalOpen]).classList.remove('on');
    focusEl = prevFocus;
    modalOpen = null;
  }
  setArt($('lcover'), g, g.poster_url || artUrl(g));
  const launchArt = g.banner_url || g.poster_url || artUrl(g);
  const launchBg = $('launch-bg');
  if (launchBg) launchBg.style.backgroundImage = launchArt ? `url("${cachedImageUrl(launchArt, 'background').replace(/"/g, '%22')}")` : 'none';
  $('ltitle').textContent = g.name;
  $('lbar').style.width = '0%';
  $('lcancel').classList.remove('hidden');
  $('lstatus').textContent = t('launch.check');
  openModal('launch');
  sfx('playLaunch');
  rumble('rumbleHeavy');

  launchTimers.forEach(clearTimeout);
  launchTimers = [
    setTimeout(() => {
      $('lbar').style.width = '35%';
      $('lstatus').textContent = g.launcher_missing ? 'Apertura del download ufficiale…' : (g.source === 'Steam' ? t('launch.steam') : (g.source === 'Custom' ? t('launch.prep') : t('launch.epic')));
    }, 350),
    setTimeout(() => {
      $('lbar').style.width = '75%';
      $('lstatus').textContent = t('launch.starting', { name: g.name });
    }, 1000),
    setTimeout(async () => {
      $('lbar').style.width = '100%';
      try {
        const r = g.launcher_missing
          ? await post('/api/launcher/install', { launcher: g.launcher_key })
          : await post('/api/launch', { id: g.id });
        const d = await r.json();
        $('lstatus').textContent = r.ok
          ? (g.launcher_missing ? 'Download ufficiale aperto.' : t('launch.running', { name: g.name }))
          : t('launch.err', { e: d.detail || t('launch.fail') });
        if (r.ok) {
          if (window.SFX && !g.launcher_missing) SFX.setForeground(false);
          showToast(g.launcher_missing ? 'Download ufficiale aperto' : t('toast.launched', { name: g.name }), g.launcher_missing ? 'download' : 'play_arrow');
          rumble('rumbleSoft');
          if (!g.launcher_missing) {
            // Windows ha accettato il comando, ma il gioco potrebbe non essere
            // ancora visibile. Chiudiamo il modal quando FEYORA perde il focus.
            launchAccepted = true;
            // Il gioco può aver preso il focus prima che la risposta API arrivi.
            if (document.visibilityState === 'hidden' || !document.hasFocus()) {
              closeLaunchAfterFocusLoss();
            }
          }
        }
      } catch (e) {
        $('lstatus').textContent = t('launch.conn', { e: e.message });
      }
      $('lcancel').classList.add('hidden');
    }, 1800)
  ];
}

// ---- Settings
async function quitApp() {
  try { await post('/api/quit'); } catch (e) { /* server closing */ }
  try { await window.pywebview.api.close(); } catch (e) { window.close(); }
}

async function toggleFullscreen() {
  try { await window.pywebview.api.toggle_fullscreen(); }
  catch (e) {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen();
  }
}

// ---------------------------------------------------------------- Focus & Spatial Navigation
// Navigate by actual geometry, including responsive grids and wrapped actions.
function moveSpatialFocus(elements, dir) {
  const list = elements.filter(el => el && el.isConnected && !el.disabled && el.offsetParent !== null);
  if (!list.includes(focusEl)) { setFocus(list[0]); return; }
  const origin = focusEl.getBoundingClientRect();
  const horizontal = dir === 'left' || dir === 'right';
  const cx = origin.left + origin.width / 2, cy = origin.top + origin.height / 2;
  let best = null, score = Infinity;
  for (const el of list) {
    if (el === focusEl) continue;
    const r = el.getBoundingClientRect();
    const dx = r.left + r.width / 2 - cx, dy = r.top + r.height / 2 - cy;
    const forward = dir === 'left' ? -dx : dir === 'right' ? dx : dir === 'up' ? -dy : dy;
    if (forward <= 1) continue;
    const overlap = horizontal ? r.bottom > origin.top && r.top < origin.bottom : r.right > origin.left && r.left < origin.right;
    const distance = forward + (horizontal ? Math.abs(dy) : Math.abs(dx)) * 2 + (overlap ? 0 : 10000);
    if (distance < score) { score = distance; best = el; }
  }
  if (best) { setFocus(best); sfx('playMove'); }
}

function setFocus(el, scroll = true) {
  if (!el || !el.isConnected || el.disabled || el.offsetParent === null || getComputedStyle(el).visibility === 'hidden') return;
  const nextRow = el.closest ? el.closest('[data-row]') : null;
  if (activeSelectId && nextRow?.dataset.row !== activeSelectId) clearActiveSelect();
  document.querySelectorAll('.focused').forEach((e) => e.classList.remove('focused'));
  focusEl = el;
  el.classList.add('focused');
  if (scroll) el.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'auto' });

  const storeCard = el.classList.contains('store-card') ? el : (el.closest && el.closest('.store-card'));
  if (storeCard) {
    const t = storeState.tiles[Number(storeCard.dataset.i)];
    if (t && t !== storeSpot) setStoreSpotlight(t);
  }

  // Update last tracked positions
  if (['btn-play', 'btn-cover', 'btn-fav', 'btn-details'].includes(el.id)) {
    lastActionBtn = el.id;
  }
  if (['sp-prev', 'sp-play', 'sp-next', 'sp-open', 'dc-open', 'br-open'].includes(el.id)) {
    lastWidgetBtn = el.id;
  }
}

function focusCard() {
  if (currentCat === 'store') {
    const f = $('store-q');
    setFocus(f);
    return f;
  }
  const sel = document.querySelector('.game-card.sel') || $('empty-rescan-btn') || $('btn-play');
  setFocus(sel);
  return sel;
}

// Identify current home zone
function getHomeZone() {
  if (!focusEl) return 'carousel';
  if (focusEl.closest && focusEl.closest('#emu-page')) return 'emu';
  if (focusEl.closest && focusEl.closest('#store-page')) return 'store';
  if (focusEl.id === 'avbtn' || focusEl.classList.contains('tab') || focusEl.id === 'fsbtn' || focusEl.id === 'setbtn') {
    return 'header';
  }
  if (['btn-play', 'btn-cover', 'btn-fav', 'btn-details'].includes(focusEl.id)) {
    return 'actions';
  }
  if (focusEl.classList.contains('game-card') || focusEl.id === 'empty-rescan-btn') {
    return 'carousel';
  }
  if (['sp-prev', 'sp-play', 'sp-next', 'sp-open', 'dc-open', 'br-open'].includes(focusEl.id)) {
    return 'widgets';
  }
  return 'carousel';
}

function getHeaderElements() {
  const tabs = Array.from(document.querySelectorAll('#cats-nav .tab'));
  return [$('avbtn'), ...tabs, $('fsbtn'), $('setbtn')].filter((e) => e && e.offsetParent !== null);
}

function getActionElements() {
  return [$('btn-play'), $('btn-cover'), $('btn-fav'), $('btn-details')].filter((e) => e && !e.disabled && e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden');
}

function getWidgetElements() {
  const spButtons = [$('sp-prev'), $('sp-play'), $('sp-next'), $('sp-open')];
  return [...spButtons, $('dc-open'), $('br-open')].filter((e) => e && e.offsetParent !== null);
}

// Deterministic Zone Navigation Engine for Home Screen
function navigateHome(dir) {
  const zone = getHomeZone();

  if (zone === 'header') {
    const list = getHeaderElements();
    const idx = list.indexOf(focusEl);
    if (dir === 'left') {
      const next = idx > 0 ? list[idx - 1] : list[list.length - 1];
      setFocus(next);
      sfx('playMove');
    } else if (dir === 'right') {
      const next = idx < list.length - 1 ? list[idx + 1] : list[0];
      setFocus(next);
      sfx('playMove');
    } else if (dir === 'down') {
      if (currentCat === 'store') { focusCard(); sfx('playMove'); return; }
      if (currentCat === 'emu') {
        if (!$('emu-config').classList.contains('hidden')) {
          setFocus($('emu-manager-grid').querySelector('.emu-manager-action') || $('emu-config-close'));
        } else focusEmuCard();
        sfx('playMove');
        return;
      }
      // Down from Header lands on Action Zone
      const target = getActionElements().find(el => el.id === lastActionBtn) || $('btn-play');
      setFocus(target);
      sfx('playMove');
    }
    return;
  }

  if (zone === 'store') {
    navigateStore(dir);
    return;
  }
  if (zone === 'emu') {
    const managerControls = Array.from(document.querySelectorAll('#emu-config [data-f]')).filter((el) => el.offsetParent !== null);
    if (managerControls.includes(focusEl)) {
      const current = focusEl.getBoundingClientRect();
      const cx = current.left + current.width / 2;
      const cy = current.top + current.height / 2;
      let next = null;
      let bestScore = Infinity;
      managerControls.forEach((candidate) => {
        if (candidate === focusEl) return;
        const rect = candidate.getBoundingClientRect();
        const dx = rect.left + rect.width / 2 - cx;
        const dy = rect.top + rect.height / 2 - cy;
        const primary = dir === 'left' ? -dx : dir === 'right' ? dx : dir === 'up' ? -dy : dy;
        if (primary <= 1) return;
        const secondary = dir === 'left' || dir === 'right' ? Math.abs(dy) : Math.abs(dx);
        const score = primary + secondary * 1.8;
        if (score < bestScore) { bestScore = score; next = candidate; }
      });
      if (next) { setFocus(next); sfx('playMove'); }
      else if (dir === 'up') { setFocus($('emu-config-close')); sfx('playMove'); }
      return;
    }
    const cards = Array.from(document.querySelectorAll('#emu-grid .emu-library-card'));
    const index = cards.indexOf(focusEl);
    if (index >= 0) {
      let target = index;
      if (dir === 'left' && index > 0) target--;
      else if (dir === 'right' && index < cards.length - 1) target++;
      else if (dir === 'up') { setFocus($('btn-play')); sfx('playMove'); return; }
      else if (dir === 'down') { setFocus(getWidgetElements()[0]); return; }
      else return;
      emuSelectedIndex = target;
      cards.forEach((card, cardIndex) => card.classList.toggle('sel', cardIndex === target));
      updateHero(emuGames[target] || null, target >= emuGames.length);
      setFocus(cards[target]);
    } else if (focusEl.closest && focusEl.closest('#emu-config')) {
      const controls = Array.from(document.querySelectorAll('#emu-config [data-f]')).filter((el) => el.offsetParent !== null);
      const controlIndex = controls.indexOf(focusEl);
      if ((dir === 'left' || dir === 'up') && controlIndex > 0) setFocus(controls[controlIndex - 1]);
      else if ((dir === 'right' || dir === 'down') && controlIndex < controls.length - 1) setFocus(controls[controlIndex + 1]);
      else if (dir === 'up' && controlIndex <= 0) setFocus($('emu-config-close'));
      else return;
    } else if (dir === 'up') { setFocus(document.querySelector('#cats-nav .tab[data-cat="emu"]')); }
    else return;
    sfx('playMove');
    return;
  }
  if (zone === 'actions') {
    const list = getActionElements();
    const idx = list.indexOf(focusEl);
    if (dir === 'left') {
      if (idx > 0) { setFocus(list[idx - 1]); sfx('playMove'); }
    } else if (dir === 'right') {
      if (idx < list.length - 1) { setFocus(list[idx + 1]); sfx('playMove'); }
    } else if (dir === 'up') {
      // Up from Action Zone lands on Header Zone (active category tab)
      const curTab = document.querySelector(`#cats-nav .tab[data-cat="${currentCat}"]`) || $('cats-nav').firstElementChild || $('avbtn');
      setFocus(curTab);
      sfx('playMove');
    } else if (dir === 'down') {
      // Down from Action Zone lands on Carousel
      if (currentCat === 'emu') focusEmuCard(); else focusCard();
      sfx('playMove');
    }
    return;
  }

  if (zone === 'carousel') {
    if (dir === 'left') {
      selectGame(Math.max(0, selectedIndex - 1));
    } else if (dir === 'right') {
      selectGame(selectedIndex + 1);
    } else if (dir === 'up') {
      // Up from Carousel lands on Action Zone
      const target = getActionElements().find(el => el.id === lastActionBtn) || $('btn-play');
      setFocus(target);
      sfx('playMove');
    } else if (dir === 'down') {
      // Down from Carousel lands on Widgets Zone
      const target = getWidgetElements().find(el => el.id === lastWidgetBtn) || getWidgetElements()[0];
      setFocus(target);
      sfx('playMove');
    }
    return;
  }

  if (zone === 'widgets') {
    const list = getWidgetElements();
    const idx = list.indexOf(focusEl);
    if (dir === 'left') {
      if (idx > 0) { setFocus(list[idx - 1]); sfx('playMove'); }
    } else if (dir === 'right') {
      if (idx < list.length - 1) { setFocus(list[idx + 1]); sfx('playMove'); }
    } else if (dir === 'up') {
      // Up from Widgets lands back on Carousel
      if (currentCat === 'emu') focusEmuCard(); else focusCard();
      sfx('playMove');
    }
    return;
  }
}

// Modal Focus Navigation
function navigateModal(dir) {
  const list = modalFocusables();
  if (!list.length) return;
  const idx = list.indexOf(focusEl);

  if (modalOpen === 'discord-social') {
    const friends = list.filter(el => el.classList.contains('discord-friend'));
    const controls = list.filter(el => !el.classList.contains('discord-friend'));
    const friendIndex = friends.indexOf(focusEl);
    let next = null;
    if (idx < 0) next = controls[0];
    else if (friendIndex >= 0) {
      if (dir === 'up') next = friends[friendIndex - 1] || controls[0];
      if (dir === 'down') next = friends[friendIndex + 1];
    } else {
      const controlIndex = controls.indexOf(focusEl);
      if (dir === 'down') next = friends[0];
      if (dir === 'up') next = $('discord-social-close');
      if (dir === 'left') next = controls[controlIndex - 1];
      if (dir === 'right') next = controls[controlIndex + 1];
    }
    if (next && next !== focusEl) { setFocus(next); sfx('playMove'); }
    return;
  }

  if (modalOpen === 'settings') {
    navigateSettings(dir);
    return;
  }

  if (modalOpen === 'emu-folder') {
    const entries = Array.from(document.querySelectorAll('#emu-folder-list .emu-folder-entry'));
    const topControls = [$('emu-folder-up'), $('emu-folder-use'), $('emu-folder-cancel')]
      .filter((el) => el && !el.disabled && el.offsetParent !== null);
    if (topControls.includes(focusEl)) {
      const index = topControls.indexOf(focusEl);
      if (dir === 'left' && index > 0) setFocus(topControls[index - 1]);
      else if (dir === 'right' && index < topControls.length - 1) setFocus(topControls[index + 1]);
      else if (dir === 'down' && entries.length) setFocus(entries[0]);
      else return;
      sfx('playMove');
      return;
    }
    const currentIndex = entries.indexOf(focusEl);
    if (currentIndex >= 0) {
      const current = entries[currentIndex].getBoundingClientRect();
      const cx = current.left + current.width / 2;
      const cy = current.top + current.height / 2;
      let next = null;
      let bestScore = Infinity;
      entries.forEach((candidate, candidateIndex) => {
        if (candidateIndex === currentIndex) return;
        const rect = candidate.getBoundingClientRect();
        const dx = rect.left + rect.width / 2 - cx;
        const dy = rect.top + rect.height / 2 - cy;
        const primary = dir === 'left' ? -dx : dir === 'right' ? dx : dir === 'up' ? -dy : dy;
        if (primary <= 1) return;
        const secondary = dir === 'left' || dir === 'right' ? Math.abs(dy) : Math.abs(dx);
        const score = primary + secondary * 1.65;
        if (score < bestScore) { bestScore = score; next = candidate; }
      });
      if (next) setFocus(next);
      else if (dir === 'up') setFocus($('emu-folder-use'));
      else if (dir === 'down') setFocus($('emu-folder-cancel'));
      if (next || dir === 'up' || dir === 'down') sfx('playMove');
      return;
    }
    setFocus(entries[0] || $('emu-folder-use'));
    return;
  }

  if (modalOpen === 'details') { moveSpatialFocus(list, dir); return; }

  if (modalOpen === 'owned') {
    const games = Array.from(document.querySelectorAll('#owned-grid .owned-game'));
    const connect = $('owned-connect-accounts');
    const back = $('owned-close');
    if (focusEl === connect || focusEl === back) {
      if (dir === 'left' && focusEl === back) setFocus(connect);
      else if (dir === 'right' && focusEl === connect) setFocus(back);
      else if (dir === 'down' && games.length) setFocus(games[0]);
      return;
    }
    const index = games.indexOf(focusEl);
    if (index < 0) { setFocus(connect); return; }
    const current = games[index].getBoundingClientRect();
    const cx = current.left + current.width / 2;
    const cy = current.top + current.height / 2;
    let next = null;
    let bestScore = Infinity;
    games.forEach((candidate, candidateIndex) => {
      if (candidateIndex === index) return;
      const rect = candidate.getBoundingClientRect();
      const dx = rect.left + rect.width / 2 - cx;
      const dy = rect.top + rect.height / 2 - cy;
      if ((dir === 'left' || dir === 'right') && Math.abs(dy) > current.height * 0.35) return;
      const primary = dir === 'left' ? -dx : dir === 'right' ? dx : dir === 'up' ? -dy : dy;
      if (primary <= 1) return;
      const secondary = dir === 'left' || dir === 'right' ? Math.abs(dy) : Math.abs(dx);
      const score = primary + secondary * 1.8;
      if (score < bestScore) { bestScore = score; next = candidate; }
    });
    if (next) setFocus(next);
    else if (dir === 'up') setFocus(connect);
    return;
  }

  if (modalOpen === 'cover') {
    if (focusEl?.matches('input[type="range"]') && (dir === 'left' || dir === 'right')) {
      nudgeCoverPosition(focusEl.id === 'cp-position-y' ? 'y' : 'x', dir === 'left' ? -5 : 5);
      return;
    }
    moveSpatialFocus(list, dir);
    return;
  }
  // Generic fallback for any other modal
  if (dir === 'left' || dir === 'up') {
    const next = idx > 0 ? list[idx - 1] : list[list.length - 1];
    setFocus(next); sfx('playMove');
  } else if (dir === 'right' || dir === 'down') {
    const next = idx < list.length - 1 ? list[idx + 1] : list[0];
    setFocus(next); sfx('playMove');
  }
}

function activate() {
  const el = focusEl;
  if (!el) return;
  if (el.disabled) return;
  if (el.tagName === 'INPUT') { if (el.type !== 'range') focusTextInput(el); return; }
  if (el.id === 'add-tile') { addCustomApp(); return; }
  if (el.id === 'library-tile') { openOwnedLibrary(); return; }
  if (el.id === 'emu-add-tile') { openEmuConfiguration(); return; }
  if (el.classList.contains('emu-game-card')) { launchEmuGame(el.dataset.path, el.dataset.name, el.dataset.platform); return; }
  if (el.classList.contains('owned-game')) { installOwnedGame(el.dataset.appid, el.dataset.name, el.dataset.store); return; }
  if (el.classList.contains('set-cat')) { navigateSettings('right'); return; }
  if (el.classList.contains('game-card')) { openLaunch(); return; }
  if (el.classList.contains('store-card')) {
    storeState.selectedKey = el.dataset.key;
    document.querySelectorAll('#store-grid .store-card').forEach((card) => {
      const selected = card === el;
      card.classList.toggle('store-selected', selected);
      card.setAttribute('aria-pressed', String(selected));
    });
    const firstOffer = el.querySelector('.sc-row[data-store]');
    if (firstOffer) setFocus(firstOffer);
    else showToast(t('toast.open_page_err'), 'error');
    return;
  }
  el.click();
}

// ---------------------------------------------------------------- Gamepad & Input Listener
GamepadManager.on('action', ({ action }) => {
  markActivity();
  // FEYORA is primarily gamepad-driven. Attempt to unlock WebView2 audio on
  // controller input so music and UI cues work without a mouse/keyboard click.
  if (window.SFX) SFX.unlockMusic();
  if (modalOpen === 'settings' && (action === 'lb' || action === 'rb')) { switchSetCat(action === 'lb' ? -1 : 1, true); return; }
  if (action === 'f11') return toggleFullscreen();

  if (modalOpen) {
    if (action === 'b') {
      if (modalOpen === 'settings' && focusEl?.closest('#set-panel')) {
        setFocus($('set-cats').querySelector('.active')); return;
      }
      return closeModal();
    }
    if (modalOpen === 'cover' && (action === 'lb' || action === 'rb')) {
      setCoverMode(action === 'lb' ? 'cover' : 'background', coverArtworkData);
      setFocus($(action === 'lb' ? 'cp-mode-cover' : 'cp-mode-background')); return;
    }
    if (modalOpen === 'details' && action === 'select') return closeModal();
    if (modalOpen === 'launch') {
      if (action === 'a') return activate();
      return;
    }
    if (['left', 'right', 'up', 'down'].includes(action)) {
      return navigateModal(action);
    }
    if (action === 'a') return activate();
    if (modalOpen === 'cover' && action === 'y') return resetCover();
    if (modalOpen === 'details' && action === 'y') return toggleFavorite();
    if (modalOpen === 'details' && action === 'x') { closeModal(); return openCoverModal(); }
    if (action === 'start' && modalOpen === 'settings') return closeModal();
    return;
  }

  // Home Screen
  switch (action) {
    case 'left': case 'right': case 'up': case 'down':
      return navigateHome(action);
    case 'a':
      return activate();
    case 'b':
      if (getHomeZone() === 'emu') {
        if (!$('emu-config').classList.contains('hidden')) {
          showEmuPage(true);
          $('emu-config').classList.add('hidden');
          $('emu-grid').classList.remove('hidden');
          focusEmuCard();
          sfx('playBack');
          return;
        }
        const tab = document.querySelector('#cats-nav .tab[data-cat="emu"]');
        if (tab) { setFocus(tab); sfx('playBack'); }
        return;
      }
      if (getHomeZone() === 'store') {
        const card = focusEl?.closest('.store-card');
        if (card && focusEl !== card) { setFocus(card); sfx('playBack'); return; }
        if (storeKeyboardOpen) { showStoreKeyboard(false); setFocus($('store-q')); return; }
        const tab = document.querySelector('#cats-nav .tab[data-cat="store"]');
        if (tab) { showStoreKeyboard(false); setFocus(tab); sfx('playBack'); }
      } else if (getHomeZone() !== 'carousel') {
        focusCard();
        sfx('playBack');
      }
      return;
    case 'x':
      if (currentCat === 'store') return loadStore(true);
      return openCoverModal();
    case 'y':
      if (currentCat === 'store') {
        focusTextInput($('store-q'));
        sfx('playMove');
        return;
      }
      return toggleFavorite();
    case 'start':
      openModal('settings');
      sfx('playSelect');
      return;
    case 'select': case 'info':
      return openDetails();
    case 'l3':
      if (currentCat === 'store') {
        const card = focusEl?.closest('.store-card');
        const tile = card ? storeState.tiles[Number(card.dataset.i)] : storeSpot;
        if (tile) return toggleStoreFavorite(tile);
        return;
      }
      return rescanLibrary();
    case 'lb':
      return cycleCategory(-1);
    case 'rb':
      return cycleCategory(1);
    case 'lt':
      return selectGame(Math.max(0, selectedIndex - 5));
    case 'rt':
      return selectGame(selectedIndex + 5);
  }
});

let padState = { connected: false, id: '' };
function renderPadLabel() {
  const name = padState.connected ? (padState.id || t('tip.pad')).replace(/\(.*$/, '').trim().slice(0, 28) : t('w.no_pad');
  $('gp-name').textContent = padState.connected ? t('tip.pad') : 'Gamepad';
  $('dock-gamepad-label').textContent = name;
  $('gp-pill').classList.toggle('text-tertiary-fixed', padState.connected);
}
GamepadManager.on('connectionChange', ({ connected, id }) => {
  markActivity();
  padState = { connected, id };
  renderPadLabel();
  renderStoreFavoriteHint();
  if (connected) {
    showToast(t('w.pad_on'), 'sports_esports');
    rumble('rumbleHeavy');
  } else {
    showToast(t('w.no_pad'), 'sports_esports');
  }
});


// ---------------------------------------------------------------- Spotify Media Sync (WinRT)
let media = { active: false, playing: false, position: 0, duration: 0, key: '', stamp: 0 };
let mediaPollTimer = null;
let mediaRenderTimer = null;
let telemetryPollTimer = null;
let epicPollTimer = null;

function homeWidgetsActive() {
  return document.visibilityState !== 'hidden' && document.hasFocus()
    && currentCat !== 'store' && currentCat !== 'emu' && !modalOpen;
}

function scheduleMediaPoll(delay = 0) {
  clearTimeout(mediaPollTimer);
  if (!homeWidgetsActive() || settings.widgets?.spotify === false) return;
  mediaPollTimer = setTimeout(async () => {
    await pollMedia();
    scheduleMediaPoll(media.active ? 2500 : 5000);
  }, delay);
}

function scheduleMediaRender() {
  clearTimeout(mediaRenderTimer);
  if (!homeWidgetsActive() || settings.widgets?.spotify === false || !media.active || !media.playing) return;
  mediaRenderTimer = setTimeout(() => {
    renderMedia();
    scheduleMediaRender();
  }, 1000);
}

function scheduleTelemetry(delay = 0) {
  clearTimeout(telemetryPollTimer);
  if (!homeWidgetsActive() || settings.widgets?.telemetry === false) return;
  telemetryPollTimer = setTimeout(async () => {
    await pollTelemetry();
    scheduleTelemetry(5000);
  }, delay);
}

function syncBackgroundTasks() {
  if (homeWidgetsActive()) {
    scheduleMediaPoll();
    scheduleMediaRender();
    scheduleTelemetry();
    if (settings.widgets?.spotify === false) releaseMediaThumbnail();
    return;
  }
  clearTimeout(mediaPollTimer);
  clearTimeout(mediaRenderTimer);
  clearTimeout(telemetryPollTimer);
  releaseMediaThumbnail();
}

function releaseMediaThumbnail() {
  const art = $('sp-art');
  if (art) art.style.backgroundImage = 'none';
  if (media.key) post('/api/media/idle', {}).catch(() => {});
  media = { active: false, playing: false, position: 0, duration: 0, key: '', stamp: 0 };
}

function handleAppBlur() {
  if (window.SFX) SFX.setForeground(false);
  syncBackgroundTasks();
}

function handleAppFocus() {
  clearTimeout(gameModeTimer);
  gameModeTimer = null;
  if (window.SFX) SFX.setForeground(true);
  post('/api/system/memory-mode', { active: false }).catch(() => {});
  syncBackgroundTasks();
}

window.addEventListener('blur', handleAppBlur);
window.addEventListener('focus', handleAppFocus);
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') handleAppBlur();
  else handleAppFocus();
});

async function pollMedia() {
  if (!homeWidgetsActive() || settings.widgets?.spotify === false) return;
  try {
    const res = await fetch('/api/media');
    if (!res.ok) return;
    const m = await res.json();
    if (!m.available || !m.active) {
      media = { active: false, playing: false, position: 0, duration: 0, key: '', stamp: 0 };
      $('sp-title').textContent = m.available === false ? t('w.unavailable') : t('w.no_track');
      $('sp-artist').textContent = m.available === false ? t('w.media_off') : t('w.open_to_start');
      $('sp-art').style.backgroundImage = 'none';
      $('sp-art').innerHTML = '<span class="material-symbols-outlined text-[26px]">music_note</span>';
    } else {
      media = { active: true, playing: m.playing, position: m.position, duration: m.duration, key: m.key, stamp: Date.now() };
      $('sp-title').textContent = m.title || t('w.unknown');
      $('sp-artist').textContent = [m.artist, m.album].filter(Boolean).join(' • ');
      if (m.has_thumb) {
        $('sp-art').innerHTML = '';
        $('sp-art').style.backgroundImage = `url("/api/media/thumb?k=${encodeURIComponent(m.key)}")`;
      } else {
        $('sp-art').style.backgroundImage = 'none';
        $('sp-art').innerHTML = '<span class="material-symbols-outlined text-[26px]">music_note</span>';
      }
    }
  } catch (e) { /* offline / launching */ }
  renderMedia();
  scheduleMediaRender();
}

function renderMedia() {
  const pos = media.playing ? media.position + (Date.now() - media.stamp) / 1000 : media.position;
  const p = media.duration > 0 ? Math.min(100, pos / media.duration * 100) : 0;
  $('sp-bar').style.width = `${p}%`;
  $('sp-time').lastChild.textContent = ` ${fmtMMSS(pos)} / ${fmtMMSS(media.duration)}`;
  $('sp-play-ic').textContent = media.playing ? 'pause' : 'play_arrow';
  $('sp-eq').classList.toggle('live', media.playing);
}

async function mediaCmd(cmd) {
  try { await post('/api/media/control', { cmd }); } catch (e) { /* noop */ }
  if (cmd === 'toggle') {
    media.position += media.playing ? (Date.now() - media.stamp) / 1000 : 0;
    media.playing = !media.playing;
    media.stamp = Date.now();
    renderMedia();
  }
  scheduleMediaPoll(300);
}

async function openApp(target) {
  try {
    const r = await (await post('/api/open', { target })).json();
    if (!r.ok) showToast(t('toast.app_err', { x: ({ spotify: 'Spotify', discord: 'Discord', browser: t('w.the_browser') })[target] || target }), 'error');
  } catch (e) {
    showToast(t('toast.app_err2'), 'error');
  }
}

function renderDiscordFriends(data) {
  const list = $('discord-social-friends');
  const status = $('discord-social-status');
  const connect = $('discord-social-connect');
  const refresh = $('discord-social-refresh');
  if (!list || !status) return;
  const previousFriendIndex = Array.from(list.children).indexOf(focusEl);
  const previousScroll = list.scrollTop;
  const repairFocus = () => {
    list.scrollTop = previousScroll;
    if (modalOpen !== 'discord-social') return;
    if (previousFriendIndex >= 0) {
      setFocus(list.querySelectorAll('.discord-friend')[previousFriendIndex] || modalFocusables()[0], false);
    } else if (!modalFocusables().includes(focusEl)) setFocus(modalFocusables()[0], false);
  };
  connect.disabled = !data.available || data.connected || data.status === 'authorizing';
  refresh.disabled = !data.available || !data.connected;
  if (!data.available) {
    status.textContent = data.error || 'Integrazione Discord Social non inclusa in questa build.';
    list.innerHTML = '<div class="p-5 rounded-2xl bg-surface-container-high/50 text-on-surface-variant">Puoi comunque aprire Discord dall’apposito pulsante.</div>';
    repairFocus();
    return;
  }
  if (data.connected) {
    status.textContent = `Connesso · ${data.friends?.length || 0} amici online`;
  } else if (data.status === 'authorizing') {
    status.textContent = 'Completa il collegamento Discord nella finestra del browser.';
  } else if (data.error) {
    status.textContent = data.error;
  } else {
    status.textContent = 'Collega Discord per vedere gli amici online.';
  }
  const friends = Array.isArray(data.friends) ? data.friends : [];
  list.innerHTML = friends.length ? friends.map((friend) => {
    const avatar = String(friend.avatar || '');
    const safeAvatar = /^https:\/\/(cdn\.discordapp\.com|media\.discordapp\.net)\//i.test(avatar) ? avatar : '';
    const label = String(friend.status || 'Online').replace(/([A-Z])/g, ' $1').trim();
    return `<article tabindex="0" class="discord-friend"><div class="discord-avatar">${safeAvatar ? `<img loading="lazy" alt="" src="${esc(safeAvatar)}">` : esc(String(friend.name || 'D').slice(0, 1))}</div><div class="discord-friend-info"><div class="discord-friend-name">${esc(friend.name || 'Utente Discord')}</div><div>${esc(label)}</div></div></article>`;
  }).join('') : `<div class="p-5 rounded-2xl bg-surface-container-high/50 text-on-surface-variant">${data.connected ? 'Nessun amico Discord online al momento.' : 'La lista apparirà dopo il collegamento.'}</div>`;
  repairFocus();
}

async function refreshDiscordSocial() {
  clearTimeout(discordSocialPollTimer);
  try {
    const response = await fetch('/api/discord/social/friends', { cache: 'no-store' });
    const data = await response.json();
    renderDiscordFriends(data);
    if (modalOpen === 'discord-social' && (data.status === 'authorizing' || data.connected)) {
      discordSocialPollTimer = setTimeout(refreshDiscordSocial, data.connected ? 5000 : 1200);
    }
  } catch (error) {
    renderDiscordFriends({ available: false, error: 'Impossibile contattare l’integrazione Discord.' });
  }
}

async function connectDiscordSocial() {
  const status = $('discord-social-status');
  if (status) status.textContent = 'Apertura del collegamento Discord…';
  try {
    const response = await post('/api/discord/social/connect', {});
    const data = await response.json();
    renderDiscordFriends({ ...data, friends: [] });
    if (data.status === 'authorizing') refreshDiscordSocial();
  } catch (error) {
    renderDiscordFriends({ available: false, error: 'Impossibile avviare il collegamento Discord.' });
  }
}

// ---------------------------------------------------------------- Temi (solo colori)
const THEMES = [['nexus', 'Nexus'], ['obsidian', 'Obsidian'], ['xbox', 'Xbox Mode'], ['ps5', 'PS5'], ['white', 'Bianco totale']];

// ---------------------------------------------------------------- SteamGridDB
// ================================================================ IMPOSTAZIONI
const COUNTRY_CODES = ['IT', 'DE', 'FR', 'ES', 'PT', 'GB', 'IE', 'NL', 'BE', 'AT', 'CH', 'PL', 'SE', 'NO', 'DK', 'FI', 'TR', 'US', 'CA', 'MX', 'BR', 'AR', 'CL', 'AU', 'JP', 'KR'];
const PCT = (arr) => arr.map((v) => [v, `${v}%`]);
const GLYPHS = { xbox: { A: 'A', B: 'B', X: 'X', Y: 'Y' }, ps: { A: '✕', B: '○', X: '□', Y: '△' } };
let setCatId = 'general';
let resetArmed = null;
let sysInfo = null;
let gamebarStatusTimer = null;
let gamebarInstallStarted = false;
let autostartState = { supported: false, enabled: false, checked: false };

const getPath = (o, p) => p.split('.').reduce((a, k) => (a == null ? a : a[k]), o);
function setPath(o, p, v) {
  const ks = p.split('.');
  let c = o;
  ks.slice(0, -1).forEach((k) => { if (typeof c[k] !== 'object' || c[k] === null) c[k] = {}; c = c[k]; });
  c[ks[ks.length - 1]] = v;
}

function glyphify(str) {
  const g = GLYPHS[settings.glyphs] || GLYPHS.xbox;
  return str.replace(/\[([ABXY])\]/g, (m, k) => `[${g[k]}]`);
}

function applyGlyphs() {
  const g = GLYPHS[settings.glyphs] || GLYPHS.xbox;
  ['A', 'B', 'X', 'Y'].forEach((k) => document.querySelectorAll('.kb-' + k.toLowerCase()).forEach((el) => { el.textContent = g[k]; }));
}

function applyTheme(id) {
  if (!THEMES.some((x) => x[0] === id)) id = 'nexus';
  settings.theme = id;
  document.documentElement.dataset.theme = id;
}

function applyWidgets() {
  const map = [['w-spotify', 'spotify', 4], ['w-links', 'links', 3], ['w-telemetry', 'telemetry', 5]];
  const w = settings.widgets || {};
  const vis = map.filter(([, k]) => w[k] !== false);
  map.forEach(([id, k]) => $(id).classList.toggle('hidden', w[k] === false));
  const sum = vis.reduce((a, m) => a + m[2], 0) || 12;
  const wide = window.matchMedia('(min-width: 768px)').matches;
  let used = 0;
  vis.forEach(([id, , n], i) => {
    const span = i === vis.length - 1 ? 12 - used : Math.round(n * 12 / sum);
    used += span;
    $(id).style.gridColumn = wide ? `span ${span} / span ${span}` : '';
  });
  map.filter(([, k]) => w[k] === false).forEach(([id]) => { $(id).style.gridColumn = ''; });
  syncBackgroundTasks();
}

function applySettings() {
  applyTheme(settings.theme);
  const root = document.documentElement;
  root.style.fontSize = `${16 * (settings.ui_scale || 100) / 100}px`;
  root.classList.toggle('tile-layout-portrait', settings.tile_layout === 'portrait');
  root.classList.toggle('reduce-motion', !!settings.reduce_motion);
  root.style.setProperty('--bd-mult', settings.show_backdrop === false ? '0' : String((settings.backdrop_strength || 100) / 100));
  applyWidgets();
  applyGlyphs();
  if (window.SFX) { SFX.enabled = settings.sfx !== false; SFX.volume = (settings.sfx_volume == null ? 70 : settings.sfx_volume) / 100; }
  syncMusicScene();
  try {
    GamepadManager.rumbleEnabled = settings.rumble !== false;
    GamepadManager.rumbleScale = (settings.rumble_strength == null ? 100 : settings.rumble_strength) / 100;
  } catch (e) { /* noop */ }
  $('user-nickname').textContent = (settings.nick || 'Giocatore 1').toUpperCase();
}

function refreshI18n() {
  I18N.apply(document);
  applyGlyphs();
  renderPadLabel();
  renderCategories();
  renderCarousel();
  updateClock();
  if (!$('store-page').classList.contains('hidden')) { storeState.tiles = []; loadStore(); }
  if (modalOpen === 'settings') renderSettings();
}

function changeLang(code) {
  settings.lang = code;
  settings.lang_user = true;
  I18N.setLang(code);
  refreshI18n();
  post('/api/settings', { lang: code, lang_user: true }).catch(() => {});
}

function initSettingsAndLanguage() {
  if (!settings.lang_user) {
    const nav = String(navigator.language || 'it').slice(0, 2).toLowerCase();
    if (I18N.langs.some(([c]) => c === nav)) settings.lang = nav;
  }
  I18N.post = glyphify;
  I18N.setLang(settings.lang || 'it');
  applySettings();
  renderPadLabel();
}

async function setSetting(path, value) {
  const previous = getPath(settings, path);
  setPath(settings, path, value);
  applySettings();
  if (path === 'platforms.steam' || path === 'platforms.epic' || path === 'sort') { selectedIndex = 0; renderCarousel(); }
  if (path === 'show_emu') {
    if (value === false && currentCat === 'emu') setCategory('all');
    else renderCategories();
  }
  try {
    const body = {}; setPath(body, path, value);
    const response = await post('/api/settings', body);
    if (!response.ok) throw new Error('settings update failed');
  } catch (e) {
    if (path === 'hud_enabled' || path.startsWith('hud_')) {
      const fallback = path === 'hud_enabled' ? false : path === 'hud_mode' ? 'native' : path === 'hud_keyboard_shortcut' ? 'ctrl_alt_f10' : 'lb_rb_view_menu';
      setPath(settings, path, previous ?? fallback);
      applySettings();
      showToast('Impossibile applicare la modifica al Control Center.', 'error');
    }
  }
}

function countryName(code) {
  try { return new Intl.DisplayNames([I18N.localeTag()], { type: 'region' }).of(code) || code; } catch (e) { return code; }
}

function setCats() {
  const tg = (path, label, desc, dflt = true) => ({ type: 'toggle', id: path, label, desc, get: () => { const v = getPath(settings, path); return v === undefined ? dflt : !!v; }, set: (v) => setSetting(path, v) });
  const sel = (path, label, desc, opts, dflt, conv) => ({ type: 'select', id: path, label, desc, opts, get: () => { const v = getPath(settings, path); return v === undefined ? dflt : v; }, set: (v) => setSetting(path, conv ? conv(v) : v) });
  return [
    { id: 'general', label: 'set.cat.general', icon: 'tune', rows: [
      { type: 'select', id: 'lang', label: 'set.lang', desc: 'set.lang_d', opts: () => I18N.langs.map(([c, n]) => [c, n]), get: () => settings.lang || 'it', set: (v) => changeLang(v) },
      { type: 'text', id: 'nick', label: 'set.nick', desc: 'set.nick_d', ph: 'set.nick_ph', get: () => settings.nick || '', set: (v) => setSetting('nick', v.trim() || 'Giocatore 1') },
      { type: 'autostart', id: 'autostart', label: 'set.autostart', desc: 'set.autostart_d' },
      tg('start_fullscreen', 'set.fullscreen', 'set.fullscreen_d'),
    ] },
    { id: 'hud', label: 'HUD', icon: 'widgets', rows: [
      tg('hud_enabled', 'FEYORA HUD nativo', "Attiva il pannello nativo durante il gioco. L'estensione Game Bar resta separata e disponibile.", false),
      sel('hud_mode', 'Modalita HUD', 'Scegli il comportamento dell\'HUD nativo. L\'estensione FEYORA per Game Bar resta indipendente.', () => [['native', 'Overlay nativo'], ['xbox', 'Modalita Xbox']], 'native'),
      sel('hud_keyboard_shortcut', 'Scorciatoia HUD', null, () => [['ctrl_alt_f10', 'Ctrl + Alt + F10'], ['ctrl_alt_f9', 'Ctrl + Alt + F9'], ['ctrl_alt_f8', 'Ctrl + Alt + F8']], 'ctrl_alt_f10'),
      sel('hud_controller_combo', 'Tasto controller HUD', 'Start + Select apre il pannello HUD nativo anche in Xbox/FSE. Sono disponibili combinazioni alternative.', () => [['start_select', 'Start + Select'], ['lb_rb_view_menu', 'LB + RB + View + Menu'], ['lb_rb_l3_r3', 'LB + RB + L3 + R3']], 'start_select'),
    ] },
    { id: 'look', label: 'set.cat.look', icon: 'palette', rows: [
      sel('theme', 'set.theme', 'set.theme_d', () => THEMES.map(([id]) => [id, t('theme.' + id)]), 'nexus'),
      sel('ui_scale', 'set.scale', 'set.scale_d', () => PCT([90, 100, 110, 125, 140]), 100, Number),
      sel('tile_layout', 'set.tile_layout', 'set.tile_layout_d', () => [['landscape', t('set.tile_layout_wide')], ['portrait', t('set.tile_layout_portrait')]], 'landscape'),
      tg('show_backdrop', 'set.backdrop', 'set.backdrop_d'),
      sel('backdrop_strength', 'set.backdrop_str', null, () => PCT([50, 75, 100, 125, 150]), 100, Number),
      tg('reduce_motion', 'set.motion', 'set.motion_d', false),
      tg('widgets.spotify', 'set.w_spotify', 'set.show_d'),
      tg('widgets.links', 'set.w_links', 'set.show_d'),
      tg('widgets.telemetry', 'set.w_tele', 'set.show_d'),
    ] },
    { id: 'library', label: 'set.cat.library', icon: 'video_library', rows: [
      tg('show_emu', 'set.emu', 'set.emu_d'),
      tg('platforms.steam', 'set.steam', 'set.steam_d'),
      tg('platforms.epic', 'set.epic', 'set.epic_d'),
      { type: 'button', id: 'accounts_helper', label: 'owned.connect_accounts', desc: 'owned.connect_desc', icon: 'qr_code_2', run: openSteamSetup },
      sel('sort', 'set.sort', 'set.sort_d', () => ['recent', 'hours', 'added'].map((k) => [k, t('sort.' + k)]), 'recent'),
      { type: 'keyrow', id: 'sgdb', label: 'set.sgdb', desc: 'set.sgdb_d', endpoint: '/api/sgdb/key', flag: 'sgdb_enabled',
        after: (on) => { showToast(t(on ? 'set.sgdb_on_toast' : 'set.sgdb_off_toast'), 'image'); if (on) { allGames.forEach((g) => { g.sgdb_done = false; }); fillSgdbArt(); } } },
      { type: 'button', id: 'rescan', label: 'set.rescan', desc: 'set.rescan_d', icon: 'refresh', run: () => { closeModal(); rescanLibrary(); } },
      { type: 'button', id: 'clearcache', label: 'set.clear_cache', desc: 'set.clear_cache_d', icon: 'cleaning_services',
        run: async () => { try { await post('/api/system/clear-cache', {}); allGames.forEach((g) => { g.sgdb_done = false; }); storeState.tiles = []; showToast(t('set.cleared'), 'check_circle'); } catch (e) { showToast(t('set.net_err'), 'error'); } } },
    ] },
    { id: 'input', label: 'set.cat.input', icon: 'sports_esports', rows: [
      sel('glyphs', 'set.glyphs', 'set.glyphs_d', () => [['xbox', t('glyph.xbox')], ['ps', t('glyph.ps')]], 'xbox'),
      tg('rumble', 'set.rumble', 'set.rumble_d'),
      sel('rumble_strength', 'set.rumble_str', null, () => PCT([25, 50, 75, 100]), 100, Number),
      tg('sfx', 'set.sfx', 'set.sfx_d'),
      sel('sfx_volume', 'set.sfx_vol', null, () => PCT([0, 25, 50, 75, 100]), 70, Number),
    ] },
    { id: 'store', label: 'set.cat.store', icon: 'shopping_bag', rows: [
      sel('store_country', 'set.country', 'set.country_d', () => COUNTRY_CODES.map((c) => [c, `${countryName(c)} (${c})`]), 'IT', (v) => { storeState.tiles = []; return v; }),
      tg('store_enabled.steam', 'Steam', 'set.store_on_d'),
      tg('store_enabled.epic', 'Epic Games', 'set.store_on_d'),
      tg('store_enabled.xbox', 'Xbox / Microsoft Store', 'set.store_on_d'),
      { type: 'keyrow', id: 'itad', label: 'set.itad', desc: 'set.itad_d', endpoint: '/api/itad/key', flag: 'itad_enabled',
        after: (on) => { storeState.tiles = []; showToast(t(on ? 'set.itad_on_toast' : 'set.itad_off_toast'), 'savings'); } },
      { type: 'button', id: 'storetest', label: 'set.test', desc: 'set.test_d', icon: 'network_check', run: () => runStoreTest(), out: true },
    ] },
    { id: 'system', label: 'set.cat.system', icon: 'settings', rows: [
      { type: 'info', id: 'ver', label: 'set.version', value: () => (sysInfo ? sysInfo.version : '…') },
      { type: 'info', id: 'dir', label: 'set.data_dir', value: () => (sysInfo ? sysInfo.data_dir : '…') },
      { type: 'info', id: 'gn', label: 'set.games_n', value: () => String(allGames.length) },
      { type: 'button', id: 'update_components', label: 'Aggiorna Magpie', desc: 'Controlla e installa gli aggiornamenti di Magpie nella cartella componenti di FEYORA.', icon: 'system_update_alt', run: async () => {
        try {
          const response = await downloadPost('/api/system/update-components', {}, 'Magpie');
          const data = await response.json();
          if (!response.ok) throw new Error(data.detail || 'Aggiornamento componenti non riuscito.');
          showToast(data.installed_now ? `Magpie ${data.version} installato.` : data.updated ? `Magpie aggiornato alla versione ${data.version}.` : `Magpie ${data.version} è già aggiornato.`, 'system_update_alt');
        } catch (error) { showToast(error.message || 'Aggiornamento componenti non riuscito.', 'error'); }
      } },
      { type: 'button', id: 'install_gamebar_widget', label: 'Installa estensione Game Bar', desc: 'Installa il widget FEYORA Control Center per Xbox Game Bar.', icon: 'widgets', run: async () => {
        try {
          const response = await post('/api/system/install-gamebar-widget', {});
          const data = await response.json();
          if (!response.ok) throw new Error(data.detail || 'Installazione Game Bar non riuscita.');
          showToast('Installazione avviata. Completa la procedura nella finestra aperta.', 'widgets');
        } catch (error) { showToast(error.message || 'Installazione Game Bar non riuscita.', 'error'); }
      } },
      { type: 'button', id: 'diag', label: 'set.diag', desc: 'set.diag_d', icon: 'monitor_heart', out: true, run: () => showMemoryDiagnostics() },
      { type: 'button', id: 'opendata', label: 'set.open_data', desc: 'set.open_data_d', icon: 'folder_open', run: () => post('/api/system/open-data-folder', {}).catch(() => {}) },
      { type: 'button', id: 'reset', label: 'set.reset', desc: 'set.reset_d', icon: 'restart_alt', confirm: true,
        run: async () => {
          try {
            const d = await (await post('/api/system/reset-settings', {})).json();
            Object.assign(settings, d.settings);
            delete settings.lang_user;
            I18N.setLang(settings.lang); applySettings(); refreshI18n();
            showToast(t('set.reset_done'), 'restart_alt');
          } catch (e) { showToast(t('set.net_err'), 'error'); }
        } },
      { type: 'button', id: 'quit', label: 'set.quit', icon: 'power_settings_new', run: () => quitApp() },
      { type: 'credit', id: 'playnite', label: 'Playnite', desc: 'set.thanks.playnite_desc', value: 'playnite.link' },
      { type: 'credit', id: 'magpie', label: 'Magpie', desc: 'set.thanks.magpie_desc', value: 'github.com/Blinue/Magpie' },
    ] },
  ];
}

function setPrims() {
  return Array.from(document.querySelectorAll('#set-rows [data-prim]')).filter((e) => !e.disabled && e.offsetParent !== null);
}

function rowDef(el) {
  const row = el.closest('[data-row]');
  if (!row) return null;
  const cat = setCats().find((c) => c.id === setCatId);
  return cat ? cat.rows.find((r) => String(r.id) === row.dataset.row) : null;
}

function renderSettings(focusRow) {
  const cats = setCats();
  const nav = $('set-cats');
  nav.innerHTML = '';
  cats.forEach((c) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'set-cat' + (c.id === setCatId ? ' active' : '');
    b.dataset.cat = c.id;
    b.innerHTML = `<span class="material-symbols-outlined text-[22px]">${c.icon}</span><span>${esc(t(c.label))}</span>`;
    b.onclick = () => { switchSetCat(c.id); setFocus(b); };
    nav.appendChild(b);
  });
  const cat = cats.find((c) => c.id === setCatId) || cats[0];
  $('set-panel-title').textContent = t(cat.label);
  const host = $('set-rows');
  host.innerHTML = '';
  cat.rows.forEach((def) => host.appendChild(buildSetRow(def)));
  if (!focusRow) $('set-panel').scrollTop = 0;
  if (cat.id === 'general' && !autostartState.checked) fetchAutostart();
  if (cat.id === 'system' && !sysInfo) fetchSysInfo();
  if (focusRow) {
    const el = host.querySelector(`[data-row="${focusRow}"] [data-prim], [data-row="${focusRow}"][data-prim]`);
    if (el) setFocus(el);
  }
}

async function fetchAutostart() {
  autostartState.checked = true;
  try { Object.assign(autostartState, await (await fetch('/api/system/autostart')).json()); } catch (e) { /* noop */ }
  if (modalOpen === 'settings' && setCatId === 'general') renderSettingsKeepFocus();
}

async function fetchSysInfo() {
  try { sysInfo = await (await fetch('/api/system/info')).json(); } catch (e) { sysInfo = { version: '?', data_dir: '?' }; }
  if (modalOpen === 'settings' && setCatId === 'system') renderSettingsKeepFocus();
}

function renderSettingsKeepFocus() {
  const cur = focusEl && focusEl.closest ? focusEl.closest('[data-row]') : null;
  const sidebar = focusEl?.closest('#set-cats');
  const secondary = focusEl?.hasAttribute('data-sec');
  renderSettings(cur ? cur.dataset.row : null);
  if (sidebar) setFocus($('set-cats').querySelector('.active'));
  else if (secondary && cur) setFocus($('set-rows').querySelector(`[data-row="${cur.dataset.row}"] [data-sec]`));
}

function buildSetRow(def) {
  const row = document.createElement('div');
  row.className = 'srow' + (def.type === 'keyrow' ? ' srow-col' : '');
  row.dataset.row = def.id;
  row.addEventListener('click', (event) => {
    if (def.type === 'select' && activeSelectId === def.id) return;
    clearActiveSelect();
  }, true);
  const lbl = def.label.startsWith('set.') ? t(def.label) : def.label;
  const desc = def.desc ? (def.desc.startsWith('set.') ? t(def.desc) : def.desc) : '';
  const left = `<div class="min-w-0"><div class="font-headline-sm text-headline-sm text-on-surface font-semibold">${esc(lbl)}</div>${desc ? `<div class="font-body-sm text-body-sm text-on-surface-variant mt-0.5">${esc(desc)}</div>` : ''}</div>`;
  const prim = (el) => { el.setAttribute('data-prim', ''); el.classList.add('sf'); };

  if (def.type === 'toggle' || def.type === 'autostart') {
    const isAuto = def.type === 'autostart';
    const on = isAuto ? !!autostartState.enabled : def.get();
    const disabled = isAuto && !autostartState.supported;
    row.innerHTML = left + `<span class="tg ${on ? 'on' : ''}"><span></span></span>`;
    if (disabled) { row.classList.add('srow-off'); const d = row.querySelector('.font-body-sm'); if (d) d.textContent = t('set.autostart_na'); }
    prim(row);
    row.onclick = async () => {
      if (disabled) return;
      sfx('playTab'); rumble('rumbleSoft');
      if (isAuto) {
        try { const d = await (await post('/api/system/autostart', { enabled: !autostartState.enabled })).json(); autostartState.enabled = !!d.enabled; } catch (e) { showToast(t('set.net_err'), 'error'); }
        renderSettingsKeepFocus();
      } else {
        await def.set(!def.get());
        renderSettingsKeepFocus();
      }
    };
  } else if (def.type === 'select') {
    const opts = def.opts();
    const cur = opts.find(([v]) => String(v) === String(def.get())) || opts[0];
    const active = activeSelectId === def.id;
    row.classList.toggle('select-active', active);
    row.setAttribute('aria-label', `${lbl}: ${cur[1]}`);
    row.setAttribute('aria-pressed', String(active));
    row.innerHTML = left + `<span class="sel-ctl" aria-label="${esc(lbl)}"><button type="button" class="sel-step" data-step="-1" aria-label="Valore precedente" title="Valore precedente"><span class="material-symbols-outlined" aria-hidden="true">chevron_left</span></button><span class="sel-val">${esc(cur[1])}</span><button type="button" class="sel-step" data-step="1" aria-label="Valore successivo" title="Valore successivo"><span class="material-symbols-outlined" aria-hidden="true">chevron_right</span></button></span>`;
    prim(row);
    row.onclick = () => {
      if (activeSelectId === def.id) return;
      activateSelect(def, row);
    };
    row.querySelectorAll('.sel-step').forEach((button) => {
      button.onclick = (event) => {
        event.stopPropagation();
        if (activeSelectId !== def.id) { activateSelect(def, row); return; }
        cycleSelect(def, Number(button.dataset.step));
      };
    });
  } else if (def.type === 'button') {
    row.innerHTML = left + `<span class="material-symbols-outlined text-primary text-[26px]">${def.icon || 'chevron_right'}</span>`;
    prim(row);
    row.onclick = () => {
      if (def.confirm) {
        if (resetArmed !== def.id) {
          resetArmed = def.id;
          const d = row.querySelector('.font-body-sm');
          if (d) d.textContent = t('set.reset_confirm');
          row.classList.add('srow-warn');
          setTimeout(() => { if (resetArmed === def.id) { resetArmed = null; if (modalOpen === 'settings') renderSettingsKeepFocus(); } }, 4000);
          return;
        }
        resetArmed = null;
      }
      sfx('playSelect');
      def.run();
    };
    if (def.out) { const out = document.createElement('div'); out.id = 'set-test-out'; out.className = 'set-test-out'; row.appendChild(out); }
  } else if (def.type === 'info') {
    row.innerHTML = left + `<span class="font-label-lg text-label-lg text-on-surface-variant text-right break-all max-w-[22rem]">${esc(def.value())}</span>`;
  } else if (def.type === 'credit') {
    row.classList.add('srow-credit');
    row.innerHTML = left + `<span class="credit-source"><span class="material-symbols-outlined" aria-hidden="true">favorite</span><span>${esc(def.value)}</span></span>`;
  } else if (def.type === 'text') {
    row.innerHTML = left + `<input type="text" autocomplete="off" spellcheck="false" maxlength="${def.id === 'steam_id' ? 20 : 24}" class="srow-in" value="${esc(def.get())}" placeholder="${esc(t(def.ph || ''))}">`;
    const inp = row.querySelector('input');
    prim(inp);
    inp.addEventListener('change', () => def.set(inp.value));
    inp.addEventListener('blur', () => def.set(inp.value));
  } else if (def.type === 'keyrow') {
    row.innerHTML = left + `<div class="flex items-center gap-space-sm w-full mt-space-sm"><input type="${def.secret ? 'password' : 'text'}" autocomplete="off" spellcheck="false" class="srow-in flex-1 min-w-0" placeholder="${esc(t('set.key_ph'))}"><button type="button" class="srow-btn">${esc(t('set.save'))}</button></div><div class="font-body-sm text-body-sm text-on-surface-variant mt-1 key-status"></div>`;
    const inp = row.querySelector('input'); const btn = row.querySelector('button'); const st = row.querySelector('.key-status');
    prim(inp); btn.classList.add('sf'); btn.setAttribute('data-sec', '');
    st.textContent = settings[def.flag] ? t('set.key_on') : t('set.key_none');
    const save = async () => {
      const key = inp.value.trim();
      st.textContent = t(key ? 'set.key_checking' : 'set.key_removing');
      try {
        const payload = { key };
        if (def.includeSteamId) payload.steam_id = settings.steam_id || '';
        const d = await (await post(def.endpoint, payload)).json();
        if (!d.ok) { st.textContent = d.error || t('set.key_invalid'); sfx('playBack'); return; }
        settings[def.flag] = !!d.enabled; inp.value = ''; st.textContent = settings[def.flag] ? t('set.key_on') : t('set.key_none');
        sfx('playSelect'); if (def.after) def.after(!!d.enabled);
      } catch (e) { st.textContent = t('set.net_err'); }
    };
    btn.onclick = save;
    inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') save(); });
  }
  return row;
}

function cycleSelect(def, delta) {
  const opts = def.opts();
  const i = Math.max(0, opts.findIndex(([v]) => String(v) === String(def.get())));
  const next = opts[(i + delta + opts.length) % opts.length][0];
  sfx('playTab'); rumble('rumbleSoft');
  Promise.resolve(def.set(next)).then(() => renderSettingsKeepFocus());
}

function clearActiveSelect() {
  activeSelectId = null;
  document.querySelectorAll('#set-rows .select-active').forEach((row) => {
    row.classList.remove('select-active');
    row.setAttribute('aria-pressed', 'false');
  });
}

function activateSelect(def, row) {
  clearActiveSelect();
  activeSelectId = def.id;
  row.classList.add('select-active');
  row.setAttribute('aria-pressed', 'true');
  setFocus(row);
  sfx('playMove');
}

function switchSetCat(idOrDelta, focusSidebar) {
  clearActiveSelect();
  const cats = setCats();
  let i = cats.findIndex((c) => c.id === setCatId);
  i = typeof idOrDelta === 'number' ? (i + idOrDelta + cats.length) % cats.length : cats.findIndex((c) => c.id === idOrDelta);
  if (i < 0) return;
  setCatId = cats[i].id;
  renderSettings();
  if (focusSidebar) setFocus($('set-cats').children[i]);
  sfx('playTab');
}

function navigateSettings(dir) {
  const catBtns = Array.from($('set-cats').children);
  if (focusEl === $('st-close-top')) {
    if (dir === 'up') setFocus(catBtns[catBtns.length - 1]);
    else if (dir === 'right') setFocus(setPrims()[0]);
    return;
  }
  if (focusEl && catBtns.includes(focusEl)) {
    const i = catBtns.indexOf(focusEl);
    if (dir === 'up' || dir === 'down') {
      const n = dir === 'up' ? i - 1 : i + 1;
      if (n >= 0 && n < catBtns.length) { switchSetCat(catBtns[n].dataset.cat, false); setFocus($('set-cats').children[n]); }
      else if (dir === 'down') setFocus($('st-close-top'));
    } else if (dir === 'right') {
      const p = setPrims()[0];
      if (p) { setFocus(p); sfx('playMove'); }
    }
    return;
  }
  const prims = setPrims();
  const isSec = !!(focusEl && focusEl.hasAttribute && focusEl.hasAttribute('data-sec'));
  const prim = isSec ? focusEl.closest('[data-row]').querySelector('[data-prim]') : focusEl;
  const i = prims.indexOf(prim);
  if (dir === 'up') {
    if (i > 0) setFocus(prims[i - 1]); else setFocus($('set-cats').querySelector('.active') || catBtns[0]);
    sfx('playMove');
  } else if (dir === 'down') {
    if (i < prims.length - 1) { setFocus(prims[i + 1]); sfx('playMove'); }
  } else if (dir === 'left' || dir === 'right') {
    const def = rowDef(focusEl);
    if (def && def.type === 'select') {
      if (activeSelectId !== def.id) activateSelect(def, focusEl.closest('[data-row]'));
      else cycleSelect(def, dir === 'left' ? -1 : 1);
      return;
    }
    if (def && def.type === 'keyrow') {
      const btn = focusEl.closest('[data-row]').querySelector('[data-sec]');
      if (dir === 'right' && !isSec) { setFocus(btn); sfx('playMove'); return; }
      if (dir === 'left' && isSec) { setFocus(prim); sfx('playMove'); return; }
    }
    if (dir === 'left') { setFocus($('set-cats').querySelector('.active') || catBtns[0]); sfx('playMove'); }
  }
}

async function showMemoryDiagnostics() {
  const out = $('set-test-out');
  if (!out) return;
  out.innerHTML = `<div class="set-test-line">${esc(t('test.running'))}</div>`;
  const mib = (bytes) => `${(Math.max(0, Number(bytes) || 0) / 1048576).toFixed(1)} MiB`;
  try {
    const response = await fetch('/api/system/diagnostics');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const d = await response.json();
    if (!d.enabled) {
      out.innerHTML = `<div class="set-test-line">${esc(t('set.diag_off'))}</div>`;
      return;
    }
    const c = d.cache || {};
    const rows = [
      ['RAM privata', mib(d.private_bytes)], ['Working set', mib(d.working_set_bytes)],
      ['Memoria impegnata', mib(d.committed_bytes)],
      ['Cache RAM / budget', `${mib(c.ram_bytes)} / ${mib(c.effective_ram_budget_bytes)}`],
      ['Cache SSD / budget', `${mib(c.disk_bytes)} / ${mib(c.disk_budget_bytes)}`],
      ['Hit L1 / L2 · miss', `${c.l1_hits || 0} / ${c.l2_hits || 0} · ${c.misses || 0}`],
      ['Espulsioni · letture · scritture', `${c.evictions || 0} · ${c.disk_reads || 0} · ${c.disk_writes || 0}`],
      ['Processi · CPU', `${d.process_count || 0} · ${Number(d.cpu_percent || 0).toFixed(1)}%`],
    ];
    out.innerHTML = rows.map(([label, value]) => `<div class="set-test-line"><b>${esc(label)}</b><span>${esc(String(value))}</span></div>`).join('');
    if (Array.isArray(d.processes) && d.processes.length) {
      const top = [...d.processes].sort((a, b) => (b.private_bytes || 0) - (a.private_bytes || 0)).slice(0, 4);
      out.innerHTML += top.map((p) => `<div class="set-test-line"><b>${esc(p.name || 'Processo')}</b><span>${mib(p.private_bytes)} privati · ${mib(p.working_set_bytes)} WS</span></div>`).join('');
    }
  } catch (e) {
    out.innerHTML = `<div class="set-test-line ko">${esc(t('set.net_err'))}</div>`;
  }
}

async function runStoreTest() {
  const out = $('set-test-out');
  if (!out) return;
  out.innerHTML = `<div class="set-test-line">${esc(t('test.running'))}</div>`;
  try {
    const d = await (await fetch('/api/store/diagnose')).json();
    const names = { steam: 'Steam', epic: 'Epic Games', epic_free: t('test.epic_free'), xbox: 'Xbox / Microsoft', itad: 'IsThereAnyDeal' };
    let blocked = false;
    out.innerHTML = Object.keys(names).filter((k) => d[k]).map((k) => {
      const r = d[k];
      let msg;
      if (r.ok) msg = t('test.ok', { n: r.count, ms: r.ms });
      else if (r.detail === 'nessun risultato') msg = t('test.empty');
      else { msg = t('test.fail', { e: r.detail }); if (k === 'epic' && /anti-bot|403/.test(r.detail)) blocked = true; }
      return `<div class="set-test-line ${r.ok ? 'ok' : 'ko'}"><span class="material-symbols-outlined text-[18px]">${r.ok ? 'check_circle' : 'error'}</span><b>${esc(names[k])}</b><span>${esc(msg)}</span></div>`;
    }).join('') + (blocked && !(d._info && d._info.itad_key) ? `<div class="set-test-hint">${esc(t('test.hint_blocked'))}</div>` : '');
  } catch (e) {
    out.innerHTML = `<div class="set-test-line ko">${esc(t('set.net_err'))}</div>`;
  }
}

let sgdbRunning = false;
async function fillSgdbArt() {
  if (sgdbRunning || !settings.sgdb_enabled) return;
  sgdbRunning = true;
  try {
    for (const g of allGames.slice()) {
      if (g.sgdb_done) continue;
      let d;
      try { d = await (await fetch(`/api/sgdb/art?id=${encodeURIComponent(g.id)}`)).json(); } catch (e) { break; }
      if (!d.enabled) break;
      if (d.error) { if (d.error === 'offline' || /chiave/i.test(d.error)) break; continue; }
      g.sgdb_done = true;
      if (d.cover && !g.is_custom_cover) g.poster_url = d.cover;
      if (d.background && !g.is_custom_background) g.banner_url = d.background;
      if (d.cover || d.background) updateCardArt(g);
    }
  } finally {
    sgdbRunning = false;
  }
}

function updateCardArt(g) {
  const games = getFilteredGames();
  const i = games.findIndex((x) => x.id === g.id);
  if (i < 0) return;
  const card = document.querySelector(`#carousel-rail .game-card[data-index="${i}"]`);
  if (card && card.dataset.artLoaded === 'true') setArt(card.querySelector('.art'), g, artUrl(g));
  if (i === selectedIndex) applyBackdrop(g);
}

// ---------------------------------------------------------------- App / giochi personalizzati
function buildAddTile() {
  const c = document.createElement('div');
  c.className = 'game-card add-tile';
  c.id = 'add-tile';
  c.dataset.index = String(getFilteredGames().length);
  c.setAttribute('role', 'button');
  c.innerHTML = `
    <div class="flex flex-col items-center justify-center gap-2 w-full text-on-surface-variant py-8">
      <span class="material-symbols-outlined text-[56px] text-primary">add_circle</span>
      <span class="font-headline-sm font-bold text-on-surface">${esc(t('addtile.title'))}</span>
      <span class="font-body-sm">${esc(t('addtile.sub'))}</span>
    </div>`;
  const tileIdx = () => getFilteredGames().length;
  c.onclick = () => {
    if (selectedIndex === tileIdx()) addCustomApp();
    else { selectGame(tileIdx()); setFocus(c); }
  };
  c.onmouseenter = () => { if (selectedIndex !== tileIdx()) selectGame(tileIdx(), false); };
  return c;
}

function buildLibraryTile() {
  const c = document.createElement('div');
  c.className = 'game-card add-tile';
  c.id = 'library-tile';
  c.dataset.index = String(getFilteredGames().length + (hasAddTile() ? 1 : 0));
  c.setAttribute('role', 'button');
  c.innerHTML = `<div class="flex flex-col items-center justify-center gap-2 w-full text-on-surface-variant py-8"><span class="material-symbols-outlined text-[56px] text-primary">video_library</span><span class="font-headline-sm font-bold text-on-surface">${esc(t('owned.title'))}</span><span class="font-body-sm">${esc(t('owned.tile_desc'))}</span></div>`;
  const tileIdx = () => getFilteredGames().length + (hasAddTile() ? 1 : 0);
  c.onclick = () => { if (selectedIndex === tileIdx()) openOwnedLibrary(); else { selectGame(tileIdx()); setFocus(c); } };
  c.onmouseenter = () => { if (selectedIndex !== tileIdx()) selectGame(tileIdx(), false); };
  return c;
}

// Keep metadata and existing tiles between visits; artwork remains lazy-loaded.
const ownedLibraryCache = new Map();
const OWNED_REFRESH_MS = 5 * 60 * 1000;
let ownedLibraryScope = '';
let ownedLibrarySelection = '';

function ownedGameKey(game) { return game.store + ':' + game.appid; }

function renderOwnedLibrary() {
  const grid = $('owned-grid');
  const active = [...ownedLibraryCache.values()];
  const games = active.flatMap(entry => entry.games || []);
  const keys = new Set(games.map(ownedGameKey));
  const existing = new Map([...grid.children].map(node => [node.dataset.store + ':' + node.dataset.appid, node]));
  const hadFocusedTile = grid.contains(focusEl);
  for (const [key, node] of existing) {
    if (!keys.has(key)) node.remove();
  }
  for (const game of games) {
    const key = ownedGameKey(game);
    const previous = existing.get(key);
    const signature = JSON.stringify([game.name, game.cover_url]);
    if (previous?.dataset.signature === signature) continue;
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'owned-game sf';
      button.dataset.appid = game.appid; button.dataset.name = game.name; button.dataset.store = game.store;
      button.style.setProperty('--owned-order', String(grid.children.length));
      button.setAttribute('aria-label', `${t('owned.install_action')}: ${game.name}`);
      const cover = game.cover_url || (game.store === 'steam' ? `https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/${encodeURIComponent(game.appid)}/library_600x900.jpg` : '');
      button.innerHTML = `<span class="owned-art"><span class="sc-fallback material-symbols-outlined">sports_esports</span>${cover ? `<img loading="lazy" src="${esc(cachedImageUrl(cover, 'cover'))}" alt="">` : ''}</span><span class="owned-title" title="${esc(game.name)}">${esc(game.name)}</span><span class="sc-cta"><span>${esc(t('owned.install_action'))}</span><span class="material-symbols-outlined">download</span></span>`;
      const image = button.querySelector('img');
      if (image) {
        image.dataset.originalSrc = cover;
        image.dataset.cacheFallback = 'false';
        image.onerror = (event) => {
          const current = event.currentTarget;
          if (current.dataset.cacheFallback === 'false') {
            current.dataset.cacheFallback = 'true';
            current.src = current.dataset.originalSrc;
          } else current.remove();
        };
      }
      button.onclick = () => installOwnedGame(game.appid, game.name, game.store);

    button.dataset.signature = signature;
    button.onfocus = () => { ownedLibrarySelection = key; };
    if (previous?.isConnected) {
      previous.replaceWith(button);
      if (modalOpen === 'owned' && focusEl === previous) setFocus(button, false);
    } else grid.appendChild(button);
  }
  const pending = active.some(entry => entry.pending);
  const failures = active.filter(entry => entry.error);
  $('owned-status').textContent = games.length ? t('owned.count', { n: games.length })
    : pending ? t('owned.loading_generic') : failures.length ? failures[0].error : t('owned.empty_generic');
  if (games.length && failures.length) $('owned-status').textContent += ' ? ' + t('owned.error_generic');
  if (modalOpen === 'owned' && hadFocusedTile && !focusEl?.isConnected) {
    setFocus(grid.querySelector('.owned-game') || $('owned-connect-accounts'), false);
  }
}

async function openOwnedLibrary() {
  if (modalOpen === 'owned' && $('owned-grid').contains(focusEl)) {
    ownedLibrarySelection = focusEl.dataset.store + ':' + focusEl.dataset.appid;
  }
  openModal('owned');
  pollEpicConnection();
  const scope = String(settings.steam_id || '');
  if (scope !== ownedLibraryScope) {
    ownedLibraryCache.delete('steam');
    ownedLibraryScope = scope;
  }
  const providers = [];
  if (settings.steam_library_enabled) providers.push(['steam', '/api/steam/library']);
  else ownedLibraryCache.delete('steam');
  if (settings.epic_library_enabled) providers.push(['epic', '/api/epic/library']);
  else ownedLibraryCache.delete('epic');
  for (const [store, url] of providers) {
    let entry = ownedLibraryCache.get(store);
    if (!entry) {
      entry = { games: [], updatedAt: 0, pending: null, error: '' };
      ownedLibraryCache.set(store, entry);
    }
    if (entry.pending || Date.now() - entry.updatedAt < OWNED_REFRESH_MS) continue;
    entry.error = '';
    entry.pending = (async () => {
      try {
        const response = await fetch(url);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || t('owned.error_generic'));
        if (!Array.isArray(data.games)) throw new Error(t('owned.error_generic'));
        entry.games = [...new Map(data.games.map(game => [String(game.appid), { ...game, store }])).values()];
        entry.updatedAt = Date.now();
      } catch (error) {
        entry.error = error.message || t('owned.error_generic');
      } finally {
        entry.pending = null;
        if (ownedLibraryCache.get(store) === entry) renderOwnedLibrary();
      }
    })();
  }
  renderOwnedLibrary();
  const tiles = [...$('owned-grid').children];
  setFocus(tiles.find(node => node.dataset.store + ':' + node.dataset.appid === ownedLibrarySelection)
    || tiles[0] || $('owned-connect-accounts'), false);
}

async function installOwnedGame(appid, name, store = 'steam') {
  try {
    const endpoint = store === 'epic' ? '/api/epic/install' : '/api/steam/install';
    const response = await post(endpoint, { appid });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || t('owned.error'));
    const cached = ownedLibraryCache.get(store);
    if (cached) cached.updatedAt = 0;
    showToast(t('owned.started', { name }), 'download');
  } catch (error) { showToast(error.message || t('owned.error'), 'error'); }
}

async function pollEpicConnection() {
  clearTimeout(epicPollTimer);
  if (modalOpen !== 'owned' || document.visibilityState === 'hidden' || !document.hasFocus()) return;
  try {
    const response = await fetch('/api/epic/library/status', { cache: 'no-store' });
    if (!response.ok) return;
    const state = await response.json();
    const justConnected = state.connected && !settings.epic_library_enabled;
    if (!state.connected && settings.epic_library_enabled) {
      ownedLibraryCache.delete('epic');
      renderOwnedLibrary();
    }
    settings.epic_library_enabled = Boolean(state.connected);
    if (justConnected) {
      showToast(t('owned.epic_connected'), 'check_circle');
      if (modalOpen === 'owned') openOwnedLibrary();
    }
  } catch (_) {
    // The Helper can be offline while the PC launcher remains open.
  } finally {
    if (modalOpen === 'owned' && document.visibilityState !== 'hidden' && document.hasFocus()) {
      epicPollTimer = setTimeout(pollEpicConnection, 5000);
    }
  }
}

async function openSteamSetup() {
  clearTimeout(steamSetupSuccessTimer);
  steamSetupSuccessTimer = null;
  openModal('steam-setup');
  const image = $('steam-setup-qr');
  const link = $('steam-setup-link');
  const status = $('steam-setup-status');
  $('steam-setup-key').value = '';
  $('steam-setup-keybox').classList.add('hidden');
  image.classList.add('hidden');
  image.style.display = 'none';
  image.onload = null;
  image.onerror = null;
  link.textContent = '';
  status.textContent = t('owned.setup_starting');
  clearTimeout(steamSetupPollTimer);
  try {
    const response = await post('/api/steam/setup/start', {});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || t('owned.setup_error'));
    if (typeof data.qr_data_uri !== 'string' || !data.qr_data_uri.startsWith('data:image/png;base64,')) {
      throw new Error(t('owned.qr_error'));
    }
    image.onload = () => { image.style.display = 'block'; };
    image.onerror = () => {
      image.style.display = 'none';
      statusText(t('owned.qr_error'));
    };
    image.src = data.qr_data_uri;
    image.classList.remove('hidden');
    image.style.display = 'block';
    link.href = data.url;
    link.textContent = data.url;
    status.textContent = t('owned.setup_scan');
    pollSteamSetup();
  } catch (error) {
    status.textContent = error.message || t('owned.setup_error');
  }
}

async function loadEmuHelperQr() {
  const image = $('emu-helper-qr');
  const status = $('emu-helper-status');
  const link = $('emu-helper-link');
  if (!image || !status || !link) return;
  image.classList.add('hidden');
  link.classList.add('hidden');
  status.textContent = 'Preparazione del QR…';
  try {
    const response = await post('/api/steam/setup/start', {});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Impossibile preparare FEYORA Helper.');
    if (typeof data.qr_data_uri !== 'string' || !data.qr_data_uri.startsWith('data:image/png;base64,')) {
      throw new Error(t('owned.qr_error'));
    }
    image.src = data.qr_data_uri;
    image.classList.remove('hidden');
    link.href = data.url;
    link.classList.remove('hidden');
    status.textContent = 'Scansiona con il telefono sulla stessa rete Wi-Fi.';
  } catch (error) {
    status.textContent = error.message || 'FEYORA Helper non disponibile.';
  }
}

async function pollSteamSetup() {
  if (modalOpen !== 'steam-setup') return;
  try {
    const response = await fetch('/api/steam/setup/status');
    const data = await response.json();
    if (!response.ok || data.status === 'stopped') throw new Error(t('owned.setup_expired'));
    if (data.status === 'steam_connected') {
      statusText(t('owned.setup_key'));
      const keybox = $('steam-setup-keybox');
      const newlyShown = keybox.classList.contains('hidden');
      keybox.classList.remove('hidden');
      if (newlyShown) setFocus($('steam-setup-key'));
    }
    else if (data.status === 'complete') {
      settings.steam_library_enabled = true;
      statusText(t('owned.setup_done'));
      clearTimeout(steamSetupPollTimer);
      steamSetupSuccessTimer = setTimeout(() => {
        steamSetupSuccessTimer = null;
        if (modalOpen === 'steam-setup') closeModal();
      }, 2200);
      return;
    } else statusText(t('owned.setup_scan'));
  } catch (error) {
    statusText(error.message || t('owned.setup_error'));
    clearTimeout(steamSetupPollTimer);
    return;
  }
  steamSetupPollTimer = setTimeout(pollSteamSetup, 1800);
}

function statusText(message) {
  const status = $('steam-setup-status');
  if (status) status.textContent = message;
}

async function submitSteamSetupKey() {
  const keyInput = $('steam-setup-key');
  try {
    const response = await post('/api/steam/setup/complete', { key: keyInput.value.trim() });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || t('owned.setup_error'));
    keyInput.value = '';
    $('steam-setup-keybox').classList.add('hidden');
    pollSteamSetup();
  } catch (error) {
    statusText(error.message || t('owned.setup_error'));
  }
}

async function addCustomApp() {
  showToast(t('toast.pick_app'), 'folder_open');
  try {
    const r = await post('/api/custom/add', {});
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || 'error');
    if (d.status === 'cancelled') return;
    if (d.status === 'exists') showToast(t('toast.exists'), 'info');
    else { showToast(t('toast.added', { name: d.name }), 'add_circle'); sfx('playSelect'); rumble('rumbleSoft'); }
    const gd = await (await fetch('/api/games')).json();
    allGames = gd.games || [];
    renderCarousel();
    const i = getFilteredGames().findIndex((x) => x.id === d.id);
    if (i >= 0) selectGame(i, false);
    focusCard();
    if (settings.sgdb_enabled) fillSgdbArt();
  } catch (e) {
    showToast(t('toast.add_err', { e: e.message }), 'error');
  }
}

async function removeCustom() {
  const g = curGame();
  if (!g || g.source !== 'Custom') return;
  try {
    const r = await post('/api/custom/remove', { id: g.id });
    if (!r.ok) throw new Error();
    allGames = allGames.filter((x) => x.id !== g.id);
    closeModal();
    selectedIndex = Math.max(0, selectedIndex - 1);
    renderCarousel();
    focusCard();
    showToast(t('toast.removed', { name: g.name }), 'delete');
  } catch (e) {
    showToast(t('toast.remove_err'), 'error');
  }
}

async function markCurrentEmuGameAsDlc() {
  const game = currentCat === 'emu' ? curGame() : null;
  if (!game) return;
  const button = $('md-dlc');
  button.disabled = true;
  try {
    const response = await post('/api/emu/dlc', { id: game.id, dlc: true });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Impossibile aggiornare il titolo.');
    closeModal();
    await refreshEmuGames();
    showToast(`“${result.name || game.name}” segnato come DLC e rimosso dalla lista`, 'check_circle');
  } catch (error) {
    showToast(error.message || 'Impossibile aggiornare il titolo.', 'error');
  } finally {
    button.disabled = false;
  }
}

// ---------------------------------------------------------------- Store / comparatore prezzi
const STORES = [['steam', 'Steam'], ['epic', 'Epic'], ['xbox', 'Xbox']];
const storeState = { tiles: [], errors: {}, mode: 'home', loading: false, token: 0, q: '', selectedKey: null };
const EMU_SYSTEMS = {
  ps1: ['PlayStation 1', 'PS1', 'DuckStation'],
  ps2: ['PlayStation 2', 'PS2', 'PCSX2'],
  psp: ['PlayStation Portable', 'PSP', 'PPSSPP'],
  gamecube: ['Nintendo GameCube', 'GameCube', 'Dolphin'],
  wii: ['Nintendo Wii', 'Wii', 'Dolphin'],
  ps3: ['PlayStation 3', 'PS3', 'RPCS3'],
  '3ds': ['Nintendo 3DS', '3DS', 'Azahar'],
  wiiu: ['Nintendo Wii U', 'Wii U', 'Cemu'],
  switch: ['Nintendo Switch', 'Switch', 'Eden'],
  retroarch: ['Altre console', 'RetroArch', 'RetroArch'],
};
const emuState = { platform: 'ps1', emulator: 'duckstation', installed: false, games_dir: '', core: '', cores: [] };
let emuGames = [];
let emuSelectedIndex = 0;
const emuManagerStatuses = {};

function storeKey(tile) {
  return String(tile && tile.title || '').trim().toLocaleLowerCase();
}

function isStoreFavorite(tile) {
  return Array.isArray(settings.store_favorites) && settings.store_favorites.includes(storeKey(tile));
}

async function toggleStoreFavorite(tile) {
  const key = storeKey(tile);
  if (!key) return;
  const favs = new Set(Array.isArray(settings.store_favorites) ? settings.store_favorites : []);
  if (favs.has(key)) favs.delete(key); else favs.add(key);
  settings.store_favorites = [...favs];
  tile.is_fav = favs.has(key);
  renderStore();
  try { await post('/api/settings', { store_favorites: settings.store_favorites }); }
  catch (e) { /* il preferito resta attivo nella sessione */ }
}

function fmtMoney(v, cur) {
  try { return new Intl.NumberFormat(I18N.localeTag(), { style: 'currency', currency: cur || 'EUR' }).format(v); }
  catch (e) { return `${Number(v).toFixed(2)} ${cur || ''}`.trim(); }
}

function showEmuPage(on) {
  $('home-content').classList.remove('hidden');
  $('carousel-section').classList.remove('hidden');
  $('home-widgets').classList.remove('hidden');
  $('carousel-rail').classList.toggle('hidden', on);
  if (on) {
    $('carousel-empty').classList.add('hidden');
    $('carousel-section').appendChild($('emu-page'));
  } else {
    $('home-content').after($('emu-page'));
  }
  $('store-page').classList.add('hidden');
  $('emu-page').classList.toggle('hidden', !on);
  if (on) {
    setBackdrop(null);
    const glow = $('ambient-glow');
    if (glow) glow.style.backgroundColor = '';
  }
}

function focusEmuCard() {
  const cards = Array.from(document.querySelectorAll('#emu-grid .emu-library-card'));
  if (!cards.length) { updateHero(null); return; }
  emuSelectedIndex = Math.max(0, Math.min(emuSelectedIndex, cards.length - 1));
  cards.forEach((card, index) => card.classList.toggle('sel', index === emuSelectedIndex));
  updateHero(emuGames[emuSelectedIndex] || null, emuSelectedIndex >= emuGames.length);
  setFocus(cards[emuSelectedIndex]);
}

function renderEmuManager() {
  const grid = $('emu-manager-grid');
  if (!grid) return;
  const helperCard = $('emu-helper-card');
  if (helperCard) grid.before(helperCard);
  grid.innerHTML = '';
  const managerCount = $('emu-manager-count');
  if (managerCount) managerCount.textContent = `${Object.keys(EMU_SYSTEMS).length} piattaforme`;
  Object.entries(EMU_SYSTEMS).forEach(([platform, [name, label, emulator]]) => {
    const status = emuManagerStatuses[platform];
    const installed = Boolean(status?.installed);
    const gameCount = emuGames.filter((game) => game.platform === platform).length;
    const configured = Boolean(status?.games_dir);
    const card = document.createElement('article');
    card.className = `emu-manager-card ${emuState.platform === platform ? 'active' : ''}`;
    const manualSetup = status?.manual_setup || '';
    const coreSelect = platform === 'retroarch' && installed
      ? `<label class="emu-core-picker">Core RetroArch<select data-f class="emu-core-select" aria-label="Core RetroArch"><option value="">Seleziona un core installato</option>${(status.cores || []).map((core) => `<option value="${esc(core.id)}" ${core.id === status.core ? 'selected' : ''}>${esc(core.name)} (${esc((core.extensions || []).slice(0, 5).join(', '))})</option>`).join('')}</select></label>`
      : '';
    const actionLabel = installed ? 'Aggiungi cartella giochi' : 'Scarica in FEYORA';
    card.innerHTML = `<div class="emu-manager-card-head"><span class="emu-manager-monogram">${esc(label.replace(/[^A-Z0-9]/gi, '').slice(0, 3).toUpperCase())}</span><span class="emu-manager-state ${installed ? 'ready' : ''}"><span class="emu-state-dot"></span>${status ? (installed ? 'Installato' : 'Non rilevato') : 'Controllo…'}</span></div><div class="emu-manager-card-title">${esc(emulator)}</div><div class="emu-manager-card-subtitle">${esc(name)}</div>${manualSetup ? `<span class="emu-manual-setup-tag" title="${esc(manualSetup)}">Configurazione al primo avvio</span>` : ''}<div class="emu-manager-card-meta"><span>${gameCount} ${gameCount === 1 ? 'gioco' : 'giochi'}</span><span>${configured ? 'Cartella impostata' : 'Cartella da scegliere'}</span></div><button type="button" data-f class="emu-manager-action ${!installed ? 'install' : ''}">${installed ? '<span class="material-symbols-outlined">folder_open</span>' : '<span class="material-symbols-outlined">download</span>'} ${actionLabel}</button>${coreSelect}`;
    const action = card.querySelector('.emu-manager-action');
    action.dataset.platform = platform;
    action.setAttribute('aria-label', `${actionLabel} ${emulator}`);
    action.onclick = async () => {
      if (!installed) {
        emuState.platform = platform;
        action.disabled = true;
        action.textContent = 'Download in corso…';
        await refreshEmuStatus();
        await installEmulator(platform);
        return;
      }
      await chooseEmuGamesFolder(platform);
    };
    if (installed) {
      const update = document.createElement('button');
      update.type = 'button';
      update.dataset.f = '';
      update.dataset.platform = platform;
      update.className = 'emu-manager-action emu-manager-update';
      update.setAttribute('aria-label', `Aggiorna ${emulator}`);
      update.innerHTML = '<span class="material-symbols-outlined">system_update_alt</span> Aggiorna';
      update.onclick = () => updateEmulator(platform);
      action.after(update);
    }
    const core = card.querySelector('.emu-core-select');
    if (core) {
      core.dataset.platform = platform;
      core.onchange = () => selectRetroArchCore(core.value);
    }
    grid.appendChild(card);
  });
}

async function refreshEmuManager() {
  const results = await Promise.all(Object.keys(EMU_SYSTEMS).map(async (platform) => {
    try {
      const response = await fetch(`/api/emu/status?platform=${encodeURIComponent(platform)}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Stato non disponibile');
      return [platform, data];
    } catch (error) {
      return [platform, null];
    }
  }));
  results.forEach(([platform, status]) => {
    if (status) emuManagerStatuses[platform] = status;
  });
  // Capture focus immediately before rebuilding: navigation may have moved
  // while the status requests were in flight.
  const focusedPlatform = focusEl?.dataset?.platform;
  renderEmuManager();
  if (focusedPlatform && !$('emu-manager-overview').classList.contains('hidden')) {
    const target = Array.from(document.querySelectorAll('#emu-manager-grid [data-f]'))
      .find((button) => button.dataset.platform === focusedPlatform);
    if (target) setFocus(target);
  }
}

function renderEmuGames() {
  const grid = $('emu-grid');
  grid.innerHTML = '';
  emuGames.forEach((game, index) => {
    const card = document.createElement('div');
    card.className = 'game-card group rounded-lg emu-library-card emu-game-card';
    card.dataset.path = game.id;
    card.dataset.name = game.name;
    card.dataset.platform = game.platform;
    card.setAttribute('role', 'button');
    const platformLabel = EMU_SYSTEMS[game.platform]?.[1] || game.platform_label || 'EMU';
    card.setAttribute('aria-label', `${game.name} · ${platformLabel}`);
    card.innerHTML = `<div class="art flex-1 min-h-[150px]"><span class="emu-platform-badge">${esc(platformLabel)}</span><span class="emu-selected-chip">A SELEZIONATO</span><div class="emu-game-caption"><span class="emu-game-title">${esc(game.name)}</span><span class="emu-game-system">${esc(EMU_SYSTEMS[game.platform]?.[0] || game.platform_label || 'Emulatore')}</span></div></div>`;
    setArt(card.querySelector('.art'), game, artUrl(game));
    card.onclick = () => {
      if (emuSelectedIndex === index) launchEmuGame(game.id, game.name, game.platform);
      else { emuSelectedIndex = index; focusEmuCard(); }
    };
    grid.appendChild(card);
  });
  const add = document.createElement('div');
  add.id = 'emu-add-tile';
  add.className = 'game-card add-tile emu-library-card';
  add.setAttribute('role', 'button');
  add.innerHTML = `<div class="flex flex-col items-center justify-center gap-2 w-full text-on-surface-variant py-8"><span class="material-symbols-outlined text-[56px] text-primary">sports_esports</span><span class="font-headline-sm font-bold text-on-surface">Gestisci emulatori</span><span class="font-body-sm">Installa emulatori e aggiungi cartelle giochi</span></div>`;
  add.onclick = openEmuConfiguration;
  grid.appendChild(add);
  renderEmuManager();
  focusEmuCard();
}

async function refreshEmuGames() {
  try {
    const response = await fetch('/api/emu/all-games', { cache: 'no-store' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Impossibile leggere i giochi.');
    emuGames = data.games || [];
  } catch (error) {
    emuGames = [];
    showToast(error.message || 'Impossibile leggere i giochi', 'error');
  }
  renderEmuGames();
  if (settings.sgdb_enabled) autoEmuArtwork();
}

const emuSgdbLookups = new Set();
async function autoEmuArtwork() {
  const pending = emuGames.filter((game) => !game.sgdb_done && !emuSgdbLookups.has(game.id));
  for (let i = 0; i < pending.length; i += 4) {
    const batch = pending.slice(i, i + 4);
    batch.forEach((game) => emuSgdbLookups.add(game.id));
    await Promise.all(batch.map(async (game) => {
      try {
        const response = await fetch(`/api/sgdb/art?id=${encodeURIComponent(game.id)}`);
        const data = await response.json();
        if (data.cover && !game.is_custom_cover) game.poster_url = data.cover;
        if (data.background && !game.is_custom_background) game.banner_url = data.background;
        game.sgdb_done = Boolean(data.cover || data.background || data.error);
        updateEmuCardArt(game);
        if (curGame() && curGame().id === game.id) updateHero(game);
      } catch (error) { /* ritentare alla successiva apertura */ }
    }));
  }
}

function updateEmuCardArt(game) {
  const card = Array.from(document.querySelectorAll('#emu-grid .emu-game-card')).find((item) => item.dataset.path === game.id);
  if (card) setArt(card.querySelector('.art'), game, artUrl(game));
}

function openEmuConfiguration() {
  $('home-content').after($('emu-page'));
  $('carousel-section').classList.add('hidden');
  $('home-widgets').classList.add('hidden');
  $('emu-grid').classList.add('hidden');
  $('emu-config').classList.remove('hidden');
  $('emu-manager-overview').classList.remove('hidden');
  $('emu-config-description').textContent = 'Installa un emulatore e aggiungi la cartella in cui tieni i tuoi giochi.';
  renderEmuManager();
  refreshEmuManager();
  $('emu-config').scrollTop = 0;
  setFocus($('emu-config-close'));
  loadEmuHelperQr();
}

async function launchEmuGame(path, name, platform = emuState.platform) {
  try {
    const response = await post('/api/emu/launch', { path, platform });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Avvio del gioco non riuscito.');
    showToast(`Avvio di ${name || data.name}`, 'sports_esports');
    if (window.SFX) SFX.setForeground(false);
  } catch (error) { showToast(error.message || 'Avvio del gioco non riuscito', 'error'); }
}

async function refreshEmuStatus() {
  try {
    const response = await fetch(`/api/emu/status?platform=${encodeURIComponent(emuState.platform)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Impossibile leggere lo stato.');
    Object.assign(emuState, data);
    emuManagerStatuses[emuState.platform] = data;
    renderEmuManager();
  } catch (error) {
    showToast(error.message || 'Impossibile controllare lo stato degli emulatori.', 'error');
  }
}

async function selectRetroArchCore(core) {
  if (!core) return;
  try {
    const response = await post('/api/emu/select', { platform: 'retroarch', emulator: 'retroarch', core });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Selezione core non riuscita.');
    await refreshEmuGames();
    showToast('Core RetroArch selezionato', 'check_circle');
  } catch (error) {
    showToast(error.message || 'Selezione core non riuscita', 'error');
  }
}

async function installEmulator(platform = emuState.platform) {
  emuState.platform = platform;
  try {
    const response = await downloadPost('/api/emu/install', { platform }, EMU_SYSTEMS[platform][2]);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Installazione non riuscita.');
    await refreshEmuStatus();
    await refreshEmuManager();
    showToast(`${EMU_SYSTEMS[platform][2]} installato. Ora aggiungi la cartella giochi.`, 'check_circle');
  } catch (error) {
    showToast(error.message || 'Installazione non riuscita.', 'error');
  } finally {
    renderEmuManager();
  }
}

async function updateEmulator(platform) {
  const button = document.querySelector(`.emu-manager-update[data-platform="${CSS.escape(platform)}"]`);
  if (button) { button.disabled = true; button.textContent = 'Aggiornamento…'; }
  emuState.platform = platform;
  try {
    const response = await downloadPost('/api/emu/update', { platform }, EMU_SYSTEMS[platform][2]);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Aggiornamento non riuscito.');
    await refreshEmuStatus();
    await refreshEmuManager();
    showToast(`${EMU_SYSTEMS[platform][2]} aggiornato. Configurazioni e giochi sono stati conservati.`, 'check_circle');
  } catch (error) {
    showToast(error.message || 'Aggiornamento non riuscito.', 'error');
  } finally {
    renderEmuManager();
  }
}

let emuFolderPickerPlatform = 'ps1';
let emuFolderPickerCurrent = '';

function chooseEmuGamesFolder(platform = emuState.platform) {
  emuState.platform = platform;
  emuFolderPickerPlatform = platform;
  emuFolderPickerCurrent = '';
  $('emu-folder-current').textContent = 'Scegli una posizione';
  $('emu-folder-status').textContent = 'Caricamento delle cartelle…';
  $('emu-folder-up').disabled = true;
  $('emu-folder-use').disabled = true;
  $('emu-folder-list').innerHTML = '';
  openModal('emu-folder');
  loadEmuDirectories();
}

async function loadEmuDirectories(path = '') {
  const list = $('emu-folder-list');
  const status = $('emu-folder-status');
  list.innerHTML = '';
  status.textContent = 'Caricamento delle cartelle…';
  try {
    const query = path ? `?path=${encodeURIComponent(path)}` : '';
    const response = await fetch(`/api/emu/directories${query}`, { cache: 'no-store' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Impossibile leggere le cartelle.');
    emuFolderPickerCurrent = data.current || '';
    $('emu-folder-current').textContent = emuFolderPickerCurrent || 'Posizioni rapide e unità disponibili';
    $('emu-folder-up').disabled = !data.parent;
    $('emu-folder-up').onclick = () => loadEmuDirectories(data.parent);
    $('emu-folder-use').disabled = !emuFolderPickerCurrent;
    $('emu-folder-use').onclick = selectEmuGamesFolder;
    $('emu-folder-cancel').onclick = closeModal;
    list.innerHTML = '';
    (data.entries || []).forEach((entry) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'emu-folder-entry';
      button.dataset.path = entry.path;
      button.innerHTML = `<span class="material-symbols-outlined" aria-hidden="true">${path ? 'folder' : (entry.name.startsWith('Unità ') ? 'hard_drive' : 'folder_special')}</span><span>${esc(entry.name)}</span>`;
      button.setAttribute('aria-label', `Apri cartella ${entry.name}`);
      button.onclick = () => loadEmuDirectories(entry.path);
      list.appendChild(button);
    });
    if (!list.children.length) list.innerHTML = '<div class="emu-folder-empty">Nessuna sottocartella disponibile in questa posizione.</div>';
    status.textContent = `${(data.entries || []).length} cartelle`;
    setFocus(list.querySelector('.emu-folder-entry') || ($('emu-folder-use').disabled ? $('emu-folder-cancel') : $('emu-folder-use')));
  } catch (error) {
    status.textContent = error.message || 'Impossibile leggere le cartelle.';
    list.innerHTML = '<div class="emu-folder-empty">Controlla di avere accesso a questa posizione, poi torna indietro e prova un’altra cartella.</div>';
    setFocus($('emu-folder-up').disabled ? $('emu-folder-cancel') : $('emu-folder-up'));
  }
}

async function selectEmuGamesFolder() {
  if (!emuFolderPickerCurrent) return;
  const useButton = $('emu-folder-use');
  const status = $('emu-folder-status');
  useButton.disabled = true;
  status.textContent = 'Aggiunta della cartella alla libreria…';
  try {
    const response = await post('/api/emu/games-folder', {
      platform: emuFolderPickerPlatform,
      folder: emuFolderPickerCurrent,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Selezione cartella non riuscita.');
    emuState.platform = emuFolderPickerPlatform;
    emuState.games_dir = data.games_dir;
    closeModal();
    await refreshEmuGames();
    await refreshEmuManager();
    showToast('Cartella giochi aggiunta', 'folder');
  } catch (error) {
    status.textContent = error.message || 'Selezione cartella non riuscita.';
    useButton.disabled = false;
  }
}

function showStorePage(on) {
  $('home-content').classList.toggle('hidden', on);
  $('store-page').classList.toggle('hidden', !on);
  if (on) {
    setBackdrop(null);
    const glow = $('ambient-glow');
    if (glow) glow.style.backgroundColor = '';
    if (!storeState.tiles.length && !storeState.loading) loadStore();
  }
}

async function loadStore(refresh = false) {
  const q = $('store-q').value.trim();
  const search = q.length >= 2;
  const my = ++storeState.token;
  storeState.loading = true;
  storeState.q = q;
  renderStore();
  try {
    const url = search ? `/api/store/search?q=${encodeURIComponent(q)}` : `/api/store/home${refresh === true ? '?refresh=true' : ''}`;
    const d = await (await fetch(url)).json();
    if (my !== storeState.token) return;
    storeState.tiles = d.tiles || [];
    storeState.errors = d.errors || {};
    storeState.updated = d.updated || 0;
  } catch (e) {
    if (my !== storeState.token) return;
    storeState.tiles = [];
    storeState.errors = { rete: 'connessione assente' };
  }
  storeState.mode = search ? 'search' : 'home';
  storeState.loading = false;
  renderStore();
}

async function openUrl(url, successMessage = null) {
  try {
    const r = await (await post('/api/open', { url })).json();
    if (r.ok) { showToast(successMessage || t('toast.open_page'), 'open_in_new'); sfx('playSelect'); return true; }
    return false;
  } catch (e) {
    return false;
  }
}

function storeOfferUrl(tile, preferred = null) {
  if (!tile || !tile.offers) return '';
  // Se l'utente ha scelto uno store, non aprire silenziosamente l'offerta di un altro.
  const candidates = preferred
    ? [tile.offers[preferred] && tile.offers[preferred].url]
    : [tile.best && tile.offers[tile.best] && tile.offers[tile.best].url,
      ...Object.values(tile.offers).map((offer) => offer && offer.url)];
  const url = candidates.find((value) => /^https?:\/\//i.test(String(value || '').trim()));
  return String(url || '').trim();
}

function storeSearchUrl(tile, store) {
  const query = encodeURIComponent(tile && tile.title || '');
  const locale = (I18N.localeTag && I18N.localeTag()) || 'it-IT';
  if (store === 'steam') return `https://store.steampowered.com/search/?term=${query}`;
  if (store === 'epic') return `https://store.epicgames.com/${locale.split('-')[0]}/browse?q=${query}`;
  if (store === 'xbox') return `https://www.xbox.com/${locale}/Search/Results?q=${query}`;
  return '';
}

async function openStoreTile(tile, preferred = null) {
  const store = preferred || tile.best || Object.keys(tile.offers || {})[0];
  const url = storeOfferUrl(tile, preferred);
  if (!url) { showToast(t('toast.open_page_err'), 'error'); return; }
  if (await openUrl(url)) return;
  // Se il link dell'offerta non si apre, passa subito alla ricerca sullo store reale.
  const directUrl = storeSearchUrl(tile, store);
  if (!directUrl || !await openUrl(directUrl, 'Apertura diretta')) showToast(t('toast.open_page_err'), 'error');
}

const STORE_ICONS = { steam: 'desktop_windows', epic: 'storefront', xbox: 'sports_esports' };
const STORE_LABEL = { steam: 'Steam', epic: 'Epic Games', xbox: 'Xbox Store' };
let storeSpot = null;

function offerText(o) {
  return o.free ? t('store.free') : (o.price == null ? '—' : fmtMoney(o.price, o.currency));
}

// "In evidenza" + pannello di confronto: segue il riquadro selezionato
function setStoreSpotlight(t) {
  const changed = t && (!storeSpot || storeKey(storeSpot) !== storeKey(t));
  storeSpot = t || null;
  const hero = $('store-hero');
  hero.classList.toggle('hidden', !t);
  if (!t) return;

  const best = t.best && t.offers[t.best];
  const priced = Object.entries(t.offers).filter(([, o]) => o.price != null).sort((x, y) => x[1].price - y[1].price);

  const tags = [`<span class="sh-tag sh-tag-hl">${esc(I18N.t('store.featured').toUpperCase())}${best && best.discount > 0 ? ' • ' + esc(I18N.t('store.top_discount').toUpperCase()) : ''}</span>`];
  if (best) tags.push(`<span class="sh-tag">${esc(I18N.t('store.best_in', { store: STORE_LABEL[t.best] }).toUpperCase())}</span>`);
  if (best && best.discount > 0) tags.push(`<span class="sh-tag" style="background:rgb(var(--c-tertiary-container));color:rgb(var(--c-on-tertiary-container))">-${best.discount}%</span>`);
  $('sh-tags').innerHTML = tags.join('');
  $('sh-title').textContent = t.title;
  $('sh-title').title = t.title;
  $('sh-sub').textContent = best ? I18N.t('store.price_on', { price: offerText(best), store: STORE_LABEL[t.best] }) : I18N.t('store.no_price');

  let note = '';
  if (priced.length >= 2) {
    const worst = priced[priced.length - 1];
    const diff = worst[1].price - priced[0][1].price;
    note = diff > 0.005 ? I18N.t('store.save', { x: fmtMoney(diff, priced[0][1].currency), store: STORE_LABEL[worst[0]] }) : I18N.t('store.same');
  } else if (priced.length === 1) {
    note = I18N.t('store.only', { store: STORE_LABEL[priced[0][0]] });
  }
  $('sh-note').textContent = note;

  const order = [...priced.map(([id]) => id), ...STORES.map(([id]) => id).filter((id) => !priced.some(([p]) => p === id))];
  const bestPrice = priced.length ? priced[0][1].price : null;
  $('sh-rows').innerHTML = order.map((id) => {
    const o = t.offers[id];
    if (!o) {
      return `<div class="sh-row na"><div class="flex items-center gap-space-md"><div class="sh-ico"><span class="material-symbols-outlined">${STORE_ICONS[id]}</span></div>
        <div class="flex flex-col"><span class="sh-name">${STORE_LABEL[id]}</span><span class="sh-sub">${esc(I18N.t('store.na'))}</span></div></div></div>`;
    }
    const isBest = id === t.best;
    const old = o.discount > 0 && o.original ? `<span class="sh-old">${esc(fmtMoney(o.original, o.currency))}</span>` : '';
    const off = o.discount > 0 ? `<span class="sh-off">${esc(I18N.t('store.off', { n: o.discount }).toUpperCase())}</span>` : '';
    const sub = isBest ? I18N.t('store.lowest') : (bestPrice != null && o.price != null ? I18N.t('store.vs_best', { x: fmtMoney(o.price - bestPrice, o.currency) }) : '');
    return `<div class="sh-row${isBest ? ' best' : ''}" data-url="${esc(o.url || '')}">
      <div class="flex items-center gap-space-md min-w-0"><div class="sh-ico"><span class="material-symbols-outlined">${STORE_ICONS[id]}</span></div>
        <div class="flex flex-col min-w-0"><span class="sh-name">${STORE_LABEL[id]}${isBest ? '<span class="sh-badge">' + esc(I18N.t('store.best_tag').toUpperCase()) + '</span>' : ''}</span><span class="sh-sub">${esc(sub)}</span></div></div>
      <div class="sh-price">${old}${esc(offerText(o))}${off}</div></div>`;
  }).join('');
  $('sh-rows').querySelectorAll('.sh-row[data-url]').forEach((r) => {
    r.onclick = () => { if (r.dataset.url) openUrl(r.dataset.url); };
  });

  $('sh-open-label').textContent = best ? I18N.t('store.open_on', { store: STORE_LABEL[t.best], price: offerText(best) }) : I18N.t('store.open');
  $('sh-open').dataset.url = best ? (best.url || '') : '';
  $('sh-updated').innerHTML = storeState.updated
    ? `<span class="material-symbols-outlined text-[14px]">sync</span>${esc(I18N.t('store.synced', { t: new Date(storeState.updated * 1000).toLocaleTimeString(I18N.localeTag(), { hour: '2-digit', minute: '2-digit' }) }))}` : '';

  const artwork = [t.hero || t.image || t.poster].filter(Boolean);
  $('sh-bg').style.backgroundImage = artwork.length
    ? artwork.map(url => `url("${cachedImageUrl(url, 'background').replace(/"/g, '%22')}")`).join(', ')
    : 'none';
  if (changed && !settings.reduce_motion && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    [$('sh-bg'), $('sh-title'), $('sh-sub')].forEach(el => {
      el.getAnimations().forEach(animation => animation.cancel());
      el.animate([{ opacity: 0 }, { opacity: getComputedStyle(el).opacity }], { duration: 280, easing: 'ease-out' });
    });
  }
}

function buildStoreTile(t, idx) {
  const el = document.createElement('div');
  el.className = 'store-card group';
  el.style.setProperty('--store-enter-delay', `${Math.min(idx, 7) * 35}ms`);
  el.dataset.i = idx;
  el.dataset.key = storeKey(t);
  const selected = storeState.selectedKey === el.dataset.key;
  el.classList.toggle('store-selected', selected);
  el.setAttribute('role', 'button');
  el.setAttribute('aria-pressed', String(selected));
  const best = t.best && t.offers[t.best];
  const badge = best ? `<span class="sc-badge">${esc(I18N.t('store.badge', { store: STORE_LABEL[t.best].replace(' Store', '').replace(' Games', '') }))}</span>` : '';
  const disc = best && best.discount > 0 ? `<span class="sc-disc">-${best.discount}%</span>` : '';
  const rows = STORES.map(([id]) => {
    const o = t.offers[id];
    if (!o) return `<div class="sc-row na"><span>${STORE_LABEL[id].replace(' Store', '').replace(' Games', '')}</span><span>${esc(I18N.t('store.nd'))}</span></div>`;
    const off = o.discount > 0 ? `<span class="sc-off">(-${o.discount}%)</span>` : '';
    return `<div class="sc-row${t.best === id ? ' best' : ''}" data-store="${id}"><span>${STORE_LABEL[id].replace(' Store', '').replace(' Games', '')}</span><span>${esc(offerText(o))}${off}</span></div>`;
  }).join('');
  const fav = isStoreFavorite(t);
  t.is_fav = fav;
  el.innerHTML = `<div class="sc-art"><span class="sc-fallback material-symbols-outlined">sports_esports</span>${t.image ? `<img alt="" loading="lazy" src="${esc(cachedImageUrl(t.image, 'store'))}">` : ''}${badge}${disc}<button type="button" class="store-fav${fav ? ' on' : ''}" title="${esc(I18N.t(fav ? 'store.remove_favorite' : 'store.add_favorite'))}"><span class="material-symbols-outlined">${fav ? 'favorite' : 'favorite_border'}</span></button></div>
    <h3 class="font-headline-sm text-headline-sm text-primary font-bold truncate px-1" title="${esc(t.title)}">${esc(t.title)}</h3>
    <div class="sc-prices">${rows}</div>
    <div class="sc-cta"><span>${esc(I18N.t('store.view_offer'))}</span><span class="material-symbols-outlined text-[16px]">arrow_forward</span></div>`;
  const img = el.querySelector('img');
  if (img) {
    const chain = [t.image2, t.poster].filter((u) => u && u !== t.image);
    let activeUrl = t.image;
    let directFallback = false;
    img.onerror = () => {
      if (!directFallback && activeUrl) {
        directFallback = true;
        img.src = activeUrl;
        return;
      }
      activeUrl = chain.shift();
      directFallback = false;
      if (activeUrl) img.src = cachedImageUrl(activeUrl, 'store');
      else img.remove();
    };
  }
  const open = (store) => openStoreTile(t, store);
  el.onclick = () => openStoreTile(t);
  el.querySelector('.store-fav').onclick = (ev) => { ev.stopPropagation(); toggleStoreFavorite(t); };
  el.onmouseenter = () => { if (storeSpot !== t) setStoreSpotlight(t); };
  el.querySelectorAll('.sc-row[data-store]').forEach((r) => {
    r.onclick = (ev) => { ev.stopPropagation(); open(r.dataset.store); };
  });
  return el;
}

function storeStickLabel() {
  const id = String(padState.id || '').toLowerCase();
  if (id.includes('playstation') || id.includes('dualshock') || id.includes('dualsense')) return 'L3';
  if (id.includes('nintendo') || id.includes('switch')) return 'Levetta sinistra';
  if (id.includes('xbox')) return 'LS';
  return 'L3';
}

function renderStoreFavoriteHint() {
  const key = $('store-fav-hint-key');
  const text = $('store-fav-hint');
  if (!key || !text) return;
  const label = storeStickLabel();
  key.textContent = label;
  text.textContent = `A: offerte · B: indietro · Y: cerca · X: aggiorna · ${label}: preferiti`;
}

function renderStore() {
  const grid = $('store-grid');
  renderStoreFavoriteHint();
  const hadFocus = focusEl && grid.contains(focusEl);
  const focusedKey = hadFocus ? focusEl.closest('.store-card')?.dataset.key : null;
  grid.innerHTML = '';
  const names = { steam: 'Steam', epic: 'Epic Games', xbox: 'Xbox', rete: 'Rete' };
  const bad = Object.keys(storeState.errors).map((k) => names[k] || k);
  $('store-title').textContent = storeState.mode === 'search' && storeState.q ? I18N.t('store.results', { q: storeState.q }) : I18N.t('store.latest');
  $('store-count').textContent = storeState.loading ? '…' : String(storeState.tiles.length);
  $('store-note').textContent = storeState.loading ? I18N.t('store.loading')
    : (bad.length ? I18N.t('store.unreachable', { list: bad.join(', ') }) : I18N.t('store.note'));
  const empty = !storeState.loading && storeState.tiles.length === 0;
  $('store-empty').classList.toggle('hidden', !empty);
  if (empty) {
    $('store-empty-text').textContent = bad.length ? I18N.t('store.empty_net')
      : (storeState.mode === 'search' ? I18N.t('store.empty_search') : I18N.t('store.empty_home'));
    setStoreSpotlight(null);
  }
  if (storeState.loading) {
    for (let i = 0; i < 8; i++) { const d = document.createElement('div'); d.className = 'store-skel'; grid.appendChild(d); }
    if (hadFocus) setFocus($('store-q'));
    return;
  }
  storeState.tiles.sort((a, b) => Number(isStoreFavorite(b)) - Number(isStoreFavorite(a)));
  storeState.tiles.forEach((t, i) => grid.appendChild(buildStoreTile(t, i)));
  if (!empty) {
    const keep = storeSpot && storeState.tiles.find((t) => t.title === storeSpot.title);
    setStoreSpotlight(keep || storeState.tiles[0]);
  }
  if (hadFocus) {
    const tiles = grid.querySelectorAll('.store-card');
    const keep = focusedKey ? Array.from(tiles).find((tile) => tile.dataset.key === focusedKey) : null;
    setFocus(keep || tiles[0] || $('store-q'));
  }
}

// Navigazione "spaziale": sceglie l'elemento più vicino nella direzione premuta
function spatialNext(list, from, dir) {
  if (!from) return list[0] || null;
  const fr = from.getBoundingClientRect();
  const fx = fr.left + fr.width / 2;
  const fy = fr.top + fr.height / 2;
  let best = null;
  let bestScore = Infinity;
  list.forEach((el) => {
    if (el === from) return;
    const r = el.getBoundingClientRect();
    const dx = r.left + r.width / 2 - fx;
    const dy = r.top + r.height / 2 - fy;
    let main; let cross;
    if (dir === 'right') { main = dx; cross = Math.abs(dy); }
    else if (dir === 'left') { main = -dx; cross = Math.abs(dy); }
    else if (dir === 'down') { main = dy; cross = Math.abs(dx); }
    else { main = -dy; cross = Math.abs(dx); }
    if (main <= 8) return;
    const score = main + cross * 2.5;
    if (score < bestScore) { bestScore = score; best = el; }
  });
  return best;
}

function navigateStore(dir) {
  const q = $('store-q');
  if (storeKeyboardOpen) {
    if (focusEl === q && dir === 'down') {
      setFocus($('store-virtual-keyboard').querySelector('.vk-key'));
      sfx('playMove');
      return;
    }
    if (focusEl && focusEl.closest('#store-virtual-keyboard')) {
      const keys = Array.from(document.querySelectorAll('#store-virtual-keyboard .vk-key'));
      const next = spatialNext(keys, focusEl, dir);
      if (next) setFocus(next);
      else if (dir === 'up' && Number(focusEl.dataset.row) === 0) setFocus(q);
      sfx('playMove');
      return;
    }
  }
  const rf = $('store-refresh');
  const so = $('sh-open');
  const sr = $('sh-refresh');
  const soOk = so && so.offsetParent !== null;
  const tiles = Array.from(document.querySelectorAll('#store-grid .store-card'));
  const tab = document.querySelector('#cats-nav .tab[data-cat="store"]');
  const firstBelow = soOk ? so : (tiles[0] || q);
  const focusedStoreRow = focusEl && focusEl.closest && focusEl.closest('.sc-row[data-store]');
  if (focusedStoreRow) {
    const card = focusedStoreRow.closest('.store-card');
    const rows = Array.from(card.querySelectorAll('.sc-row[data-store]'));
    const rowIndex = rows.indexOf(focusedStoreRow);
    let moved = false;
    if (dir === 'up' || dir === 'down') {
      const step = dir === 'up' ? -1 : 1;
      const next = rows[rowIndex + step];
      if (next) { setFocus(next); moved = true; }
    } else if (dir === 'left' || dir === 'right') {
      const nextCard = spatialNext(tiles, card, dir);
      if (nextCard) {
        const sameStore = nextCard.querySelector(`[data-store="${CSS.escape(focusedStoreRow.dataset.store)}"]`);
        setFocus(sameStore || nextCard);
        moved = true;
      }
    } else return;
    if (moved) sfx('playMove');
    return;
  }
  if (focusEl === q) {
    if (dir === 'right') setFocus(rf);
    else if (dir === 'down') setFocus(firstBelow);
    else if (dir === 'up') setFocus(tab);
    else return;
  } else if (focusEl === rf) {
    if (dir === 'left') setFocus(q);
    else if (dir === 'down') setFocus(firstBelow);
    else if (dir === 'up') setFocus(tab);
    else return;
  } else if (focusEl === so) {
    if (dir === 'right') setFocus(sr);
    else if (dir === 'up') setFocus(q);
    else if (dir === 'down') setFocus(tiles[0] || so);
    else return;
  } else if (focusEl === sr) {
    if (dir === 'left') setFocus(so);
    else if (dir === 'up') setFocus(q);
    else if (dir === 'down') setFocus(tiles[0] || sr);
    else return;
  } else {
    const next = spatialNext(tiles, focusEl, dir);
    if (next) setFocus(next);
    else if (dir === 'up') setFocus(soOk ? so : q);
    else return;
  }
  sfx('playMove');
}

// ---------------------------------------------------------------- Telemetry & Clock
async function pollTelemetry() {
  if (!homeWidgetsActive() || settings.widgets?.telemetry === false) return;
  try {
    const res = await fetch('/api/telemetry');
    if (!res.ok) return;
    const t = await res.json();
    $('telemetry-cpu-val').textContent = `${Math.round(t.cpu_percent)}%`;
    $('telemetry-cpu-bar').style.width = `${t.cpu_percent}%`;
    $('telemetry-ram-val').textContent = `${Math.round(t.ram_percent)}%`;
    $('telemetry-ram-bar').style.width = `${t.ram_percent}%`;
    $('ram-detail').textContent = `${t.ram_used_gb} / ${t.ram_total_gb} GB`;
  } catch (e) { /* noop */ }
}

function updateNet() {
  const on = navigator.onLine;
  $('net-ic').textContent = on ? 'wifi' : 'wifi_off';
  $('net-ic').classList.toggle('text-tertiary-fixed', on);
  $('net-ic').classList.toggle('text-error', !on);
}

function updateClock() {
  const now = new Date();
  $('clock').textContent = now.toLocaleTimeString(I18N.localeTag(), { hour: '2-digit', minute: '2-digit' });
  const dEl = $('clock-date');
  if (dEl) dEl.textContent = now.toLocaleDateString(I18N.localeTag(), { weekday: 'short', day: '2-digit', month: 'short' }).replace(/\./g, '').toUpperCase();
}

// ---------------------------------------------------------------- Bindings & Initialization
function blockPhysicalMouseInput() {
  let lastTouchAt = 0;
  let lastMouseAt = 0;
  let lastKeyboardAt = 0;
  const stop = (event) => {
    event.preventDefault();
    event.stopImmediatePropagation();
    event.stopPropagation();
  };

  const pointerEvents = ['pointerdown', 'pointerup', 'pointermove', 'pointerover', 'pointerout', 'pointerenter', 'pointerleave', 'pointercancel'];
  pointerEvents.forEach((type) => window.addEventListener(type, (event) => {
    if (!event.isTrusted) return;
    if (event.pointerType === 'touch' || event.pointerType === 'pen') {
      if (type === 'pointerdown') lastTouchAt = Date.now();
      return;
    }
    if (event.pointerType === 'mouse') {
      lastMouseAt = Date.now();
      stop(event);
    }
  }, { capture: true, passive: false }));

  const mouseEvents = ['mousedown', 'mouseup', 'mousemove', 'mouseover', 'mouseout', 'mouseenter', 'mouseleave', 'auxclick', 'contextmenu', 'dragstart', 'drop'];
  mouseEvents.forEach((type) => window.addEventListener(type, (event) => {
    if (!event.isTrusted) return;
    const touchGenerated = Date.now() - lastTouchAt < 900;
    if (!touchGenerated) {
      lastMouseAt = Date.now();
      stop(event);
    }
  }, { capture: true, passive: false }));

  window.addEventListener('keydown', (event) => {
    if (event.isTrusted) lastKeyboardAt = Date.now();
  }, { capture: true });

  window.addEventListener('click', (event) => {
    if (!event.isTrusted) return; // Activation via GamepadManager.el.click().
    const touchGenerated = !!(event.sourceCapabilities && event.sourceCapabilities.firesTouchEvents)
      || (Date.now() - lastTouchAt < 900 && lastTouchAt >= lastMouseAt);
    const keyboardGenerated = event.detail === 0 && Date.now() - lastKeyboardAt < 2000;
    if (!touchGenerated && !keyboardGenerated) stop(event);
  }, { capture: true, passive: false });

  window.addEventListener('wheel', (event) => {
    if (event.isTrusted) stop(event);
  }, { capture: true, passive: false });
}

function bind() {
  blockPhysicalMouseInput();
  ['pointerdown', 'keydown', 'wheel', 'touchstart'].forEach((eventName) => {
    window.addEventListener(eventName, markActivity, { passive: true });
  });
  window.addEventListener('blur', () => {
    if (window.SFX) SFX.setForeground(false);
    closeLaunchAfterFocusLoss();
  });
  window.addEventListener('focus', () => {
    if (launchReturnTimer) {
      clearTimeout(launchReturnTimer);
      launchReturnTimer = null;
    }
    if (window.SFX) SFX.setForeground(true);
    markActivity();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
      if (window.SFX) SFX.setForeground(document.hasFocus());
      markActivity();
    } else if (window.SFX) {
      SFX.setForeground(false);
      closeLaunchAfterFocusLoss();
    }
  });
  // Gli input del launcher sono usati anche senza mouse: apri la tastiera
  // virtuale quando l'utente li attiva con click o con A sul gamepad.
  document.addEventListener('click', (e) => {
    const input = e.target && e.target.closest ? e.target.closest('input[type="text"], input[type="password"]') : null;
    if (input) openOnScreenKeyboard();
  });

  // Hero action buttons
  $('btn-play').onclick = () => {
    if (currentCat === 'emu') {
      const game = curGame();
      return game ? launchEmuGame(game.id, game.name, game.platform) : openEmuConfiguration();
    }
    return hasLibraryTile() && selectedIndex === getFilteredGames().length + (hasAddTile() ? 1 : 0) ? openOwnedLibrary() : openLaunch();
  };
  $('owned-close').onclick = closeModal;
  $('owned-connect-accounts').onclick = () => { closeModal(); openSteamSetup(); };
  $('steam-setup-close').onclick = closeModal;
  $('steam-setup-submit').onclick = submitSteamSetupKey;
  $('btn-cover').onclick = openCoverModal;
  $('btn-fav').onclick = toggleFavorite;
  $('btn-details').onclick = openDetails;

  // Header buttons
  $('fsbtn').onclick = toggleFullscreen;
  $('setbtn').onclick = () => { openModal('settings'); sfx('playSelect'); };
  $('avbtn').onclick = openDetails;
  $('br-open').onclick = () => openApp('browser');
  $('md-remove').onclick = removeCustom;
  $('store-refresh').onclick = () => loadStore(true);
  $('emu-config-close').onclick = () => { showEmuPage(true); $('emu-config').classList.add('hidden'); $('emu-grid').classList.remove('hidden'); focusEmuCard(); };
  $('sh-open').onclick = () => { const u = $('sh-open').dataset.url; if (u) openUrl(u); };
  $('sh-refresh').onclick = () => loadStore(true);
  $('store-q').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') submitStoreSearch();
    else if (e.key === 'Escape') showStoreKeyboard(false);
  });
  initStoreKeyboard();
  let storeTimer = null;
  $('store-q').addEventListener('input', () => { clearTimeout(storeTimer); storeTimer = setTimeout(() => loadStore(), 700); });
  $('empty-rescan-btn').onclick = rescanLibrary;
  $('first-run-continue').onclick = () => closeModal();
  $('first-run-install').onclick = async () => {
    const button = $('first-run-install');
    button.disabled = true;
    try {
      const response = await post('/api/system/install-gamebar-widget', {});
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.detail || onboardingText('startError'));
      gamebarInstallStarted = true;
      $('first-run-status').textContent = onboardingText('waiting');
      $('first-run-status').classList.remove('error');
      if (gamebarStatusTimer) clearInterval(gamebarStatusTimer);
      gamebarStatusTimer = setInterval(refreshGamebarInstallStatus, 2500);
      setTimeout(() => { if (modalOpen === 'onboarding') refreshGamebarInstallStatus(); }, 1200);
    } catch (error) {
      gamebarInstallStarted = false;
      $('first-run-status').textContent = onboardingText('startError') + (error.message || '');
      $('first-run-status').classList.add('error');
      button.disabled = false;
    }
  };

  // Spotify controls
  $('sp-prev').onclick = () => mediaCmd('prev');
  $('sp-play').onclick = () => mediaCmd('toggle');
  $('sp-next').onclick = () => mediaCmd('next');
  $('sp-open').onclick = () => openApp('spotify');

  // Discord (tasto)
  $('dc-open').onclick = () => openModal('discord-social');
  $('discord-social-close').onclick = closeModal;
  $('discord-social-connect').onclick = connectDiscordSocial;
  $('discord-social-refresh').onclick = refreshDiscordSocial;
  $('discord-social-open-app').onclick = () => openApp('discord');

  // Details modal
  $('md-play').onclick = () => currentCat === 'emu' ? launchEmuGame((curGame() || {}).id, (curGame() || {}).name, (curGame() || {}).platform) : openLaunch();
  $('md-dlc').onclick = markCurrentEmuGameAsDlc;
  $('md-cover-btn').onclick = () => { closeModal(); openCoverModal(); };
  $('md-close').onclick = closeModal;
  $('md-close-top').onclick = closeModal;

  // Cover modal
  $('cp-browse-btn').onclick = browseCover;
  $('cp-reset-btn').onclick = resetCover;
  $('cp-apply-url-btn').onclick = () => applyCover((curGame() || {}).id, $('cp-url-in').value.trim());
  $('cp-close-btn').onclick = closeModal;
  $('cp-position-x').oninput = (e) => { coverPosition.x = Number(e.target.value); scheduleCoverPositionSave(); };
  $('cp-position-y').oninput = (e) => { coverPosition.y = Number(e.target.value); scheduleCoverPositionSave(); };

  // Settings modal
  $('st-close-top').onclick = closeModal;

  // Launch modal
  $('lcancel').onclick = closeModal;

  // Recalculate marquees on window resize
  let resizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      const g = curGame();
      if (g) updateHero(g);
      const selCard = document.querySelector('.game-card.sel');
      if (selCard && g) {
        setMarqueeText(selCard.querySelector('.card-title-box'), g.name, true);
      }
    }, 150);
  });
}

async function init() {
  const bootMinimum = new Promise((resolve) => setTimeout(resolve, 2450));
  bind();
  markActivity();

  try {
    const s = await (await fetch('/api/settings')).json();
    Object.assign(settings, s);
  } catch (e) { /* defaults */ }
  settings.platforms = Object.assign({ steam: true, epic: true }, settings.platforms);
  initSettingsAndLanguage();
  renderCategories();

  try {
    const gd = await (await fetch('/api/games')).json();
    allGames = gd.games || [];
  } catch (e) { console.error('games error:', e); }

  try {
    const st = await (await fetch('/api/stats')).json();
    totalHours = st.total_hours || 0;
    $('user-level').textContent = `${Math.round(totalHours)}H`;
  } catch (e) { /* noop */ }

  await fetchSysInfo();

  renderCarousel();
  focusCard();
  // Imposta esplicitamente la scena iniziale: senza questo passaggio il
  // target musicale può restare a zero fino alla prima apertura di un modal.
  syncMusicScene();
  if (settings.sgdb_enabled) fillSgdbArt();

  updateClock();
  setInterval(updateClock, 15000);

  updateNet();
  window.addEventListener('online', updateNet);
  window.addEventListener('offline', updateNet);

  syncBackgroundTasks();
  checkForFeyoraUpdate();
  await finishBootSequence(bootMinimum);
  const currentVersion = String(sysInfo?.version || 'unknown');
  let onboardingVersion = null;
  try { onboardingVersion = localStorage.getItem(ONBOARDING_VERSION_KEY); } catch (error) { /* storage can be disabled */ }
  if (onboardingVersion !== currentVersion) setTimeout(() => openModal('onboarding'), 350);
}

async function checkForFeyoraUpdate() {
  let updateWasAccepted = false;
  try {
    const result = await (await fetch('/api/system/update-check')).json();
    if (!result.available) return;
    const notes = result.notes ? `\n\nNovità:\n${result.notes}` : '';
    if (!window.confirm(`È disponibile FEYORA ${result.version}. Vuoi scaricare e installare l'aggiornamento?${notes}`)) return;
    updateWasAccepted = true;
    const response = await downloadPost('/api/system/update-start', {}, 'Aggiornamento FEYORA');
    const started = await response.json();
    if (!response.ok || !started.ok) throw new Error(started.detail || 'Aggiornamento non riuscito.');
    window.alert(`Installer FEYORA ${started.version} verificato. Il launcher si chiuderà e verrà riaperto al termine.`);
    fetch('/api/quit', { method: 'POST' }).catch(() => {});
  } catch (error) {
    console.error('Controllo aggiornamenti FEYORA:', error);
    // Errori di rete del controllo silenzioso non interrompono l'avvio.
    if (updateWasAccepted) window.alert(error.message || 'Aggiornamento FEYORA non riuscito.');
  }
}

window.addEventListener('DOMContentLoaded', init);
