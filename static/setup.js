/* Configurazione iniziale (Linux): un passo alla volta, tutta col controller.
   A sinistra che cosa si sceglie, a destra le scelte; la guida usa una Home in miniatura.
   Il passo raggiunto si salva: se FEYORA si chiude a meta', si riparte da li'. */
const Setup = (() => {
  const STEPS = ['hello', 'language', 'comfort', 'keyboard', 'clock', 'stores', 'guide', 'accounts', 'done'];
  let step = '', view = '', rows = [], past = [], busy = false, loading = false, leaving = false, way = 1, timer = null, token = 0;
  let keyboards = null, clock = null, stores = [], wanted = new Set(), installing = null, lesson = 0, mini = null, learned = false;

  const fail = (message) => { showToast(message, 'error', 6000); sfx('playEdge'); };
  const load = async (url) => { const r = await fetch(url, { cache: 'no-store' }); if (!r.ok) throw new Error(); return r.json(); };
  const send = async (url, body) => {
    const r = await post(url, body), data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || 'failed');
    return data;
  };

  // ---------------------------------------------------------------- pagina
  /* Una riga: id, label, value, desc, icon, main (il pulsante che prosegue), on (interruttore),
     chosen (la scelta di adesso), run, change(-1|1). */
  function rowHtml(row, i) {
    const end = row.on !== undefined ? `<span class="su-switch${row.on ? ' on' : ''}"><i></i></span>`
      : row.change ? `<span class="su-value"><span class="material-symbols-outlined">chevron_left</span><b>${esc(row.value)}</b><span class="material-symbols-outlined">chevron_right</span></span>`
      : row.value ? `<span class="su-value"><b>${esc(row.value)}</b></span>` : '';
    const tick = row.chosen ? '<span class="material-symbols-outlined su-tick">check</span>' : '';
    return `<button type="button" class="su-row${row.main ? ' main' : ''}" data-i="${i}"${row.on !== undefined ? ` role="switch" aria-checked="${row.on}"` : ''}>
      ${row.icon ? `<span class="material-symbols-outlined su-icon">${row.icon}</span>` : ''}
      <span class="su-text"><b>${esc(row.label)}</b>${row.desc ? `<small>${esc(row.desc)}</small>` : ''}</span>${end}${tick}</button>`;
  }

  function show(title, text, list, { focus, keep = false } = {}) {
    const was = keep ? rows[index()]?.id : focus;
    rows = list;
    $('su-title').textContent = title;
    PadIcons.write($('su-text'), text || '');
    $('su-rows').innerHTML = list.map(rowHtml).join('');
    $('su-stage').hidden = step !== 'guide';
    $('su-rows').hidden = !list.length;
    $('su-clock').hidden = step !== 'clock' || !!view;
    $('su-back').hidden = !view && !past.length;
    $('su-back').setAttribute('aria-label', t('set.nav.back'));
    const at = STEPS.indexOf(step);
    $('su-steps').innerHTML = STEPS.map((_, i) => `<i class="${i < at ? 'past' : i === at ? 'now' : ''}"></i>`).join('');
    if (modalOpen !== 'setup') return;
    const chosen = list.findIndex((row) => row.id === was);
    const target = buttons()[Math.max(0, chosen >= 0 ? chosen : list.findIndex((row) => row.chosen))];
    if (target) {
      setFocus(target, false);
      target.scrollIntoView({ block: keep ? 'nearest' : 'center' });
    } else {
      document.querySelectorAll('.focused').forEach((el) => el.classList.remove('focused'));
      focusEl = null;
    }
    renderHints();
  }

  const buttons = () => [...$('su-rows').children];
  const index = () => buttons().indexOf(focusEl);
  const next = (label = t('su.next'), run = forward) => ({ id: 'next', label, icon: 'arrow_forward', main: true, run });

  // direction: 1 avanti, 0 avanti senza ricordare il passo che si lascia, -1 indietro.
  async function go(name, direction = 1) {
    clearInterval(timer);
    const mine = ++token;
    if (step && direction === 1) past.push(step);
    way = direction; step = name; view = ''; busy = false; loading = true;
    setSetting('setup_step', name);
    $('setup-page').dataset.step = name;
    await SCREENS[name]();
    if (mine !== token) return;
    loading = false;
    const body = $('su-body');
    if (!document.documentElement.classList.contains('reduce-motion')) {
      body.animate([{ opacity: 0, translate: `${direction < 0 ? -28 : 28}px 0` }, { opacity: 1, translate: '0 0' }], { duration: 260, easing: 'cubic-bezier(.2,.8,.2,1)' });
    }
  }
  function forward() { sfx('playSelect'); return go(STEPS[STEPS.indexOf(step) + 1]); }
  // Un passo che qui non serve si salta, nella direzione in cui si va.
  const unneeded = () => (way < 0 && past.length ? go(past.pop(), -1) : go(STEPS[STEPS.indexOf(step) + 1], 0));

  // ---------------------------------------------------------------- passi
  const PCT = (values) => values.map((v) => [v, `${v}%`]);
  function cycle(path, label, options, standard) {
    const now = getPath(settings, path) ?? standard;
    const at = Math.max(0, options.findIndex(([v]) => v === now));
    return { id: path, label, value: options[at][1], change: (way) => {
      const to = options[at + way];
      if (!to) return sfx('playEdge');
      setSetting(path, to[0]);
      if (path === 'glyphs') PadIcons.apply(to[0]);
      comfort(true); sfx('playMove');
    } };
  }
  function comfort(keep = false) {
    show(t('su.comfort'), t('su.comfort_d'), [
      cycle('ui_scale', t('set.scale'), PCT([90, 100, 110, 125, 140]), 100),
      cycle('sfx_volume', t('set.volume'), PCT([0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]), 70),
      cycle('glyphs', t('set.glyphs'), [['xbox', t('glyph.xbox')], ['ps', t('glyph.ps')]], 'xbox'),
      next()], { keep });
  }

  // ---- data e ora
  const two = (n) => String(n).padStart(2, '0');
  const city = (zone) => zone.split('/').slice(1).join(' · ').replaceAll('_', ' ');
  function offset(zone) {
    try {
      return new Intl.DateTimeFormat('en', { timeZone: zone, timeZoneName: 'shortOffset' }).formatToParts().find((p) => p.type === 'timeZoneName').value.replace('GMT', 'UTC');
    } catch (e) { return ''; }
  }
  const AREAS = ['Africa', 'America', 'Antarctica', 'Asia', 'Atlantic', 'Australia', 'Europe', 'Indian', 'Pacific'];
  const areaName = (area) => t(`su.area.${area.toLowerCase()}`);
  const areaOf = (zone) => zone.split('/')[0];

  function openClock(data) {
    const now = new Date();
    clock = { ...data, was: { zone: data.zone, auto: data.auto }, moment: null,
      zones: data.zones.filter((zone) => AREAS.includes(areaOf(zone))),
      now: [now.getFullYear(), now.getMonth() + 1, now.getDate(), now.getHours(), now.getMinutes()] };
  }
  const clockChanged = () => clock.zone !== clock.was.zone || clock.auto !== clock.was.auto || !!clock.moment;
  function tick() {
    if (step !== 'clock' || !clock) return;
    const tag = I18N.localeTag(), manual = clock.moment;
    const when = manual ? new Date(Date.UTC(manual[0], manual[1] - 1, manual[2], manual[3], manual[4])) : new Date();
    const zone = { timeZone: manual ? 'UTC' : clock.zone || undefined };
    try {
      $('su-hour').textContent = new Intl.DateTimeFormat(tag, { hour: '2-digit', minute: '2-digit', ...zone }).format(when);
      $('su-day').textContent = new Intl.DateTimeFormat(tag, { dateStyle: 'full', ...zone }).format(when);
    } catch (e) { $('su-hour').textContent = $('su-day').textContent = ''; }
  }
  function clockRows(keep = false, focus = 'next') {
    const part = (id, at, low, high) => {
      const value = (clock.moment || clock.now)[at];
      return { id, label: t(`su.${id}`), value: at ? two(value) : String(value), change: (way) => {
        const moment = [...(clock.moment || clock.now)];
        moment[at] = value + way > high() ? low : value + way < low ? high() : value + way;
        moment[2] = Math.min(moment[2], days(moment));
        clock.moment = moment;
        clockRows(true); sfx('playMove');
      } };
    };
    const days = ([year, month]) => new Date(year, month, 0).getDate();
    show(t('su.clock'), t('su.clock_d'), [
      { id: 'zone', label: t('su.zone'), value: clock.zone ? `${city(clock.zone)} · ${offset(clock.zone)}` : '…', icon: 'public', run: () => { sfx('playSelect'); areas(); } },
      ...(clock.auto === null ? [] : [{ id: 'auto', label: t('su.auto'), desc: t('su.auto_d'), icon: 'schedule', on: clock.auto, run: () => {
        clock.auto = !clock.auto; clock.moment = null; clockRows(true); sfx('playSelect');
      } }]),
      ...(clock.auto ? [] : [part('day', 2, 1, () => days(clock.moment || clock.now)), part('month', 1, 1, () => 12),
        part('year', 0, 2024, () => 2099), part('hour', 3, 0, () => 23), part('minute', 4, 0, () => 59)]),
      next(t(clockChanged() ? 'su.apply' : 'su.next'), applyClock)], { keep, focus });
    tick();
  }
  function areas() {
    view = 'areas';
    show(t('su.zone'), t('su.zone_d'), [...new Set(clock.zones.map(areaOf))].map((area) => ({
      id: area, label: areaName(area), chosen: area === areaOf(clock.zone), run: () => { sfx('playSelect'); cities(area); } })));
  }
  function cities(area) {
    view = 'cities';
    show(areaName(area), t('su.zone_d'), clock.zones.filter((zone) => areaOf(zone) === area).map((zone) => ({
      id: zone, label: city(zone), value: offset(zone), chosen: zone === clock.zone,
      run: () => { clock.zone = zone; view = ''; clockRows(); sfx('playSelect'); } })));
  }
  async function applyClock() {
    if (!clockChanged()) return forward();
    wait(t('su.password'));
    const mine = token, [y, mo, d, h, mi] = clock.moment || [];
    try {
      await send('/api/setup/clock', { zone: clock.zone, auto: clock.auto, moment: clock.moment && `${y}-${two(mo)}-${two(d)} ${two(h)}:${two(mi)}` });
      if (mine === token) { busy = false; forward(); }
    } catch (e) {
      if (mine !== token) return;
      busy = false;
      clockRows();
      fail(t(e.message === 'cancelled' ? 'su.cancelled' : 'su.clock_err'));
    }
  }
  // La finestra della password e' del sistema: qui intanto non si preme nulla.
  function wait(text) {
    busy = true;
    const button = buttons().at(-1);
    button.classList.add('waiting');
    button.querySelector('.su-text b').textContent = text;
    button.querySelector('.su-icon').textContent = 'progress_activity';
    renderHints();
  }

  // ---- negozi
  const loadStores = async () => { stores = (await load('/api/setup/stores')).stores; };
  function storeRows(keep = false) {
    const missing = stores.filter((store) => !store.installed && !installing?.has(store.id));
    const chosen = missing.some((store) => wanted.has(store.id));
    show(t('su.stores'), t(navigator.onLine ? 'su.stores_d' : 'su.offline'), [
      ...stores.map((store) => {
        const label = store.name, desc = t(`su.store.${store.id}`);
        if (store.installed || installing?.has(store.id)) return { id: store.id, label, desc, value: t(store.installed ? 'su.installed' : 'su.installing'), run: () => sfx('playEdge') };
        return { id: store.id, label, desc: store.way === 'page' ? t('su.by_page') : desc, on: wanted.has(store.id), run: () => {
          wanted[wanted.has(store.id) ? 'delete' : 'add'](store.id); storeRows(true); sfx('playSelect');
        } };
      }),
      next(t(chosen ? 'su.install' : 'su.next'), () => (chosen ? install(missing.filter((store) => wanted.has(store.id))) : forward()))], { keep, focus: 'next' });
  }
  async function install(list) {
    const packages = list.filter((store) => store.way === 'package'), others = list.filter((store) => store.way !== 'package');
    const mine = token;
    const rest = async () => {           // Nexus e le pagine ufficiali, uno alla volta
      for (const store of others) {
        await installLauncher(store.id, store.name);
        installing?.delete(store.id);
      }
      installing = null;
    };
    installing = new Set(list.map((store) => store.id));
    if (!packages.length) { rest(); return forward(); }
    wait(t('su.password'));
    const names = packages.map((store) => store.name).join(', ');
    let over = false;
    const work = downloadPost('/api/setup/install', { stores: packages.map((store) => store.id) }, names).then(async (response) => {
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail);
      showToast(t('su.stores_ok', { name: names }), 'check_circle', 6000);
      rescanLibrary();
    }).finally(() => { over = true; packages.forEach((store) => installing?.delete(store.id)); });
    const failed = (e) => fail(t(I18N.has(`lc.err.${e.message}`) ? `lc.err.${e.message}` : 'lc.err.failed'));
    // Accettata la password si va avanti: il download continua da solo.
    const started = (async () => {
      while (!over) {
        if ((await load('/api/setup/install').catch(() => ({}))).started) return;
        await new Promise((done) => setTimeout(done, 800));
      }
    })();
    try {
      await Promise.race([work, started]);
    } catch (e) {
      installing = null;
      if (mine === token) { busy = false; storeRows(); }
      return failed(e);
    }
    work.catch(failed).then(rest);
    if (mine === token) { busy = false; forward(); }
  }

  // ---- accessi
  function accountRows(keep = false) {
    const list = stores.filter((store) => store.installed || installing?.has(store.id));
    show(t('su.accounts'), t(list.length ? 'su.accounts_d' : 'su.accounts_none'), [
      ...list.map((store) => ({ id: store.id, label: store.name,
        value: t(!store.installed ? 'su.installing' : store.signed ? 'su.signed' : 'su.signin'),
        icon: !store.installed ? 'downloading' : store.signed ? 'check_circle' : 'login',
        run: () => (store.installed ? signIn(store) : sfx('playEdge')) })),
      next()], { keep, focus: list.find((store) => store.installed && !store.signed)?.id || 'next' });
  }
  async function signIn(store) {
    sfx('playSelect');
    try {
      await send('/api/setup/signin', { store: store.id });
      showToast(t('su.opening', { name: store.name }), 'open_in_new', 6000);
    } catch (e) { fail(t('lc.err.failed')); }
  }

  // ---------------------------------------------------------------- guida
  const GAMES = ['psp', 'gamecube', 'ps2', 'switch', 'retroarch'], TABS = ['tab.games', 'tab.fav', 'tab.store'];
  const LESSONS = [
    { id: 'move', start: () => { mini = { at: 0, tab: 0, open: '', fav: false }; }, does: (a) => {
      if (!['left', 'right', 'up', 'down'].includes(a)) return false;
      const to = mini.at + ({ left: -1, right: 1 }[a] || 0);
      if (to === mini.at || !GAMES[to]) return 'edge';
      mini.at = to;
      return to === 3 ? 'done' : 'move';
    } },
    { id: 'open', start: () => { mini.open = ''; }, does: (a) => a === 'a' && (mini.open = 'game', 'done') },
    { id: 'back', start: () => { mini.open = 'game'; }, does: (a) => a === 'b' && (mini.open = '', 'done') },
    { id: 'tabs', start: () => { mini.tab = 0; }, does: (a) => a === 'rb' && (mini.tab = 1, 'done') },
    { id: 'fav', start: () => { mini.tab = 0; mini.fav = false; }, does: (a) => a === 'y' && (mini.fav = true, 'done') },
    { id: 'menu', start: () => { mini.open = ''; }, does: (a) => a === 'start' && (mini.open = 'menu', 'done') },
    { id: 'settings', start: () => { mini.open = ''; }, does: (a) => a === 'select' && (mini.open = 'settings', 'done') },
    { id: 'panel', start: () => { mini.open = 'panel'; } },
  ];
  function drawMini() {
    const cover = (name, i) => `<div class="su-game${i === mini.at ? ' sel' : ''}${lesson === 0 && i === 3 ? ' goal' : ''}" style="background-image:url('${emuCover(name, '-bg')}')"><img alt="" src="${emuCover(name)}">${i === mini.at && mini.fav ? '<span class="material-symbols-outlined">favorite</span>' : ''}${lesson === 0 && i === 3 ? '<span class="material-symbols-outlined">star</span>' : ''}</div>`;
    const line = (icon, key) => `<p><span class="material-symbols-outlined">${icon}</span>${esc(t(key))}</p>`;
    const over = { game: () => `<div class="su-over game" style="background-image:url('${emuCover(GAMES[mini.at], '-bg')}')"><img alt="" src="${emuCover(GAMES[mini.at])}"><b>${esc(t('su.playing'))}</b></div>`,
      menu: () => `<div class="su-over menu">${line('play_arrow', 'btn.play')}${line('favorite', 'btn.fav')}${line('tune', 'hint.options')}</div>`,
      settings: () => `<div class="su-over menu">${line('tune', 'set.cat.general')}${line('settings', 'set.cat.system')}</div>`,
      panel: () => `<div class="su-over game" style="background-image:url('${emuCover(GAMES[mini.at], '-bg')}')"></div><div class="su-over panel">${line('volume_up', 'su.p.volume')}${line('speed', 'su.p.fps')}${line('bluetooth', 'su.p.bluetooth')}${line('home', 'su.p.home')}</div>` }[mini.open];
    $('su-stage').innerHTML = `<nav>${TABS.map((key, i) => `<span class="${i === mini.tab ? 'on' : ''}">${esc(t(key))}</span>`).join('')}</nav>
      <div class="su-games">${GAMES.map((name, i) => (mini.tab && !(mini.fav && i === mini.at) ? '' : cover(name, i))).join('')}</div>${over ? over() : ''}`;
  }
  function teach(at) {
    lesson = at; learned = false;
    LESSONS[at].start?.();
    const { id, does } = LESSONS[at];
    show(t(`su.g.${id}`), t(`su.g.${id}_d`), does ? [] : [
      // In modalità gioco il pannello c'e' sempre.
      ...(sysInfo?.gamemode === 'active' ? [] : [{ id: 'hud', label: t('set.hud'), on: !!settings.hud_enabled, run: async () => { sfx('playSelect'); await setSetting('hud_enabled', !settings.hud_enabled); if (step === 'guide') teach(at); } }]),
      next()], { focus: settings.hud_enabled || sysInfo?.gamemode === 'active' ? 'next' : 'hud' });
    $('su-count').textContent = `${at + 1} / ${LESSONS.length}`;
    drawMini();
  }
  function practise(action) {
    if (learned) return;
    const result = LESSONS[lesson].does(action);
    if (!result) {                        // tasti che non c'entrano: [B] torna indietro, [VIEW] salta la guida
      if (action === 'b') return goBack();
      if (action === 'select') return forward();
      return sfx('playEdge');
    }
    drawMini();
    if (result !== 'done') return sfx(result === 'edge' ? 'playEdge' : 'playMove');
    learned = true;
    const mine = token, at = lesson;
    sfx('playSuccess'); rumble('rumbleSoft');
    $('su-title').textContent = t('su.g.ok');
    setTimeout(() => { if (mine === token && step === 'guide' && lesson === at) teach(at + 1); }, 1000);
  }

  // ---------------------------------------------------------------- schermate
  const SCREENS = {
    hello() {
      show(t('su.hello'), t('su.hello_d'), [next(t('su.start'))]);
    },
    language() {
      show(t('set.lang'), t('su.language_d'), I18N.langs.map(([code, name]) => ({ id: code, label: name, chosen: code === I18N.lang,
        run: () => { changeLang(code); forward(); } })));
    },
    comfort: () => comfort(),
    async keyboard() {
      const mine = token;
      try { keyboards = await load('/api/setup/keyboard'); } catch (e) { keyboards = null; }
      if (mine !== token) return;
      if (!keyboards?.used) return unneeded();
      show(t('su.keyboard'), t('su.keyboard_d'), keyboards.layouts.map(([id, name]) => ({ id, label: name, chosen: id === keyboards.layout,
        run: async () => {
          try { if (id !== keyboards.layout) await send('/api/setup/keyboard', { layout: id }); forward(); } catch (e) { fail(t('su.keyboard_err')); }
        } })));
    },
    async clock() {
      const mine = token;
      let data;
      try { data = await load('/api/setup/clock'); } catch (e) { data = null; }
      if (mine !== token) return;
      if (!data?.zones.length) return unneeded();
      openClock(data);
      clockRows();
      timer = setInterval(tick, 1000);
    },
    async stores() {
      const mine = token;
      try { await loadStores(); } catch (e) { stores = []; }
      if (mine === token) storeRows();
    },
    guide() { teach(0); },
    async accounts() {
      const mine = token;
      try { await loadStores(); } catch (e) { /* restano quelli di prima */ }
      if (mine !== token) return;
      accountRows();
      timer = setInterval(async () => {
        const before = JSON.stringify([stores, [...(installing || [])]]);
        try { await loadStores(); } catch (e) { return; }
        if (mine === token && JSON.stringify([stores, [...(installing || [])]]) !== before) accountRows(true);
      }, 4000);
    },
    done() {
      show(t('su.done'), t('su.done_d'), [
        { id: 'home', label: t('su.home'), icon: 'home', main: true, run: () => finish() },
        { id: 'phone', label: t('su.phone'), desc: t('su.phone_d'), icon: 'smartphone', run: () => finish(() => openSteamSetup()) },
        { id: 'emu', label: t('emu.manage'), desc: t('emu.manage_d'), icon: 'sports_esports', run: () => finish(() => { setCategory('emu'); openEmuConfiguration(); }) }]);
    },
  };

  function goBack() {
    if (view === 'cities') { sfx('playBack'); return areas(); }
    if (view) { view = ''; sfx('playBack'); return clockRows(false, 'zone'); }
    if (step === 'guide' && lesson > 0 && !learned) { sfx('playBack'); return teach(lesson - 1); }
    if (!past.length) return sfx('playEdge');
    sfx('playBack');
    return go(past.pop(), -1);
  }

  function finish(then) {
    const version = String(sysInfo?.version || 'unknown');
    token++; clearInterval(timer);
    settings.onboarding_version = version;
    try { localStorage.setItem(ONBOARDING_VERSION_KEY, version); } catch (e) { /* storage can be disabled */ }
    post('/api/settings', { onboarding_version: version, setup_step: '' }).catch(() => {});
    settings.setup_step = '';
    leaving = true; closeModal(); leaving = false;
    step = ''; past = []; installing = installing?.size ? installing : null;
    if (then) then(); else { setCategory('all'); rescanLibrary(); }
  }

  function action(name) {
    if (busy || loading) return;
    if (step === 'guide' && LESSONS[lesson].does) return practise(name);
    const list = buttons(), at = index(), row = rows[at];
    const move = (to) => { if (list[to] && to !== at) { setFocus(list[to]); sfx('playMove'); } else sfx('playEdge'); };
    switch (name) {
      case 'up': return move(at - 1);
      case 'down': return move(at + 1);
      case 'lt': return move(Math.max(0, at - 8));
      case 'rt': return move(Math.min(list.length - 1, at + 8));
      case 'left': case 'right': return row?.change ? row.change(name === 'left' ? -1 : 1) : sfx('playEdge');
      case 'a': return row?.change ? row.change(1) : row?.run();
      case 'b': return goBack();
      case 'select': if (step === 'done') return; sfx('playSelect'); return go(step === 'guide' ? 'accounts' : 'done');
    }
  }

  function hints() {
    if (busy) return [];
    if (step === 'guide' && LESSONS[lesson].does) return LESSONS[lesson].id === 'settings' ? [] : [...(LESSONS[lesson].id === 'back' ? [] : [BACK]), ['VIEW', 'su.skip_guide']];
    const row = rows[index()];
    return [row?.change ? ['LEFT_RIGHT', 'set.nav.change'] : SELECT, ...(rows.length > 12 ? [['LT RT', 'hint.scroll']] : []),
      ...(past.length || view ? [BACK] : []), ...(step === 'done' ? [] : [['VIEW', step === 'guide' ? 'su.skip_guide' : 'su.skip']])];
  }

  // Un controller PlayStation mostra subito i suoi simboli.
  function recognisePad(id) {
    if (/dualsense|dualshock|playstation|sony|054c|^wireless controller/i.test(id || '') && settings.glyphs !== 'ps') {
      setSetting('glyphs', 'ps');
      PadIcons.apply('ps');
      renderHints();
    }
  }

  function open(from = 'hello') {
    const at = Math.max(0, STEPS.indexOf(from));
    past = STEPS.slice(0, at); step = ''; rows = []; token++;
    $('su-rows').innerHTML = '';
    openModal('setup');
    for (const pad of navigator.getGamepads?.() || []) if (pad?.connected) recognisePad(pad.id);
    return go(STEPS[at]);
  }

  $('su-rows').addEventListener('click', (event) => {
    const button = event.target.closest('.su-row');
    if (!button || busy || loading || modalOpen !== 'setup') return;
    setFocus(button, false);
    action('a');
  });
  $('su-back').addEventListener('click', () => { if (!busy && !loading) goBack(); });
  GamepadManager.on('connectionChange', ({ connected, id }) => { if (connected && modalOpen === 'setup') recognisePad(id); });

  return { open, action, hints, focusables: buttons, get leaving() { return leaving; } };
})();
