// Icone dei tasti del controller, disegnate: non dipendono dai caratteri installati.
// Nelle traduzioni si scrivono [A] [B] [X] [Y] [LB] [RB] [MENU] [VIEW]; nella pagina <span data-pad="A"></span>.
(function () {
  const line = (d) => `<path d="${d}" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>`;
  const XBOX = {
    A: ['#7ddc55', line('M7.7 17 12 6.8 16.3 17M9.3 13.7h5.4')],
    B: ['#ff6f61', line('M8.9 7v10h3.8a2.75 2.75 0 0 0 0-5.5H8.9h3.4a2.25 2.25 0 0 0 0-4.5Z')],
    X: ['#5cabff', line('m8.2 7 7.6 10M15.8 7 8.2 17')],
    Y: ['#ffc93c', line('m8 7 4 5.3L16 7M12 12.3V17')],
  };
  const PS = {
    A: ['#93b4ff', line('m7.9 7.9 8.2 8.2m0-8.2-8.2 8.2')],
    B: ['#ff7676', '<circle cx="12" cy="12" r="4.7" fill="none" stroke="currentColor" stroke-width="2.2"/>'],
    X: ['#f29ad8', '<rect x="7.9" y="7.9" width="8.2" height="8.2" rx=".6" fill="none" stroke="currentColor" stroke-width="2.2"/>'],
    Y: ['#56dcb4', line('M12 6.6 17 15.4H7Z')],
  };
  // Levetta sinistra premuta e croce direzionale: uguali su tutti i controller.
  const COMMON = {
    L3: '<circle cx="12" cy="12" r="10.4" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="12" cy="12" r="6.6" fill="currentColor" opacity=".25"/>' + line('M10.4 8.6v6.6h3.6'),
    MENU: '<circle cx="12" cy="12" r="10.6" fill="none" stroke="currentColor" stroke-opacity=".55" stroke-width="1.4"/>' + line('M7.8 8.6h8.4M7.8 12h8.4M7.8 15.4h8.4'),
    VIEW: '<circle cx="12" cy="12" r="10.6" fill="none" stroke="currentColor" stroke-opacity=".55" stroke-width="1.4"/>' + line('M7.6 7.8h6.2v5.4H7.6ZM10.6 13.4v2.9h6v-5.4h-2.6').replace('2.3', '1.8'),
    LEFT_RIGHT: '<path d="M9 2.5h6V9h6.5v6H15v6.5H9V15H2.5V9H9Z" fill="currentColor" opacity=".25"/><path d="M8.3 8.7v6.6L3.7 12Zm7.4 0v6.6l4.6-3.3Z" fill="currentColor"/>',
  };
  const LABELS = { xbox: { LB: 'LB', RB: 'RB', LT: 'LT', RT: 'RT' }, ps: { LB: 'L1', RB: 'R1', LT: 'L2', RT: 'R2' } };
  const TOKEN = /(\[(?:[ABXY]|[LR][BT]|MENU|VIEW)\])/;
  let style = 'xbox';

  function svg(key, look) {
    if (COMMON[key]) return `<svg viewBox="0 0 24 24">${COMMON[key]}</svg>`;
    const [color, shape] = (look === 'ps' ? PS : XBOX)[key];
    return `<svg viewBox="0 0 24 24" style="color:${color}"><circle cx="12" cy="12" r="11.2" fill="#12171c" stroke="currentColor" stroke-opacity=".55" stroke-width="1.2"/>${shape}</svg>`;
  }

  function fill(el) {
    const key = el.dataset.pad;
    if (LABELS.xbox[key]) { el.textContent = LABELS[style][key]; return; }
    el.classList.add('pad-key');
    el.setAttribute('aria-hidden', 'true');
    el.innerHTML = svg(key, style);
  }

  window.PadIcons = {
    // look: icone di uno stile preciso, che non seguono l'impostazione
    html: (key, look) => LABELS.xbox[key] ? `<kbd data-pad="${key}">${LABELS[style][key]}</kbd>` : `<span class="pad-key" aria-hidden="true"${look ? '' : ` data-pad="${key}"`}>${svg(key, look || style)}</span>`,
    apply(name) {
      style = name === 'ps' ? 'ps' : 'xbox';
      document.querySelectorAll('[data-pad]').forEach(fill);
    },
    // Scrive un testo tradotto, con le icone al posto dei nomi fra parentesi.
    write(el, text) {
      if (!TOKEN.test(text)) { el.textContent = text; return; }
      el.replaceChildren(...text.split(TOKEN).filter(Boolean).map((part) => {
        if (!TOKEN.test(part)) return document.createTextNode(part);
        const key = part.slice(1, -1);
        const icon = document.createElement(LABELS.xbox[key] ? 'kbd' : 'span');
        icon.dataset.pad = key;
        fill(icon);
        return icon;
      }));
    },
  };
})();
