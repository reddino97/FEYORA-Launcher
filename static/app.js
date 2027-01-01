// FEYORA Launcher - Obsidian Kinetic Engine
// Full Gamepad & Keyboard Spatial Navigation, Marquee Horizontal Text Scroller,
// Dual-Layer Cinematic Backdrop with Opacity Crossfade,
// WinRT Spotify Media Sync, PC Telemetry.

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// Un pad a due tasti degli anni Ottanta: Material Symbols non ne ha uno.
const RETRO_PAD = '<svg class="tab-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 7V5.2c0-1.4 1.8-.9 1.8-2.4"/><rect x="1.4" y="7" width="21.2" height="12" rx="2.2"/><path d="M6.6 10.7v4.6M4.3 13h4.6" stroke-width="2"/><path d="M11 15.2h2.2" /><g fill="currentColor" stroke="none"><circle cx="15.9" cy="14.3" r="1.55"/><circle cx="19.4" cy="12" r="1.55"/></g></svg>';

const CATS = [
  ['all', 'tab.games', 'sports_esports'],
  ['emu', 'tab.emu', RETRO_PAD],
  ['fav', 'tab.fav', 'favorite'],
  ['custom', 'tab.apps', 'widgets'],
  ['store', 'tab.store', 'shopping_bag']
];

let allGames = [];
let currentCat = 'all';
let selectedIndex = 0;
let modalOpen = null;          // null | 'cover' | 'details' | 'settings' | 'launch' | 'owned' | 'steam-setup' | 'emu-folder'
let focusEl = null;            // Element with current controller focus
let prevFocus = null;          // Focus restoration element upon modal close
let toastTimer = null;
let launchTimers = [];
let launchAccepted = false;
let launchReturnTimer = null;
let steamSetupPollTimer = null;
let steamSetupSuccessTimer = null;
let discordTimer = null;
let modalCloseTimer = null;
let idleTimer = null;
let idle = false;
let totalHours = 0;
let settings = { sfx: true, rumble: true, nick: 'Giocatore 1', platforms: { steam: true, epic: true, nexus: true }, theme: 'aurora', accent: 'feyora', tile_layout: 'portrait', sgdb_enabled: false };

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
    const cWidth = containerEl.clientWidth - inner.offsetLeft;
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

// `box` = [larghezza, altezza] in pixel CSS: il server prepara l'immagine per quella misura,
// perche' WebKit rimpicciolendola da se' la sgrana.
function cachedImageUrl(url, preset = 'cover', box = null) {
  if (!url) return url;
  const ratio = window.devicePixelRatio || 1;
  // Uno sfondo riempie lo schermo, e muovendosi cresce ancora un po'.
  if (!box && preset === 'background') box = [innerWidth * 1.1, innerHeight * 1.1];
  const size = box && box[0] > 0 && box[1] > 0
    ? `&w=${Math.ceil(box[0] * ratio)}&h=${Math.ceil(box[1] * ratio)}` : '';
  if (/^\/covers\//i.test(String(url))) {
    const filename = String(url).slice('/covers/'.length).split(/[?#]/, 1)[0];
    return `/api/cache/user-image?preset=${encodeURIComponent(preset)}&filename=${encodeURIComponent(filename)}${size}`;
  }
  if (!/^https?:\/\//i.test(String(url))) return url;
  return `/api/cache/image?preset=${encodeURIComponent(preset)}&url=${encodeURIComponent(url)}${size}`;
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
const fmtHours = (h) => (!h ? t('time.new') : h < 1 ? `${Math.max(1, Math.round(h * 60))}min` : `${Number.isInteger(h) ? h : h.toFixed(1)}h`);
const fmtMMSS = (s) => { s = Math.max(0, Math.floor(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
function fmtLast(ts) {
  if (!ts) return t('time.never_launched');
  const d = Math.floor((Date.now() / 1000 - ts) / 86400);
  if (d <= 0) return t('time.today');
  if (d === 1) return t('time.yesterday');
  if (d < 30) return t('time.days_ago', { n: d });
  return t('time.months_ago', { n: Math.floor(d / 30) });
}

let heldCue = null;             // { cue } mentre navigateWithSound decide quale suono serve
const sfx = (name, ...args) => {
  if (heldCue) { heldCue.cue = [name, ...args]; return; }
  try {
    if (!window.SFX || !SFX[name]) return;
    const box = focusEl?.isConnected ? focusEl.getBoundingClientRect() : null;
    SFX.pan = box?.width ? (box.left + box.width / 2) / window.innerWidth * 2 - 1 : 0;
    SFX[name](...args);
  } catch (e) { /* audio off */ }
};
const rumble = (kind) => { try { GamepadManager && GamepadManager[kind] && GamepadManager[kind](); } catch (e) { /* no gamepad */ } };
const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

const activeDownloads = new Map();
function downloadPost(url, body, title) {
  const operation = `${url}:${body?.platform || body?.launcher || ''}`;
  if (activeDownloads.has(operation)) return activeDownloads.get(operation).then(response => response.clone());
  let tray = document.getElementById('download-tray');
  if (!tray) {
    tray = document.createElement('section');
    tray.id = 'download-tray';
    tray.setAttribute('aria-label', t('tray.title'));
    document.body.appendChild(tray);
  }
  const card = document.createElement('article');
  card.className = 'download-card';
  card.innerHTML = '<div class="download-heading"><span class="material-symbols-outlined">download</span><strong></strong><button type="button" hidden>×</button></div><div class="download-phase" role="status" aria-live="polite"></div><div class="download-track" role="progressbar" aria-valuemin="0" aria-valuemax="100"><div class="download-fill"></div></div><div class="download-detail"></div>';
  card.querySelector('strong').textContent = title;
  card.querySelector('button').setAttribute('aria-label', t('set.close'));
  const phase = card.querySelector('.download-phase');
  const track = card.querySelector('.download-track');
  const fill = card.querySelector('.download-fill');
  const detail = card.querySelector('.download-detail');
  const close = card.querySelector('button');
  track.setAttribute('aria-label', title);
  close.onclick = () => card.remove();
  tray.appendChild(card);
  const phases = Object.fromEntries(['preparing', 'downloading', 'installing', 'complete', 'error'].map((name) => [name, t('tray.' + name)]));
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
      : state.phase === 'downloading' ? t('tray.received', { size: bytes(state.received) }) : '';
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
        detail.textContent = (error.detail && I18N.has(`lc.err.${error.detail}`) ? t(`lc.err.${error.detail}`) : error.detail) || t('tray.retry');
      } else setTimeout(() => card.remove(), 6000);
      return response;
    } catch (error) {
      finished = true;
      render({ phase: 'error' });
      detail.textContent = t('tray.lost');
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

// Un campo scelto con A o col mouse: la tastiera compare solo se e' attiva nelle impostazioni.
function focusTextInput(input) {
  if (!input) return;
  input.focus();
  if (settings.virtual_keyboard !== false) PadKeyboard.open(input);
}

function submitStoreSearch() {
  loadStore().then(() => {
    if (currentCat !== 'store' || PadKeyboard.target) return;
    enterStore();
  });
}

function showToast(msg, icon = 'info', duration = 2500) {
  const t = $('toast');
  if (!t) return;
  t.innerHTML = `<span class="material-symbols-outlined text-[18px] text-primary-container">${icon}</span><span></span>`;
  PadIcons.write(t.lastElementChild, String(msg));
  t.classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('on'), duration);
  if (icon === 'error' || icon === 'warning') sfx('playError');
}

// ---------------------------------------------------------------- Artwork Loader
const artUrl = (g) => (g.is_custom_cover ? g.poster_url : (g.poster_url || g.banner_url));
// La tessera scelta cresce del 25% e l'immagine respira ancora un po'.
const artBox = (el) => {
  const grow = el.closest('.game-card') ? 1.3 : 1.05;
  return [el.clientWidth * grow, el.clientHeight * grow];
};
function refitArt() {
  document.querySelectorAll('.art-holder > img[data-art-url]').forEach((img) => {
    const box = artBox(img.parentNode.parentNode);
    if (!box[0] || img.dataset.cacheFallback === 'true' || Math.abs(box[0] - Number(img.dataset.artWidth)) < 24) return;
    img.dataset.artWidth = box[0];
    img.src = cachedImageUrl(img.dataset.artUrl, img.dataset.artPreset, box);
  });
}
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
  // Senza copertina i disegni si somigliano: nelle caselle serve anche il nome.
  const icon = g.icon_url ? `<img class="art-app-icon" src="${esc(g.icon_url)}" alt="" onerror="this.remove()">` : '';
  const drawn = `${procArt(g)}${icon}<span class="art-name"><b>${esc(g.name)}</b></span>`;
  if (!url) { h.innerHTML = drawn; return; }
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
    h.innerHTML = drawn;
  };
  const box = preset === 'cover' ? artBox(el) : null;
  if (box) Object.assign(img.dataset, { artUrl: url, artPreset: preset, artWidth: box[0] });
  img.src = cachedImageUrl(url, preset, box);
  h.appendChild(img);
}

// ---------------------------------------------------------------- Filters & Carousel
const srcName = (g) => (g.source === 'Custom' ? t('hero.app') : (g.source === 'Emulator' ? (EMU_SYSTEMS[g.platform]?.[0] || g.platform_label || 'Emulatore') : g.source));
const isAppEntry = (g) => g.source === 'Custom' || g.source === 'Launcher';
const gameLibraryCount = () => allGames.filter((g) => !isAppEntry(g) && !g.is_hidden).length;
const hasAddTile = () => currentCat === 'all' || currentCat === 'custom';
const hasLibraryTile = () => currentCat === 'all';

// Ordine: ultimo aperto per primo (mai alfabetico). A parita': aggiunti/installati piu' di recente, poi ordine di scansione.
function sortGames(list) {
  const mode = settings.sort || 'recent';
  const order = new Map(list.map((g, i) => [g.id, i]));
  const keyOf = (g) => (mode === 'hours' ? (g.hours || 0) : mode === 'added' ? (g.added_at || 0) : (g.last_played || 0));
  return list.slice().sort((a, b) => {
    let d = keyOf(b) - keyOf(a);
    if (d) return d;
    d = (b.added_at || 0) - (a.added_at || 0);
    if (d) return d;
    return order.get(a.id) - order.get(b.id);
  });
}

function markGameRecentlyPlayed(gameId, lastPlayed) {
  const game = allGames.find((item) => item.id === gameId);
  const emuGame = emuGames.find((item) => item.id === gameId);
  if (game) game.last_played = lastPlayed;
  if (emuGame) emuGame.last_played = lastPlayed;

  if (currentCat === 'emu' && emuGame) {
    emuGames = sortGames(emuGames);
    emuSelectedIndex = emuGames.findIndex((item) => item.id === gameId);
    renderEmuGames();
  } else if (game && currentCat !== 'store') {
    selectedIndex = getFilteredGames().findIndex((item) => item.id === gameId);
    if (selectedIndex >= 0) renderCarousel();
  }
}

const platformShown = (g) => !(g.source === 'Steam' && settings.platforms.steam === false
  || g.source === 'Epic Games' && settings.platforms.epic === false
  || ['Nexus', 'Xbox'].includes(g.source) && settings.platforms.nexus === false);

function getFilteredGames() {
  if (currentCat === 'store') return [];
  const arriving = currentCat === 'all' ? downloads.filter((g) => platformShown(g) && !allGames.some(({ id }) => id === g.id)) : [];
  return arriving.concat(sortGames(allGames.filter((g) => {
    if (!platformShown(g)) return false;
    if (currentCat === 'hidden') return g.is_hidden;
    if (g.is_hidden) return false;
    if (currentCat === 'emu') return g.category === 'emu' || g.source === 'Emulator';
    if (currentCat === 'fav') return g.is_fav;
    if (currentCat === 'custom') return isAppEntry(g);
    if (currentCat === 'all' && isAppEntry(g)) return false;
    return true;
  })));
}
const curGame = () => currentCat === 'emu' ? (emuGames[emuSelectedIndex] || null) : (getFilteredGames()[selectedIndex] || null);

function renderCategories() {
  const nav = $('cats-nav');
  if (!nav) return;
  nav.innerHTML = '';
  // I giochi nascosti si aprono dalle impostazioni: la scheda c'e' solo mentre li si guarda.
  const hidden = currentCat === 'hidden' ? [['hidden', 'tab.hidden', 'visibility_off']] : [];
  CATS.filter(([id]) => id !== 'emu' || settings.show_emu !== false).concat(hidden).forEach(([id, label, icon]) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.cat = id;
    const on = id === currentCat;
    b.className = 'tab px-space-lg py-space-xs rounded-full font-headline-sm text-headline-sm flex items-center gap-1.5 transition-all cursor-pointer ' +
      (on ? 'bg-primary-container text-on-primary-container shadow-[0_0_24px_rgb(var(--c-primary-container)/0.4)]' : 'text-on-surface-variant hover:text-on-surface');
    b.title = t(label);
    b.setAttribute('aria-label', t(label));
    if (on) b.setAttribute('aria-current', 'page');
    b.innerHTML = `${icon.startsWith('<') ? icon : `<span class="material-symbols-outlined text-[18px]" aria-hidden="true">${icon}</span>`}<span class="tab-label ${on ? '' : 'hidden min-[1500px]:inline'}">${t(label)}</span>`;
    b.onclick = () => setCategory(id);
    nav.appendChild(b);
  });
}

function setCategory(id) {
  if (id === 'emu' && settings.show_emu === false) id = 'all';
  if (id === currentCat) return;
  const wasStore = currentCat === 'store';
  const wasEmu = currentCat === 'emu';
  const order = Array.from(document.querySelectorAll('#cats-nav .tab'), (tab) => tab.dataset.cat);
  const direction = order.indexOf(id) - order.indexOf(currentCat);
  currentCat = id;
  syncBackgroundTasks();
  syncMusicScene();
  selectedIndex = 0;
  renderCategories();
  sfx('playTab', direction);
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
    if (wasStore) showStorePage(false);
    showEmuPage(true);
    $('emu-config').classList.add('hidden');
    $('emu-grid').classList.remove('hidden');
    Promise.all([refreshEmuStatus(), refreshEmuGames()]).then(() => {
      if (currentCat === 'emu' && !$('emu-page').classList.contains('hidden') &&
          $('emu-config').classList.contains('hidden')) focusEmuCard();
    });
    return;
  }
  if (wasStore) {
    showStorePage(false);
  }
  if (wasEmu) {
    $('emu-config').classList.add('hidden');
    $('emu-grid').classList.remove('hidden');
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
  const arriving = game.download || gameUpdate(game);
  if (arriving) paintDownload(card.querySelector('.art'), arriving);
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
      centerCarouselCard(rail, card);
    }
  }

  if (announce) {
    sfx('playMove');
    rumble('rumbleSoft');
  }

  updateHero(g, isAdd, isLibrary, 160);
}

function updateHero(g, addMode = false, libraryMode = false, backdropDelay = 0) {
  const none = !g, item = g?.download, update = gameUpdate(g);
  const bare = addMode || Boolean(item);        // niente ore, preferiti e dettagli da mostrare
  const emuSetup = currentCat === 'emu' && addMode;

  // Horizontal scrolling marquee for Hero Title and Subtitle
  const titleBox = $('hero-title-box');
  const titleText = emuSetup ? t('emu.add_title') : (libraryMode ? t('owned.title') : (addMode ? t('hero.add_title') : (none ? t('hero.none') : g.name)));
  setMarqueeText(titleBox, titleText, true);

  const subBox = $('hero-subtitle-box');
  const subText = emuSetup ? t('emu.manage_d') : (libraryMode ? t('owned.tile_desc') : (addMode ? t('hero.add_sub') : (none ? t('hero.none_sub') : `${srcName(g)}${g.is_fav ? ' · ' + t('hero.favorite') : ''}`)));
  setMarqueeText(subBox, subText, true);

  const emuSpec = g && EMU_SYSTEMS[g.platform];
  const heroCategory = emuSetup ? 'EMU' : (currentCat === 'emu' && g ? (emuSpec?.[1] || g.platform_label || 'EMU') : (libraryMode ? t('owned.steam') : (addMode ? t('hero.add') : (none ? t('hero.empty') : item ? t(item.update ? 'dl.updating' : 'dl.title') : (g.is_fav ? t('hero.favorite') : t('hero.installed'))))));
  $('hero-category-label').textContent = heroCategory.toUpperCase();
  $('hero-status-text').textContent = (addMode ? t('hero.new') : (none ? t('hero.na') : item ? downloadText(item) : update ? (update.status === 'available' ? t('dl.available') : `${t('dl.updating')} · ${downloadText(update)}`) : t('hero.ready'))).toUpperCase();
  $('hero-status-icon').textContent = item || update ? DOWNLOAD_ICONS[(item || update).status] : 'play_arrow';
  $('hero-platform-text').textContent = currentCat === 'emu' ? (emuSpec?.[2] || (emuSetup ? 'FEYORA' : '--')).toUpperCase() : (addMode ? t('hero.app').toUpperCase() : (none ? '--' : srcName(g).toUpperCase()));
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
    ['hero-hours-pill', 'hero-last-pill'].forEach((id) => $(id).classList.toggle('hidden', Boolean(item)));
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
  ['btn-menu', 'btn-fav', 'btn-details'].forEach((id) => {
    $(id).classList.toggle('hero-action-placeholder', bare);
  });
  $('actions-strip').classList.toggle('is-empty', none && !addMode && !libraryMode);
  // Mantieni il riepilogo nel flusso anche sul tile "+": evita che la barra
  // della libreria salga quando il riepilogo non è disponibile.
  $('hero-stats').classList.toggle('is-add-placeholder', bare);
  $('btn-play-label').textContent = currentCat === 'emu' ? t(g ? 'btn.play' : 'emu.manage').toUpperCase() : (libraryMode ? t('owned.open').toUpperCase() : (addMode ? t('btn.add_app').toUpperCase() : (item ? t(downloadAction(item)).toUpperCase() : g && g.launcher_missing ? 'DOWNLOAD' : t('btn.play').toUpperCase())));
  clearTimeout(backdropSelectTimer);
  if (backdropDelay > 0) backdropSelectTimer = setTimeout(() => applyBackdrop(g), backdropDelay);
  else applyBackdrop(g);
  const glow = $('ambient-glow');
  if (glow) glow.style.backgroundColor = (g && g.palette && g.palette[2]) ? `${g.palette[2]}38` : '';
}

// ---------------------------------------------------------------- Favorites & Rescan
async function toggleFavorite() {
  const g = curGame();
  if (!g || g.download) return;
  g.is_fav = !g.is_fav;
  try {
    const r = await post('/api/favorite', { id: g.id, favorite: g.is_fav });
    if (!r.ok) throw new Error();
    sfx(g.is_fav ? 'playFavorite' : 'playOff');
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
  sfx('playSelect');
  try {
    const r = await post('/api/rescan');
    const d = await r.json();
    if (r.ok) {
      allGames = d.games || [];
      renderCarousel();
      fillGameArt();
      showToast(t('toast.scan_done', { n: allGames.length }), 'check_circle');
      sfx('playSuccess');
      rumble('rumbleHeavy');
    }
  } catch (e) {
    showToast(t('toast.scan_err'), 'error');
  }
}

// ---------------------------------------------------------------- Modals
const MODALS = {
  cover: 'm-cover', details: 'm-details', settings: 'm-settings', launch: 'launch', owned: 'owned-page', 'steam-setup': 'm-steam-setup', 'emu-folder': 'm-emu-folder', discord: 'm-discord', 'control-center': 'm-control-center', onboarding: 'first-run-onboarding', apps: 'apps-page', shots: 'shots-page', options: 'm-options', menu: 'm-game-menu', shop: 'm-shop', setup: 'setup-page'
};

const ONBOARDING_VERSION_KEY = 'feyora.first-run.version';
function setOnboardingLanguage() {
  const fields = {
    'first-run-eyebrow': 'eyebrow', 'first-run-title': 'title', 'first-run-desc': 'intro',
    'first-run-widget-title': 'widget', 'first-run-widget-desc': 'widget_d',
    'first-run-continue-label': 'continue', 'first-run-hint': 'hint'
  };
  Object.entries(fields).forEach(([id, key]) => { if ($(id)) $(id).textContent = t('ob.' + key); });
  $('first-run-status').textContent = '';
}

async function refreshGamebarInstallStatus() {
  try {
    const response = await fetch('/api/system/gamebar-status');
    if (!response.ok) throw new Error('status');
    const status = await response.json();
    if (status.update_available && !gamebarAutoUpdateStarted) {
      gamebarAutoUpdateStarted = true;
      gamebarInstallStarted = true;
      post('/api/system/install-gamebar-widget', {}).then((result) => {
        if (!result.ok) throw new Error('widget update failed');
      }).catch(() => {
        gamebarAutoUpdateStarted = false;
        gamebarInstallStarted = false;
      });
      if (!gamebarStatusTimer) gamebarStatusTimer = setInterval(refreshGamebarInstallStatus, 3500);
    }
    const widgetCard = $('first-run-widget-check')?.closest('.first-run-feature');
    widgetCard?.classList.toggle('installed', !!status.widget_installed);
    const allInstalled = !!status.widget_installed && !status.update_available;
    const justInstalled = allInstalled && gamebarInstallStarted;
    if (allInstalled) gamebarInstallStarted = false;
    $('first-run-install').disabled = allInstalled || gamebarInstallStarted;
    $('first-run-install-label').textContent = allInstalled ? t('ob.installed') : t('ob.install');
    PadIcons.write($('first-run-status'), allInstalled ? t(justInstalled ? 'ob.done' : 'ob.ready') : gamebarInstallStarted ? t('ob.waiting') : '');
    $('first-run-status').classList.remove('error');
    if (allInstalled && modalOpen === 'onboarding' && focusEl === $('first-run-install')) setFocus($('first-run-continue'));
    if (allInstalled && gamebarStatusTimer) { clearInterval(gamebarStatusTimer); gamebarStatusTimer = null; }
    return allInstalled;
  } catch (error) {
    $('first-run-status').textContent = t('ob.status_err');
    $('first-run-status').classList.add('error');
    return false;
  }
}

function finishBootSequence(minimumDelay) {
  return new Promise((resolve) => {
    Promise.resolve(minimumDelay).then(() => {
      const screen = $('boot-screen');
      window.SFX?.finishBootAudio();
      playHomeEntrance();
      screen?.classList.add('boot-exit');
      syncMusicScene();
      setTimeout(() => {
        if (screen) screen.hidden = true;
        resolve();
      }, 740);
    });
  });
}

function playHomeEntrance() {
  const root = document.documentElement;
  const reducedMotion = document.documentElement.classList.contains('reduce-motion') ||
      matchMedia('(prefers-reduced-motion: reduce)').matches;
  const feedback = (cue, vibrate = false) => {
    if (document.hidden || !document.hasFocus() || modalOpen) return;
    sfx(cue);
    if (vibrate) rumble('rumbleSoft');
  };
  if (reducedMotion) {
    root.classList.remove('home-entry-pending', 'home-entry-reveal');
    setTimeout(() => feedback('playReady', true), 740);
    return;
  }
  const rail = $('carousel-rail');
  const bounds = rail?.getBoundingClientRect();
  const cards = bounds ? Array.from(rail.children).filter(card => {
    const rect = card.getBoundingClientRect();
    return rect.right > bounds.left && rect.left < bounds.right;
  }) : [];
  const widgets = Array.from(document.querySelectorAll('#home-widgets > div')).filter(el => el.offsetParent !== null);
  const selectedCard = document.querySelector('.game-card.sel:not(.add-tile)');
  selectedCard?.classList.add('boot-light-sweep');
  if (selectedCard) setTimeout(() => selectedCard.classList.remove('boot-light-sweep'), 3000);
  const animate = (el, frames, delay, duration = 650) => {
    if (!el) return;
    el.animate(frames, { duration, delay: 500 + delay, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards' });
  };
  animate(document.querySelector('.app-header'), [{ opacity: 0, translate: '0 -100%' }, { opacity: 1, translate: '0 0' }], 0);
  cards.forEach((card, index) => animate(card, [{ opacity: 0, translate: '100vw 0' }, { opacity: 1, translate: '0 0' }], index * 85));
  const heroDelay = cards.length ? 650 + (cards.length - 1) * 85 : 180;
  animate($('hero-spotlight'), [{ opacity: 0 }, { opacity: 1 }], heroDelay, 2850);
  // Anche la riga "Recenti", che altrimenti comparirebbe da sola prima di tutto il resto.
  animate(document.querySelector('#carousel-section > div:first-child'), [{ opacity: 0 }, { opacity: 1 }], heroDelay);
  setTimeout(() => {
    root.classList.remove('home-entry-pending');
    root.classList.add('home-entry-reveal');
    setTimeout(() => root.classList.remove('home-entry-reveal'), 3000);
  }, 500 + heroDelay);
  widgets.forEach((widget, index) => animate(widget, [{ opacity: 0, translate: '100vw 0' }, { opacity: 1, translate: '0 0' }], 350 + index * 100));
  const settledAt = 3350 + Math.max(650 + Math.max(0, cards.length - 1) * 85,
    widgets.length ? 350 + (widgets.length - 1) * 100 : 0);
  setTimeout(() => feedback('playReady', true), settledAt);
}

function syncMusicScene() {
  if (!window.SFX) return;
  if (!SFX.bootFinished) { SFX.setMusicScene('silent'); return; }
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
  // Una finestra che si sta ancora chiudendo resterebbe aperta sotto quella nuova.
  if (modalCloseTimer && modalOpen !== name) closeModal(true);
  clearTimeout(modalCloseTimer);
  modalCloseTimer = null;
  if (modalOpen) $(MODALS[modalOpen])?.classList.remove('closing');
  if (name === 'settings') { protonState.asked = false; renderSettings(); if (IS_LINUX) loadLaunchers(); }
  if (name === 'discord') openDiscord();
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
  renderHints();
}

function closeModal(afterAnimation = false) {
  if (!modalOpen) return;
  if (modalOpen === 'shots' && shotOpen) { closeShot(); return; }
  if (modalOpen === 'options' && optionsBusy) return;     // Steam si sta chiudendo
  if (modalOpen === 'setup' && !Setup.leaving) return;    // finisce solo dal suo ultimo passo
  PadKeyboard.close();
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
    helperWatch = setTimeout(watchHelper, 5000);
  }
  if (modalOpen === 'shop') { shopOpen = null; shopPane('end'); }
  if (modalOpen === 'cover') {
    clearTimeout(artTimer);
    artTokens.cover++;
    artTokens.background++;
    artData = artShown = null;
    artFraming = artGoogle = '';
    googlePane('end');
  }
  if (modalOpen === 'onboarding') {
    const seenVersion = String(sysInfo?.version || 'unknown');
    settings.onboarding_version = seenVersion;
    try { localStorage.setItem(ONBOARDING_VERSION_KEY, seenVersion); } catch (error) { /* storage can be disabled */ }
    post('/api/settings', { onboarding_version: seenVersion }).catch(() => {});
    if (gamebarStatusTimer) { clearInterval(gamebarStatusTimer); gamebarStatusTimer = null; }
    gamebarInstallStarted = false;
  }
  $(MODALS[modalOpen]).classList.remove('on', 'closing');
  if (modalOpen === 'owned') $('owned-page').setAttribute('aria-hidden', 'true');
  if (modalOpen === 'onboarding') $('first-run-onboarding').setAttribute('aria-hidden', 'true');
  if (modalOpen === 'launch') {
    launchAccepted = false;
    if (window.SFX && document.hasFocus()) SFX.setForeground(true);
    launchTimers.forEach(clearTimeout);
    launchTimers = [];
    if (launchReturnTimer) {
      clearTimeout(launchReturnTimer);
      launchReturnTimer = null;
    }
  }
  const closed = modalOpen;
  if (closed === 'discord') clearInterval(discordTimer);
  modalOpen = closed === 'menu' ? menuBelow : null;
  menuBelow = null;
  syncMusicScene();
  syncBackgroundTasks();
  sfx('playClose');
  if (closed !== 'launch' || document.hasFocus()) rumble('rumbleSoft');   // non dentro il gioco

  if (closed === 'apps' && lastAddedApp) {
    showAddedApp(lastAddedApp);
  } else if (prevFocus && document.body.contains(prevFocus) && prevFocus.offsetParent !== null) {
    setFocus(prevFocus);
  } else if (modalOpen === 'owned') {
    setFocus(firstOwnedGame());
  } else {
    focusCard();
  }
  renderHints();
}

function returnToHome(foreground = true) {
  if (modalOpen) closeModal();
  if (modalOpen === 'setup') { if (window.SFX) SFX.setForeground(foreground); return; }
  if (currentCat !== 'all') setCategory('all');
  else focusCard();
  if (window.SFX) SFX.setForeground(foreground);
  syncMusicScene();
}

// Senza overlay le finestre non si vedono: si aspettano 30 secondi di fila dietro un'altra, che
// coprono launcher e anti-cheat, e il processo del gioco se si sa riconoscere.
function closeLaunchAfterFocusLoss() {
  if (!launchAccepted || modalOpen !== 'launch' || launchReturnTimer) return;
  launchReturnTimer = setTimeout(() => {
    launchReturnTimer = null;
    if (!launchAccepted || modalOpen !== 'launch') return;
    if (launchWatched || (launchKnown && launchPhase === 'starting')) closeLaunchAfterFocusLoss();
    else finishLaunch();
  }, 30000);
}

function modalFocusables() {
  if (!modalOpen) return [];
  if (modalOpen === 'onboarding') return [$('first-run-install'), $('first-run-continue')].filter((e) => e && !e.disabled && e.offsetParent !== null);
  if (modalOpen === 'emu-folder') return [$('emu-folder-up'), ...Array.from(document.querySelectorAll('#emu-folder-list .emu-folder-entry')), $('emu-folder-use'), $('emu-folder-cancel')].filter((e) => e && !e.disabled && e.offsetParent !== null);
  if (modalOpen === 'steam-setup') return [$('steam-setup-key'), $('steam-setup-submit'), $('steam-setup-allow'), $('steam-setup-close')].filter((e) => e && e.offsetParent !== null);
  if (modalOpen === 'discord') return [$('dc-share'), $('dc-autostart'), $('dc-connect'), ...document.querySelectorAll('#dc-friends .dc-friend'), $('dc-main'), $('dc-close')].filter((e) => e && !e.disabled && e.offsetParent !== null);
  if (modalOpen === 'owned') return Array.from(document.querySelectorAll('#owned-page .sf')).filter((e) => e && e.offsetParent !== null);
  if (modalOpen === 'settings') {
    const cats = Array.from($('set-cats').children);
    const act = cats.find((b) => b.classList.contains('active')) || cats[0];
    return [act, ...cats.filter((b) => b !== act), ...setPrims(), $('st-close-top')].filter(e => e && !e.disabled && e.offsetParent !== null);
  }
  if (modalOpen === 'apps') return [$('apps-q'), $('apps-file'), $('apps-close'), ...$('apps-grid').children].filter((e) => e.offsetParent !== null);
  if (modalOpen === 'shots') return (shotOpen ? [$('shot-phone'), $('shot-trash'), $('shot-back')] : [$('shots-phone'), $('shots-close'), ...$('shots-grid').children]).filter((e) => e.offsetParent !== null);
  if (modalOpen === 'setup') return Setup.focusables();
  if (modalOpen === 'menu') return [...$('gm-rows').children];
  if (modalOpen === 'options') return [...$('opt-rows').querySelectorAll('button'), $('opt-apply'), $('opt-close')].filter((e) => !e.disabled && e.offsetParent !== null);
  if (modalOpen === 'control-center') return Array.from(document.querySelectorAll('#m-control-center .cc-actions button'));
  if (modalOpen === 'details') {
    return [
      $('md-close'), $('md-dlc'), $('md-remove'), $('md-close-top')
    ].filter((e) => e && e.offsetParent !== null);
  }

  if (modalOpen === 'cover') return [...$('m-cover').querySelectorAll('header button, header input, .ap-card')].filter((e) => e.offsetParent !== null);
  if (modalOpen === 'shop') return [];               // la scelta si muove nella pagina del negozio
  if (modalOpen === 'launch') {
    return [$('lcancel')];
  }
  return [];
}

// ---- Dettagli: solo informazioni. Cio' che si fa col gioco sta nel suo menu (openGameMenu)
function openDetails() {
  const g = curGame();
  if (!g || g.download) return;
  $('md-src').textContent = srcName(g).toUpperCase();
  setMarqueeText($('md-title-box'), g.name, true);
  $('md-id').textContent = g.id;
  $('md-size').textContent = fmtSize(g.size_bytes);
  $('md-last').textContent = fmtLast(g.last_played);
  $('md-hours').textContent = g.hours ? fmtHours(g.hours) : t('time.never_played');
  $('md-path').textContent = g.install_path || g.launch_cmd || '-';
  $('md-remove').classList.toggle('hidden', g.source !== 'Custom');
  $('md-dlc').classList.toggle('hidden', currentCat !== 'emu' || !g.id);
  $('md-dlc').textContent = t('emu.dlc');
  openModal('details');
  sfx('playOpen');
}

// ---- Copertina e sfondo: a tutto schermo, con l'immagine scelta gia' al suo posto
let artMode = 'cover';           // 'cover' | 'background'
let artData = null;              // { cover, background, state: 'loading' | 'ready' | 'error' }
let artShown = null;             // l'immagine in anteprima
let artPosition = { x: 50, y: 50 };
let artFraming = '';             // asse lungo cui si sposta la copertina, mentre la si inquadra
let artTimer = null;
let artBusy = false;
let artGoogle = '';              // '' | 'loading' | 'open': Google Immagini sopra la pagina

const artList = () => (artData && artData[artMode]) || [];
const artUsed = (g, mode = artMode) => (mode === 'background' ? g.banner_url : artUrl(g)) || '';

// L'immagine gia' scaricata e pronta: si mostra senza un attimo di vuoto.
function loadArt(url, preset, box = null) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.alt = '';
    let direct = false;
    image.onload = () => resolve(image);
    image.onerror = () => {
      if (direct) { reject(new Error('image')); return; }
      direct = true;
      image.src = url;
    };
    image.src = cachedImageUrl(url, preset, box);
  });
}

function setArtLayer(url) {
  const layers = [...$('ap-bg').children];
  const front = layers.find((layer) => layer.classList.contains('on'));
  const back = layers.find((layer) => layer !== front);
  if (url) { back.style.backgroundImage = `url("${url.replace(/"/g, '%22')}")`; back.classList.add('on'); }
  front?.classList.remove('on');
}

// Copertina o sfondo al loro posto; quella che arriva dopo un cambio non si mostra piu'.
const artTokens = { cover: 0, background: 0 };
async function placeArtwork(mode, url) {
  const token = ++artTokens[mode], tile = $('ap-art');
  let image = null;
  try { if (url) image = await loadArt(url, mode, mode === 'background' ? null : artBox(tile)); } catch (e) { /* vuoto */ }
  if (token !== artTokens[mode]) return;
  if (mode === 'background') { setArtLayer(image ? image.src : ''); return; }
  tile.replaceChildren();
  if (image) { placeArt(image); tile.append(image); } else setArt(tile, curGame() || {}, '');
}

function showArt(item) {
  const g = curGame();
  if (!g) return;
  artShown = item;
  const parts = [item.source, item.game, item.shot ? t('cover.shot') : '', item.width ? `${item.width} × ${item.height}` : '',
    item.url && item.url === artUsed(g) ? t('cover.in_use') : ''].filter(Boolean);
  $('ap-info').textContent = parts.join(' · ');
  if (item.width && !item.sharp) {
    const low = document.createElement('span');
    low.textContent = t('cover.low');
    $('ap-info').append(low);
  }
  placeArtwork(artMode, item.url);
}

function placeArt(image = $('ap-art').querySelector(':scope > img')) {
  if (image) image.style.objectPosition = `${artPosition.x}% ${artPosition.y}%`;
}

// Quello che c'e' sotto il fuoco si prova subito; altrove si rivede l'immagine in uso.
function previewArt() {
  const g = curGame();
  if (!g || artFraming) return;
  const used = artUsed(g);
  const item = artList()[Number(focusEl?.closest('.ap-card')?.dataset.i ?? -1)] ||
    artList().find((entry) => entry.url === used) || { url: used };
  if (item === artShown) return;
  clearTimeout(artTimer);
  artTimer = setTimeout(() => { if (modalOpen === 'cover') showArt(item); }, 130);
}

function renderArtRail() {
  const g = curGame(), rail = $('ap-rail');
  if (!g) return;
  const background = artMode === 'background', used = artUsed(g), list = artList();
  const at = Number(focusEl?.closest('.ap-card')?.dataset.i ?? -1);
  $('ap-cover').setAttribute('aria-selected', String(!background));
  $('ap-background').setAttribute('aria-selected', String(background));
  $('ap-frame').hidden = background;
  $('m-cover').dataset.mode = artMode;
  rail.setAttribute('aria-busy', String(artData?.state === 'loading'));
  const text = document.createElement('p');
  text.textContent = t({ loading: 'cover.loading', error: 'cover.error' }[artData?.state] || 'cover.none');
  if (artData.state === 'loading') { rail.replaceChildren(text); return; }
  const google = document.createElement('button');
  google.type = 'button';
  google.className = 'ap-card ap-more';
  google.innerHTML = `<span class="material-symbols-outlined" aria-hidden="true">image_search</span>${esc(t('cover.google'))}`;
  google.onclick = () => openGoogle();
  const height = rail.clientHeight || innerHeight * .25;
  rail.replaceChildren(...list.map((item, i) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'ap-card' + (item.url === used ? ' used' : '');
    button.dataset.i = i;
    button.setAttribute('aria-pressed', String(item.url === used));
    button.setAttribute('aria-label', [item.source, item.width ? `${item.width} × ${item.height}` : ''].filter(Boolean).join(', '));
    loadArt(item.thumb || item.url, 'thumbnail', background ? [height * 16 / 9, height] : [height * .75, height])
      .then((image) => button.prepend(image), () => button.classList.add('broken'));
    if (item.url === used) button.insertAdjacentHTML('beforeend', '<span class="material-symbols-outlined" aria-hidden="true">check</span>');
    button.onclick = () => { setFocus(button); if (item.url === artUsed(g)) sfx('playMove'); else useArt(item.url); };
    return button;
  }), google);
  if (!artData.found[artMode]) google.before(text);       // al piu' c'e' l'immagine in uso
  if (at >= 0) setFocus(rail.children[Math.min(at, list.length - 1)]);
}

// Il fuoco va sull'immagine in uso, o sulla prima.
function focusArt() {
  const rail = $('ap-rail');
  setFocus(rail.querySelector('.ap-card.used') || rail.querySelector('.ap-card') || $(artMode === 'background' ? 'ap-background' : 'ap-cover'));
}

// Un'immagine scelta dal PC o da un link non e' fra quelle proposte: si aggiunge in testa.
function keepUsedArt(g) {
  for (const mode of ['cover', 'background']) {
    const url = artUsed(g, mode), custom = mode === 'background' ? g.is_custom_background : g.is_custom_cover;
    if (url && artData[mode] && !artData[mode].some((item) => item.url === url)) {
      artData[mode].unshift({ url, source: custom ? t('cover.mine') : srcName(g) });
    }
  }
}

function setArtMode(mode) {
  const g = curGame();
  if (!g || artFraming || mode === artMode) return;
  clearTimeout(artTimer);
  if (artShown && artShown.url !== artUsed(g)) placeArtwork(artMode, artUsed(g));   // provata, ma non scelta
  artMode = mode;
  artShown = null;
  renderArtRail();
  focusArt();
  previewArt();
  renderArtHints();
  sfx('playMove');
}

function renderArtHints(note = '') {
  $('ap-note').textContent = note;
  renderHints();
}

// La riga sotto i pulsanti: 'search', 'link' o nessuna.
function showArtRow(name, focus = true) {
  const before = ['search', 'link'].find((row) => !$(`ap-${row}-row`).hidden);
  for (const row of ['search', 'link']) {
    $(`ap-${row}-row`).hidden = row !== name;
    $(`ap-${row}`).setAttribute('aria-expanded', String(row === name));
  }
  if (focus && (name || before)) setFocus($({ search: 'ap-query', link: 'ap-url' }[name] || `ap-${before}`));
}

// Le immagini proposte per il gioco, o per il titolo scritto dall'utente.
async function loadArtChoices(query = '') {
  const g = curGame(), token = {};
  if (!g) return;
  artData = { state: 'loading', token };
  renderArtRail();
  let found = { state: 'error', cover: [], background: [] };
  try {
    const response = await fetch(`/api/game/covers?id=${encodeURIComponent(g.id)}&q=${encodeURIComponent(query)}`);
    if (!response.ok) throw new Error();
    const data = await response.json();
    found = { state: 'ready', cover: data.suggestions, background: data.background_suggestions };
  } catch (e) { /* restano l'immagine in uso, il PC, il link e Google */ }
  if (artData?.token !== token || modalOpen !== 'cover') return;
  artData = { ...found, token, found: { cover: found.cover.length, background: found.background.length } };
  keepUsedArt(g);
  const waiting = !focusEl?.isConnected || [$('ap-cover'), $('ap-background')].includes(focusEl);
  artShown = null;
  renderArtRail();
  if (waiting && !artGoogle) focusArt();
  previewArt();
}

function searchArt() {
  const query = $('ap-query').value.trim();
  if (!query) { setFocus($('ap-query')); return; }
  showArtRow('', false);
  setFocus($(artMode === 'background' ? 'ap-background' : 'ap-cover'));
  sfx('playSelect');
  loadArtChoices(query);
}

// ---- Google Immagini: una vista a parte, posata sulla pagina. I tasti passano da qui.
const googlePane = async (...command) => {
  try { return await window.pywebview.api.google_images(...command); } catch (e) { return false; }
};

async function openGoogle() {
  const query = $('ap-query').value.trim();
  if (!query || artGoogle || artFraming) return;
  const kind = artMode === 'background' ? 'background' : settings.tile_layout === 'landscape' ? 'wide' : 'cover';
  showArtRow('', false);
  artGoogle = 'loading';
  $('ap-pane').hidden = false;
  renderArtHints();
  sfx('playOpen');
  const footer = Math.round(innerHeight - $('ap-note').getBoundingClientRect().top + 12);
  if (await googlePane('open', query, kind, I18N.lang, footer)) return;
  closeGoogle(false);
  try {                                 // senza la vista: browser, e l'indirizzo si incolla
    await answerOf(await post('/api/game/covers/google', { query, kind, lang: I18N.lang }));
    showArtRow('link');
    showToast(t('cover.google_paste'), 'link', 7000);
  } catch (e) { showToast(t('cover.google_failed'), 'error'); }
}

function closeGoogle(sound = true) {
  if (!artGoogle) return;
  artGoogle = '';
  $('ap-pane').hidden = true;
  googlePane('hide');
  renderArtHints();
  if (sound) sfx('playBack');
}

// Lo chiama image_search.py.
async function googleEvent(message) {
  if (!artGoogle || modalOpen !== 'cover') { googlePane('end'); return; }
  if (message.event === 'ready') artGoogle = 'open';
  if (message.event === 'close') closeGoogle();
  if (message.event === 'missing') renderArtHints(t('cover.google_missing'));   // un avviso resterebbe coperto
  if (message.event === 'failed') { closeGoogle(false); showToast(t('cover.google_failed'), 'error'); }
  if (message.event !== 'picked' || !artData?.[artMode]) return;
  const { event, ...item } = message, data = artData, mode = artMode;
  try { await loadArt(item.url, mode, mode === 'background' ? null : artBox($('ap-art'))); }
  catch (e) { renderArtHints(t('cover.google_missing')); return; }
  if (!artGoogle || artData !== data || artMode !== mode) return;
  data[mode] = [item, ...data[mode].filter((entry) => entry.url !== item.url)];
  closeGoogle(false);
  artShown = null;
  renderArtRail();
  setFocus($('ap-rail').firstElementChild);       // si prova come le altre, poi si sceglie
  sfx('playSelect');
}

function googleAction(action) {
  if (action === 'b') closeGoogle();
  if (action === 'y') { closeGoogle(); showArtRow('search'); }
  if (artGoogle !== 'open') return;
  if (['left', 'right', 'up', 'down'].includes(action)) { googlePane(action); sfx('playMove'); }
  if (action === 'a') { renderArtHints(); googlePane('press'); sfx('playSelect'); }
}

async function openCoverModal() {
  const g = curGame();
  if (!g) return;
  artMode = 'cover';
  artShown = null;
  artFraming = '';
  $('ap-tile').removeAttribute('data-axis');
  artPosition = { x: Number(g.cover_position?.x ?? 50), y: Number(g.cover_position?.y ?? 50) };
  $('ap-title').textContent = g.name;
  $('ap-info').textContent = '';
  $('ap-url').value = '';
  $('ap-query').value = g.name.replace(/ \(\d+\)$/, '');
  showArtRow('', false);
  artGoogle = '';
  $('ap-pane').hidden = true;
  artData = { state: 'loading' };
  $('ap-art').replaceChildren();
  [...$('ap-bg').children].forEach((layer) => layer.classList.remove('on'));
  openModal('cover');
  renderArtRail();
  renderArtHints();
  sfx('playOpen');
  if (g.banner_url) placeArtwork('background', g.banner_url);
  loadArtChoices();
}

function artChanged(g, background, url, custom) {
  if (background) { g.banner_url = url; g.is_custom_background = custom; }
  else { g.poster_url = url; g.is_custom_cover = custom; }
  if (currentCat === 'emu') updateEmuCardArt(g);
  updateHero(g);
  if (modalOpen === 'cover' && curGame()?.id === g.id) {
    keepUsedArt(g);
    artShown = null;
    renderArtRail();
    previewArt();
  }
  refreshKeepSelection();
}

// call() salva e ritorna l'indirizzo della nuova immagine; vuoto se l'utente ha annullato.
async function changeArt(call, custom, done, failed) {
  const g = curGame(), background = artMode === 'background';
  if (!g || artBusy) return false;
  artBusy = true;
  try {
    const url = await call(g, background);
    if (url === undefined) return false;
    artChanged(g, background, url, custom);
    showToast(t(done), custom ? 'check_circle' : 'refresh');
    sfx('playSuccess');
    return true;
  } catch (e) {
    showToast(t(failed), 'error');
    return false;
  } finally { artBusy = false; }
}

async function answerOf(response) {
  if (!response.ok) throw new Error();
  return response.json();
}

const useArt = (url) => changeArt(async (g, background) => {
  await answerOf(await post(background ? '/api/game/background' : '/api/game/cover',
    background ? { id: g.id, background_url: url } : { id: g.id, cover_url: url }));
  return url;
}, true, 'toast.art_ok', 'toast.art_err');

const browseArt = () => changeArt(async (g, background) => {
  const data = await answerOf(await post('/api/game/cover/browse', { id: g.id, kind: background ? 'background' : 'cover' }));
  return data.status === 'ok' ? data.background_url || data.cover_url : undefined;
}, true, 'toast.art_ok', 'toast.file_err');

const resetArt = () => changeArt(async (g, background) => {
  const data = await answerOf(await post(background ? '/api/game/background/reset' : '/api/game/cover/reset', { id: g.id }));
  let url = data.default_background || data.default_cover || null;
  if (settings.sgdb_enabled) {      // la stessa che si vedrebbe al prossimo avvio
    try {
      const art = await (await fetch(`/api/sgdb/art?id=${encodeURIComponent(g.id)}`)).json();
      url = (background ? art.background : art.cover) || url;
    } catch (e) { /* senza rete resta quella ufficiale */ }
  }
  if (!background) { artPosition = { x: 50, y: 50 }; g.cover_position = { ...artPosition }; }
  return url;
}, false, 'toast.art_reset', 'toast.art_reset_err');

async function useArtLink() {
  const url = $('ap-url').value.trim();
  if (!/^https?:\/\/\S+$/i.test(url)) { showToast(t('cover.bad_link'), 'error'); setFocus($('ap-url')); return; }
  try { await loadArt(url, artMode, artMode === 'background' ? null : artBox($('ap-art'))); }
  catch (e) { showToast(t('cover.bad_link'), 'error'); return; }
  if (await useArt(url)) { $('ap-url').value = ''; showArtRow('', false); focusArt(); }
}

// ---- Inquadratura: la copertina si sposta solo nel verso in cui sporge dalla tessera
function startFraming() {
  const image = $('ap-art').querySelector(':scope > img');
  if (artMode !== 'cover' || !image) return;
  const tile = $('ap-art'), ratio = (image.naturalWidth / image.naturalHeight) / (tile.clientWidth / tile.clientHeight);
  if (Math.abs(ratio - 1) < .01) { showToast(t('cover.fits'), 'crop'); return; }
  clearTimeout(artTimer);
  artFraming = ratio > 1 ? 'x' : 'y';
  $('ap-tile').dataset.axis = artFraming;
  renderArtHints();
  sfx('playSelect');
}

function moveFraming(step) {
  const before = artPosition[artFraming];
  artPosition[artFraming] = Math.max(0, Math.min(100, before + step * 5));
  placeArt();
  sfx('playStep', artPosition[artFraming] === before ? 0 : step);
}

async function endFraming(save) {
  const g = curGame();
  artFraming = '';
  $('ap-tile').removeAttribute('data-axis');
  renderArtHints();
  if (!save) {
    artPosition = { x: Number(g.cover_position?.x ?? 50), y: Number(g.cover_position?.y ?? 50) };
    placeArt();
    sfx('playBack');
    return;
  }
  const position = { ...artPosition }, url = artShown?.url;
  try {
    await answerOf(await post('/api/game/cover/position', { id: g.id, ...position }));
    g.cover_position = position;
  } catch (e) { showToast(t('toast.art_err'), 'error'); return; }
  if (url && url !== artUsed(g)) { await useArt(url); return; }
  if (currentCat === 'emu') updateEmuCardArt(g);
  refreshKeepSelection();
  showToast(t('toast.art_ok'), 'check_circle');
  sfx('playSuccess');
}

// I tasti di questa pagina. Ritorna false per quelli uguali in ogni finestra.
function artAction(action) {
  if (artGoogle) { googleAction(action); return true; }
  if (artFraming) {
    const step = { left: -1, up: -1, right: 1, down: 1 }[action];
    if (step && ['left', 'right'].includes(action) === (artFraming === 'x')) moveFraming(step);
    if (action === 'a' || action === 'x') endFraming(true);
    if (action === 'b') endFraming(false);
    return true;
  }
  if (action === 'b' && !($('ap-link-row').hidden && $('ap-search-row').hidden)) { showArtRow(''); sfx('playBack'); return true; }
  const run = { lb: () => setArtMode('cover'), rb: () => setArtMode('background'), x: startFraming, y: resetArt }[action];
  if (run) run();
  return Boolean(run);
}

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

// ---- Avvio di un gioco
const LAUNCH_HOLD = 900;          // il tempo di vedere cosa parte e di annullare
const LAUNCH_SLOW = 45000;        // Steam puo' aggiornare il gioco prima di avviarlo
let launchWatched = true;         // l'overlay guarda le finestre e dira' quando il gioco disegna
let launchKnown = false;          // si puo' riconoscere il processo del gioco
let launchPhase = '';

function launchStatus(text, failed = false) {
  $('launch').classList.toggle('failed', failed);
  if ($('lstatus').textContent !== text) $('lstatus').textContent = text;
}

async function openLaunch(instance = null) {
  if (currentCat !== 'store' && hasAddTile() && selectedIndex === getFilteredGames().length) { addCustomApp(); return; }
  const g = curGame();
  if (!g || modalOpen === 'launch') return;
  if (g.download) { openDownload(g); return; }
  if (g.launcher_missing) { installLauncher(g.launcher_key, g.name); return; }
  launchAccepted = false;
  if (modalOpen) {
    $(MODALS[modalOpen]).classList.remove('on');
    focusEl = prevFocus;
    modalOpen = null;
  }
  if (g.instances?.length > 1 && !instance) { chooseInstance(g); return; }
  const art = g.banner_url || g.poster_url || artUrl(g);
  $('launch-bg').style.backgroundImage = art ? `url("${cachedImageUrl(art, 'background').replace(/"/g, '%22')}")` : 'none';
  $('lsource').textContent = g.source === 'Custom' ? '' : (g.source || '');
  $('ltitle').textContent = instance && instance.name !== g.name ? `${g.name} · ${instance.name}` : g.name;
  PadIcons.write($('lcancel'), t('launch.cancel'));
  launchStatus(t(g.source === 'Steam' ? 'launch.steam' : g.source === 'Epic Games' || g.category === 'epic' ? 'launch.epic' : 'launch.prep'));
  openModal('launch');
  sfx('playLaunch');
  rumble('rumbleHeavy');
  launchTimers.forEach(clearTimeout);
  launchTimers = [setTimeout(() => sendLaunch(g, instance), LAUNCH_HOLD)];
}

// ---- Steam, Epic e Nexus: installati da qui se mancano. I loro aggiornamenti si controllano da soli.
let launcherRows = null;

async function loadLaunchers(check = false, force = false) {
  try {
    const query = new URLSearchParams({ check, force });
    launcherRows = (await (await fetch(`/api/launchers?${query}`)).json()).launchers;
  } catch (e) { launcherRows = launcherRows || []; }
  if (modalOpen === 'settings' && setCatId === 'library') renderSettingsKeepFocus();
  return launcherRows;
}

async function installLauncher(key, name) {
  if (modalOpen === 'details' || modalOpen === 'menu') closeModal();
  sfx('playSelect');
  try {
    const response = await (IS_LINUX ? downloadPost : post)('/api/launcher/install', { launcher: key }, name);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail);
    showToast(t(data.page ? 'lc.page' : 'lc.done', { name }), data.page ? 'open_in_new' : 'check_circle', 6000);
    if (!data.page) rescanLibrary();
  } catch (e) {
    showToast(I18N.has(`lc.err.${e.message}`) ? t(`lc.err.${e.message}`) : t('lc.err.failed'), 'error', 7000);
  }
  loadLaunchers();
}

function launcherRow(item) {
  const about = [item.installed ? t('lc.installed', { version: item.version }).trim() : t(item.way === 'page' ? 'lc.missing_page' : 'lc.missing'),
    item.update && t(item.way === 'system' ? 'lc.update_system' : 'lc.update', { version: item.update })].filter(Boolean).join(' · ');
  const act = !item.installed || (item.update && item.way === 'appimage');
  return { type: 'button', id: `launcher_${item.id}`, label: item.name, desc: about,
    icon: item.update ? 'system_update_alt' : item.installed ? 'check_circle' : 'download',
    run: () => (act ? installLauncher(item.id, item.name) : checkLaunchers()) };
}

async function checkLaunchers() {
  showToast(t('lc.checking'), 'refresh');
  const found = (await loadLaunchers(true, true)).filter((item) => item.update);
  showToast(found.length ? t('lc.found', { list: found.map((item) => item.name).join(', ') }) : t('lc.none'), found.length ? 'system_update_alt' : 'check_circle', 6000);
}

// All'accensione, con calma; lo stesso aggiornamento si annuncia una volta sola.
async function announceLauncherUpdates() {
  const found = (await loadLaunchers(true)).filter((item) => item.update);
  const key = found.map((item) => `${item.id} ${item.update}`).join();
  if (!key || localStorage.getItem('feyora.launcher-updates') === key) return;
  localStorage.setItem('feyora.launcher-updates', key);
  showToast(t('lc.found', { list: found.map((item) => item.name).join(', ') }), 'system_update_alt', 7000);
}

// Piu' istanze dello stesso gioco (Prism Launcher): la prima e' l'ultima giocata.
function chooseInstance(g) {
  if (modalOpen) closeModal();
  const about = (item) => [[item.version, item.loader].filter(Boolean).join(' '), item.last_played ? fmtLast(item.last_played) : t('time.never_played')].filter(Boolean).join(' · ');
  openChoices(g, t('prism.choose'), g.instances.map((item) => [item.id, 'deployed_code', item.name, () => openLaunch(item), about(item)]));
}

async function sendLaunch(g, instance = null) {
  const failed = (text) => {
    if (modalOpen !== 'launch') { showToast(text, 'error', 5000); return; }
    launchStatus(text, true);
    PadIcons.write($('lcancel'), t('launch.home'));
    sfx('playError');
  };
  let data;
  try {
    const response = await post('/api/launch', { id: g.id, instance: instance?.id });
    data = await response.json();
    if (!response.ok) {
      const known = ['prism_open', 'prism_gone'].includes(data.detail);
      failed(known ? t(data.detail.replace('_', '.')) : t('launch.err', { e: data.detail || t('launch.fail') }));
      return;
    }
  } catch (e) { failed(t('launch.conn', { e: e.message })); return; }
  rumble('rumbleSoft');
  if (data.hud_warning) showToast(data.hud_warning, 'warning', 7000);
  if (window.SFX) SFX.setForeground(false);
  markGameRecentlyPlayed(g.id, data.last_played);
  if (modalOpen !== 'launch') return;     // tornato alla Home mentre la richiesta partiva
  launchAccepted = true;
  launchPhase = 'starting';
  PadIcons.write($('lcancel'), t('launch.home'));
  followLaunch(Date.now());
  // Il gioco puo' aver preso il focus prima della risposta.
  if (document.visibilityState === 'hidden' || !document.hasFocus()) closeLaunchAfterFocusLoss();
}

// La schermata resta finche' il gioco non disegna davvero: prima possono passare il client,
// un launcher e l'anti-cheat, e ognuno prende e lascia il primo piano.
async function followLaunch(since) {
  if (!launchAccepted || modalOpen !== 'launch') return;
  try {
    const state = await (await fetch('/api/launch/state')).json();
    if (!launchAccepted || modalOpen !== 'launch') return;
    launchPhase = state.phase;
    launchWatched = state.watched;
    launchKnown = state.known;
    if (state.phase === 'started' || state.phase === 'ended') { finishLaunch(); return; }
    if (Date.now() - since > LAUNCH_SLOW) launchStatus(t('launch.slow'));
    else if (state.phase === 'open') launchStatus(t('launch.open'));
  } catch (e) { /* si riprova */ }
  launchTimers = [setTimeout(followLaunch, 700, since)];
}

function finishLaunch() {
  launchAccepted = false;
  returnToHome(document.hasFocus());
}

// ---- Settings
async function quitApp() {
  try { await post('/api/quit'); } catch (e) { /* server closing */ }
  try { await window.pywebview.api.close(); } catch (e) { window.close(); }
}

// FEYORA si chiude da sola quando il passaggio riesce.
let gameModeSwitching = false;
async function switchGameMode(direction) {
  if (gameModeSwitching) return;
  gameModeSwitching = true;
  if (direction === 'enter') showToast(t(sysInfo?.legacy ? 'set.session_wait' : 'set.gamemode_wait'), 'sports_esports', 8000);
  try {
    const response = await post(`/api/gamemode/${direction}`);
    if (!response.ok) {
      const { detail } = await response.json();
      showToast(t(detail === 'gamemode_cancelled' ? 'set.gamemode_cancelled' : 'set.gamemode_failed'), 'error', 5000);
      gameModeSwitching = false;
    } else if ((await response.json()).status === 'session_ready') {     // FEYORA Legacy
      showToast(t('set.session_ready'), 'sports_esports', 12000);
      gameModeSwitching = false;
    }
  } catch (e) { gameModeSwitching = false; /* il server si e' gia' chiuso */ }
}

// Accendere il computer in FEYORA: {enabled} chiede la password, {next} vale una volta sola.
async function setBoot(change) {
  if ('enabled' in change) {
    if (sysInfo.gamemode === 'active') return showToast(t('set.boot_desktop'), 'desktop_windows', 6000);
    showToast(t('set.boot_wait'), 'lock', 8000);
  }
  try {
    const response = await post('/api/gamemode/boot', change);
    if (!response.ok) return showToast(t('set.boot_failed'), 'error', 5000);
    Object.assign(sysInfo, await response.json());
    if (change.enabled) showToast(t('set.boot_on'), 'sports_esports', 6000);
  } catch (e) { showToast(t('set.net_err'), 'error'); }
}

async function toggleFullscreen() {
  try { await window.pywebview.api.toggle_fullscreen(); }
  catch (e) {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen();
  }
}

// ---------------------------------------------------------------- Focus & Spatial Navigation
// Il riquadro che scorre intorno a un comando, se ne ha uno dentro la finestra aperta.
function scrollerOf(el) {
  for (let box = el.parentElement; box && box !== document.body && box.tagName !== 'DIALOG'; box = box.parentElement) {
    if (box.scrollHeight > box.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(box).overflowY)) return box;
  }
  return null;
}

// Navigate by actual geometry, including responsive grids and wrapped actions.
function moveSpatialFocus(elements, dir) {
  const list = elements.filter(el => el && el.isConnected && !el.disabled && el.offsetParent !== null);
  if (!list.includes(focusEl)) { setFocus(list[0]); return; }
  const origin = focusEl.getBoundingClientRect();
  const horizontal = dir === 'left' || dir === 'right';
  const cx = origin.left + origin.width / 2, cy = origin.top + origin.height / 2;
  const scroller = scrollerOf(focusEl), view = new Map();
  let best = null, bestInside = false, score = Infinity;
  for (const el of list) {
    if (el === focusEl) continue;
    const r = el.getBoundingClientRect();
    // Le righe scorse via stanno, sulla carta, dietro ai pulsanti fissi: finche' l'elenco ha
    // altre righe si resta dentro, e da fuori si entra solo su una riga che si vede.
    const inside = !horizontal && !!scroller?.contains(el);
    if (bestInside && !inside) continue;
    const box = scrollerOf(el);
    if (box && box !== scroller) {
      if (!view.has(box)) view.set(box, box.getBoundingClientRect());
      if (r.bottom <= view.get(box).top + 1 || r.top >= view.get(box).bottom - 1) continue;
    }
    const dx = r.left + r.width / 2 - cx, dy = r.top + r.height / 2 - cy;
    const forward = dir === 'left' ? -dx : dir === 'right' ? dx : dir === 'up' ? -dy : dy;
    if (forward <= 1) continue;
    const overlap = horizontal ? r.bottom > origin.top && r.top < origin.bottom : r.right > origin.left && r.left < origin.right;
    const distance = forward + (horizontal ? Math.abs(dy) : Math.abs(dx)) * 2 + (overlap ? 0 : 10000);
    if (distance < score || (inside && !bestInside)) { score = distance; best = el; bestInside = inside; }
  }
  if (!best) return;
  setFocus(best);
  sfx('playMove');
  // Sulla prima riga l'elenco torna del tutto in cima.
  if (bestInside && dir === 'up') {
    const top = best.getBoundingClientRect().top;
    if (!list.some((el) => scroller.contains(el) && el.getBoundingClientRect().bottom <= top)) scroller.scrollTop = 0;
  }
}

function setFocus(el, scroll = true) {
  if (!el || !el.isConnected || el.disabled || el.offsetParent === null || getComputedStyle(el).visibility === 'hidden') return;
  document.querySelectorAll('.focused').forEach((e) => e.classList.remove('focused'));
  focusEl = el;
  el.classList.add('focused');
  if (scroll) el.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'auto' });

  const storeCard = el.classList.contains('store-card') ? el : (el.closest && el.closest('.store-card'));
  if (storeCard) {
    const t = storeState.tiles[Number(storeCard.dataset.i)];
    if (t && t !== storeSpot) setStoreSpotlight(t);
  }

  if (el.classList.contains('emu-console') && el.dataset.console !== emuSpot) showEmuSystem(el.dataset.console);

  if (modalOpen === 'cover') previewArt();
  if (el.classList.contains('owned-game')) {
    const game = ownedGames().find((item) => ownedGameKey(item) === el.dataset.store + ':' + el.dataset.appid);
    if (game && game !== ownedShown) showOwnedGame(game);
  }

  // Update last tracked positions
  if (['btn-play', 'btn-menu', 'btn-fav', 'btn-details'].includes(el.id)) {
    lastActionBtn = el.id;
  }
  if (['sp-prev', 'sp-play', 'sp-next', 'sp-open', 'dc-open', 'br-open'].includes(el.id)) {
    lastWidgetBtn = el.id;
  }
  renderHints();
}

// Che cosa fanno i tasti adesso: solo quelli utili nel punto in cui si e'.
const SELECT = ['A', 'set.nav.select'], BACK = ['B', 'set.nav.back'];

function modalHints() {
  switch (modalOpen) {
    case 'launch': return [];                       // il suo pulsante ha gia' il tasto
    case 'onboarding': return [SELECT];
    case 'setup': return Setup.hints();
    case 'cover':
      if (artGoogle) return [['A', 'cover.pick'], ['Y', 'cover.rename'], BACK];
      if (artFraming) return [['LEFT_RIGHT', 'cover.frame'], ['A', 'cover.done'], BACK];
      return [focusEl?.closest('#ap-rail') ? ['A', 'cover.use'] : SELECT, ...(usable('ap-frame') ? [['X', 'cover.frame']] : []),
        ...(usable('ap-reset') ? [['Y', 'cover.reset']] : []), ['LB RB', artMode === 'cover' ? 'cover.background' : 'btn.cover'], BACK];
    case 'shop': return [SELECT, ['X', 'store.buy'], ['LT RT', 'hint.scroll'], BACK];
    case 'settings':
      return [...(focusEl?.querySelector?.('.sel-ctl, .set-cards') ? [['LEFT_RIGHT', 'set.nav.change']] : [SELECT]), ['LB RB', 'set.nav.category'], BACK];
    case 'owned':
      return [focusEl?.closest('#owned-grid') ? ['A', ownedDownload(focusEl.dataset) ? downloadAction(ownedDownload(focusEl.dataset)) : 'owned.install_action'] : SELECT,
        ['X', 'owned.sort'], ['Y', 'hint.search'], ...(ownedTabs().length > 1 ? [['LB RB', 'hint.store']] : []), BACK];
    case 'apps': return [focusEl?.closest('#apps-grid') ? ['A', 'hint.add_remove'] : SELECT, BACK];
    case 'shots':
      if (shotOpen) return [SELECT, ['LB RB', 'hint.more_shots'], BACK];
      return [focusEl?.closest('#shots-grid') ? ['A', 'hint.open'] : SELECT, BACK];
    default: return [SELECT, BACK];
  }
}

const usable = (id) => { const el = $(id); return !!el && !el.hidden && !el.disabled && !el.matches('.hidden, .hero-action-placeholder'); };

function pageHints() {
  const settingsKey = ['VIEW', 'set.title'];
  if (currentCat === 'store') {
    if (focusEl?.closest('.offer')) return [['A', 'store.page'], ['X', 'store.buy'], ['Y', 'btn.fav'], BACK];
    return [focusEl?.closest('.store-card') ? ['A', 'store.view_offer'] : SELECT, ['X', 'hint.search'], ['Y', 'btn.fav'], BACK, settingsKey];
  }
  if (focusEl?.closest('.emu-console')) return [['A', 'emu.actions_hint'], BACK, settingsKey];
  if (!focusEl?.closest('.game-card, #actions-strip')) return [SELECT, BACK, settingsKey];
  const game = curGame();
  const open = !focusEl.closest('.game-card, #btn-play') || !game ? SELECT : ['A', game.download ? downloadAction(game.download) : game.launcher_missing ? 'set.nav.select' : 'btn.play'];
  return [open, ...(game && usable('btn-details') ? [['X', 'btn.details'], ['Y', game.is_fav ? 'btn.unfav' : 'btn.fav'], ['MENU', 'hint.options']] : []), settingsKey];
}

let hintsShown = '';
function renderHints() {
  const hints = modalOpen ? modalHints() : pageHints();
  const key = JSON.stringify([settings.lang, settings.glyphs, hints]);
  if (key === hintsShown) return;
  hintsShown = key;
  $('pad-hints').innerHTML = hints.map(([pads, text]) => `<span>${pads.split(' ').map((pad) => PadIcons.html(pad)).join('')}${esc(t(text))}</span>`).join('');
}

function focusCard() {
  if (currentCat === 'emu') {
    if (managingEmulators()) enterEmuManager(); else focusEmuCard();
    return focusEl;
  }
  if (currentCat === 'store') {
    enterStore();
    return focusEl;
  }
  const sel = document.querySelector('.game-card.sel') || $('empty-rescan-btn') || $('btn-play');
  setFocus(sel);
  return sel;
}

// Identify current home zone
function getHomeZone() {
  // Un elemento tolto dalla pagina non dice piu' dove si era: qui si riparte dai comandi visibili.
  if (managingEmulators() && !focusEl?.offsetParent) return 'emu';
  if (!focusEl) return 'carousel';
  if (focusEl.closest && focusEl.closest('#emu-page')) return 'emu';
  if (focusEl.closest && focusEl.closest('#store-page')) return 'store';
  if (focusEl.id === 'avbtn' || focusEl.classList.contains('tab') || ['fsbtn', 'shotsbtn', 'setbtn'].includes(focusEl.id)) {
    return 'header';
  }
  if (['btn-play', 'btn-menu', 'btn-fav', 'btn-details'].includes(focusEl.id)) {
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
  return [$('avbtn'), ...tabs, $('fsbtn'), $('shotsbtn'), $('setbtn')].filter((e) => e && e.offsetParent !== null);
}

function getActionElements() {
  return [$('btn-play'), $('btn-menu'), $('btn-fav'), $('btn-details')].filter((e) => e && !e.disabled && e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden');
}

function getWidgetElements() {
  const spButtons = [$('sp-prev'), $('sp-play'), $('sp-next'), $('sp-open')];
  return [...spButtons, $('dc-open'), $('br-open')].filter((e) => e && e.offsetParent !== null);
}

function enterWidgets() {
  const list = getWidgetElements();
  setFocus(list.find((el) => el.id === lastWidgetBtn) || list[0]);
}

// Nei riquadri ci si muove come si vedono: di lato lungo la riga, che ricomincia da capo,
// e in verticale tra i comandi dello stesso riquadro (o di quello sotto, se sono impilati).
function widgetNeighbour(from, dir) {
  const a = from.getBoundingClientRect(), home = from.closest('#home-widgets > div').getBoundingClientRect();
  const others = getWidgetElements().filter((el) => el !== from).map((el) => ({ el, r: el.getBoundingClientRect(), box: el.closest('#home-widgets > div').getBoundingClientRect() }));
  const row = others.filter(({ r }) => r.bottom > a.top && r.top < a.bottom);
  const dx = ({ r }) => r.left + r.width / 2 - a.left - a.width / 2, dy = ({ r }) => r.top + r.height / 2 - a.top - a.height / 2;
  const nearest = (list, cost) => list.reduce((best, item) => (!best || cost(item) < cost(best) ? item : best), null)?.el;
  if (dir === 'up' || dir === 'down') {
    const sign = dir === 'up' ? -1 : 1;
    return nearest(others.filter((item) => !row.includes(item) && dy(item) * sign > 0 && item.box.right > home.left && item.box.left < home.right),
      (item) => dy(item) * sign * 2 + Math.abs(dx(item)));
  }
  const sign = dir === 'left' ? -1 : 1, ahead = (item) => dx(item) * sign > 1;
  return nearest(row.filter(ahead), (item) => Math.abs(dx(item)))
    || nearest(others.filter(ahead), (item) => Math.abs(dx(item)) + Math.abs(dy(item)) * 2)
    || nearest(row, (item) => dx(item) * sign);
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
      if (currentCat === 'emu') { focusCard(); sfx('playMove'); return; }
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
    if (managingEmulators()) {
      navigateEmuManager(dir);
      return;
    }
    const cards = Array.from(document.querySelectorAll('#emu-grid .emu-library-card'));
    const index = cards.indexOf(focusEl);
    if (index >= 0) {
      let target = index;
      if (dir === 'left' && index > 0) target--;
      else if (dir === 'right' && index < cards.length - 1) target++;
      else if (dir === 'up') { setFocus($('btn-play')); sfx('playMove'); return; }
      else if (dir === 'down') { enterWidgets(); return; }
      else return;
      emuSelectedIndex = target;
      focusEmuCard();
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
      enterWidgets();
      sfx('playMove');
    }
    return;
  }

  if (zone === 'widgets') {
    const next = widgetNeighbour(focusEl, dir);
    if (next) { setFocus(next); sfx('playMove'); }
    else if (dir === 'up') {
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

  if (modalOpen === 'discord' || modalOpen === 'menu') {
    const next = dir === 'up' || dir === 'down' ? list[idx < 0 ? 0 : idx + (dir === 'up' ? -1 : 1)] : null;
    if (next) { setFocus(next); sfx('playMove'); } else sfx('playEdge');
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

  if (modalOpen === 'options' && focusEl?.id === 'opt-proton' && (dir === 'left' || dir === 'right')) { cycleProton(dir === 'left' ? -1 : 1); return; }
  if (['details', 'apps', 'owned', 'shots', 'options', 'cover'].includes(modalOpen)) { moveSpatialFocus(list, dir); return; }

  // Generic fallback for any other modal
  if (dir === 'left' || dir === 'up') {
    const next = idx > 0 ? list[idx - 1] : list[list.length - 1];
    setFocus(next); sfx('playMove');
  } else if (dir === 'right' || dir === 'down') {
    const next = idx < list.length - 1 ? list[idx + 1] : list[0];
    setFocus(next); sfx('playMove');
  }
}

// Un solo punto decide il suono di una direzione: spostamento riuscito, comando specifico
// (scheda, valore) oppure fine corsa, che si sente una volta e non a ripetizione.
let edgeSounded = false;
function navigateWithSound(navigate, dir) {
  const before = [focusEl, selectedIndex, emuSelectedIndex];
  const held = heldCue = { cue: null };
  try { navigate(dir); } finally { heldCue = null; }
  const moved = [focusEl, selectedIndex, emuSelectedIndex].some((value, i) => value !== before[i]);
  if (held.cue && held.cue[0] !== 'playMove') sfx(...held.cue);
  else if (moved) sfx('playMove', dir === 'left' || dir === 'up' ? -1 : 1);
  else if (!edgeSounded) sfx('playEdge');
  edgeSounded = !moved && !held.cue?.[0].match(/Step|Tab/);
}

function activate() {
  const sounds = window.SFX?.calls;
  activateFocused();
  // Chi non ha un suono suo conferma comunque la pressione.
  if (window.SFX && SFX.calls === sounds) sfx(focusEl && !focusEl.disabled ? 'playSelect' : 'playEdge');
}

function activateFocused() {
  const el = focusEl;
  if (!el) return;
  if (el.disabled) return;
  if (el.tagName === 'INPUT') { if (el.type !== 'range') focusTextInput(el); return; }
  if (el.id === 'add-tile') { addCustomApp(); return; }
  if (el.id === 'library-tile') { openOwnedLibrary(); return; }
  if (el.id === 'emu-add-tile') { openEmuConfiguration(); return; }
  if (el.classList.contains('emu-core-select')) {     // col controller il menu non si apre: A passa al core dopo
    el.selectedIndex = (el.selectedIndex + 1) % el.options.length;
    el.onchange();
    return;
  }
  if (el.classList.contains('emu-game-card')) { launchEmuGame(el.dataset.path, el.dataset.name, el.dataset.platform); return; }
  if (el.classList.contains('set-cat')) { navigateSettings('right'); return; }
  if (el.classList.contains('game-card')) { openLaunch(); return; }
  el.click();
}

// Con il mouse vale la stessa regola: ogni pulsante risponde.
let soundsBeforeClick = 0;
document.addEventListener('click', (event) => { if (event.isTrusted) soundsBeforeClick = window.SFX?.calls; }, true);
document.addEventListener('click', (event) => {
  if (event.isTrusted && window.SFX && SFX.calls === soundsBeforeClick && event.target.closest?.('button, [data-f]')) sfx('playSelect');
});

// ---------------------------------------------------------------- Control Center (tasto Guida)
// Nei giochi il pannello e' disegnato dal renderer HUD; qui e' la stessa funzione dentro il launcher.
const CONTROL_CENTER_COPY = {
  it: { down: 'Abbassa', mute: 'Muto', unmute: 'Riattiva', up: 'Alza', close: 'Chiudi', muted: 'Muto' },
  en: { down: 'Lower', mute: 'Mute', unmute: 'Unmute', up: 'Raise', close: 'Close', muted: 'Muted' }
};
const controlCenterCopy = () => CONTROL_CENTER_COPY[settings.lang] || CONTROL_CENTER_COPY.en;

function toggleControlCenter() {
  if (modalOpen === 'control-center') return closeModal();
  if (!settings.hud_enabled) return;
  // Un avvio o una procedura guidata in corso non vanno interrotti.
  if (modalOpen && !['settings', 'details', 'discord'].includes(modalOpen)) return;
  if (modalOpen) closeModal();
  const copy = controlCenterCopy();
  for (const key of ['down', 'mute', 'up', 'close']) $('cc-' + key).textContent = copy[key];
  openModal('control-center');
  sfx('playOpen');
  updateControlCenter();
}

async function updateControlCenter(action) {
  if (action === 'up' || action === 'down') sfx('playStep', action === 'up' ? 1 : -1);
  try {
    const response = action ? await post('/api/audio/volume', { action }) : await fetch('/api/audio/volume');
    const state = await response.json();
    if (!response.ok) throw new Error(state.detail);
    const copy = controlCenterCopy();
    $('cc-volume').textContent = state.muted ? copy.muted : `${state.volume}%`;
    $('cc-mute').textContent = state.muted ? copy.unmute : copy.mute;
    $('cc-meter').style.width = `${state.muted ? 0 : Math.min(100, state.volume)}%`;
  } catch (error) {
    $('cc-volume').textContent = '--';
    showToast(error.message, 'error');
  }
}

document.querySelectorAll('#m-control-center [data-audio]').forEach((button) => {
  button.addEventListener('click', () => updateControlCenter(button.dataset.audio));
});
$('cc-close-btn').addEventListener('click', () => closeModal());

// ---------------------------------------------------------------- Gamepad & Input Listener
GamepadManager.on('action', ({ action }) => {
  markActivity();
  if (action !== 'guide' && action !== 'f11') {
    const field = PadKeyboard.target || document.activeElement;
    if (PadKeyboard.action(action)) {
      if (!PadKeyboard.target && field.offsetParent !== null) setFocus(field, false);
      return;
    }
    if (PadKeyboard.isText(field)) {    // scrittura con la tastiera vera
      field.blur();
      if (action === 'b') { sfx('playBack'); return; }
    }
  }
  if (action === 'guide') return toggleControlCenter();
  // FEYORA is primarily gamepad-driven. Attempt to unlock WebView2 audio on
  // controller input so music and UI cues work without a mouse/keyboard click.
  if (window.SFX) SFX.unlockMusic();
  if (modalOpen === 'owned' && (action === 'lb' || action === 'rb')) { switchOwnedStore(action === 'lb' ? -1 : 1); return; }
  if (modalOpen === 'shots' && shotOpen && (action === 'lb' || action === 'rb')) { stepShot(action === 'lb' ? -1 : 1); return; }
  if (modalOpen === 'settings' && (action === 'lb' || action === 'rb')) { switchSetCat(action === 'lb' ? -1 : 1, true); return; }
  if (action === 'f11') return toggleFullscreen();
  if (modalOpen === 'setup') return Setup.action(action);

  if (modalOpen) {
    if (modalOpen === 'cover' && artAction(action)) return;
    if (modalOpen === 'shop') return shopAction(action);
    if (action === 'b') {
      if (modalOpen === 'settings' && focusEl?.closest('#set-panel')) {
        setFocus($('set-cats').querySelector('.active')); sfx('playBack'); return;
      }
      return closeModal();
    }
    if (modalOpen === 'launch') {
      if (action === 'a') return activate();
      return;
    }
    if (['left', 'right', 'up', 'down'].includes(action)) {
      return navigateWithSound(navigateModal, action);
    }
    if (action === 'a') return activate();
    if (modalOpen === 'owned' && action === 'x') return cycleOwnedSort();
    if (modalOpen === 'owned' && action === 'y') return focusTextInput($('owned-q'));
    if (modalOpen === 'details' && action === 'y') return toggleFavorite();
    // Il tasto che apre una finestra la richiude.
    if (modalOpen === 'details' && (action === 'x' || action === 'info')) return closeModal();
    if (modalOpen === 'menu' && action === 'start') return closeModal();
    if (modalOpen === 'settings' && (action === 'select' || action === 'start')) return closeModal();
    return;
  }

  // Home Screen
  switch (action) {
    case 'left': case 'right': case 'up': case 'down':
      return navigateWithSound(navigateHome, action);
    case 'a':
      return activate();
    case 'b':
      if (getHomeZone() === 'emu') {
        if (managingEmulators()) {
          if (focusEl?.closest('#eh-rows')) return leaveEmuActions();
          closeEmuManager();
          sfx('playBack');
          return;
        }
        setCategory('all');
        return;
      }
      if (focusEl?.closest('.offer')) return leaveOffers();
      if (getHomeZone() === 'store') {
        // Da una ricerca si torna alla vetrina, dalla vetrina alla libreria.
        if (!storeState.q) { setCategory('all'); return; }
        $('store-q').value = '';
        sfx('playBack');
        loadStore().then(() => { if (currentCat === 'store' && !modalOpen) enterStore(); });
      } else if (getHomeZone() !== 'carousel') {
        focusCard();
        sfx('playBack');
      } else if (currentCat !== 'all') setCategory('all');
      return;
    case 'x':
      if (currentCat !== 'store') return openDetails();
      if (focusEl?.closest('.offer')) return buyGame(storeSpot, focusEl.closest('.offer').dataset.store);
      focusTextInput($('store-q'));
      sfx('playMove');
      return;
    case 'y':
      if (currentCat !== 'store') return toggleFavorite();
      return storeSpot ? toggleStoreFavorite(storeSpot) : undefined;
    case 'start':
      if (openGameMenu()) return;
      openModal('settings');
      sfx('playOpen');
      return;
    case 'select':
      openModal('settings');
      sfx('playOpen');
      return;
    case 'info':
      return currentCat === 'store' ? undefined : openDetails();
    case 'refresh':
      return currentCat === 'store' ? loadStore(true) : rescanLibrary();
    case 'lb':
      return cycleCategory(-1);
    case 'rb':
      return cycleCategory(1);
    case 'lt':
      return currentCat === 'store' || managingEmulators() ? pageStore(-1) : selectGame(Math.max(0, selectedIndex - 5));
    case 'rt':
      return currentCat === 'store' || managingEmulators() ? pageStore(1) : selectGame(selectedIndex + 5);
  }
});

let padState = { connected: false, id: '' };
function renderNickname() {
  $('user-nickname').textContent = (!settings.nick || settings.nick === 'Giocatore 1' ? t('nick.default') : settings.nick).toUpperCase();
}

function renderPadLabel() {
  const pads = Array.from(navigator.getGamepads?.() || []).filter((pad) => pad?.connected);
  const activePads = pads.length ? pads : (padState.connected ? [{ id: padState.id }] : []);
  const name = activePads.length ? activePads.map((pad) => (pad.id || t('tip.pad')).replace(/\(.*$/, '').trim().slice(0, 28)).join(', ') : t('w.no_pad');
  $('gp-icons').innerHTML = activePads.map((_, i) => `<span class="material-symbols-outlined gp-icon gp-color-${i % 4}">sports_esports</span>`).join('');
  $('dock-gamepad-label').textContent = name;
  $('gp-pill').classList.toggle('text-tertiary-fixed', activePads.length > 0);
  $('gp-pill').dataset.state = activePads.length ? 'online' : 'offline';
  $('gp-pill').setAttribute('aria-label', name);
  $('gp-pill').title = name;
}
GamepadManager.on('connectionChange', ({ connected, id }) => {
  markActivity();
  padState = { connected, id };
  renderPadLabel();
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
      media = { active: true, app: IS_LINUX ? m.app : '', playing: m.playing, position: m.position, duration: m.duration, key: m.key, stamp: Date.now() };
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
  $('sp-app').textContent = media.app || 'Spotify';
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

async function openApp(target, options = {}) {
  try {
    const r = await (await post(target === 'discord' ? '/api/discord/open' : '/api/open', { target, ...options })).json();
    // Dentro FEYORA e' l'overlay a dire che si sta aprendo.
    if (r.ok && target === 'discord' && !discord?.inside) showToast(t('dc.opening'), 'open_in_new');
    if (!r.ok) showToast(t('toast.app_err', { x: ({ spotify: 'Spotify', discord: 'Discord', browser: t('w.the_browser') })[target] || target }), 'error');
  } catch (e) {
    showToast(t('toast.app_err2'), 'error');
  }
}

// ---------------------------------------------------------------- Discord
let discord = null;          // ultima risposta di /api/discord
let discordStart = 0;        // inizio della partita, sull'orologio di questa pagina
let discordOpening = 0;      // fino a quando mostrare che Discord si sta aprendo

function openDiscord() {
  let seconds = 0;
  renderDiscord();
  refreshDiscord();
  clearInterval(discordTimer);
  discordTimer = setInterval(() => {
    renderDiscordClock();
    if (++seconds % 3 === 0) refreshDiscord();
  }, 1000);
}

async function refreshDiscord() {
  try {
    discord = await (await fetch('/api/discord', { cache: 'no-store' })).json();
    if (discord.running) discordOpening = 0;
    discordStart = Date.now() - discord.elapsed * 1000;
    if (discord.social && modalOpen === 'discord') refreshDiscordFriends();
  } catch (error) { return; }   // il prossimo tentativo e' fra tre secondi
  if (modalOpen === 'discord') renderDiscord();
}

function renderDiscord() {
  const d = discord || {};
  const sharing = !!settings.discord_presence;
  const opening = !d.running && Date.now() < discordOpening;
  const elsewhere = d.inside && d.place === 'desktop';
  const status = !discord ? '' : !d.client ? t('dc.missing') : opening ? t(d.inside ? 'dc.opening_here' : 'dc.opening')
    : elsewhere ? t('dc.elsewhere')
    : d.error && sharing ? t('dc.error') : d.user ? t('dc.connected', { x: d.user.name })
    : t(d.running ? 'dc.open' : 'dc.closed');
  $('dc-status').textContent = status;
  $('dc-status').dataset.state = d.error && sharing ? 'error' : d.running ? 'on' : 'off';
  document.querySelectorAll('#dc-preview, #m-discord .dc-row').forEach((el) => el.classList.toggle('hidden', !!discord && !d.client));
  [['dc-share', sharing], ['dc-autostart', !!settings.discord_autostart]].forEach(([id, on]) => {
    $(id).setAttribute('aria-checked', on);
    $(id).querySelector('.tg').classList.toggle('on', on);
  });

  const name = d.user?.name || settings.nick || 'FEYORA';
  $('dc-name').textContent = name;
  setDiscordImage($('dc-avatar'), d.user?.avatar, esc(name.slice(0, 1).toUpperCase()));
  const game = sharing ? d.game : null;
  $('dc-preview').classList.toggle('idle', !game || !d.user);
  $('dc-game').textContent = game ? game.name : t(sharing ? 'dc.idle' : 'dc.hidden');
  $('dc-note').textContent = game ? '' : t(sharing ? 'dc.idle_d' : 'dc.hidden_d');
  setDiscordImage($('dc-cover'), game?.cover, `<span class="material-symbols-outlined">${sharing ? 'sports_esports' : 'visibility_off'}</span>`);
  renderDiscordClock();

  const main = $('dc-main');
  main.textContent = t(!d.client && discord ? 'dc.download' : d.running ? 'dc.show' : 'dc.start');
  if (!modalFocusables().includes(focusEl)) setFocus(modalFocusables()[0], false);
}

// Solo gli indirizzi https che anche Discord puo' caricare; altrimenti resta il segnaposto.
function setDiscordImage(box, url, fallback) {
  const source = /^https:\/\//i.test(url || '') ? url : '';
  if (box.dataset.source === source + fallback) return;
  box.dataset.source = source + fallback;
  box.innerHTML = source ? `<img alt="" src="${esc(source)}">` : fallback;
  const image = box.querySelector('img');
  if (image) image.onerror = () => { box.innerHTML = fallback; };
}

function renderDiscordClock() {
  if (!discord?.game || !settings.discord_presence) return;
  const total = Math.max(0, Math.floor((Date.now() - discordStart) / 1000));
  const parts = [Math.floor(total / 60) % 60, total % 60].map((n) => String(n).padStart(2, '0'));
  $('dc-note').textContent = discord.user ? `${Math.floor(total / 3600)}:${parts.join(':')}` : t('dc.wait_d');
}

async function toggleDiscord(key) {
  const on = !settings[key];
  rumble('rumbleSoft');
  sfx(on ? 'playOn' : 'playOff');
  await setSetting(key, on);
  renderDiscord();
  setTimeout(refreshDiscord, 700);   // il collegamento richiede qualche istante
}

// Un tasto solo: Discord si apre, o torna davanti. Se manca, la finestra offre di scaricarlo.
async function pressDiscord() {
  await refreshDiscord();
  if (discord && !discord.client) return openModal('discord');
  sfx('playSelect');
  openApp('discord');
}

function discordMain() {
  sfx('playSelect');
  if (discord && !discord.client) return post('/api/open', { url: 'https://discord.com/download' });
  if (!discord?.running) discordOpening = Date.now() + 20000;
  renderDiscord();
  openApp('discord');
}

const DISCORD_STATUS = { Online: 'online', Idle: 'idle', Dnd: 'dnd', Streaming: 'streaming' };

// Elenco amici: richiede il Discord Social SDK, che non e' in tutte le build.
async function refreshDiscordFriends() {
  const d = await (await fetch('/api/discord/social/friends', { cache: 'no-store' })).json();
  const friends = d.connected ? d.friends || [] : [];
  $('dc-friends-box').classList.remove('hidden');
  const waiting = d.status === 'resuming' || d.status === 'Connecting' || d.status === 'Connected';
  $('dc-connect').classList.toggle('hidden', waiting);
  $('dc-connect').textContent = t(d.connected ? 'dc.disconnect' : 'dc.connect');
  $('dc-connect').dataset.connected = d.connected ? '1' : '';
  $('dc-friends-note').textContent = d.status === 'authorizing' ? t('dc.authorizing')
    : d.connected ? (friends.length || t('dc.no_friends')) : waiting ? t('dc.loading_friends')
    : d.error ? t('dc.friends_error') : t('dc.connect_d');
  $('dc-friends-note').title = d.error || '';
  const index = Array.from($('dc-friends').children).indexOf(focusEl);
  $('dc-friends').innerHTML = friends.map((friend) => {
    const avatar = /^https:\/\/(cdn\.discordapp\.com|media\.discordapp\.net)\//i.test(friend.avatar || '') ? friend.avatar : '';
    const name = friend.name || 'Discord';
    const state = DISCORD_STATUS[friend.status] || 'online';
    return `<button type="button" class="sf dc-friend" data-id="${esc(friend.id)}" data-state="${state}"><span class="dc-avatar">${avatar ? `<img loading="lazy" alt="" src="${esc(avatar)}">` : esc(name.slice(0, 1))}</span><span><b>${esc(name)}</b><small>${esc(friend.playing ? t('dc.playing', { x: friend.playing }) : t(`dc.st_${state}`))}</small></span><span class="material-symbols-outlined">forum</span></button>`;
  }).join('');
  if (index >= 0 && modalOpen === 'discord') setFocus($('dc-friends').children[index] || $('dc-main'), false);
}

async function connectDiscordFriends() {
  const action = $('dc-connect').dataset.connected ? 'disconnect' : 'connect';
  try { await post(`/api/discord/social/${action}`, {}); } catch (error) { showToast(t('toast.app_err2'), 'error'); }
  refreshDiscordFriends();
}

// ---------------------------------------------------------------- Temi e colori d'accento (themes.css)
// Nome proprio, oppure nessuno: allora si traduce theme.<id> o accent.<id>.
const THEMES = [['aurora', 'FEYORA'], ['beta', 'FEYORA Beta'], ['black'], ['white']];
const ACCENTS = [['feyora', 'FEYORA'], ['blue'], ['green'], ['violet'], ['orange']];
const named = (kind, list) => list.map(([id, name]) => [id, name || t(`${kind}.${id}`)]);

// ---------------------------------------------------------------- SteamGridDB
// ================================================================ IMPOSTAZIONI
const COUNTRY_CODES = ['IT', 'DE', 'FR', 'ES', 'PT', 'GB', 'IE', 'NL', 'BE', 'AT', 'CH', 'PL', 'SE', 'NO', 'DK', 'FI', 'TR', 'US', 'CA', 'MX', 'BR', 'AR', 'CL', 'AU', 'JP', 'KR'];
const PCT = (arr) => arr.map((v) => [v, `${v}%`]);
let setCatId = 'general';
let resetArmed = null;
let sysInfo = null;
let gamebarStatusTimer = null;
let gamebarInstallStarted = false;
let gamebarAutoUpdateStarted = false;
let autostartState = { supported: false, enabled: false, checked: false };

const getPath = (o, p) => p.split('.').reduce((a, k) => (a == null ? a : a[k]), o);
function setPath(o, p, v) {
  const ks = p.split('.');
  let c = o;
  ks.slice(0, -1).forEach((k) => { if (typeof c[k] !== 'object' || c[k] === null) c[k] = {}; c = c[k]; });
  c[ks[ks.length - 1]] = v;
}

function applyTheme(id) {
  if (!THEMES.some((x) => x[0] === id)) id = 'aurora';
  settings.theme = id;
  document.documentElement.dataset.theme = id;
}

function applyAccent(id) {
  if (!ACCENTS.some((x) => x[0] === id)) id = 'feyora';
  settings.accent = id;
  document.documentElement.dataset.accent = id;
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

// Con poca altezza utile (schermo basso o interfaccia ingrandita) la Home si stringe,
// cosi' caselle e riquadri restano visibili insieme.
function syncCompactHeight() {
  const scale = (settings.ui_scale || 100) / 100;
  const height = window.innerHeight / scale, root = document.documentElement;
  root.classList.toggle('compact-height', height < 880);
  root.classList.toggle('short-height', height < 820);
  root.classList.toggle('home-scroll', height < 700);
}
window.addEventListener('resize', syncCompactHeight);

function applySettings() {
  syncCompactHeight();
  applyTheme(settings.theme);
  applyAccent(settings.accent);
  const root = document.documentElement;
  root.style.fontSize = `${16 * (settings.ui_scale || 100) / 100}px`;
  root.classList.toggle('tile-layout-portrait', settings.tile_layout !== 'landscape');
  root.classList.toggle('reduce-motion', !!settings.reduce_motion);
  root.style.setProperty('--bd-mult', settings.show_backdrop === false ? '0' : String((settings.backdrop_strength || 100) / 100));
  applyWidgets();
  PadIcons.apply(settings.glyphs);
  renderHints();
  if (window.SFX) { SFX.enabled = settings.sfx !== false; SFX.volume = (settings.sfx_volume == null ? 70 : settings.sfx_volume) / 100; SFX.setStyle(settings.sfx_style); }
  syncMusicScene();
  try {
    GamepadManager.rumbleEnabled = settings.rumble !== false;
    GamepadManager.rumbleScale = (settings.rumble_strength == null ? 100 : settings.rumble_strength) / 100;
  } catch (e) { /* noop */ }
  renderNickname();
}

function refreshI18n() {
  I18N.apply(document);
  renderNickname();
  PadIcons.apply(settings.glyphs);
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
  I18N.setLang(settings.lang || 'it');
  applySettings();
  renderPadLabel();
}

async function setSetting(path, value) {
  const previous = getPath(settings, path);
  setPath(settings, path, value);
  applySettings();
  if (path.startsWith('platforms.') || path === 'sort') { selectedIndex = 0; renderCarousel(); }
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
      showToast(t('set.hud_err'), 'error');
    }
  }
}

function countryName(code) {
  try { return new Intl.DisplayNames([I18N.localeTag()], { type: 'region' }).of(code) || code; } catch (e) { return code; }
}

const IS_LINUX = /Linux/i.test(navigator.userAgent || '');
// Le anteprime usano gli stessi valori di themes.css, col tema e l'accento che rappresentano.
const themeArt = (id) => `<span class="art-theme" data-theme="${id}" data-accent="${settings.accent}"><i></i><b></b><b></b><b></b><u></u></span>`;
const accentArt = (id) => `<span class="art-accent" data-theme="${settings.theme}" data-accent="${id}"><b></b><i></i></span>`;
const padArt = (id) => `<span class="art-pad">${['A', 'B', 'X', 'Y'].map((key) => PadIcons.html(key, id)).join('')}</span>`;
const tileArt = (id) => `<span class="art-tiles ${id}"><b></b><b></b><b></b></span>`;

/* Ogni categoria e' divisa in gruppi. `when` toglie le voci che in quel momento non hanno effetto
   (l'intensita' dello sfondo se lo sfondo e' spento) o che non esistono sul sistema in uso. */
function setCats() {
  const tg = (path, label, desc, dflt = true) => ({ type: 'toggle', id: path, label, desc, get: () => { const v = getPath(settings, path); return v === undefined ? dflt : !!v; }, set: (v) => setSetting(path, v) });
  const sel = (path, label, desc, opts, dflt, conv) => ({ type: 'select', id: path, label, desc, opts, get: () => { const v = getPath(settings, path); return v === undefined ? dflt : v; }, set: (v) => setSetting(path, conv ? conv(v) : v) });
  const group = (label, ...rows) => ({ label, rows: rows.filter((r) => r && (!r.when || r.when())) });
  const cats = [
    { id: 'general', label: 'set.cat.general', icon: 'tune', groups: [
      group('set.g.profile',
        { type: 'text', id: 'nick', label: 'set.nick', desc: 'set.nick_d', ph: 'set.nick_ph', get: () => settings.nick || '', set: (v) => setSetting('nick', v.trim() || 'Giocatore 1') },
        { type: 'select', id: 'lang', label: 'set.lang', desc: 'set.lang_d', opts: () => I18N.langs.map(([c, n]) => [c, n]), get: () => settings.lang || 'it', set: (v) => changeLang(v) }),
      group('set.g.startup',
        tg('start_fullscreen', 'set.fullscreen', 'set.fullscreen_d'),
        { ...tg('keep_awake', 'set.awake', 'set.awake_d'), when: () => IS_LINUX },
        { ...tg('update_check', 'set.updates', 'set.updates_d'), when: () => IS_LINUX },
        { type: 'autostart', id: 'autostart', label: 'set.autostart', desc: 'set.autostart_d', when: () => !IS_LINUX }),
    ] },
    { id: 'look', label: 'set.cat.look', icon: 'palette', groups: [
      group('set.g.interface',
        { ...sel('theme', 'set.theme', 'set.theme_d', () => named('theme', THEMES), 'aurora'), art: themeArt },
        { ...sel('accent', 'set.accent', 'set.accent_d', () => named('accent', ACCENTS), 'feyora'), art: accentArt },
        { ...sel('tile_layout', 'set.tile_layout', 'set.tile_layout_d', () => [['portrait', t('set.tile_layout_portrait')], ['landscape', t('set.tile_layout_wide')]], 'portrait'), art: tileArt },
        sel('ui_scale', 'set.scale', 'set.scale_d', () => PCT([90, 100, 110, 125, 140]), 100, Number),
        tg('reduce_motion', 'set.motion', 'set.motion_d', false)),
      group('set.g.backdrop',
        tg('show_backdrop', 'set.backdrop', 'set.backdrop_d'),
        { ...sel('backdrop_strength', 'set.backdrop_str', null, () => PCT([50, 75, 100, 125, 150]), 100, Number), when: () => settings.show_backdrop !== false }),
      group('set.g.widgets',
        tg('widgets.spotify', 'set.w_spotify'),
        tg('widgets.links', 'set.w_links'),
        tg('widgets.telemetry', 'set.w_tele')),
    ] },
    { id: 'input', label: 'set.cat.input', icon: 'sports_esports', groups: [
      group('set.g.audio',
        tg('sfx', 'set.sound', 'set.sound_d'),
        { ...sel('sfx_volume', 'set.volume', null, () => PCT([...new Set([0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, settings.sfx_volume ?? 70])].sort((a, b) => a - b)), 70, Number), when: () => settings.sfx !== false },
        { ...sel('sfx_style', 'set.sfx_style', 'set.sfx_style_d', () => [['feyora', 'FEYORA'], ['console', 'Console'], ['cinema', t('set.sfx_cinema')], ['arcade', 'Arcade'], ['zen', 'Zen']], 'feyora', previewSoundStyle), when: () => settings.sfx !== false }),
      group('set.g.controller',
        { ...sel('glyphs', 'set.glyphs', 'set.glyphs_d', () => [['xbox', t('glyph.xbox')], ['ps', t('glyph.ps')]], 'xbox'), art: padArt },
        tg('virtual_keyboard', 'set.vkb', 'set.vkb_d'),
        tg('rumble', 'set.rumble', 'set.rumble_d'),
        { ...sel('rumble_strength', 'set.rumble_str', null, () => PCT([25, 50, 75, 100]), 100, Number), when: () => settings.rumble !== false }),
    ] },
    { id: 'library', label: 'set.cat.library', icon: 'video_library', groups: [
      group('set.g.sources',
        tg('platforms.steam', 'set.steam', 'set.steam_d'),
        tg('platforms.epic', 'set.epic', 'set.epic_d'),
        IS_LINUX ? tg('platforms.nexus', 'set.nexus', 'set.nexus_d') : tg('platforms.nexus', 'set.xbox', 'set.xbox_d'),
        tg('show_emu', 'set.emu', 'set.emu_d'),
        sel('sort', 'set.sort', 'set.sort_d', () => ['recent', 'hours', 'added'].map((k) => [k, t('sort.' + k)]), 'recent')),
      ...(IS_LINUX ? [group('lc.title', ...(launcherRows || []).map(launcherRow),
        { type: 'button', id: 'launchers_check', label: 'lc.check', desc: 'lc.check_d', icon: 'refresh', run: () => checkLaunchers() })] : []),
      group('set.g.accounts',
        { type: 'button', id: 'accounts_helper', label: 'helper.name', desc: 'helper.desc', icon: 'qr_code_2', run: () => { closeModal(); openSteamSetup(); } },
        { type: 'button', id: 'helper_forget', label: 'helper.forget', desc: t('helper.forget_d', { n: helperPaired }), icon: 'phonelink_erase', confirm: true, when: () => helperPaired > 0, run: forgetPhones },
        { type: 'button', id: 'discord_window', label: 'dc.window', desc: 'dc.window_d', icon: 'forum', run: () => { closeModal(); openModal('discord'); } },
        { type: 'keyrow', id: 'sgdb', label: 'set.sgdb', desc: 'set.sgdb_d', endpoint: '/api/sgdb/key', flag: 'sgdb_enabled',
          after: (on) => { showToast(t(on ? 'set.sgdb_on_toast' : 'set.sgdb_off_toast'), 'image'); if (on) { allGames.forEach((g) => { g.sgdb_done = false; }); fillSgdbArt(); } } }),
      group('set.g.maintenance',
        { type: 'button', id: 'hidden_games', label: 'set.hidden', desc: 'set.hidden_d', icon: 'visibility_off', when: () => allGames.some((g) => g.is_hidden), run: () => { closeModal(); setCategory('hidden'); focusCard(); } },
        { type: 'button', id: 'rescan', label: 'set.rescan', desc: 'set.rescan_d', icon: 'refresh', run: () => { closeModal(); rescanLibrary(); } },
        { type: 'button', id: 'clearcache', label: 'set.clear_cache', desc: 'set.clear_cache_d', icon: 'cleaning_services',
          run: async () => { try { await post('/api/system/clear-cache', {}); allGames.forEach((g) => { g.sgdb_done = false; }); storeState.tiles = []; showToast(t('set.cleared'), 'check_circle'); } catch (e) { showToast(t('set.net_err'), 'error'); } } }),
    ] },
    ...(IS_LINUX ? [{ id: 'proton', label: 'Proton', icon: 'deployed_code', groups: protonGroups(group) }] : []),
    { id: 'store', label: 'set.cat.store', icon: 'shopping_bag', groups: [
      group('set.g.prices',
        sel('store_country', 'set.country', 'set.country_d', () => COUNTRY_CODES.map((c) => [c, `${countryName(c)} (${c})`]), 'IT', (v) => { storeState.tiles = []; return v; })),
      group('set.g.compare',
        tg('store_enabled.steam', 'Steam'),
        tg('store_enabled.epic', 'Epic Games'),
        tg('store_enabled.xbox', 'Xbox / Microsoft Store'),
        tg('store_enabled.instant', 'Instant Gaming', 'set.instant_d')),
      group('set.g.connection',
        { type: 'keyrow', id: 'itad', label: 'set.itad', desc: 'set.itad_d', endpoint: '/api/itad/key', flag: 'itad_enabled',
          after: (on) => { storeState.tiles = []; showToast(t(on ? 'set.itad_on_toast' : 'set.itad_off_toast'), 'savings'); } },
        { type: 'button', id: 'storetest', label: 'set.test', desc: 'set.test_d', icon: 'network_check', run: () => runStoreTest(), out: true }),
    ] },
    { id: 'hud', label: 'HUD', icon: 'widgets', groups: [
      group('set.g.overlay',
        tg('hud_enabled', 'set.hud', 'set.hud_d', false),
        ...(IS_LINUX ? [
          { ...tg('hud_sfx', 'set.hud_sfx', 'set.hud_sfx_d'), when: () => settings.sfx !== false },
          { type: 'info', id: 'hud_open', label: 'set.hud_open', value: () => t('set.hud_guide') },
          { type: 'info', id: 'hud_where', label: 'set.hud_where', value: () => t(sysInfo?.legacy ? 'set.hud_where_desktop' : 'set.hud_where_v') },
        ] : [
          sel('hud_mode', 'set.hud_mode', 'set.hud_mode_d', () => [['native', t('set.hud_mode_native')], ['xbox', t('set.hud_mode_xbox')]], 'native'),
          sel('hud_keyboard_shortcut', 'set.hud_keys', null, () => [['ctrl_alt_f10', 'Ctrl + Alt + F10'], ['ctrl_alt_f9', 'Ctrl + Alt + F9'], ['ctrl_alt_f8', 'Ctrl + Alt + F8']], 'ctrl_alt_f10'),
          sel('hud_controller_combo', 'set.hud_combo', 'set.hud_combo_d', () => [['start_select', 'Start + Select'], ['lb_rb_view_menu', 'LB + RB + View + Menu'], ['lb_rb_l3_r3', 'LB + RB + L3 + R3']], 'start_select'),
        ])),
      group('set.g.components',
        { type: 'button', id: 'update_components', label: 'set.magpie', desc: 'set.magpie_d', icon: 'system_update_alt', when: () => !IS_LINUX, run: async () => {
          try {
            const response = await downloadPost('/api/system/update-components', {}, 'Magpie');
            const data = await response.json();
            if (!response.ok) throw new Error(data.detail || t('mag.err'));
            showToast(t(data.installed_now ? 'mag.installed' : data.updated ? 'mag.updated' : 'mag.current', { v: data.version }), 'system_update_alt');
          } catch (error) { showToast(error.message || t('mag.err'), 'error'); }
        } },
        { type: 'button', id: 'install_gamebar_widget', label: 'set.gamebar', desc: 'set.gamebar_d', icon: 'widgets', when: () => !IS_LINUX, run: async () => {
          try {
            const response = await post('/api/system/install-gamebar-widget', {});
            const data = await response.json();
            if (!response.ok) throw new Error(data.detail || t('gb.err'));
            showToast(t('gb.started'), 'widgets');
          } catch (error) { showToast(error.message || t('gb.err'), 'error'); }
        } }),
    ] },
    { id: 'system', label: 'set.cat.system', icon: 'settings', groups: [
      group('set.about',
        { type: 'info', id: 'ver', label: 'set.version', value: () => (sysInfo ? sysInfo.version : '…') },
        { type: 'info', id: 'gn', label: 'set.games_n', value: () => String(allGames.length) },
        { type: 'info', id: 'dir', label: 'set.data_dir', value: () => (sysInfo ? sysInfo.data_dir : '…') }),
      group('set.g.tools',
        { type: 'button', id: 'setup', label: 'set.setup', desc: 'set.setup_d', icon: 'auto_awesome', when: () => IS_LINUX, run: () => { closeModal(); Setup.open(); } },
        { type: 'button', id: 'backup', label: 'set.backup', desc: 'set.backup_d', icon: 'qr_code_2', run: () => { closeModal(); openSteamSetup('files'); } },
        { type: 'button', id: 'opendata', label: 'set.open_data', desc: 'set.open_data_d', icon: 'folder_open', run: () => post('/api/system/open-data-folder', {}).catch(() => {}) },
        { type: 'button', id: 'diag', label: 'set.diag', desc: 'set.diag_d', icon: 'monitor_heart', out: true, run: () => showMemoryDiagnostics() }),
      group('set.g.exit',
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
        { type: 'button', id: 'gamemode', label: 'set.gamemode', desc: sysInfo?.legacy ? 'set.session_d' : 'set.gamemode_d', icon: 'sports_esports', when: () => sysInfo?.gamemode === 'available', run: () => switchGameMode('enter') },
        { type: 'toggle', id: 'boot', label: 'set.boot', desc: 'set.boot_d', when: () => !!sysInfo?.boot, get: () => sysInfo.boot === 'on', set: (v) => setBoot({ enabled: v }) },
        { type: 'toggle', id: 'boot_next', label: 'set.boot_next', desc: 'set.boot_next_d', when: () => sysInfo?.boot === 'on', get: () => sysInfo.next_boot === 'gnome', set: (v) => setBoot({ next: v ? 'gnome' : '' }) },
        { type: 'button', id: 'to_desktop', label: 'set.to_desktop', icon: 'desktop_windows', when: () => sysInfo?.gamemode === 'active', run: () => switchGameMode('leave') },
        { type: 'button', id: 'quit', label: 'set.quit', icon: 'power_settings_new', when: () => sysInfo?.gamemode !== 'active', run: () => quitApp() }),
      group('set.cat.thanks',
        { type: 'credit', id: 'playnite', label: 'Playnite', desc: 'set.thanks.playnite_desc', value: 'playnite.link' },
        { type: 'credit', id: 'magpie', label: 'Magpie', desc: 'set.thanks.magpie_desc', value: 'github.com/Blinue/Magpie', when: () => !IS_LINUX }),
    ] },
  ];
  cats.forEach((c) => { c.groups = c.groups.filter((g) => g.rows.length); });
  return cats;
}

function setPrims() {
  return Array.from(document.querySelectorAll('#set-rows [data-prim]')).filter((e) => !e.disabled && e.offsetParent !== null);
}

function rowDef(el) {
  const row = el.closest('[data-row]');
  if (!row) return null;
  const cat = setCats().find((c) => c.id === setCatId);
  return cat ? cat.groups.flatMap((g) => g.rows).find((r) => String(r.id) === row.dataset.row) : null;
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
  $('set-panel-icon').textContent = cat.icon;
  const host = $('set-rows');
  host.innerHTML = '';
  cat.groups.forEach((g) => {
    const box = document.createElement('section');
    box.className = 'set-group';
    box.innerHTML = `<h4>${esc(t(g.label))}</h4><div class="set-group-rows"></div>`;
    g.rows.forEach((def) => box.lastElementChild.appendChild(buildSetRow(def)));
    host.appendChild(box);
  });
  if (!focusRow) $('set-panel').scrollTop = 0;
  if (cat.id === 'general' && !IS_LINUX && !autostartState.checked) fetchAutostart();
  if (cat.id === 'system' && !sysInfo) fetchSysInfo();
  if (cat.id === 'proton' && !protonState.asked) fetchProton();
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

// ---------------------------------------------------------------- Versioni di Proton (Linux)
const protonState = { asked: false, local: null, latest: null, busy: '' };
const PROTON_ERRORS = ['network', 'space', 'download', 'used', 'steam', 'busy', 'closed_only'];
const protonError = (detail) => t(detail === 'playing' ? 'opt.err.playing' : `proton.err.${PROTON_ERRORS.includes(detail) ? detail : 'failed'}`);

async function fetchProton(refresh = false) {
  protonState.asked = true;
  protonState.latest = refresh ? null : protonState.latest;
  const load = async (url) => { const response = await fetch(url); if (!response.ok) throw new Error(); return response.json(); };
  const show = () => { if (modalOpen === 'settings' && setCatId === 'proton') renderSettingsKeepFocus(); };
  try { protonState.local = await load('/api/proton'); } catch (e) { protonState.local = { steam: false, installed: [] }; }
  show();
  try { protonState.latest = (await load('/api/proton/latest' + (refresh ? '?refresh=true' : ''))).latest; } catch (e) { protonState.latest = []; }
  show();
}

async function protonAction(action, body, done) {
  if (protonState.busy) return;
  protonState.busy = action;
  try {
    const url = '/api/proton/' + action;
    const response = action === 'install' ? await downloadPost(url, { ...body, platform: body.source }, body.label) : await post(url, body);
    const data = await response.json();
    if (!response.ok) throw new Error(protonError(data.detail));
    showToast(done(data), 'check_circle', 4500);
    sfx('playSuccess');
  } catch (error) { showToast(error.message || protonError(), 'error', 4500); sfx('playError'); }
  protonState.busy = '';
  fetchProton();
}

function protonGroups(group) {
  const { local, latest } = protonState;
  const nothing = () => sfx('playEdge');
  const row = (id, label, desc, icon, run = nothing, confirm) => ({ type: 'button', id, label, desc, icon, run, confirm });
  if (local && !local.steam) return [group('proton.g.mine', row('proton_none', 'Steam', 'proton.err.steam', 'info'))];
  const size = (bytes) => `${Math.round(bytes / 1048576)} MB`;
  const fresh = !latest ? [row('proton_wait', 'proton.checking', '', 'hourglass_empty')]
    : !latest.length ? [row('proton_retry', 'proton.offline', 'proton.offline_d', 'refresh', () => fetchProton(true))]
      : latest.map((item) => {
        const own = (local?.installed || []).filter((tool) => tool.source === item.source);
        const ready = own.some((tool) => tool.version === item.version);
        const about = own.length && !ready ? t('proton.update', { v: own[0].version || own[0].label }) : t(`proton.${item.source}_d`);
        return row('proton_get_' + item.source, `${item.label} · ${item.version.replace(/^(GE-Proton|cachyos-)/, '')}`,
          ready ? 'proton.ready' : `${about} · ${size(item.size)}`, ready ? 'check_circle' : own.length ? 'upgrade' : 'download',
          ready ? nothing : () => protonAction('install', { source: item.source, label: item.version }, () => t('proton.installed', { v: item.version })));
      });
  const mine = (local?.installed || []).map((tool, i) => {
    const id = 'proton_tool_' + i;
    if (tool.used && tool.newer) return row(id, tool.label, t('proton.move', { n: tool.used }), 'move_up',
      () => protonAction('move', { name: tool.name, close: true }, (data) => t('proton.moved', { v: data.label })), local.steam_open ? 'proton.confirm_close' : 'proton.confirm_move');
    if (tool.managed && !tool.used) return row(id, tool.label, 'proton.unused', 'delete',
      () => protonAction('remove', { name: tool.name }, () => t('proton.removed', { v: tool.label })), 'proton.confirm_remove');
    const origin = tool.managed ? '' : t(tool.source === 'valve' ? 'proton.valve' : 'proton.other');
    return row(id, tool.label, [origin, tool.used ? t('proton.used', { n: tool.used }) : ''].filter(Boolean).join(' · '), 'check');
  });
  return [group('proton.g.new', ...fresh), group('proton.g.mine', ...mine),
    group('opt.proton', row('proton_how', 'proton.how', 'proton.how_d', 'sports_esports'))];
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
  const lbl = t(def.label);   // t() lascia com'e' cio' che non e' una chiave ("Steam")
  const desc = def.desc ? t(def.desc) : '';
  const left = `<div class="srow-text"><div class="srow-label">${esc(lbl)}</div>${desc ? `<div class="srow-desc">${esc(desc)}</div>` : ''}</div>`;
  const prim = (el) => { el.setAttribute('data-prim', ''); el.classList.add('sf'); };

  if (desc) queueMicrotask(() => { const el = row.querySelector('.srow-desc'); if (el?.textContent === desc) PadIcons.write(el, desc); });

  if (def.type === 'toggle' || def.type === 'autostart') {
    const isAuto = def.type === 'autostart';
    const on = isAuto ? !!autostartState.enabled : def.get();
    const disabled = isAuto && !autostartState.supported;
    row.innerHTML = left + `<span class="tg ${on ? 'on' : ''}"><span></span></span>`;
    if (disabled) { row.classList.add('srow-off'); const d = row.querySelector('.srow-desc'); if (d) d.textContent = t('set.autostart_na'); }
    prim(row);
    row.onclick = async () => {
      if (disabled) { sfx('playEdge'); return; }
      rumble('rumbleSoft');
      if (isAuto) {
        sfx(on ? 'playOff' : 'playOn');
        try { const d = await (await post('/api/system/autostart', { enabled: !autostartState.enabled })).json(); autostartState.enabled = !!d.enabled; } catch (e) { showToast(t('set.net_err'), 'error'); }
        renderSettingsKeepFocus();
      } else {
        const saved = def.set(!def.get());
        sfx(on ? 'playOff' : 'playOn');   // dopo set: chi accende i suoni deve sentirli
        await saved;
        renderSettingsKeepFocus();
      }
    };
  } else if (def.type === 'select') {
    const opts = def.opts();
    const cur = opts.find(([v]) => String(v) === String(def.get())) || opts[0];
    row.classList.add('srow-select');
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', `${lbl}: ${cur[1]}`);
    if (def.art) {
      row.classList.add('srow-col');
      row.innerHTML = left + `<div class="set-cards">${opts.map(([v, name]) => `<button type="button" class="set-card${v === cur[0] ? ' on' : ''}" data-v="${esc(v)}" aria-pressed="${v === cur[0]}">${def.art(v)}<span>${esc(name)}</span></button>`).join('')}</div>`;
      prim(row);
      row.querySelectorAll('.set-card').forEach((card) => {
        card.onclick = (event) => {
          event.stopPropagation();
          setFocus(row, false);
          sfx('playSelect');
          Promise.resolve(def.set(card.dataset.v)).then(() => renderSettingsKeepFocus());
        };
      });
      row.onclick = (event) => { if (!event.isTrusted) cycleSelect(def, 1); };   // solo A / Invio
      return row;
    }
    row.innerHTML = left + `<span class="sel-ctl" aria-label="${esc(lbl)}"><button type="button" class="sel-step" data-step="-1" aria-label="${esc(t('aria.prev'))}" title="${esc(t('aria.prev'))}"><span class="material-symbols-outlined" aria-hidden="true">chevron_left</span></button><span class="sel-val">${esc(cur[1])}</span><button type="button" class="sel-step" data-step="1" aria-label="${esc(t('aria.next'))}" title="${esc(t('aria.next'))}"><span class="material-symbols-outlined" aria-hidden="true">chevron_right</span></button></span>`;
    prim(row);
    row.onclick = () => cycleSelect(def, 1);
    row.querySelectorAll('.sel-step').forEach((button) => {
      button.onclick = (event) => {
        event.stopPropagation();
        setFocus(row, false);
        cycleSelect(def, Number(button.dataset.step));
      };
    });
  } else if (def.type === 'button') {
    row.innerHTML = left + `<span class="material-symbols-outlined srow-icon">${def.icon || 'chevron_right'}</span>`;
    prim(row);
    row.onclick = () => {
      if (def.confirm) {
        if (resetArmed !== def.id) {
          resetArmed = def.id;
          const d = row.querySelector('.srow-desc');
          if (d) PadIcons.write(d, t(def.confirm === true ? 'set.reset_confirm' : def.confirm));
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
    row.innerHTML = left + `<span class="srow-value">${esc(def.value())}</span>`;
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
    row.innerHTML = left + `<div class="srow-key"><input type="${def.secret ? 'password' : 'text'}" autocomplete="off" spellcheck="false" class="srow-in" placeholder="${esc(t('set.key_ph'))}"><button type="button" class="srow-btn">${esc(t('set.save'))}</button></div><div class="srow-desc key-status"></div>`;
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
        if (!d.ok) { st.textContent = d.error || t('set.key_invalid'); sfx('playError'); return; }
        settings[def.flag] = !!d.enabled; inp.value = ''; st.textContent = settings[def.flag] ? t('set.key_on') : t('set.key_none');
        sfx('playSuccess'); if (def.after) def.after(!!d.enabled);
      } catch (e) { st.textContent = t('set.net_err'); }
    };
    btn.onclick = save;
    inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') save(); });
  }
  return row;
}

// Fa sentire la serie appena scelta: due spostamenti e una conferma.
let stylePreview = [];
function previewSoundStyle(style) {
  if (window.SFX) SFX.setStyle(style);
  stylePreview.forEach(clearTimeout);
  stylePreview = [['playMove', 300, -1], ['playMove', 480, 1], ['playSelect', 680]]
    .map(([cue, delay, direction]) => setTimeout(() => sfx(cue, direction), delay));
  return style;
}

function cycleSelect(def, delta) {
  const opts = def.opts();
  const i = Math.max(0, opts.findIndex(([v]) => String(v) === String(def.get())));
  const next = opts[(i + delta + opts.length) % opts.length][0];
  const saved = def.set(next);
  sfx('playStep', delta); rumble('rumbleSoft');   // dopo set: il volume si sente gia' cambiato
  Promise.resolve(saved).then(() => renderSettingsKeepFocus());
}

function switchSetCat(idOrDelta, focusSidebar) {
  const cats = setCats();
  let i = cats.findIndex((c) => c.id === setCatId);
  i = typeof idOrDelta === 'number' ? (i + idOrDelta + cats.length) % cats.length : cats.findIndex((c) => c.id === idOrDelta);
  if (i < 0) return;
  const direction = typeof idOrDelta === 'number' ? idOrDelta : i - cats.findIndex((c) => c.id === setCatId);
  setCatId = cats[i].id;
  renderSettings();
  if (focusSidebar) setFocus($('set-cats').children[i]);
  sfx('playTab', direction);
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
    if (i <= 1) $('set-panel').scrollTop = 0;
    sfx('playMove');
  } else if (dir === 'down') {
    if (i < prims.length - 1) { setFocus(prims[i + 1]); sfx('playMove'); }
    if (i >= prims.length - 2) $('set-panel').scrollTop = $('set-panel').scrollHeight;
  } else if (dir === 'left' || dir === 'right') {
    const def = rowDef(focusEl);
    if (def && def.type === 'select') {
      cycleSelect(def, dir === 'left' ? -1 : 1);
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

// Le immagini ufficiali di Microsoft e dei giochi Steam recenti vanno chieste ai loro cataloghi.
async function fillGameArt() {
  if (allGames.some((g) => g.source === 'Steam' || ['Nexus', 'Xbox'].includes(g.source) && !(g.poster_url && g.banner_url))) {
    try {
      const { games } = await (await fetch('/api/games/art')).json();
      for (const g of allGames) {
        const art = games[g.id];
        if (!art || (art.cover === g.poster_url && art.background === g.banner_url)) continue;
        if (art.cover && !g.is_custom_cover) g.poster_url = art.cover;
        if (art.background && !g.is_custom_background) g.banner_url = art.background;
        updateCardArt(g);
      }
    } catch (e) { /* senza rete restano le copertine disegnate */ }
  }
  if (settings.sgdb_enabled) fillSgdbArt();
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
  c.className = 'game-card rounded-lg add-tile';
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
  c.className = 'game-card rounded-lg add-tile';
  c.id = 'library-tile';
  c.dataset.index = String(getFilteredGames().length + (hasAddTile() ? 1 : 0));
  c.setAttribute('role', 'button');
  c.innerHTML = `<div class="flex flex-col items-center justify-center gap-2 w-full text-on-surface-variant py-8"><span class="material-symbols-outlined text-[56px] text-primary">video_library</span><span class="font-headline-sm font-bold text-on-surface">${esc(t('owned.title'))}</span><span class="font-body-sm">${esc(t('owned.tile_desc'))}</span></div>`;
  const tileIdx = () => getFilteredGames().length + (hasAddTile() ? 1 : 0);
  c.onclick = () => { if (selectedIndex === tileIdx()) openOwnedLibrary(); else { selectGame(tileIdx()); setFocus(c); } };
  c.onmouseenter = () => { if (selectedIndex !== tileIdx()) selectGame(tileIdx(), false); };
  return c;
}

// ---------------------------------------------------------------- Download in corso
// Cio' che Steam, Epic e Nexus stanno scaricando, anche se avviato da loro. In Home sono tessere
// in testa alla fila; `download` le distingue dai giochi veri.
let downloads = [];
let downloadsTimer = null;
const STORE_CLIENT = { steam: 'Steam', epic: 'Epic Games', xbox: 'Nexus' };
const DOWNLOAD_ICONS = { available: 'update', starting: 'hourglass_top', queued: 'schedule', downloading: 'download', paused: 'pause', error: 'error' };
const INSTALL_ERRORS = ['playing', 'space', 'installed', 'closed_only', 'ignored', 'failed', 'busy', 'signin', 'xbox'];

function downloadGame(item) {
  return { id: item.id, name: item.name, source: item.store === 'xbox' ? 'Nexus' : STORE_LABEL[item.store], category: 'download',
    poster_url: item.cover, banner_url: item.background, size_bytes: item.size, hours: 0, last_played: 0, download: item };
}

const installError = (reason, store = 'steam') => t('dl.err.' + (INSTALL_ERRORS.includes(reason) ? reason : 'failed'), { store: STORE_CLIENT[store] });
// L'aggiornamento di un gioco che c'e' gia': si vede sulla sua copertina e si puo' giocare lo stesso.
const gameUpdate = (g) => (g && !g.download ? downloads.find(({ id }) => id === g.id)?.download : undefined);
const downloadPercent = (item) => (item.fraction === null || ['available', 'starting', 'error'].includes(item.status) ? '' : `${Math.floor(item.fraction * 100)}%`);
const downloadText = (item) => [downloadPercent(item), item.status === 'downloading' && downloadPercent(item) ? '' : t('dl.' + item.status)].filter(Boolean).join(' · ');

// La copertina e' spenta, e quella a colori la copre dal basso man mano che il gioco arriva.
function paintDownload(art, item) {
  let fill = art.querySelector(':scope > .dl-fill');
  art.classList.toggle('is-download', Boolean(item) && item.status !== 'available');
  if (!item) {
    art.querySelectorAll(':scope > .dl-fill, :scope > .dl-mark').forEach((node) => node.remove());
    return;
  }
  if (!fill) {
    art.insertAdjacentHTML('beforeend', '<span class="dl-fill"><i></i></span><span class="dl-mark"><span class="material-symbols-outlined" aria-hidden="true"></span><b></b></span>');
    fill = art.querySelector(':scope > .dl-fill');
  }
  const picture = fill.firstElementChild;
  if (item.cover && picture.dataset.url !== item.cover && art.clientWidth) {
    picture.dataset.url = item.cover;
    picture.style.backgroundImage = `url("${cachedImageUrl(item.cover, 'cover', artBox(art)).replace(/"/g, '%22')}")`;
  }
  art.dataset.download = item.status;
  art.classList.toggle('unknown', item.fraction === null);
  fill.style.setProperty('--done', `${((item.fraction ?? 0) * 100).toFixed(1)}%`);
  const mark = art.querySelector(':scope > .dl-mark');
  mark.firstElementChild.textContent = DOWNLOAD_ICONS[item.status];
  mark.lastElementChild.textContent = downloadPercent(item) || t('dl.' + item.status);
}

// Ogni aggiornamento si annuncia una volta sola, quando compare e quando finisce.
const updatesTold = new Set();
function announceUpdates(list) {
  const found = list.filter((item) => item.update && !updatesTold.has(item.id));
  found.forEach((item) => updatesTold.add(item.id));
  if (found.length) showToast(t('dl.found', { names: found.map((item) => item.name).join(', ') }), 'update', 5000);
  const done = downloads.filter(({ id, download }) => download.update && download.status !== 'available' && !list.some((item) => item.id === id));
  done.forEach(({ id }) => updatesTold.delete(id));
  if (done.length) showToast(t('dl.updated', { names: done.map(({ name }) => name).join(', ') }), 'check_circle', 5000);
}

function showDownloads(list) {
  const homeGames = () => getFilteredGames().map((game) => game.id).join('\n');
  const before = homeGames(), current = currentCat === 'emu' ? null : curGame()?.id, onTile = selectedIndex - getFilteredGames().length;
  // I nuovi davanti; gli altri restano dov'erano anche se i client li elencano in altro ordine.
  const place = (item) => downloads.findIndex((game) => game.id === item.id);
  announceUpdates(list);
  downloads = list.slice().sort((a, b) => place(a) - place(b)).map(downloadGame);
  if (currentCat !== 'store' && currentCat !== 'emu') {
    const games = getFilteredGames();
    if (before !== homeGames()) {
      const onCard = !modalOpen && focusEl?.classList.contains('game-card');
      // Una tessera in piu' o in meno non deve spostare la scelta su un altro gioco.
      const index = current ? games.findIndex((game) => game.id === current) : games.length + onTile;
      selectedIndex = Math.max(0, index);
      renderCarousel();
      if (onCard) focusCard();
    } else {
      games.forEach((game, index) => {
        const art = document.querySelector(`#carousel-rail .game-card[data-index="${index}"] .art`);
        if (art) paintDownload(art, game.download || gameUpdate(game));
      });
      const game = curGame();
      if (game) { updateHero(game); renderHints(); }
    }
  }
  if (modalOpen === 'owned') { paintOwnedDownloads(); renderHints(); }
}

async function followDownloads() {
  clearTimeout(downloadsTimer);
  let delay = 5000;
  try {
    if (IS_LINUX && document.visibilityState !== 'hidden' && modalOpen !== 'launch') {
      const { downloads: list } = await (await fetch('/api/installs')).json();
      const gone = downloads.some(({ id }) => !list.some((item) => item.id === id));
      if (gone) await followLibrary();        // finito: il gioco vero prende il posto della tessera
      showDownloads(list);
      delay = !document.hasFocus() ? 15000 : list.length ? 2500 : 5000;     // con un gioco davanti basta poco
    }
  } catch (e) { /* si riprova */ }
  clearTimeout(downloadsTimer);
  downloadsTimer = setTimeout(followDownloads, delay);
}

async function manageInstall(action, item) {
  try {
    const response = await post('/api/installs/' + action, { store: item.store, appid: item.appid, control: Boolean(item.control) });
    if (!response.ok) throw new Error((await response.json()).detail);
    const said = { open: 'dl.opening', resume: 'dl.resuming', update: 'dl.resuming', pause: 'dl.pausing', cancel: 'dl.cancelled' }[action];
    if (said) showToast(t(said, { store: STORE_CLIENT[item.store], name: item.name }), 'download');
  } catch (e) { showToast(installError(e.message, item.store), 'error', 5000); }
  followDownloads();
}

// Che cosa fa A su un download, nello stesso ordine di openDownload.
const downloadAction = (item) => (item.control && ['starting', 'queued', 'downloading'].includes(item.status) ? 'dl.manage' : item.control && item.status === 'paused' ? 'dl.resume' : item.status === 'available' ? 'dl.update_now' : item.status === 'paused' && item.reason === 'closed' ? 'dl.resume' : item.status === 'error' ? 'dl.solve' : 'dl.show');

function openDownload(game) {
  const item = game.download, store = STORE_CLIENT[item.store];
  if (item.control) { openControlledDownload(game); return; }
  if (item.status === 'starting') { showToast(t('dl.wait', { store }), 'hourglass_top'); return; }
  if (item.status === 'paused' && item.reason === 'closed') { manageInstall('resume', item); return; }
  if (item.status !== 'error' || item.reason === 'store' || item.reason === 'space' && item.fraction) { manageInstall('open', item); return; }
  const retry = async (extra) => { if (!extra) await manageInstall('forget', item); installOwnedGame(item.appid, item.name, item.store, extra); };
  openChoices(game, installError(item.reason, item.store), [
    ['retry', 'refresh', t('dl.retry'), () => retry()],
    ['window', 'open_in_new', t('dl.window', { store }), () => retry({ window: true })],
    ['forget', 'close', t('dl.forget'), () => manageInstall('forget', item)]]);
}

// Un download che FEYORA comanda da se': si ferma, si riprende e si annulla da qui.
function openControlledDownload(game) {
  const item = game.download, store = STORE_CLIENT[item.store];
  if (item.status === 'available') { manageInstall('update', item); return; }
  const cancel = ['cancel', 'delete', t(item.update ? 'dl.stop' : 'dl.cancel'), () => manageInstall('cancel', item)];
  if (item.status === 'error') {
    openChoices(game, installError(item.reason, item.store), [
      ['retry', 'refresh', t('dl.retry'), async () => { await manageInstall('forget', item); if (item.update) manageInstall('update', item); else installOwnedGame(item.appid, item.name, item.store); }],
      ['window', 'open_in_new', t('dl.window', { store }), () => installOwnedGame(item.appid, item.name, item.store, { window: true })],
      ['forget', 'close', t('dl.forget'), () => manageInstall('forget', item)]]);
  } else if (item.status === 'paused') {
    openChoices(game, item.reason === 'held' ? t('dl.held', { store }) : downloadText(item), [['resume', 'play_arrow', t('dl.resume'), () => manageInstall('resume', item)], cancel]);
  } else {
    openChoices(game, downloadText(item), [...(item.can_pause ? [['pause', 'pause', t('dl.pause'), () => manageInstall('pause', item)]] : []), cancel]);
  }
}

// ---------------------------------------------------------------- Libreria: giochi da installare
// Keep metadata and existing tiles between visits; artwork remains lazy-loaded.
const ownedLibraryCache = new Map();
const OWNED_REFRESH_MS = 5 * 60 * 1000;
const OWNED_SORTS = ['name', 'hours', 'size'];
let ownedLibraryScope = '';
let ownedLibrarySelection = '';
let ownedStore = '';    // scheda scelta: '' = tutti
let ownedSort = 'name';
let ownedShown = null;  // gioco descritto in alto
let ownedBackdropTimer = null;

const ownedStores = () => ['steam', 'epic', 'xbox'].filter((store) => (ownedLibraryCache.get(store)?.games || []).length);
const ownedGameKey = (game) => game.store + ':' + game.appid;
const ownedGames = () => [...ownedLibraryCache.values()].flatMap((entry) => entry.games || []);
const ownedDownload = (game) => downloads.find(({ download }) => download.store === game.store && download.appid === game.appid)?.download;

function ownedTabs() { return ownedStores().length > 1 ? ['', ...ownedStores()] : ['']; }

// Schede per store e pulsanti: compare solo cio' che serve su questo PC.
function renderOwnedTabs() {
  const tabs = ownedTabs(), row = $('owned-tabs');
  if (!tabs.includes(ownedStore)) ownedStore = '';
  const refocus = row.contains(focusEl);
  row.innerHTML = tabs.length < 2 ? '' : tabs.map((store) =>
    `<button type="button" class="sf owned-tab${store === ownedStore ? ' on' : ''}" data-store="${store}" aria-pressed="${store === ownedStore}">${esc(store ? STORE_LABEL[store].replace(' Store', '') : t('owned.all'))}<b>${ownedGames().filter((game) => !store || game.store === store).length}</b></button>`).join('');
  row.querySelectorAll('button').forEach((button) => { button.onclick = () => showOwnedStore(button.dataset.store); });
  if (refocus) setFocus(row.querySelector('.on') || $('owned-close'), false);
  $('owned-sort').lastElementChild.textContent = t('owned.sort_' + ownedSort);
  $('owned-connect-accounts').hidden = Boolean(settings.steam_library_enabled && settings.epic_library_enabled);
  // Serve solo se Nexus non ha dato l'elenco: di solito va aperto per rinnovare l'accesso.
  $('owned-nexus').hidden = !settings.nexus_available || Boolean(ownedLibraryCache.get('xbox')?.games.length);
}

function showOwnedStore(store) {
  ownedStore = store;
  renderOwnedLibrary();
  $('owned-grid').scrollTop = 0;
  sfx('playMove');
}

function switchOwnedStore(step) {
  const tabs = ownedTabs();
  if (tabs.length < 2) return;
  const inGrid = $('owned-grid').contains(focusEl);
  showOwnedStore(tabs[(tabs.indexOf(ownedStore) + step + tabs.length) % tabs.length]);
  if (inGrid) setFocus(firstOwnedGame(), false);
}

function cycleOwnedSort() {
  const inGrid = $('owned-grid').contains(focusEl);
  ownedSort = OWNED_SORTS[(OWNED_SORTS.indexOf(ownedSort) + 1) % OWNED_SORTS.length];
  renderOwnedLibrary();
  $('owned-grid').scrollTop = 0;
  if (inGrid) setFocus(firstOwnedGame(), false);
  sfx('playMove');
}

const firstOwnedGame = () => $('owned-grid').querySelector('.owned-game')
  || ($('owned-q').value ? $('owned-q') : [$('owned-connect-accounts'), $('owned-close')].find((button) => !button.hidden));

async function openNexus() {
  const response = await post('/api/nexus/open', {});
  if (response.ok) showToast(t('owned.nexus_opening'), 'open_in_new');
  else showToast(t('owned.error_generic'), 'error');
}

function visibleOwnedGames() {
  const words = $('owned-q').value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const byName = (a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' });
  const order = {
    name: byName,
    hours: (a, b) => (b.playtime_forever || 0) - (a.playtime_forever || 0) || byName(a, b),
    size: (a, b) => (a.size_bytes || Infinity) - (b.size_bytes || Infinity) || byName(a, b),
  }[ownedSort];
  return ownedGames().filter((game) => (!ownedStore || game.store === ownedStore)
    && words.every((word) => game.name.toLocaleLowerCase().includes(word)))
    .sort((a, b) => order(a, b) || 0);
}

const ownedCover = (game) => game.cover_url || (game.store === 'steam' ? `https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/${encodeURIComponent(game.appid)}/library_600x900.jpg` : '');

function buildOwnedTile(game, box) {
  const button = document.createElement('button');
  button.type = 'button'; button.className = 'owned-game sf';
  button.dataset.appid = game.appid; button.dataset.store = game.store;
  button.setAttribute('aria-label', game.name);
  const cover = ownedCover(game);
  button.innerHTML = `<span class="owned-art"><span class="owned-name">${esc(game.name)}</span>${cover ? `<img loading="lazy" src="${esc(cachedImageUrl(cover, 'cover', box))}" alt="">` : ''}${game.game_pass ? '<span class="owned-badge">Game Pass</span>' : ''}</span>`;
  const image = button.querySelector('img');
  if (image) {
    image.dataset.cacheFallback = 'false';
    image.onerror = () => {
      if (image.dataset.cacheFallback === 'false') {
        image.dataset.cacheFallback = 'true';
        image.src = cover;
      } else image.remove();
    };
  }
  button.onclick = () => activateOwnedGame(game);
  // Solo se il mouse si muove davvero: scorrendo la griglia passerebbe sotto un puntatore fermo.
  button.onmousemove = (event) => { if ((event.movementX || event.movementY) && focusEl !== button && !PadKeyboard.target) setFocus(button, false); };
  return button;
}

function renderOwnedLibrary() {
  const grid = $('owned-grid');
  const columns = getComputedStyle(grid).gridTemplateColumns.split(' ').length;
  const box = [grid.clientWidth / columns, grid.clientWidth / columns * 3 / 2];
  const games = visibleOwnedGames();
  const hadFocusedTile = grid.contains(focusEl);
  const existing = new Map([...grid.children].map((node) => [node.dataset.store + ':' + node.dataset.appid, node]));
  const nodes = games.map((game) => {
    const key = ownedGameKey(game), signature = JSON.stringify([game.name, game.cover_url]);
    let node = existing.get(key);
    if (node?.dataset.signature !== signature) {
      const fresh = buildOwnedTile(game, box);
      fresh.dataset.signature = signature;
      if (focusEl === node && node) { node.replaceWith(fresh); setFocus(fresh, false); }
      node = fresh;
    }
    return node;
  });
  const wanted = new Set(nodes);
  [...grid.children].forEach((node) => { if (!wanted.has(node)) node.remove(); });
  nodes.forEach((node, index) => { if (grid.children[index] !== node) grid.insertBefore(node, grid.children[index] || null); });
  renderOwnedTabs();
  paintOwnedDownloads();
  const entries = [...ownedLibraryCache.values()], total = ownedGames().length;
  const pending = entries.some((entry) => entry.pending), failure = entries.find((entry) => entry.error);
  const status = total ? t('owned.count', { n: total })
    : pending ? t('owned.loading_generic') : failure ? failure.error : t('owned.empty_generic');
  $('owned-status').textContent = total && failure ? `${status} · ${failure.error}` : status;
  $('owned-none').hidden = Boolean(games.length) || !total;
  if (modalOpen === 'owned' && hadFocusedTile && !focusEl?.isConnected) setFocus(firstOwnedGame(), false);
  const selected = games.find((game) => ownedGameKey(game) === ownedLibrarySelection) || games[0];
  if (!selected || !ownedShown || ownedGameKey(selected) !== ownedGameKey(ownedShown)) showOwnedGame(selected);
  if (modalOpen === 'owned') renderHints();
}

function paintOwnedDownloads() {
  for (const tile of $('owned-grid').children) paintDownload(tile.firstElementChild, ownedDownload(tile.dataset));
  if (ownedShown) describeOwnedGame();
}

// In alto il gioco scelto: titolo, quanto ci hai giocato, quanto pesa, e il suo sfondo.
function describeOwnedGame() {
  const game = ownedShown, item = game && ownedDownload(game);
  $('owned-spot').classList.toggle('empty', !game);
  if (!game) return;
  $('owned-spot-store').textContent = STORE_LABEL[game.store];
  const facts = [
    item ? [DOWNLOAD_ICONS[item.status], downloadText(item)] : null,
    game.size_bytes ? ['hard_drive', fmtSize(game.size_bytes)] : null,
    game.playtime_forever ? ['schedule', t('time.played', { h: fmtHours(game.playtime_forever / 60) })] : null,
    game.game_pass ? ['confirmation_number', 'Game Pass'] : null].filter(Boolean);
  $('owned-spot-facts').innerHTML = facts.map(([icon, text]) => `<span><span class="material-symbols-outlined" aria-hidden="true">${icon}</span>${esc(text)}</span>`).join('');
}

function showOwnedGame(game) {
  ownedShown = game || null;
  if (game) {
    ownedLibrarySelection = ownedGameKey(game);
    setMarqueeText($('owned-spot-title'), game.name, true);
  }
  describeOwnedGame();
  clearTimeout(ownedBackdropTimer);
  ownedBackdropTimer = setTimeout(() => showOwnedBackdrop(game), 180);
}

function showOwnedBackdrop(game) {
  const box = $('owned-backdrop');
  const wide = game && (game.background_url || (game.store === 'steam' ? `https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/${encodeURIComponent(game.appid)}/library_hero.jpg` : ''));
  const show = (url, blurred) => {
    const image = new Image();
    image.onload = () => {
      if (ownedShown !== game || modalOpen !== 'owned' && modalOpen !== 'menu') return;
      const layer = document.createElement('div');
      layer.className = blurred ? 'poster' : '';
      layer.style.backgroundImage = `url("${image.src.replace(/"/g, '%22')}")`;
      const old = [...box.children];
      box.append(layer);
      setTimeout(() => old.forEach((node) => node.remove()), 600);
    };
    image.onerror = () => { if (!blurred && ownedShown === game && ownedCover(game)) show(ownedCover(game), true); };
    image.src = cachedImageUrl(url, 'background');
  };
  if (wide) show(wide, false);
  else if (game && ownedCover(game)) show(ownedCover(game), true);
  else box.replaceChildren();
}

async function openOwnedLibrary() {
  if (modalOpen !== 'owned') { $('owned-q').value = ''; openModal('owned'); }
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
  if (settings.xbox_library_enabled) providers.push(['xbox', '/api/xbox/library']);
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
        entry.games = [...new Map(data.games.map(game => [String(game.appid), { ...game, appid: String(game.appid), store }])).values()];
        entry.updatedAt = Date.now();
      } catch (error) {
        entry.error = error.message || t('owned.error_generic');
      } finally {
        entry.pending = null;
        if (ownedLibraryCache.get(store) === entry) {
          // Chi aspettava l'elenco si trova sul primo gioco, senza dover scendere.
          const waiting = modalOpen === 'owned' && focusEl === $('owned-close') && !$('owned-grid').children.length;
          renderOwnedLibrary();
          if (waiting) setFocus(firstOwnedGame(), false);
        }
      }
    })();
  }
  const selection = ownedLibrarySelection;
  renderOwnedLibrary();
  if (!PadKeyboard.target) {
    setFocus([...$('owned-grid').children].find((node) => node.dataset.store + ':' + node.dataset.appid === selection)
      || firstOwnedGame(), false);
  }
  focusEl?.scrollIntoView({ block: 'nearest' });
}

function activateOwnedGame(game) {
  const item = ownedDownload(game);
  if (item) openDownload(downloadGame(item));
  else installOwnedGame(game.appid, game.name, game.store);
}

// Steam scarica in sottofondo, e se i dischi sono piu' d'uno prima si sceglie dove. Epic e Nexus
// aprono la loro finestra: `extra` = { place } o { window: true }.
async function installOwnedGame(appid, name, store = 'steam', extra = {}) {
  // Nexus deve prima chiedere licenza e dimensioni: qualche secondo.
  if (store === 'xbox' && !extra.window && !extra.place) showToast(t('dl.asking', { store: STORE_CLIENT[store] }), 'hourglass_top', 8000);
  try {
    const response = await post(`/api/${store}/install`, { appid, ...extra });
    const result = await response.json();
    if (response.status === 409) throw new Error(installError(result.detail, store));
    if (!response.ok) throw new Error(result.detail || t('owned.error'));
    if (result.places) { chooseInstallPlace(appid, name, store, result); return; }
    showToast(result.background ? t('dl.started', { name, store: STORE_CLIENT[store] }) : t('owned.requested', { name, store: STORE_CLIENT[store] }), 'download', 5000);
    sfx('playSuccess');
    followDownloads();
  } catch (error) { showToast(error.message || t('owned.error'), 'error', 5000); sfx('playError'); }
}

function chooseInstallPlace(appid, name, store, { size, places }) {
  const game = ownedGames().find((item) => item.store === store && item.appid === appid);
  const note = size ? t('dl.where_size', { size: fmtSize(size) }) : t('dl.where');
  openChoices({ name, banner_url: game?.background_url, poster_url: game && ownedCover(game) }, note, places.map((place) => [
    place.id, 'hard_drive', place.main ? t('dl.main_disk') : place.label,
    () => (place.enough ? installOwnedGame(appid, name, store, { place: place.id }) : showToast(installError('space', store), 'error')),
    place.enough ? t('dl.free', { size: fmtSize(place.free) }) : t('dl.no_space', { size: fmtSize(place.free) })]));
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

// section: la scheda che si apre sul telefono (remote, accounts, photos o files).
async function openSteamSetup(section = '') {
  clearTimeout(steamSetupSuccessTimer);
  steamSetupSuccessTimer = null;
  clearTimeout(helperWatch);
  openModal('steam-setup');
  const image = $('steam-setup-qr');
  const status = $('steam-setup-status');
  $('steam-setup-key').value = '';
  $('steam-setup-keybox').classList.add('hidden');
  image.classList.add('hidden');
  image.style.display = 'none';
  image.onload = null;
  image.onerror = null;
  $('steam-setup-firewall').classList.add('hidden');
  status.textContent = t('owned.setup_starting');
  clearTimeout(steamSetupPollTimer);
  try {
    const response = await post('/api/steam/setup/start', { section });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || t('owned.setup_error'));
    $('steam-setup-firewall').classList.toggle('hidden', !data.firewall);
    $('steam-setup-firewall-text').textContent = t('helper.firewall');
    $('steam-setup-allow').classList.remove('hidden');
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
    status.textContent = t('steamqr.instructions');
    pollSteamSetup();
  } catch (error) {
    status.textContent = error.message || t('owned.setup_error');
  }
}

async function pollSteamSetup() {
  if (modalOpen !== 'steam-setup') return;
  try {
    const response = await fetch('/api/steam/setup/status');
    const data = await response.json();
    if (!response.ok || data.status === 'stopped') throw new Error(t('owned.setup_expired'));
    helperPaired = data.paired || 0;
    noteRestore(data);
    if (data.status === 'steam_connected') {
      statusText(t('owned.setup_key'));
      const keybox = $('steam-setup-keybox');
      const newlyShown = keybox.classList.contains('hidden');
      keybox.classList.remove('hidden');
      if (newlyShown) { setFocus($('steam-setup-key')); focusTextInput($('steam-setup-key')); }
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
    } else statusText(t(data.seen ? 'helper.seen' : 'steamqr.instructions'));
    if (data.seen) $('steam-setup-firewall').classList.add('hidden');
  } catch (error) {
    statusText(error.message || t('owned.setup_error'));
    clearTimeout(steamSetupPollTimer);
    return;
  }
  steamSetupPollTimer = setTimeout(pollSteamSetup, 1800);
}

// Chiusa la finestra del QR il telefono puo' continuare: un backup ripristinato si vede subito.
// Un telefono gia' collegato rientra da solo: con almeno uno si controlla sempre.
let helperWatch = null, helperPaired = 0, helperSession;
let helperRestored = 0;
async function watchHelper() {
  if (modalOpen === 'steam-setup') return;
  try {
    const data = await (await fetch('/api/steam/setup/status')).json();
    helperPaired = data.paired || 0;
    if (data.status === 'stopped' && !helperPaired) return;
    noteRestore(data);
  } catch (error) { /* si riprova */ }
  helperWatch = setTimeout(watchHelper, 5000);
}

// Un gioco arrivato dal telefono si vede subito nella sezione EMU; altrove basta l'avviso.
let helperRoms = 0;
async function noteRoms(data) {
  const count = data.roms || 0;
  const fresh = count > helperRoms;
  helperRoms = count;
  if (!fresh) return;
  showToast(t('helper.roms'), 'sports_esports');
  if (currentCat !== 'emu') return;
  await refreshEmuGames();
  if (managingEmulators()) await refreshEmuManager();
}

// Un BIOS arrivato dal telefono cambia subito lo stato della sua scheda.
let helperFiles = 0;
function noteFiles(data) {
  const count = data.system_files || 0;
  const fresh = count > helperFiles;
  helperFiles = count;
  if (fresh && managingEmulators()) refreshEmuManager();
}

async function noteRestore(data) {
  if (data.session !== helperSession) { helperSession = data.session; helperRoms = helperFiles = helperRestored = 0; }
  noteRoms(data);
  noteFiles(data);
  const count = data.restored || 0;
  const fresh = count > helperRestored;
  helperRestored = count;
  if (!fresh) return;
  try {
    Object.assign(settings, await (await fetch('/api/settings')).json());
    allGames = (await (await fetch('/api/games')).json()).games || [];
    I18N.setLang(settings.lang || 'it');
    applySettings();
    refreshI18n();
    showToast(t('helper.restored'), 'check_circle');
    if (settings.sgdb_enabled) fillSgdbArt();
  } catch (error) { showToast(t('set.net_err'), 'error'); }
}

// Il firewall del PC blocca il telefono: lo si apre solo se l'utente preme il tasto.
async function allowHelperFirewall() {
  const button = $('steam-setup-allow');
  const text = $('steam-setup-firewall-text');
  if (button.disabled) return;
  button.disabled = true;
  text.textContent = t('helper.firewall_wait');
  try {
    const response = await post('/api/helper/firewall', {});
    const data = await response.json();
    if (response.ok) {
      $('steam-setup-firewall').classList.add('hidden');
      showToast(t('helper.firewall_done'), 'check_circle');
      setFocus($('steam-setup-close'));
    } else text.textContent = data.command ? t('helper.firewall_manual', { command: data.command }) : data.detail;
  } catch (error) {
    text.textContent = t('helper.firewall');
  } finally {
    button.disabled = false;
  }
}

async function forgetPhones() {
  try {
    const response = await post('/api/helper/forget', {});
    if (!response.ok) throw new Error();
    helperPaired = 0;
    showToast(t('helper.forgotten'), 'phonelink_erase');
    renderSettingsKeepFocus();
  } catch (error) { showToast(t('set.net_err'), 'error'); }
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

// Su Linux le app si scelgono dal menu del desktop; altrove, o per un file qualsiasi, dal gestore file.
let desktopApps = [], lastAddedApp = null;
async function addCustomApp() {
  let list;
  try {
    list = await (await fetch('/api/apps')).json();
  } catch (error) { list = {}; }
  if (!list.supported) return addAppFile();
  desktopApps = list.apps;
  lastAddedApp = null;
  $('apps-q').value = '';
  renderDesktopApps();
  sfx('playOpen');
  openModal('apps');
  setFocus($('apps-grid').firstElementChild || $('apps-file'), false);
}

function renderDesktopApps() {
  const words = $('apps-q').value.toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const shown = desktopApps.filter((app) => words.every((word) => `${app.name} ${app.comment}`.toLocaleLowerCase().includes(word)));
  $('apps-status').textContent = shown.length ? t('apps.count', { n: shown.length }) : t('apps.empty');
  $('apps-grid').replaceChildren(...shown.map((app) => {
    const tile = document.createElement('button');
    tile.type = 'button';
    tile.className = 'app-choice sf';
    tile.dataset.id = app.id;
    tile.innerHTML = `<span class="app-choice-icon"><span class="material-symbols-outlined">apps</span></span><span class="app-choice-name">${esc(app.name)}</span><span class="app-choice-mark material-symbols-outlined" aria-hidden="true">check_circle</span>`;
    const icon = new Image();
    icon.alt = '';
    icon.loading = 'lazy';
    icon.onerror = () => icon.remove();
    icon.src = `/api/apps/icon?id=${encodeURIComponent(app.id)}`;
    tile.firstElementChild.appendChild(icon);
    tile.title = app.comment || app.name;
    markDesktopApp(tile, app);
    tile.onclick = () => toggleDesktopApp(tile, app);
    return tile;
  }));
}

function markDesktopApp(tile, app) {
  tile.classList.toggle('added', app.added);
  tile.setAttribute('aria-pressed', String(app.added));
}

async function toggleDesktopApp(tile, app) {
  if (tile.disabled) return;
  tile.disabled = true;
  try {
    const r = await (app.added ? post('/api/custom/remove', { id: app.game_id }) : post('/api/custom/add', { desktop_id: app.id }));
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || 'error');
    app.added = !app.added;
    lastAddedApp = app.added ? app.game_id : null;
    markDesktopApp(tile, app);
    showToast(t(app.added ? 'apps.added' : 'toast.removed', { name: app.name }), app.added ? 'add_circle' : 'delete');
    if (app.added) sfx('playSuccess');
    rumble('rumbleSoft');
    await reloadLibrary(lastAddedApp);
  } catch (e) {
    showToast(t('toast.add_err', { e: e.message }), 'error');
  } finally {
    tile.disabled = false;
  }
}

async function reloadLibrary(selectId) {
  const current = curGame()?.id;
  allGames = (await (await fetch('/api/games')).json()).games || [];
  renderCarousel();
  const i = getFilteredGames().findIndex((game) => game.id === (selectId || current));
  if (i >= 0) selectGame(i, false);
  if (settings.sgdb_enabled) fillSgdbArt();
}

// Un client puo' installare o togliere un gioco in ogni momento: la libreria lo segue da sola.
let libraryRevision = 0;
async function followLibrary() {
  if (document.visibilityState === 'hidden' || modalOpen === 'launch') return;
  try {
    const { revision } = await (await fetch('/api/games/revision')).json();
    if (revision === libraryRevision) return;
    const known = new Set(allGames.map((game) => game.id));
    const onCard = !modalOpen && focusEl?.classList.contains('game-card');
    if (currentCat === 'store' || currentCat === 'emu') {
      allGames = (await (await fetch('/api/games')).json()).games || [];
    } else {
      await reloadLibrary();
      if (onCard) focusCard();
    }
    libraryRevision = revision;
    ownedLibraryCache.forEach((entry) => { entry.updatedAt = 0; });
    if (modalOpen === 'owned') openOwnedLibrary();
    fillGameArt();
    const added = allGames.filter((game) => !known.has(game.id));
    if (added.length) showToast(t('toast.installed', { name: added.map((game) => game.name).join(', ') }), 'check_circle', 5000);
  } catch (e) { /* si riprova al prossimo giro */ }
}

// Le app stanno nella loro scheda: chi ne ha appena aggiunta una la trova gia' scelta.
function showAddedApp(id) {
  lastAddedApp = null;
  if (currentCat !== 'custom') setCategory('custom');
  const i = getFilteredGames().findIndex((game) => game.id === id);
  if (i >= 0) selectGame(i, false);
  focusCard();
}

async function addAppFile() {
  showToast(t('toast.pick_app'), 'folder_open');
  try {
    const r = await post('/api/custom/add', {});
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || 'error');
    if (d.status === 'cancelled') return;
    if (d.status === 'exists') showToast(t('toast.exists'), 'info');
    else { showToast(t('toast.added', { name: d.name }), 'add_circle'); sfx('playSuccess'); rumble('rumbleSoft'); }
    await reloadLibrary();
    lastAddedApp = d.id;
    if (modalOpen === 'apps') closeModal();
    else showAddedApp(d.id);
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

// ---------------------------------------------------------------- Giochi nascosti
async function toggleHidden() {
  const g = curGame();
  if (!g || currentCat === 'emu') return;
  const hide = !g.is_hidden;
  try {
    const response = await post('/api/game/hide', { id: g.id, hidden: hide });
    if (!response.ok) throw new Error();
  } catch (error) { showToast(t('set.net_err'), 'error'); return; }
  g.is_hidden = hide;
  closeModal();
  showToast(t(hide ? 'toast.hidden' : 'toast.unhidden', { name: g.name }), hide ? 'visibility_off' : 'visibility', 4500);
  const left = getFilteredGames().length;
  if (currentCat === 'hidden' && !left) setCategory('all');
  else {
    selectedIndex = Math.max(0, Math.min(selectedIndex, left - 1));     // su un gioco, non su Aggiungi
    renderCarousel();
  }
  focusCard();
}

// ---------------------------------------------------------------- Parametri di avvio (Linux)
// Li conservano Steam, Epic e Nexus: qui si leggono e, con Applica, si scrivono li'.
const OPTION_ERRORS = ['playing', 'first_run', 'failed'];
let gameOptions = null;      // { id, saved, toggles, proton } + risposta del server
let optionsBusy = false;

function optionsError(detail) {
  return t(`opt.err.${OPTION_ERRORS.includes(detail) ? detail : 'failed'}`);
}

function setGameOptions(id, data) {
  gameOptions = { ...data, id, toggles: { ...data.toggles }, saved: { toggles: data.toggles, proton: data.proton } };
}

async function openGameOptions(proton = false) {
  const g = curGame();
  if (!g) return;
  closeModal();
  try {
    const response = await fetch('/api/game/options?id=' + encodeURIComponent(g.id));
    const data = await response.json();
    if (!response.ok) throw new Error(optionsError(data.detail));
    setGameOptions(g.id, data);
  } catch (error) { showToast(error.message, 'error', 4500); sfx('playError'); return; }
  $('opt-game').textContent = g.name;
  renderGameOptions();
  openModal('options');
  $('opt-rows').scrollTop = 0;
  if (proton !== true && $('opt-proton')) setFocus($('opt-rows').querySelector('[data-option]'), false);
  sfx('playOpen');
}

// ---------------------------------------------------------------- Menu del gioco (tasto Menu)
const hasLaunchOptions = (g) => IS_LINUX && currentCat !== 'emu' && ['steam', 'epic', 'nexus'].includes(g.category);

function openGameMenu() {
  const g = currentCat === 'store' || managingEmulators() ? null : curGame();
  if (!g || g.download) return false;
  const rows = [
    ['play', 'play_arrow', t('btn.play'), () => $('btn-play').click()],
    ...(gameUpdate(g) ? [['update', DOWNLOAD_ICONS[gameUpdate(g).status], t(downloadAction(gameUpdate(g))), () => openDownload(downloadGame(gameUpdate(g))), t('dl.' + gameUpdate(g).status)]] : []),
    ...(hasLaunchOptions(g) ? [
      ['proton', 'deployed_code', t('opt.proton'), () => openGameOptions(true)],
      ['options', 'tune', t('det.options'), () => openGameOptions()]] : []),
    ['fav', g.is_fav ? 'heart_minus' : 'favorite', t(g.is_fav ? 'store.remove_favorite' : 'store.add_favorite'), toggleFavorite],
    ['cover', 'image', t('menu.cover'), openCoverModal],
    ['details', 'info', t('btn.details'), openDetails],
    ...(currentCat === 'emu' ? [] : [['hide', g.is_hidden ? 'visibility' : 'visibility_off', t(g.is_hidden ? 'det.unhide' : 'det.hide'), toggleHidden]]),
  ];
  openChoices(g, srcName(g), rows);
  if (hasLaunchOptions(g)) showMenuProton(g.id);
  return true;
}

let menuBelow = null;       // la pagina rimasta sotto le scelte, a cui si torna
// Una colonna di scelte sotto l'immagine del gioco: [id, icona, testo, azione, seconda riga].
function openChoices(g, note, rows) {
  $('gm-title').textContent = g.name;
  $('gm-source').textContent = note;
  const art = g.banner_url || artUrl(g);
  $('gm-art').style.backgroundImage = art ? `url("${cachedImageUrl(art, 'background').replace(/"/g, '%22')}")` : 'none';
  $('gm-rows').innerHTML = rows.map(([id, icon, label, , detail]) => `<button type="button" class="gm-row" data-row="${esc(id)}"><span class="material-symbols-outlined" aria-hidden="true">${icon}</span><span>${esc(label)}<small${detail ? '' : ' hidden'}>${esc(detail || '')}</small></span></button>`).join('');
  rows.forEach(([, , , run], i) => { $('gm-rows').children[i].onclick = () => { closeModal(); run(); }; });
  menuBelow = modalOpen === 'owned' ? 'owned' : null;
  openModal('menu');
  sfx('playOpen');
}

// Quale Proton usa il gioco: arriva dopo, il menu non lo aspetta.
async function showMenuProton(id) {
  try {
    const response = await fetch('/api/game/options?id=' + encodeURIComponent(id));
    if (!response.ok) return;
    const { protons, proton, runtime } = await response.json();
    const line = $('gm-rows').querySelector('[data-row="proton"] small');
    if (modalOpen !== 'menu' || curGame()?.id !== id || !line) return;
    line.textContent = protons ? (protons.find(([name]) => name === proton) || ['', t('opt.proton_auto')])[1] : runtime;
    line.hidden = !line.textContent;
  } catch (error) { /* la voce resta senza versione */ }
}

function optionsChanged() {
  const { toggles, proton, saved } = gameOptions;
  return proton !== saved.proton || Object.keys(toggles).some((name) => toggles[name] !== saved.toggles[name]);
}

function renderGameOptions(note = '') {
  const { toggles, protons, proton, client, running } = gameOptions;
  const focused = focusEl?.closest?.('#opt-rows') ? focusEl.id : '';
  const text = (name) => `<div><strong>${esc(t(name))}</strong><small>${esc(t(name + '_d'))}</small></div>`;
  const rows = protons ? [`<button type="button" id="opt-proton" class="opt-row">${text('opt.proton')}<span class="opt-value"><span class="material-symbols-outlined" aria-hidden="true">chevron_left</span><span>${esc((protons.find(([name]) => name === proton) || ['', t('opt.proton_auto')])[1])}</span><span class="material-symbols-outlined" aria-hidden="true">chevron_right</span></span></button>`]
    : gameOptions.runtime ? [`<div class="opt-row read-only"><div><strong>${esc(t('opt.proton'))}</strong><small>${esc(t('opt.proton_fixed', { client }))}</small></div><span class="opt-value"><span></span><span>${esc(gameOptions.runtime)}</span></span></div>`] : [];
  Object.keys(toggles).forEach((name) => rows.push(`<button type="button" id="opt-${name}" data-option="${name}" class="opt-row" role="switch" aria-checked="${toggles[name]}">${text('opt.' + name)}<span class="opt-switch" aria-hidden="true"></span></button>`));
  const top = $('opt-rows').scrollTop;
  $('opt-rows').innerHTML = rows.join('');
  $('opt-rows').scrollTop = top;
  $('opt-rows').querySelectorAll('[data-option]').forEach((row) => {
    row.onclick = () => {
      if (optionsBusy) return;
      toggles[row.dataset.option] = !toggles[row.dataset.option];
      sfx(toggles[row.dataset.option] ? 'playOn' : 'playOff');
      renderGameOptions();
    };
  });
  if (protons) $('opt-proton').onclick = () => cycleProton(1);
  $('opt-others').textContent = gameOptions.others ? t('opt.others', { text: gameOptions.others }) : '';
  const warn = note || (running ? t(gameOptions.can_close ? 'opt.steam_open' : 'opt.close_first', { client }) : '');
  $('opt-note').textContent = warn || t('opt.where', { client });
  $('opt-note').classList.toggle('warn', Boolean(warn));
  $('opt-apply').textContent = t(optionsBusy ? 'opt.applying' : 'opt.apply');
  $('opt-apply').disabled = optionsBusy || !optionsChanged();
  if (focused) setFocus($(focused), false);
}

function cycleProton(step) {
  if (optionsBusy) return;
  const names = ['', ...gameOptions.protons.map(([name]) => name)];
  gameOptions.proton = names[(names.indexOf(gameOptions.proton) + step + names.length) % names.length];
  sfx('playStep', step);
  renderGameOptions();
}

async function applyGameOptions() {
  if (optionsBusy) return;
  const { id, toggles, proton, running, can_close: canClose } = gameOptions;
  optionsBusy = true;
  renderGameOptions();
  let problem = '';
  try {
    const response = await post('/api/game/options', { id, toggles, proton, close: running && canClose });
    const data = await response.json();
    if (response.ok) setGameOptions(id, data);
    else {
      // Il client e' stato aperto nel frattempo: lo dice la nota, e si puo' riprovare.
      if (data.detail === 'closed_only') gameOptions.running = true;
      else problem = optionsError(data.detail);
      sfx('playError');
    }
    optionsBusy = false;
    if (response.ok) { closeModal(); showToast(t('opt.saved'), 'check_circle'); sfx('playSuccess'); return; }
  } catch (error) { problem = t('set.net_err'); }
  optionsBusy = false;
  renderGameOptions(problem);
  setFocus($('opt-apply'), false);
}

// ---------------------------------------------------------------- Catture (Linux)
let shots = [];
let shotOpen = null;         // quella ingrandita
let shotArmed = 0;           // fino a quando una seconda pressione la cestina

const shotUrl = (shot, small = false) => `/api/screenshots/image?name=${encodeURIComponent(shot.name)}${small ? '&small=true' : ''}`;
const shotDate = (shot) => new Date(shot.taken * 1000).toLocaleString(settings.lang || 'it', { dateStyle: 'medium', timeStyle: 'short' });

async function openScreenshots() {
  try { shots = (await (await fetch('/api/screenshots')).json()).items || []; } catch (error) { shots = []; }
  shotOpen = null;
  $('shot-view').hidden = true;
  renderShots();
  openModal('shots');
  setFocus($('shots-grid').firstElementChild || $('shots-close'), false);
  sfx('playOpen');
}

function renderShots() {
  $('shots-status').textContent = shots.length ? t('shots.count', { n: shots.length }) : t('shots.empty');
  $('shots-phone').hidden = !shots.length;
  $('shots-grid').replaceChildren(...shots.map((shot) => {
    const tile = document.createElement('button');
    tile.type = 'button';
    tile.className = 'shot-tile sf';
    tile.dataset.name = shot.name;
    tile.innerHTML = `<img loading="lazy" src="${esc(shotUrl(shot, true))}" alt=""><strong>${esc(shot.game)}</strong><small>${esc(shotDate(shot))}</small>`;
    tile.onclick = () => { showShot(shot); setFocus($('shot-phone'), false); sfx('playOpen'); };
    return tile;
  }));
}

function showShot(shot) {
  shotOpen = shot;
  shotArmed = 0;
  $('shot-image').src = shotUrl(shot);
  $('shot-image').alt = shot.game;
  $('shot-game').textContent = shot.game;
  $('shot-info').textContent = `${shotDate(shot)} · ${shots.indexOf(shot) + 1}/${shots.length}`;
  $('shot-trash').textContent = t('shots.trash');
  $('shot-view').hidden = false;
}

function stepShot(step) {
  if (shots.length < 2) { sfx('playEdge'); return; }
  showShot(shots[(shots.indexOf(shotOpen) + step + shots.length) % shots.length]);
  sfx('playMove', step);
}

function closeShot() {
  const name = shotOpen.name;
  shotOpen = null;
  $('shot-view').hidden = true;
  $('shot-image').removeAttribute('src');
  const tiles = [...$('shots-grid').children];
  setFocus(tiles.find((tile) => tile.dataset.name === name) || tiles[0] || $('shots-close'));
  sfx('playClose');
}

async function trashShot() {
  if (Date.now() > shotArmed) {
    shotArmed = Date.now() + 4000;
    $('shot-trash').textContent = t('shots.trash_sure');
    const shot = shotOpen;
    setTimeout(() => { if (shotOpen === shot) $('shot-trash').textContent = t('shots.trash'); }, 4000);
    return;
  }
  shotArmed = 0;
  const shot = shotOpen, index = shots.indexOf(shot);
  try {
    const response = await post('/api/screenshots/trash', { name: shot.name });
    if (!response.ok) throw new Error();
  } catch (error) { showToast(t('shots.trash_err'), 'error'); return; }
  shots.splice(index, 1);
  renderShots();
  showToast(t('shots.trashed'), 'delete');
  if (shots.length) showShot(shots[Math.min(index, shots.length - 1)]);
  else closeShot();
}

function downloadShots() {
  shotOpen = null;
  closeModal();
  openSteamSetup('photos');
}

async function markCurrentEmuGameAsDlc() {
  const game = currentCat === 'emu' ? curGame() : null;
  if (!game) return;
  const button = $('md-dlc');
  button.disabled = true;
  try {
    const response = await post('/api/emu/dlc', { id: game.id, dlc: true });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || t('emu.dlc_err'));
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
// Instant Gaming non da' i prezzi ai programmi: se ne apre la ricerca, e il prezzo si legge li'.
const INSTANT_SEARCH = { it: 'it/ricerca', fr: 'fr/rechercher', de: 'de/suche', es: 'es/busquedas' };
const instantUrl = (title) => `https://www.instant-gaming.com/${INSTANT_SEARCH[settings.lang] || 'en/search'}/?q=${encodeURIComponent(title)}`;
const storeState = { tiles: [], errors: {}, mode: 'home', loading: false, token: 0, q: '', fresh: false };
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
  retroarch: ['', 'RetroArch', 'RetroArch'],
};
const emuSystemName = (platform) => EMU_SYSTEMS[platform]?.[0] || t('emu.other');
const emuState = { platform: 'ps1', emulator: 'duckstation', installed: false, games_dir: '', core: '', cores: [] };
let emuGames = [];
let emuSelectedIndex = 0;
const emuManagerStatuses = {};
const emuBusy = new Map();      // emulatore → 'install' o 'update', finche' l'operazione e' in corso
const managingEmulators = () => currentCat === 'emu' && !$('emu-config').classList.contains('hidden');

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

// Scorrimento delle file: una molla senza rimbalzo che conserva la velocita'. Una nuova
// pressione sposta solo il traguardo, quindi col tasto tenuto premuto la fila scorre
// continua invece di ripartire da ferma a ogni gioco.
const RAIL_STIFFNESS = 13;

function stopRailScroll(rail) {
  cancelAnimationFrame(rail.scrollFrame);
  rail.scrollFrame = 0;
  rail.scrollVelocity = 0;
}

function centerCarouselCard(rail, card) {
  if (!card.isConnected || !rail.clientWidth) return;
  // offsetLeft ignora le trasformazioni: e' la posizione definitiva anche a tessere in movimento.
  const start = parseFloat(getComputedStyle(rail).paddingLeft) || 0;
  const middle = start + card.offsetLeft - rail.firstElementChild.offsetLeft + card.offsetWidth / 2;
  rail.scrollGoal = Math.max(0, Math.min(rail.scrollWidth - rail.clientWidth, middle - rail.clientWidth / 2));
  if (settings.reduce_motion || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    stopRailScroll(rail);
    rail.scrollLeft = rail.scrollGoal;
    return;
  }
  if (rail.scrollFrame) return;
  if (!rail.scrollGuard) {
    // Rotella e trackpad hanno la precedenza sull'animazione.
    rail.scrollGuard = true;
    ['wheel', 'pointerdown', 'touchstart'].forEach((name) =>
      rail.addEventListener(name, () => stopRailScroll(rail), { passive: true }));
  }
  let position = rail.scrollLeft;
  let written = position;
  let last = performance.now();
  rail.scrollVelocity = 0;
  const step = (now) => {
    // Un fotogramma in ritardo non deve diventare un salto.
    const dt = Math.min(.05, Math.max(0, now - last) / 1000);
    last = Math.max(last, now);
    if (Math.abs(rail.scrollLeft - written) > 2) { stopRailScroll(rail); return; }
    const offset = position - rail.scrollGoal;
    const pull = rail.scrollVelocity + RAIL_STIFFNESS * offset;
    const decay = Math.exp(-RAIL_STIFFNESS * dt);
    position = rail.scrollGoal + (offset + pull * dt) * decay;
    rail.scrollVelocity = (rail.scrollVelocity - RAIL_STIFFNESS * pull * dt) * decay;
    const arrived = Math.abs(position - rail.scrollGoal) < .4 && Math.abs(rail.scrollVelocity) < 12;
    rail.scrollLeft = arrived ? rail.scrollGoal : position;
    written = rail.scrollLeft;
    if (arrived) stopRailScroll(rail);
    else rail.scrollFrame = requestAnimationFrame(step);
  };
  rail.scrollFrame = requestAnimationFrame(step);
}

// take: falso per aggiornare la fila senza togliere il focus a cio' che l'utente sta usando.
function focusEmuCard(scroll = true, take = true) {
  const cards = Array.from(document.querySelectorAll('#emu-grid .emu-library-card'));
  if (!cards.length) { updateHero(null); return; }
  emuSelectedIndex = Math.max(0, Math.min(emuSelectedIndex, cards.length - 1));
  cards.forEach((card, index) => card.classList.toggle('sel', index === emuSelectedIndex));
  updateHero(emuGames[emuSelectedIndex] || null, emuSelectedIndex >= emuGames.length, false, 160);
  const card = cards[emuSelectedIndex];
  if (take) setFocus(card, false);
  if (scroll) {
    const rail = $('emu-grid');
    centerCarouselCard(rail, card);
  }
}

// ---------------------------------------------------------------- Gestione emulatori
// Stessa pagina del negozio: in alto la console scelta con cio' che si puo' fare, sotto le file.
let emuSpot = '';           // console mostrata in alto
let emuActing = null;       // tessera da cui si e' saliti ai comandi

const emuCount = (platform) => emuGames.filter((game) => game.platform === platform).length;
const emuGamesText = (n) => t(n === 1 ? 'emu.game_one' : 'emu.game_many', { n });

// Che cosa manca per giocare: una cosa alla volta, come la dice il server.
function emuStage(platform) {
  const status = emuManagerStatuses[platform];
  if (!status) return 'checking';
  if (!status.installed) return 'missing';
  return status.missing === 'bios' || status.missing === 'folder' ? status.missing : 'ready';
}

function emuActions(platform) {
  const status = emuManagerStatuses[platform], stage = emuStage(platform), emulator = EMU_SYSTEMS[platform][2];
  const busy = emuBusy.get(emulator);
  if (stage === 'checking') return [];
  if (stage === 'missing') {
    return [{ id: 'install', icon: 'download', label: t(busy ? 'emu.downloading' : 'emu.install'), detail: emulator, busy, next: true, run: () => changeEmulator(platform, 'install') }];
  }
  const actions = [];
  if (stage === 'bios') actions.push({ id: 'bios', icon: 'qr_code_2', label: t('emu.bios_send'), next: true, run: () => openSteamSetup('files') });
  actions.push({ id: 'folder', icon: 'folder_open', label: t(status.games_dir ? 'emu.folder_change' : 'emu.folder_add'), next: stage === 'folder', run: () => chooseEmuGamesFolder(platform) });
  actions.push({ id: 'open', icon: 'settings', label: t('emu.open'), run: () => openEmulator(platform) });
  if (status.updatable !== false) actions.push({ id: 'update', icon: 'system_update_alt', label: t(busy ? 'emu.updating' : 'emu.update'), busy, run: () => changeEmulator(platform, 'update') });
  if (platform === 'retroarch') {
    const core = (status.cores || []).find(({ id }) => id === status.core);
    actions.push({ id: 'core', icon: 'memory', label: t('emu.core'), detail: core?.name || t(status.automatic_core ? 'emu.core_auto' : 'emu.core_none'), run: chooseRetroArchCore });
  }
  return actions;
}

function emuNote(platform) {
  const status = emuManagerStatuses[platform], stage = emuStage(platform);
  if (stage === 'checking') return '';
  if (stage === 'missing') return t('emu.note_missing');
  if (stage === 'bios') return t('emu.note_bios', { path: status.bios_dir });
  if (stage === 'folder') return t('emu.note_folder');
  return status.automatic_setup ? t('emu.note_auto') : status.manual_setup ? t('emu.note_manual') : status.games_dir_label;
}

function showEmuSystem(platform) {
  emuSpot = platform;
  const hero = $('emu-hero'), stage = emuStage(platform), status = emuManagerStatuses[platform], games = emuCount(platform);
  const changed = hero.dataset.console !== platform;
  hero.classList.remove('empty');
  hero.dataset.console = platform;
  const tone = stage === 'ready' ? 'ready' : stage === 'bios' || stage === 'folder' ? 'todo' : '';
  $('eh-tags').innerHTML = `<span class="${tone}">${esc(t('emu.state_' + stage))}</span>${status?.system_managed ? `<span>${esc(t('emu.system'))}</span>` : ''}`;
  $('eh-title').textContent = emuSystemName(platform);
  $('eh-name').innerHTML = `${esc(EMU_SYSTEMS[platform][2])}${games ? `<small>${esc(emuGamesText(games))}</small>` : ''}`;
  $('eh-note').textContent = emuNote(platform);
  const chosen = focusEl?.closest('#eh-rows .offer')?.dataset.action;
  const actions = emuActions(platform);
  // Non "disabled": perderebbe il focus proprio mentre si aspetta.
  $('eh-rows').innerHTML = actions.map(({ id, icon, label, detail, busy, next }) => `<button type="button" class="offer${next ? ' next' : ''}" data-f data-action="${id}"${busy ? ' aria-disabled="true"' : ''}><span class="material-symbols-outlined" aria-hidden="true">${icon}</span><span>${esc(label)}${detail ? `<small>${esc(detail)}</small>` : ''}</span></button>`).join('');
  actions.forEach(({ run }, i) => { $('eh-rows').children[i].onclick = run; });
  if (chosen) setFocus($('eh-rows').querySelector(`[data-action="${chosen}"]`) || $('eh-rows').firstElementChild, false);
  if (changed) showEmuArt(platform);
}

// Disegnate da tools/gen_emulators.py: l'apparecchio e, a parte, il suo sfondo.
const emuCover = (platform, part = '') => `/static/emulators/${platform}${part}.svg`;
function showEmuArt(platform) {
  const [first, second] = $('eh-bg').querySelectorAll('i');
  const front = first.classList.contains('on') ? first : second, back = front === first ? second : first;
  back.style.backgroundImage = `url("${emuCover(platform, '-bg')}")`;
  back.classList.add('on');
  front.classList.remove('on');
  const device = document.createElement('img');
  device.alt = '';
  device.src = emuCover(platform);
  $('eh-device').replaceChildren(device);
}

function buildEmuConsole(platform) {
  const stage = emuStage(platform), games = emuCount(platform), [, label, emulator] = EMU_SYSTEMS[platform];
  const card = document.createElement('div');
  card.className = `store-card emu-console ${stage === 'bios' || stage === 'folder' ? 'todo' : stage}`;
  card.dataset.console = platform;
  card.setAttribute('role', 'button');
  card.setAttribute('aria-label', `${emuSystemName(platform)}, ${emulator}: ${t('emu.state_' + stage)}`);
  const busy = emuBusy.get(emulator);
  card.innerHTML = `<div class="sk-art" style="background-image:url('${emuCover(platform, '-bg')}')"><img alt="" src="${emuCover(platform)}"><b>${esc(label)}</b></div>
    <span class="sk-name">${esc(emulator)}</span><div class="sk-price"><b>${esc(busy ? t(busy === 'install' ? 'emu.downloading' : 'emu.updating') : t('emu.state_' + stage))}</b>${games ? `<span>${esc(emuGamesText(games))}</span>` : ''}</div>`;
  card.onclick = () => enterEmuActions(card);
  return card;
}

function renderEmuManager() {
  if (!managingEmulators()) return;
  const host = $('emu-shelves');
  const held = focusEl?.closest('.emu-console') ? focusEl.dataset.console : '';
  const behind = modalOpen && prevFocus ? { console: prevFocus.dataset.console, action: prevFocus.dataset.action } : null;
  const scrolled = new Map([...host.children].map((shelf) => [shelf.dataset.shelf, shelf.lastElementChild.scrollLeft]));
  const all = Object.keys(EMU_SYSTEMS);
  const shelves = [
    ['todo', all.filter((platform) => ['bios', 'folder'].includes(emuStage(platform)))],
    ['ready', all.filter((platform) => emuStage(platform) === 'ready')],
    ['missing', all.filter((platform) => ['missing', 'checking'].includes(emuStage(platform)))],
  ].filter(([, platforms]) => platforms.length);
  host.replaceChildren(...shelves.map(([id, platforms]) => {
    const box = document.createElement('section');
    box.className = 'shelf';
    box.dataset.shelf = id;
    box.innerHTML = `<h2>${esc(t('emu.shelf_' + id))}<span>${platforms.length}</span></h2><div class="rail"></div>`;
    box.lastElementChild.append(...platforms.map(buildEmuConsole));
    return box;
  }));
  [...host.children].forEach((shelf) => { shelf.lastElementChild.scrollLeft = scrolled.get(shelf.dataset.shelf) || 0; });
  const games = emuGames.length;
  $('emu-note').textContent = games ? emuGamesText(games) : '';
  showEmuSystem(EMU_SYSTEMS[emuSpot] ? emuSpot : shelves[0][1][0]);
  if (emuActing) {
    emuActing = emuConsole(emuSpot);
    emuActing?.classList.add('chosen');
  }
  // Le tessere si ricreano: chi aveva il focus lo riprende, anche dietro una finestra.
  if (held) focusStoreCard(emuConsole(held), false);
  if (behind?.console) prevFocus = emuConsole(behind.console);
  else if (behind?.action) prevFocus = $('eh-rows').querySelector(`[data-action="${behind.action}"]`) || $('eh-rows').firstElementChild;
}

const emuConsole = (platform) => $('emu-shelves').querySelector(`[data-console="${platform}"]`);

function enterEmuManager() {
  focusStoreCard(emuConsole(emuSpot) || $('emu-shelves').querySelector('.emu-console'), false);
}

function enterEmuActions(card) {
  focusStoreCard(card);
  const first = $('eh-rows').querySelector('.next') || $('eh-rows').firstElementChild;
  if (!first) { sfx('playEdge'); return; }
  emuActing = card;
  card.classList.add('chosen');
  setFocus(first, false);
}

function leaveEmuActions() {
  $('emu-shelves').querySelectorAll('.chosen').forEach((card) => card.classList.remove('chosen'));
  emuActing = null;
  enterEmuManager();
  sfx('playBack');
}

function closeEmuManager() {
  emuActing = null;
  showEmuPage(true);
  $('emu-config').classList.add('hidden');
  $('emu-grid').classList.remove('hidden');
  focusEmuCard();
}

function navigateEmuManager(dir) {
  const row = focusEl?.closest('#eh-rows .offer');
  if (row) {
    if (dir === 'up' && row.previousElementSibling) setFocus(row.previousElementSibling, false);
    else if (dir === 'down' && row.nextElementSibling) setFocus(row.nextElementSibling, false);
    else if (dir === 'left' || dir === 'down') leaveEmuActions();
    return;
  }
  const close = $('emu-config-close'), helper = $('emu-helper-link');
  if (focusEl === close || focusEl === helper) {
    if (dir === 'down') enterEmuManager();
    else if (dir === 'up') setFocus(document.querySelector('#cats-nav .tab[data-cat="emu"]'));
    else setFocus(dir === 'right' ? helper : close);
    return;
  }
  const card = focusEl?.closest('.emu-console');
  if (!card) { enterEmuManager(); return; }
  const next = shelfNeighbour(card, dir);
  if (next) focusStoreCard(next);
  else if (dir === 'up') setFocus(helper);
}

// Il core di RetroArch si sceglie dallo stesso menu del gioco.
function chooseRetroArchCore() {
  const status = emuManagerStatuses.retroarch || {};
  const option = (id, name, detail) => [id || 'auto', id === (status.core || '') ? 'radio_button_checked' : 'radio_button_unchecked', name, () => selectRetroArchCore(id), detail];
  const rows = [...(status.automatic_core ? [option('', t('emu.core_auto'), t('emu.core_auto_d'))] : []),
    ...(status.cores || []).map((core) => option(core.id, core.name, (core.extensions || []).slice(0, 6).join(', ')))];
  if (!rows.length) { showToast(t('emu.core_empty'), 'info'); return; }
  openChoices({ name: 'RetroArch' }, t('emu.core'), rows);
}

async function refreshEmuManager() {
  const results = await Promise.all(Object.keys(EMU_SYSTEMS).map(async (platform) => {
    try {
      const response = await fetch(`/api/emu/status?platform=${encodeURIComponent(platform)}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'status');
      return [platform, data];
    } catch (error) {
      return [platform, null];
    }
  }));
  results.forEach(([platform, status]) => {
    if (status) emuManagerStatuses[platform] = status;
  });
  renderEmuManager();
}

function renderEmuGames() {
  const grid = $('emu-grid');
  const focused = grid.contains(focusEl);
  if (modalOpen && grid.contains(prevFocus)) prevFocus = null;    // closeModal torna alla tessera scelta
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
    card.innerHTML = `<div class="art flex-1 min-h-[150px]"><span class="emu-platform-badge">${esc(platformLabel)}</span><div class="emu-game-caption"><span class="emu-game-title">${esc(game.name)}</span><span class="emu-game-system">${esc(emuSystemName(game.platform))}</span></div></div>`;
    setArt(card.querySelector('.art'), game, artUrl(game));
    card.onmouseenter = () => {
      if (emuSelectedIndex !== index) { emuSelectedIndex = index; focusEmuCard(false); }
    };
    card.onclick = () => {
      if (emuSelectedIndex === index) launchEmuGame(game.id, game.name, game.platform);
      else { emuSelectedIndex = index; focusEmuCard(); }
    };
    grid.appendChild(card);
  });
  const add = document.createElement('div');
  add.id = 'emu-add-tile';
  add.className = 'game-card rounded-lg add-tile emu-library-card';
  add.setAttribute('role', 'button');
  add.innerHTML = `<div class="flex flex-col items-center justify-center gap-2 w-full text-on-surface-variant py-8"><span class="material-symbols-outlined text-[56px] text-primary">sports_esports</span><span class="font-headline-sm font-bold text-on-surface">${esc(t('emu.manage'))}</span><span class="font-body-sm">${esc(t('emu.manage_d'))}</span></div>`;
  add.onclick = openEmuConfiguration;
  grid.appendChild(add);
  renderEmuManager();
  if (currentCat === 'emu') focusEmuCard(true, focused);
}

async function refreshEmuGames() {
  try {
    const response = await fetch('/api/emu/all-games', { cache: 'no-store' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || t('emu.err.games'));
    emuGames = sortGames(data.games || []);
  } catch (error) {
    emuGames = [];
    showToast(error.message || t('emu.err.games'), 'error');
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
  emuActing = null;
  emuSpot = emuGames[emuSelectedIndex]?.platform || '';
  renderEmuManager();
  enterEmuManager();
  const before = focusEl?.dataset.console;
  refreshEmuManager().then(() => {        // finche' non ci si e' mossi si parte dalla prima fila
    if (!managingEmulators() || modalOpen || emuActing || focusEl?.dataset.console !== before || emuGames[emuSelectedIndex]) return;
    focusStoreCard($('emu-shelves').querySelector('.emu-console'), false);
  });
}

async function launchEmuGame(path, name, platform = emuState.platform) {
  try {
    const response = await post('/api/emu/launch', { path, platform, name });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || t('emu.err.launch'));
    markGameRecentlyPlayed(path, data.last_played);
    showToast(data.hud_warning || t('emu.launching', { name: name || data.name }), data.hud_warning ? 'warning' : 'sports_esports', data.hud_warning ? 7000 : 2500);
    sfx('playLaunch');
    if (window.SFX) SFX.setForeground(false);
  } catch (error) { showToast(error.message || t('emu.err.launch'), 'error', 8000); }
}

async function refreshEmuStatus() {
  try {
    const response = await fetch(`/api/emu/status?platform=${encodeURIComponent(emuState.platform)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || t('emu.err.status'));
    Object.assign(emuState, data);
    emuManagerStatuses[emuState.platform] = data;
    renderEmuManager();
  } catch (error) {
    showToast(error.message || t('emu.err.status'), 'error');
  }
}

async function openEmulator(platform) {
  try {
    const response = await post('/api/emu/open', { platform });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || t('emu.err.open'));
    showToast(t('emu.opening', { name: EMU_SYSTEMS[platform][2] }), 'settings');
    if (window.SFX) SFX.setForeground(false);
  } catch (error) { showToast(error.message || t('emu.err.open'), 'error'); }
}

async function selectRetroArchCore(core) {
  if (!core && !emuManagerStatuses.retroarch?.automatic_core) return;
  try {
    const response = await post('/api/emu/select', { platform: 'retroarch', emulator: 'retroarch', core });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || t('emu.err.core'));
    if (emuManagerStatuses.retroarch) emuManagerStatuses.retroarch.core = core;
    await refreshEmuGames();
    renderEmuManager();
    showToast(t(core ? 'emu.core_done' : 'emu.core_auto_d'), 'check_circle');
  } catch (error) {
    showToast(error.message || t('emu.err.core'), 'error');
  }
}

async function changeEmulator(platform, operation) {
  const name = EMU_SYSTEMS[platform][2];
  if (emuBusy.has(name)) return;
  const installing = operation === 'install';
  const failed = t(installing ? 'emu.err.install' : 'emu.err.update');
  emuBusy.set(name, operation);
  emuState.platform = platform;
  try {
    const pending = downloadPost(`/api/emu/${operation}`, { platform }, name);
    renderEmuManager();     // dopo l'avviso del download, che riduce lo spazio visibile
    const response = await pending;
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || failed);
    emuBusy.delete(name);
    await refreshEmuManager();
    // Chi e' rimasto sul pulsante del download si ritrova sul passo successivo.
    if (installing && !modalOpen && focusEl?.closest('#eh-rows') && emuSpot === platform) setFocus($('eh-rows').querySelector('.next') || $('eh-rows').firstElementChild, false);
    const stage = emuStage(platform);
    showToast(t(!installing ? 'emu.updated' : stage === 'bios' ? 'emu.installed_bios' : stage === 'folder' ? 'emu.installed_folder' : 'emu.installed', { name }), 'check_circle');
  } catch (error) {
    showToast(error.message || failed, 'error');
    emuBusy.delete(name);
    await refreshEmuManager();
  }
}

let emuFolderPickerPlatform = 'ps1';
let emuFolderPickerCurrent = '';

function chooseEmuGamesFolder(platform = emuState.platform) {
  emuState.platform = platform;
  emuFolderPickerPlatform = platform;
  emuFolderPickerCurrent = '';
  $('emu-folder-current').textContent = t('emu.pick');
  $('emu-folder-status').textContent = t('emu.folders_loading');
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
  status.textContent = t('emu.folders_loading');
  try {
    const query = path ? `?path=${encodeURIComponent(path)}` : '';
    const response = await fetch(`/api/emu/directories${query}`, { cache: 'no-store' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || t('emu.err.folders'));
    emuFolderPickerCurrent = data.current || '';
    $('emu-folder-current').textContent = emuFolderPickerCurrent || t('emu.places');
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
      button.setAttribute('aria-label', t('emu.folder_open', { name: entry.name }));
      button.onclick = () => loadEmuDirectories(entry.path);
      list.appendChild(button);
    });
    if (!list.children.length) list.innerHTML = `<div class="emu-folder-empty">${esc(t('emu.folders_none'))}</div>`;
    status.textContent = t('emu.folders_count', { n: (data.entries || []).length });
    setFocus(list.querySelector('.emu-folder-entry') || ($('emu-folder-use').disabled ? $('emu-folder-cancel') : $('emu-folder-use')));
  } catch (error) {
    status.textContent = error.message || t('emu.err.folders');
    list.innerHTML = `<div class="emu-folder-empty">${esc(t('emu.folders_denied'))}</div>`;
    setFocus($('emu-folder-up').disabled ? $('emu-folder-cancel') : $('emu-folder-up'));
  }
}

async function selectEmuGamesFolder() {
  if (!emuFolderPickerCurrent) return;
  const useButton = $('emu-folder-use');
  const status = $('emu-folder-status');
  useButton.disabled = true;
  status.textContent = t('emu.folder_adding');
  try {
    const response = await post('/api/emu/games-folder', {
      platform: emuFolderPickerPlatform,
      folder: emuFolderPickerCurrent,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || t('emu.err.folder'));
    emuState.platform = emuFolderPickerPlatform;
    emuState.games_dir = data.games_dir;
    closeModal();
    await refreshEmuGames();
    await refreshEmuManager();
    showToast(t('emu.folder_added'), 'folder');
  } catch (error) {
    status.textContent = error.message || t('emu.err.folder');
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
    storeState.errors = { rete: true };
  }
  storeState.mode = search ? 'search' : 'home';
  storeState.loading = false;
  storeState.fresh = true;            // file nuove: si riparte dalla prima
  renderStore();
  storeState.fresh = false;
  // Chi e' appena arrivato dalla linguetta si trova gia' sul primo gioco.
  if (!modalOpen && focusEl?.dataset.cat === 'store') enterStore();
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
  if (preferred === 'instant') return instantUrl(tile.title);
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
  if (store === 'instant') return instantUrl(tile.title);
  return '';
}

async function openStoreTile(tile, preferred = null) {
  const store = preferred || tile.best || Object.keys(tile.offers || {})[0];
  const url = storeOfferUrl(tile, preferred);
  if (!url) { showToast(t('toast.open_page_err'), 'error'); return; }
  if (await openShopPage(tile, store, url)) return;
  if (await openUrl(url)) return;
  // Se il link dell'offerta non si apre, passa subito alla ricerca sullo store reale.
  const directUrl = storeSearchUrl(tile, store);
  if (!directUrl || !await openUrl(directUrl)) showToast(t('toast.open_page_err'), 'error');
}

// ---- La pagina vera del negozio, dentro FEYORA (Linux). Accesso e pagamento restano fuori.
const shopPane = async (...command) => {
  try { return await window.pywebview.api.shop_page(...command); } catch (e) { return false; }
};
let shopOpen = null;               // { tile, store, ready }

async function openShopPage(tile, store, url) {
  if (!window.pywebview?.api?.shop_page) return false;
  const offer = tile.offers[store], shown = shopOpen = { tile, store, ready: false };
  $('shop-icon').textContent = STORE_ICONS[store];
  $('sp-title-game').textContent = tile.title;
  $('shop-store').textContent = STORE_LABEL[store];
  $('shop-price').innerHTML = !offer ? '' : `${offer.discount > 0 ? `<i>-${offer.discount}%</i>` : ''}${esc(offerText(offer))}`;
  $('shop-wait').textContent = t('store.opening', { store: STORE_LABEL[store] });
  $('shop-note').textContent = '';
  openModal('shop');
  sfx('playOpen');
  const head = $('shop-head').offsetHeight, foot = $('shop-note').offsetHeight;      // la finestra si sta ancora aprendo
  if (await shopPane('open', url, head, foot)) return true;
  if (shopOpen === shown) closeModal();
  return false;
}

// Lo chiama shop_page.py.
function shopEvent(message) {
  if (!shopOpen || modalOpen !== 'shop') { shopPane('end'); return; }
  if (message.event === 'ready') shopOpen.ready = true;
  if (message.event === 'close') closeModal();
  if (message.event === 'private') { $('shop-note').textContent = t('store.private', { store: STORE_LABEL[shopOpen.store] }); sfx('playEdge'); }
  if (message.event === 'failed') {
    const { tile, store } = shopOpen;
    closeModal();
    showToast(t('store.page_failed', { store: STORE_LABEL[store] }), 'error');
    if (storeSpot === tile) setFocus($('sh-rows').querySelector(`[data-store="${store}"]`), false);
  }
}

function shopAction(action) {
  if (action === 'b') {
    if (shopOpen?.ready) { $('shop-note').textContent = ''; shopPane('back'); } else closeModal();
    return;
  }
  if (action === 'x') { buyGame(shopOpen.tile, shopOpen.store); return; }
  if (!shopOpen?.ready) return;
  if (['left', 'right', 'up', 'down', 'lt', 'rt'].includes(action)) { shopPane(action); sfx('playMove'); }
  if (action === 'a') { $('shop-note').textContent = ''; shopPane('press'); sfx('playSelect'); }
}

// L'acquisto si fa nel negozio ufficiale. Al ritorno si guarda se il gioco e' entrato in libreria.
let purchase = null;
const ownedNow = async (bought) => {
  const query = new URLSearchParams({ shop: bought.store, title: bought.title, url: bought.url });
  try { return (await (await fetch(`/api/store/owned?${query}`)).json()).owned; } catch (e) { return null; }
};

async function buyGame(tile, store) {
  const url = tile && storeOfferUrl(tile, store);
  if (!url) { showToast(t('toast.open_page_err'), 'error'); return; }
  const bought = { store, title: tile.title, url, at: Date.now(), checking: false };
  ownedNow(bought).then((owned) => { if (owned === false) purchase = bought; });
  sfx('playSelect');
  try { await answerOf(await post('/api/store/buy', { store, url })); }
  catch (e) {
    purchase = null;
    if (shopOpen) $('shop-note').textContent = t('toast.open_page_err');
    else showToast(t('toast.open_page_err'), 'error');
    return;
  }
  const note = t('store.buying', { store: STORE_LABEL[store] });
  if (shopOpen) $('shop-note').textContent = note;       // un avviso resterebbe sotto la pagina del negozio
  else showToast(note, 'shopping_cart', 6000);
}

async function checkPurchase() {
  const bought = purchase;
  if (!bought || bought.checking) return;
  if (Date.now() - bought.at > 2 * 3600e3) { purchase = null; return; }
  bought.checking = true;
  for (const wait of [1500, 20000, 60000]) {           // il negozio puo' metterci un po' a dirlo
    await new Promise((done) => setTimeout(done, wait));
    if (purchase !== bought) return;
    if (await ownedNow(bought) !== true) continue;
    purchase = null;
    ownedLibraryCache.delete(bought.store);
    showToast(t('store.bought', { name: bought.title }), 'check_circle', 8000);
    sfx('playSuccess');
    return;
  }
  bought.checking = false;
}

const STORE_ICONS = { steam: 'desktop_windows', epic: 'storefront', xbox: 'sports_esports', instant: 'key' };
const STORE_LABEL = { steam: 'Steam', epic: 'Epic Games', xbox: 'Xbox Store', instant: 'Instant Gaming' };
let storeSpot = null;

function offerText(o) {
  return o.free ? t('store.free') : (o.price == null ? '—' : fmtMoney(o.price, o.currency));
}

// Il riquadro in alto segue il gioco scelto. L'altezza e' fissa: cambia solo il contenuto.
function setStoreSpotlight(tile) {
  const changed = tile && (!storeSpot || storeKey(storeSpot) !== storeKey(tile));
  storeSpot = tile || null;
  $('store-hero').classList.toggle('empty', !tile);
  if (!tile) return;

  const best = tile.best && tile.offers[tile.best];
  const priced = Object.entries(tile.offers).filter(([, o]) => o.price != null).sort((x, y) => x[1].price - y[1].price);
  const tags = [];
  if (best?.discount > 0) tags.push(`<span class="off">-${best.discount}%</span>`);
  if (isStoreFavorite(tile)) tags.push(`<span>${esc(t('btn.fav'))}</span>`);
  $('sh-tags').innerHTML = tags.join('');
  $('sh-title').textContent = tile.title;
  $('sh-title').title = tile.title;
  $('sh-title').dataset.size = tile.title.length > 60 ? 's' : tile.title.length > 30 ? 'm' : 'l';
  $('sh-price').innerHTML = best ? `${esc(offerText(best))}${best.discount > 0 && best.original ? `<s>${esc(fmtMoney(best.original, best.currency))}</s>` : ''}<small>${esc(STORE_LABEL[tile.best])}</small>`
    : `<small>${esc(t('store.no_price'))}</small>`;

  let note = '';
  if (priced.length >= 2) {
    const worst = priced[priced.length - 1];
    const diff = worst[1].price - priced[0][1].price;
    note = diff > 0.005 ? t('store.save', { x: fmtMoney(diff, priced[0][1].currency), store: STORE_LABEL[worst[0]] }) : t('store.same');
  } else if (priced.length === 1) note = t('store.only', { store: STORE_LABEL[priced[0][0]] });
  $('sh-note').textContent = note;

  // Sempre le stesse righe nello stesso ordine, cosi' l'occhio ritrova ogni negozio al suo posto.
  const chosen = focusEl?.closest('.offer')?.dataset.store;
  $('sh-rows').innerHTML = STORES.map(([id]) => {
    const o = tile.offers[id];
    const cheapest = o && id === tile.best && priced.length > 1;
    return `<button type="button" class="offer" data-f data-store="${id}"${o ? '' : ' disabled'}><span class="material-symbols-outlined" aria-hidden="true">${STORE_ICONS[id]}</span><span>${esc(STORE_LABEL[id])}${cheapest ? `<small>${esc(t('store.best_tag'))}</small>` : ''}</span>${o?.discount > 0 ? `<i>-${o.discount}%</i>` : ''}<b>${esc(o ? offerText(o) : t('store.na'))}</b></button>`;
  }).join('') + (settings.store_enabled?.instant === false ? '' : `<button type="button" class="offer search" data-f data-store="instant"><span class="material-symbols-outlined" aria-hidden="true">${STORE_ICONS.instant}</span><span>${esc(STORE_LABEL.instant)}</span><b>${esc(t('store.look'))}</b></button>`);
  $('sh-rows').querySelectorAll('.offer').forEach((row) => { row.onclick = () => openStoreTile(tile, row.dataset.store); });
  if (chosen) setFocus($('sh-rows').querySelector(`[data-store="${chosen}"]:not(:disabled)`) || $('sh-rows').querySelector('.offer:not(:disabled)'), false);
  if (changed) showStoreArt(tile);
}

// Lo sfondo si carica quando ci si ferma, poi sfuma dall'uno all'altro.
let storeArtTimer = null;
let storeArtToken = 0;
function showStoreArt(tile) {
  const token = ++storeArtToken;
  // Lo sfondo largo puo' mancare (giochi appena usciti): resta l'immagine del gioco.
  const sources = [tile.hero, tile.image2, tile.image, tile.poster].filter((url, i, all) => url && all.indexOf(url) === i);
  const next = () => {
    const source = sources.shift();
    const layers = [...$('sh-bg').children];
    const swap = (url) => {
      if (token !== storeArtToken) return;
      const front = layers.find((layer) => layer.classList.contains('on'));
      const back = layers.find((layer) => layer !== front);
      if (url) { back.style.backgroundImage = `url("${url.replace(/"/g, '%22')}")`; back.classList.add('on'); }
      front?.classList.remove('on');
    };
    if (!source) { swap(''); return; }
    const image = new Image();
    image.onload = () => swap(image.src);
    image.onerror = () => { if (token === storeArtToken) next(); };
    image.src = cachedImageUrl(source, 'background');
  };
  clearTimeout(storeArtTimer);
  storeArtTimer = setTimeout(next, 130);
}

function buildStoreTile(tile, idx) {
  const el = document.createElement('div');
  el.className = 'store-card';
  el.dataset.i = idx;
  el.dataset.key = storeKey(tile);
  el.setAttribute('role', 'button');
  const best = tile.best && tile.offers[tile.best];
  const fav = isStoreFavorite(tile);
  // Di Steam si preferisce la capsula quasi 16:9; la testata, piu' larga, perderebbe il titolo ai lati.
  const capsule = /capsule_616x353/.test(tile.image2 || '');
  const sources = (capsule ? [tile.image2, tile.image, tile.poster] : [tile.image, tile.image2, tile.poster])
    .filter((url, i, all) => url && all.indexOf(url) === i);
  const price = best ? `<b>${esc(offerText(best))}</b>${best.discount > 0 ? `<i>-${best.discount}%</i>${best.original ? `<s>${esc(fmtMoney(best.original, best.currency))}</s>` : ''}` : ''}<span>${esc(STORE_LABEL[tile.best])}</span>` : `<span>${esc(t('store.no_price'))}</span>`;
  el.innerHTML = `<div class="sk-art"><span class="material-symbols-outlined" aria-hidden="true">sports_esports</span>${sources.length ? `<img alt="" loading="lazy" src="${esc(cachedImageUrl(sources[0], 'store'))}">` : ''}<button type="button" class="store-fav${fav ? ' on' : ''}" title="${esc(t(fav ? 'store.remove_favorite' : 'store.add_favorite'))}"><span class="material-symbols-outlined">${fav ? 'favorite' : 'favorite_border'}</span></button></div>
    <span class="sk-name" title="${esc(tile.title)}">${esc(tile.title)}</span><div class="sk-price">${price}</div>`;
  const img = el.querySelector('img');
  if (img) {
    const chain = sources.slice(1);
    let activeUrl = sources[0];
    img.onload = () => {
      const wide = img.naturalWidth > img.naturalHeight * 1.95;
      img.parentNode.classList.toggle('wide', wide);
      if (wide) img.parentNode.style.setProperty('--sk-image', `url("${img.src}")`);
    };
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
  el.onclick = () => chooseOffer(el);
  el.querySelector('.store-fav').onclick = (ev) => { ev.stopPropagation(); toggleStoreFavorite(tile); };
  return el;
}

// Le file della vetrina; una ricerca e' una griglia sola.
function storeShelves() {
  const { tiles, mode, q } = storeState;
  if (mode === 'search') return tiles.length ? [{ id: 'results', title: t('store.results', { q }), tiles, wrap: true }] : [];
  const off = (tile) => tile.offers[tile.best]?.discount || 0;
  const free = (tile) => Object.values(tile.offers).some((offer) => offer.free);
  return [
    { id: 'fav', title: t('tab.fav'), tiles: tiles.filter(isStoreFavorite) },
    { id: 'deals', title: t('store.deals'), tiles: tiles.filter((tile) => off(tile) > 0).sort((a, b) => off(b) - off(a)) },
    { id: 'free', title: t('store.free'), tiles: tiles.filter(free) },
    { id: 'latest', title: t('store.latest'), tiles: tiles.filter((tile) => !isStoreFavorite(tile)) },
  ].filter((shelf) => shelf.tiles.length);
}

function renderStore() {
  const host = $('store-shelves');
  const card = focusEl?.closest('.store-card');
  const held = card && host.contains(card) ? { key: card.dataset.key, shelf: card.closest('.shelf').dataset.shelf, at: [...card.parentNode.children].indexOf(card) } : null;
  const names = { steam: 'Steam', epic: 'Epic Games', xbox: 'Xbox', rete: t('tip.net') };
  const bad = Object.keys(storeState.errors).map((key) => names[key] || key);
  $('store-page').classList.toggle('loading', storeState.loading);
  $('store-note').textContent = storeState.loading ? t('store.loading') : bad.length ? t('store.unreachable', { list: bad.join(', ') })
    : storeState.updated ? t('store.synced', { t: new Date(storeState.updated * 1000).toLocaleTimeString(I18N.localeTag(), { hour: '2-digit', minute: '2-digit' }) }) : '';
  const empty = !storeState.loading && !storeState.tiles.length;
  $('store-empty').classList.toggle('hidden', !empty);
  host.classList.toggle('hidden', empty);
  // Aggiornando, quello che c'e' resta al suo posto finche' non arrivano i dati nuovi.
  if (storeState.loading && storeState.tiles.length) return;
  if (storeState.loading) {
    host.innerHTML = `<section class="shelf"><h2>&nbsp;</h2><div class="rail">${'<div class="store-skel"></div>'.repeat(7)}</div></section>`;
    return;
  }
  if (empty) {
    $('store-empty-text').textContent = t(bad.length ? 'store.empty_net' : storeState.mode === 'search' ? 'store.empty_search' : 'store.empty_home');
    host.innerHTML = '';
    setStoreSpotlight(null);
    if (held) setFocus($('store-q'));
    return;
  }
  const scrolled = new Map([...host.querySelectorAll('.shelf')].map((shelf) => [shelf.dataset.shelf, shelf.lastElementChild.scrollLeft]));
  const top = host.scrollTop;
  const shelves = storeShelves();
  host.replaceChildren(...shelves.map((shelf) => {
    const box = document.createElement('section');
    box.className = `shelf${shelf.wrap ? ' wrap' : ''}`;
    box.dataset.shelf = shelf.id;
    box.innerHTML = `<h2>${esc(shelf.title)}<span>${shelf.tiles.length}</span></h2><div class="rail"></div>`;
    box.lastElementChild.append(...shelf.tiles.map((tile) => buildStoreTile(tile, storeState.tiles.indexOf(tile))));
    return box;
  }));
  host.scrollTop = storeState.fresh ? 0 : top;
  if (!storeState.fresh) host.querySelectorAll('.shelf').forEach((shelf) => { shelf.lastElementChild.scrollLeft = scrolled.get(shelf.dataset.shelf) || 0; });
  const keep = storeSpot && storeState.tiles.find((tile) => storeKey(tile) === storeKey(storeSpot));
  setStoreSpotlight(keep || shelves[0].tiles[0]);
  if (held) {
    const cards = [...host.querySelectorAll(`[data-shelf="${held.shelf}"] .store-card`)];
    focusStoreCard(cards.find((item) => item.dataset.key === held.key) || cards[Math.min(held.at, cards.length - 1)] || host.querySelector('.store-card'), false);
  }
}

const calmScroll = () => (settings.reduce_motion || matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth');

// Il gioco scelto va accanto al bordo sinistro e la sua fila in cima.
function focusStoreCard(card, smooth = true) {
  if (!card) return;
  setFocus(card, false);
  const rail = card.parentNode, shelf = rail.parentNode, host = shelf.parentNode;
  const behavior = smooth ? calmScroll() : 'auto';
  const edge = parseFloat(getComputedStyle(rail).paddingLeft) || 0;
  if (shelf.classList.contains('wrap')) {
    const first = card.offsetTop <= rail.firstElementChild.offsetTop;
    host.scrollTo({ top: first ? 0 : rail.offsetTop + card.offsetTop - 16, behavior });
    return;
  }
  rail.scrollTo({ left: Math.max(0, card.offsetLeft - edge), behavior });
  host.scrollTo({ top: shelf.offsetTop, behavior });
}

function enterStore() {
  const known = storeSpot && document.querySelector(`#store-shelves .store-card[data-key="${CSS.escape(storeKey(storeSpot))}"]`);
  const card = known || document.querySelector('#store-shelves .store-card');
  if (card) focusStoreCard(card, false); else setFocus($('store-q'));
}

// A su un gioco porta ai prezzi in alto, sul piu' conveniente; B riporta al gioco.
let storeOrigin = null;
function chooseOffer(card) {
  focusStoreCard(card);
  const tile = storeState.tiles[Number(card.dataset.i)];
  const row = $('sh-rows').querySelector(`[data-store="${tile?.best}"]:not(:disabled)`) || $('sh-rows').querySelector('.offer:not(:disabled)');
  if (!row) { showToast(t('toast.open_page_err'), 'error'); return; }
  storeOrigin = card;
  document.querySelectorAll('.store-card.chosen').forEach((item) => item.classList.remove('chosen'));
  card.classList.add('chosen');
  setFocus(row, false);
}

function leaveOffers() {
  document.querySelectorAll('.store-card.chosen').forEach((item) => item.classList.remove('chosen'));
  if (storeOrigin?.isConnected) focusStoreCard(storeOrigin); else enterStore();
  storeOrigin = null;
  sfx('playBack');
}

// LT e RT: cinque giochi per volta, come nella libreria.
function pageStore(step) {
  const card = focusEl?.closest('.store-card');
  if (!card) return;
  const cards = [...card.parentNode.children], at = cards.indexOf(card);
  const next = cards[Math.max(0, Math.min(cards.length - 1, at + step * 5))];
  if (next === card) { sfx('playEdge'); return; }
  focusStoreCard(next);
  sfx('playMove', step);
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

// La tessera accanto, in una pagina fatta di file.
function shelfNeighbour(card, dir) {
  const shelf = card.closest('.shelf');
  if (shelf.classList.contains('wrap')) return spatialNext([...card.parentNode.children], card, dir);
  if (dir === 'left') return card.previousElementSibling;
  if (dir === 'right') return card.nextElementSibling;
  // Nella fila accanto si va sulla tessera che sta piu' o meno sopra o sotto.
  const row = dir === 'up' ? shelf.previousElementSibling : shelf.nextElementSibling;
  const x = card.getBoundingClientRect().left;
  const away = (item) => Math.abs(item.getBoundingClientRect().left - x);
  return row && [...row.lastElementChild.children].reduce((a, b) => (away(b) < away(a) ? b : a));
}

function navigateStore(dir) {
  const q = $('store-q'), refresh = $('store-refresh');
  const tab = document.querySelector('#cats-nav .tab[data-cat="store"]');
  const offer = focusEl?.closest('.offer');
  if (offer) {
    const list = [...$('sh-rows').querySelectorAll('.offer:not(:disabled)')], at = list.indexOf(offer);
    if (dir === 'up' && at > 0) setFocus(list[at - 1], false);
    else if (dir === 'down' && at < list.length - 1) setFocus(list[at + 1], false);
    else if (dir === 'left' || dir === 'down') leaveOffers();
    return;
  }
  if (focusEl === q || focusEl === refresh) {
    if (dir === 'down') enterStore();
    else if (dir === 'up') setFocus(tab);
    else setFocus(dir === 'right' ? refresh : q);
    return;
  }
  const card = focusEl?.closest('.store-card');
  if (!card) { enterStore(); return; }
  const next = shelfNeighbour(card, dir);
  if (next) focusStoreCard(next);
  else if (dir === 'up') setFocus(q);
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

let netCheckId = 0;
async function updateNet() {
  const checkId = ++netCheckId;
  let on = navigator.onLine;
  let type = navigator.connection?.type;
  if (!['wifi', 'ethernet'].includes(type)) {
    try {
      const state = await (await fetch('/api/system/network', { cache: 'no-store' })).json();
      if (checkId !== netCheckId) return;
      on = on && state.online;
      type = state.type;
    } catch (e) { /* Network type is not available outside the launcher. */ }
  }
  const label = !on ? 'Offline' : type === 'wifi' ? 'Wi-Fi' : type === 'ethernet' ? 'Ethernet' : t('tip.net');
  $('net-ic').textContent = !on ? 'cloud_off' : type === 'wifi' ? 'wifi' : type === 'ethernet' ? 'lan' : 'language';
  $('net-label').textContent = label;
  $('net-pill').dataset.state = on ? 'online' : 'offline';
  $('net-pill').setAttribute('aria-label', label);
  $('net-pill').title = label;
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
    checkPurchase();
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
    if (e.isTrusted && PadKeyboard.isText(e.target)) focusTextInput(e.target);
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
  $('apps-close').onclick = closeModal;
  $('apps-file').onclick = addAppFile;
  $('apps-q').addEventListener('input', renderDesktopApps);
  $('owned-sort').onclick = cycleOwnedSort;
  $('owned-q').addEventListener('input', renderOwnedLibrary);
  $('owned-nexus').onclick = openNexus;
  $('owned-connect-accounts').onclick = () => { closeModal(); openSteamSetup('accounts'); };
  $('emu-helper-link').onclick = () => openSteamSetup('files');
  $('steam-setup-allow').onclick = allowHelperFirewall;
  $('steam-setup-close').onclick = closeModal;
  $('steam-setup-submit').onclick = submitSteamSetupKey;
  $('btn-menu').onclick = openGameMenu;
  $('btn-fav').onclick = toggleFavorite;
  $('btn-details').onclick = openDetails;

  // Header buttons
  $('fsbtn').onclick = toggleFullscreen;
  $('setbtn').onclick = () => { openModal('settings'); sfx('playOpen'); };
  $('avbtn').onclick = openDetails;
  $('shotsbtn').hidden = !IS_LINUX;
  $('shotsbtn').onclick = openScreenshots;
  $('shots-close').onclick = closeModal;
  $('shots-phone').onclick = downloadShots;
  $('shot-phone').onclick = downloadShots;
  $('shot-trash').onclick = trashShot;
  $('shot-back').onclick = closeModal;
  $('opt-apply').onclick = applyGameOptions;
  $('opt-close').onclick = closeModal;
  $('br-open').onclick = () => openApp('browser');
  $('md-remove').onclick = removeCustom;
  $('store-refresh').onclick = () => loadStore(true);
  $('emu-config-close').onclick = closeEmuManager;
  $('store-q').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') submitStoreSearch();
  });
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
      if (!response.ok || !result.ok) throw new Error(result.detail || t('ob.start_err'));
      gamebarInstallStarted = true;
      $('first-run-status').textContent = t('ob.waiting');
      $('first-run-status').classList.remove('error');
      if (gamebarStatusTimer) clearInterval(gamebarStatusTimer);
      gamebarStatusTimer = setInterval(refreshGamebarInstallStatus, 2500);
      setTimeout(() => { if (modalOpen === 'onboarding') refreshGamebarInstallStatus(); }, 1200);
    } catch (error) {
      gamebarInstallStarted = false;
      $('first-run-status').textContent = t('ob.start_err') + ' ' + (error.message || '');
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
  $('dc-open').onclick = pressDiscord;
  $('dc-close').onclick = closeModal;
  $('dc-connect').onclick = connectDiscordFriends;
  $('dc-friends').onclick = (event) => {
    const friend = event.target.closest('.dc-friend');
    if (!friend) return;
    sfx('playSelect');
    openApp('discord', { friend: friend.dataset.id });
  };
  $('dc-share').onclick = () => toggleDiscord('discord_presence');
  $('dc-autostart').onclick = () => toggleDiscord('discord_autostart');
  $('dc-main').onclick = discordMain;

  // Details modal
  $('md-dlc').onclick = markCurrentEmuGameAsDlc;
  $('md-close').onclick = closeModal;
  $('md-close-top').onclick = closeModal;

  // Copertina e sfondo
  $('ap-cover').onclick = () => setArtMode('cover');
  $('ap-background').onclick = () => setArtMode('background');
  $('ap-frame').onclick = () => (artFraming ? endFraming(true) : startFraming());
  $('ap-reset').onclick = resetArt;
  $('ap-browse').onclick = browseArt;
  $('ap-search').onclick = () => showArtRow($('ap-search-row').hidden ? 'search' : '');
  $('ap-find').onclick = searchArt;
  $('shop-buy').onclick = () => shopOpen && buyGame(shopOpen.tile, shopOpen.store);
  $('ap-google').onclick = openGoogle;
  $('ap-query').onkeydown = (event) => { if (event.key === 'Enter') { event.preventDefault(); event.stopPropagation(); searchArt(); } };
  $('ap-note').onclick = () => closeGoogle();
  $('ap-link').onclick = () => showArtRow($('ap-link-row').hidden ? 'link' : '');
  $('ap-url-ok').onclick = useArtLink;
  $('ap-url').onkeydown = (event) => { if (event.key === 'Enter') { event.preventDefault(); event.stopPropagation(); useArtLink(); } };
  document.querySelectorAll('.ap-move').forEach((button) => { button.onclick = () => { if (artFraming) moveFraming(Number(button.dataset.step)); }; });

  // Settings modal
  $('st-close-top').onclick = closeModal;

  // Launch modal
  $('lcancel').onclick = closeModal;

  // Recalculate marquees on window resize
  let resizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      refitArt();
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
  const preloadDelay = new Promise((resolve) => setTimeout(resolve, 5000));
  bind();
  markActivity();
  refreshGamebarInstallStatus();

  try {
    const s = await (await fetch('/api/settings')).json();
    Object.assign(settings, s);
  } catch (e) { /* defaults */ }
  settings.platforms = Object.assign({ steam: true, epic: true, nexus: true }, settings.platforms);
  initSettingsAndLanguage();
  // Play while the loading screen still shows the FEYORA logo, not on home reveal.
  const bootMinimum = preloadDelay.then(() => {
    document.documentElement.classList.remove('boot-preload');
    sfx('playEntrance');
    return new Promise((resolve) => setTimeout(resolve, 7450));
  });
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
  fillGameArt();

  updateClock();
  setInterval(updateClock, 15000);

  updateNet();
  window.addEventListener('online', updateNet);
  window.addEventListener('offline', updateNet);
  navigator.connection?.addEventListener('change', updateNet);
  setInterval(updateNet, 30000);
  setInterval(followLibrary, 5000);
  followDownloads();
  watchHelper();

  syncBackgroundTasks();
  checkForFeyoraUpdate();
  await finishBootSequence(bootMinimum);
  if (IS_LINUX) post('/api/updates/check', {}).catch(() => {});
  if (IS_LINUX && settings.update_check !== false) setTimeout(() => announceLauncherUpdates().catch(() => {}), 20000);
  let onboardingVersion = settings.onboarding_version || null;
  if (!onboardingVersion) {
    try { onboardingVersion = localStorage.getItem(ONBOARDING_VERSION_KEY); } catch (error) { /* storage can be disabled */ }
  }
  // The setup screen is a one-time welcome, not a per-release prompt. Any
  // previously stored version means the user has already dismissed it.
  // On Linux it is the guided setup (setup.js); elsewhere it offers the Xbox Game Bar widget.
  if (!onboardingVersion) setTimeout(() => (IS_LINUX ? Setup.open(settings.setup_step) : openModal('onboarding')), 350);
}

async function checkForFeyoraUpdate() {
  let updateWasAccepted = false;
  try {
    const result = await (await fetch('/api/system/update-check')).json();
    if (!result.available) return;
    const notes = result.notes ? `\n\n${t('up.news')}\n${result.notes}` : '';
    if (!window.confirm(t('up.ask', { v: result.version }) + notes)) return;
    updateWasAccepted = true;
    const response = await downloadPost('/api/system/update-start', {}, t('up.name'));
    const started = await response.json();
    if (!response.ok || !started.ok) throw new Error(started.detail || t('up.err'));
    window.alert(t('up.ready', { v: started.version }));
    fetch('/api/quit', { method: 'POST' }).catch(() => {});
  } catch (error) {
    console.error('Controllo aggiornamenti FEYORA:', error);
    // Errori di rete del controllo silenzioso non interrompono l'avvio.
    if (updateWasAccepted) window.alert(error.message || t('up.err'));
  }
}

window.addEventListener('DOMContentLoaded', init);
