// Movimento dell'interfaccia. Questo file decora le funzioni globali di app.js senza
// cambiarne la logica: se un'animazione fallisce, o se si toglie lo script, la
// navigazione resta identica. Usa solo API native (Web Animations, easing linear()).
//
// Regole: si animano translate, scale e opacity (transform appartiene ai temi), nessuna
// animazione blocca l'input e una nuova azione interrompe sempre quella precedente.
(() => {
  const root = document.documentElement;
  const systemReduced = matchMedia('(prefers-reduced-motion: reduce)');
  const enabled = () => !systemReduced.matches && !root.classList.contains('reduce-motion');
  const booting = () => root.classList.contains('home-entry-pending') ||
    root.classList.contains('home-entry-reveal') || !document.getElementById('boot-screen')?.hidden;

  // Molla smorzata campionata in un easing CSS: resta sul compositor, senza ciclo JS.
  function spring(stiffness, damping) {
    const w = Math.sqrt(stiffness), z = damping / (2 * w), wd = w * Math.sqrt(1 - z * z);
    const at = (s) => 1 - Math.exp(-z * w * s) * (Math.cos(wd * s) + z * w / wd * Math.sin(wd * s));
    const seconds = Math.log(500) / (z * w);
    const points = Array.from({ length: 41 }, (_, i) => at(seconds * i / 40).toFixed(4));
    points[40] = '1';
    return { easing: `linear(${points.join(',')})`, duration: Math.round(seconds * 1000) };
  }
  const SNAP = spring(520, 38);      // linguette: rapida, quasi senza rimbalzo
  const SOFT = spring(260, 25);      // pannelli e pagine
  const BOUNCE = spring(420, 19);    // conferme: rimbalzo visibile
  const OUT = { easing: 'cubic-bezier(.4,0,1,1)', duration: 170 };

  const running = new WeakMap();     // elemento -> { nome: animazione }
  function play(el, name, frames, options) {
    if (!el || !el.isConnected) return null;
    const own = running.get(el) || {};
    own[name]?.cancel();
    own[name] = el.animate(frames, { fill: 'backwards', ...options });
    running.set(el, own);
    return own[name];
  }
  const enter = (el, x, y, delay = 0, scale = 1, timing = SOFT) => play(el, 'enter', [
    { opacity: 0, translate: `${x}px ${y}px`, scale },
    { opacity: 1, offset: .35 },
    { opacity: 1, translate: '0px 0px', scale: 1 }
  ], { ...timing, delay });

  function layer(className) {
    const el = document.createElement('div');
    el.className = `motion-layer ${className}`;
    el.setAttribute('aria-hidden', 'true');
    document.body.appendChild(el);
    return el;
  }

  // ---------------------------------------------------------------- pressione
  const visible = (r) => r && r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0 &&
    r.top < innerHeight && r.left < innerWidth;
  function ripple(el) {
    const r = el.getBoundingClientRect();
    if (!visible(r)) return;
    const ring = layer('motion-ripple');
    Object.assign(ring.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`,
      height: `${r.height}px`, borderRadius: getComputedStyle(el).borderRadius });
    const grow = 1 + 26 / Math.max(60, Math.min(r.width, 420));
    ring.animate([{ opacity: .9, scale: 1 }, { opacity: 0, scale: grow }],
      { duration: 420, easing: 'cubic-bezier(.2,.7,.2,1)' }).finished
      .catch(() => {}).finally(() => ring.remove());
  }
  // Le tessere dei giochi non rimbalzano: accanto alle vicine si vedrebbe la fila tremare.
  const steady = (el) => el.classList.contains('game-card');
  function press(el) {
    ripple(el);
    if (steady(el)) return;
    play(el, 'press', [{ scale: 1 }, { scale: .94, offset: .12 }, { scale: 1 }], BOUNCE);
  }
  const VECTOR = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] };
  function bump(el, dir) {           // fine corsa: l'elemento cede e torna indietro
    if (steady(el)) return;
    const [x, y] = VECTOR[dir] || [0, 0];
    play(el, 'bump', [{ translate: '0px 0px' }, { translate: `${x * 12}px ${y * 7}px`, offset: .16 },
      { translate: '0px 0px' }], BOUNCE);
  }

  // Una linguetta sola che scorre fra le voci (categorie e sezioni delle impostazioni).
  function glide(active, before, key) {
    if (!active) return;
    let pill = active.querySelector(':scope > .motion-pill');
    if (!pill) {
      pill = document.createElement('span');
      pill.className = 'motion-pill';
      pill.setAttribute('aria-hidden', 'true');
      active.prepend(pill);
    }
    const now = active.getBoundingClientRect();
    if (!before || !visible(before) || !visible(now)) return;
    const edge = (a, b) => `${Math.round(a - b)}px`;
    play(pill, key, [
      { inset: `${edge(before.top, now.top)} ${edge(now.right, before.right)} ${edge(now.bottom, before.bottom)} ${edge(before.left, now.left)}` },
      { inset: '0px 0px 0px 0px' }], SNAP);
    play(active.querySelector('.material-symbols-outlined'), 'pop',
      [{ scale: .6, rotate: '-14deg' }, { scale: 1, rotate: '0deg' }], BOUNCE);
  }

  // ---------------------------------------------------------------- home
  let heroKey = '', heroIndex = 0, heroAt = 0;
  function hero(game, addMode, libraryMode) {
    const key = game ? String(game.id) : `${!!addMode}${!!libraryMode}`;
    const index = currentCat === 'emu' ? emuSelectedIndex : selectedIndex;
    const dir = Math.sign(index - heroIndex) || 1;
    const changed = key !== heroKey;
    heroKey = key; heroIndex = index;
    if (!changed || !enabled() || booting()) return;
    const now = performance.now(), fast = now - heroAt < 220;   // tasto tenuto premuto
    heroAt = now;
    const rows = ['hero-badges', 'hero-title-box', 'hero-subtitle-box', 'hero-specs'].map($);
    rows.forEach((el, i) => play(el, 'hero', [
      { opacity: fast ? .55 : 0, translate: `${dir * (fast ? 18 : 30 + i * 14)}px 0px` },
      { opacity: 1, translate: '0px 0px' }], { ...SOFT, delay: fast ? 0 : i * 28 }));
    if (fast) return;
    const percent = $('card-trophies-pct');
    if (percent) countUp(percent, parseInt(percent.textContent, 10) || 0, '%');
  }

  const counters = new WeakMap();
  function countUp(el, target, suffix) {
    cancelAnimationFrame(counters.get(el));
    if (!target) return;
    const started = performance.now();
    const step = (now) => {
      const p = Math.min(1, Math.max(0, (now - started) / 550));
      el.textContent = `${Math.round(target * (1 - Math.pow(1 - p, 3)))}${suffix}`;
      if (p < 1) counters.set(el, requestAnimationFrame(step));
    };
    step(started);
  }

  function hearts(el) {
    const r = el.getBoundingClientRect();
    if (!visible(r)) return;
    for (let i = 0; i < 12; i++) {
      const heart = layer('motion-heart material-symbols-outlined fill');
      heart.textContent = 'favorite';
      heart.style.left = `${r.left + r.width / 2}px`;
      heart.style.top = `${r.top + r.height / 2}px`;
      const angle = -Math.PI / 2 + (i / 11 - .5) * 2.6, reach = 60 + Math.random() * 70;
      heart.animate([
        { opacity: 1, translate: '-50% -50%', scale: .3 },
        { opacity: 1, translate: `calc(-50% + ${Math.cos(angle) * reach}px) calc(-50% + ${Math.sin(angle) * reach}px)`, scale: .7 + Math.random() * .6, offset: .5 },
        { opacity: 0, translate: `calc(-50% + ${Math.cos(angle) * reach * 1.15}px) calc(-50% + ${Math.sin(angle) * reach + 46}px)`, scale: .4 }
      ], { duration: 780 + Math.random() * 220, easing: 'cubic-bezier(.2,.7,.4,1)' }).finished
        .catch(() => {}).finally(() => heart.remove());
    }
  }

  // ---------------------------------------------------------------- finestre
  const OWN_CLOSING = new Set(['owned', 'steam-setup', 'onboarding']);
  const card = (overlay) => overlay.querySelector(':scope > .modal-card, :scope > .launch-card') ||
    overlay.firstElementChild;
  function stay(overlay) {           // annulla un'uscita ancora in corso
    overlay.classList.remove('motion-leaving');
    const own = running.get(overlay);
    own?.leave?.cancel();
    running.get(card(overlay))?.leave?.cancel();
  }
  function modalIn(name, origin) {
    const overlay = $(MODALS[name]);
    if (OWN_CLOSING.has(name)) return;
    play(overlay, 'enter', [{ opacity: 0 }, { opacity: 1 }], { duration: 190, easing: 'ease-out' });
    const panel = card(overlay);
    if (name === 'launch') { launchIn(origin); return; }
    play(panel, 'enter', [{ translate: '0px 44px', scale: .95 }, { translate: '0px 0px', scale: 1 }], SOFT);
  }
  function modalOut(name) {
    const overlay = $(MODALS[name]);
    // L'uscita e' solo visiva: la finestra e' gia' chiusa e non riceve piu' input.
    overlay.classList.add('motion-leaving');
    const done = play(overlay, 'leave', [{ opacity: 1 }, { opacity: 0 }], { ...OUT, fill: 'forwards' });
    play(card(overlay), 'leave', [{ translate: '0px 0px', scale: 1 },
      { translate: '0px 22px', scale: name === 'launch' ? 1.05 : .97 }], { ...OUT, fill: 'forwards' });
    done?.finished.then(() => stay(overlay)).catch(() => {});
  }
  // L'immagine del gioco si allarga dalla tessera scelta fino a riempire lo schermo.
  function launchIn(origin) {
    const r = visible(origin) ? origin : { top: innerHeight * .4, left: innerWidth * .4,
      right: innerWidth * .6, bottom: innerHeight * .6 };
    play($('launch-bg'), 'enter', [
      { clipPath: `inset(${Math.max(0, r.top)}px ${Math.max(0, innerWidth - r.right)}px ${Math.max(0, innerHeight - r.bottom)}px ${Math.max(0, r.left)}px round 28px)`, scale: 1.12 },
      { clipPath: 'inset(0px 0px 0px 0px round 0px)', scale: 1 }],
    { duration: 620, easing: 'cubic-bezier(.3,.9,.2,1)' });
    enter(card($('launch')), 0, 60, 180, .92);
  }

  function settingsSnapshot() {
    const active = document.querySelector('#set-cats .set-cat.active');
    const knobs = new Map(), values = new Map();
    document.querySelectorAll('#set-rows [data-row]').forEach((row) => {
      const track = row.querySelector('.tg'), knob = track?.firstElementChild;
      if (knob) knobs.set(row.dataset.row, knob.getBoundingClientRect().left - track.getBoundingClientRect().left);
      const value = row.querySelector('.sel-val');
      if (value) values.set(row.dataset.row, value.textContent);
    });
    return { cat: active?.dataset.cat, rect: active?.getBoundingClientRect(), knobs, values };
  }
  // renderSettings ricostruisce le righe: si confronta il prima col dopo.
  function settingsChanged(before) {
    const active = document.querySelector('#set-cats .set-cat.active');
    if (!active) return;
    glide(active, before.cat && before.cat !== active.dataset.cat ? before.rect : null, 'glide');
    if (modalOpen !== 'settings' || before.cat !== active.dataset.cat) return;
    document.querySelectorAll('#set-rows [data-row]').forEach((row) => {
      const track = row.querySelector('.tg'), knob = track?.firstElementChild;
      if (knob && before.knobs.has(row.dataset.row)) {
        const delta = before.knobs.get(row.dataset.row) -
          (knob.getBoundingClientRect().left - track.getBoundingClientRect().left);
        if (Math.abs(delta) > 1) {
          play(knob, 'move', [{ translate: `${delta}px 0px`, scale: '1 1' },
            { scale: '1.35 .85', offset: .18 }, { translate: '0px 0px', scale: '1 1' }], BOUNCE);
        }
      }
      const value = row.querySelector('.sel-val');
      if (value && before.values.has(row.dataset.row) && before.values.get(row.dataset.row) !== value.textContent) {
        enter(value, selectDelta * 26, 0, 0, 1, SNAP);
        play(row.querySelector(`.sel-step[data-step="${selectDelta}"]`), 'pop',
          [{ scale: .7 }, { scale: 1 }], BOUNCE);
      }
    });
  }
  let selectDelta = 1;

  // ---------------------------------------------------------------- collegamento ad app.js
  const guard = (work) => { try { return work(); } catch (error) { console.warn('Animazione saltata:', error); return null; } };
  // before() gira prima dell'originale e passa il suo risultato ad after().
  function decorate(name, before, after) {
    const original = window[name];
    if (typeof original !== 'function') return;
    window[name] = function decorated(...args) {
      const state = enabled() || name === 'renderCategories' ? guard(() => before?.(...args)) : null;
      const result = original.apply(this, args);
      if (enabled() || name === 'renderCategories') guard(() => after?.(state, ...args));
      return result;
    };
  }

  decorate('activate', () => { if (focusEl?.isConnected) press(focusEl); });
  ['navigateHome', 'navigateModal'].forEach((name) => decorate(name,
    () => ({ el: focusEl, selected: selectedIndex, emu: emuSelectedIndex, modal: modalOpen, text: focusEl?.textContent }),
    (old, dir) => {
      if (old && old.el === focusEl && focusEl?.isConnected && old.selected === selectedIndex &&
          old.emu === emuSelectedIndex && old.modal === modalOpen && old.text === focusEl.textContent) bump(focusEl, dir);
    }));

  decorate('renderCategories',
    () => document.querySelector('#cats-nav .tab[aria-current]')?.getBoundingClientRect(),
    (rect) => {
      const active = document.querySelector('#cats-nav .tab[aria-current]');
      if (enabled()) glide(active, rect, 'glide');
    });
  decorate('updateHero', null, (_old, ...args) => hero(...args));
  decorate('toggleFavorite', null, () => {
    if (!curGame()?.is_fav) return;
    const button = modalOpen === 'details' ? focusEl : $('btn-fav');
    play($('fav-icon'), 'pop', [{ scale: .3 }, { scale: 1 }], BOUNCE);
    if (button) hearts(button);
  });

  decorate('openModal', () => ({ origin: document.querySelector('.game-card.sel')?.getBoundingClientRect() }),
    (old, name) => modalIn(name, old?.origin));
  const openModal_ = window.openModal;
  window.openModal = (name) => { const el = $(MODALS[name]); if (el) guard(() => stay(el)); return openModal_(name); };
  decorate('closeModal', () => modalOpen, (old) => {
    if (old && modalOpen !== old && !OWN_CLOSING.has(old)) modalOut(old);
  });
  decorate('cycleSelect', (_def, delta) => { selectDelta = delta < 0 ? -1 : 1; });
  decorate('renderSettings', settingsSnapshot, settingsChanged);

  decorate('showToast', () => $('toast')?.classList.contains('on'), (wasOpen) => {
    const toast = $('toast');
    play(toast, 'enter', wasOpen ? [{ scale: .94 }, { scale: 1 }] :
      [{ translate: '0px 40px', scale: .85 }, { translate: '0px 0px', scale: 1 }], BOUNCE);
    play(toast.firstElementChild, 'pop', [{ scale: 0, rotate: '-90deg' }, { scale: 1, rotate: '0deg' }],
      { ...BOUNCE, delay: 90 });
  });
  // Negozio: il testo arriva dal lato verso cui ci si sposta. Schede e prezzi sono gia' al loro posto.
  let storeLeft = 0, storeAt = 0;
  decorate('setStoreSpotlight', () => storeSpot && storeKey(storeSpot), (old) => {
    if (!storeSpot || old === storeKey(storeSpot)) return;
    const now = performance.now(), fast = now - storeAt < 220;
    const left = storeState.tiles.indexOf(storeSpot), dir = Math.sign(left - storeLeft) || 1;
    storeAt = now; storeLeft = left;
    ['sh-title', 'sh-price', 'sh-note'].forEach((id, i) => play($(id), 'hero', [
      { opacity: fast ? .55 : 0, translate: `${dir * (fast ? 14 : 28 + i * 12)}px 0px` },
      { opacity: 1, translate: '0px 0px' }], { ...SOFT, delay: fast ? 0 : i * 30 }));
  });
  // Gestione emulatori: come nel negozio.
  decorate('showEmuSystem', () => $('emu-hero').dataset.console, (old) => {
    const now = $('emu-hero').dataset.console;
    if (old === now) return;
    const order = Object.keys(EMU_SYSTEMS), dir = Math.sign(order.indexOf(now) - order.indexOf(old)) || 1;
    ['eh-title', 'eh-name', 'eh-note'].forEach((id, i) => play($(id), 'hero', [
      { opacity: 0, translate: `${dir * (28 + i * 12)}px 0px` }, { opacity: 1, translate: '0px 0px' }], { ...SOFT, delay: i * 30 }));
  });
  decorate('toggleStoreFavorite', null, (_old, tile) => {
    if (isStoreFavorite(tile) && focusEl?.isConnected) hearts(focusEl);
  });
  // Il menu del gioco entra dal bordo destro, con le voci gia' al loro posto.
  decorate('openGameMenu', null, () => {
    if (modalOpen !== 'menu') return;
    play(document.querySelector('.game-menu'), 'enter', [{ translate: '100% 0px' }, { translate: '0px 0px' }], { duration: 300, easing: 'cubic-bezier(.2,.85,.2,1)' });
  });
  decorate('updateClock', () => $('clock')?.textContent, (old) => {
    if (old && old !== $('clock').textContent && !old.startsWith('-')) enter($('clock'), 0, 16, 0, 1, BOUNCE);
  });

  // Gli effetti continui si fermano quando in primo piano c'e' un gioco.
  const foreground = () => root.classList.toggle('motion-paused', !document.hasFocus() || document.hidden);
  ['focus', 'blur'].forEach((event) => window.addEventListener(event, foreground));
  document.addEventListener('visibilitychange', foreground);
  foreground();

  root.classList.add('motion');
})();
