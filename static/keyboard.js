// Tastiera su schermo per i campi di testo, comandata col controller, col mouse o col tocco.
// Compare solo se l'impostazione "virtual_keyboard" e' accesa; [B] smette di scrivere.
// Il campo resta quello attivo: una tastiera vera continua a funzionare insieme a questa.
(function () {
  const PAGES = [
    ['1234567890', 'qwertyuiop', "asdfghjkl'", 'zxcvbnm,.-'],
    ['1234567890', 'QWERTYUIOP', 'ASDFGHJKL"', 'ZXCVBNM;:_'],
    ['1234567890', '!?@#$%&*()', '+=/\\|<>[]^', '{}~`-_.,;:'],
    ['àèéìòùáíóú', 'äöüßñçâêîô', 'ÀÈÉÌÒÙÁÍÓÚ', 'ÄÖÜÑÇ€£¥§°'],
  ].map((rows) => rows.map((row) => [...row]));
  // Ultima riga: tasto, colonne occupate, icona.
  const WIDE = [['shift', 2, 'keyboard_capslock'], ['symbols', 2, ''], ['space', 3, 'space_bar'], ['erase', 1, 'backspace'], ['done', 2, 'check']];
  const LEFT = 'left', RIGHT = 'right';
  const isText = (el) => el instanceof HTMLInputElement && ['text', 'password', 'search', 'url', 'email', 'tel'].includes(el.type) && !el.readOnly && !el.disabled;

  let root = null, input = null, page = 0, row = 1, column = 0, shown = false;
  const say = (key) => window.I18N ? I18N.t(key) : key;
  const cue = (name, value) => { if (typeof sfx === 'function') sfx(name, value); };

  function build() {
    root = document.createElement('section');
    root.id = 'pad-keyboard';
    root.setAttribute('role', 'dialog');
    root.innerHTML = '<div class="pk-line"><span class="pk-label"></span><output class="pk-text"></output>'
      + '<button type="button" class="pk-eye material-symbols-outlined"></button></div><div class="pk-keys"></div><div class="pk-help" aria-hidden="true"></div>';
    // Il campo non deve perdere il cursore quando si premono i tasti col mouse.
    root.addEventListener('pointerdown', (event) => event.preventDefault());
    root.addEventListener('mousedown', (event) => event.preventDefault());
    root.addEventListener('click', (event) => {
      event.stopPropagation();
      if (event.target.closest('.pk-eye')) { shown = !shown; write(); return; }
      const key = event.target.closest('.pk-key');
      if (!key) return;
      [row, column] = [Number(key.dataset.row), Number(key.dataset.column)];
      press();
    });
    document.body.appendChild(root);
  }

  const wideAt = (value) => {
    let start = 0;
    for (const [name, width] of WIDE) {
      if (value < start + width) return { name, start, width };
      start += width;
    }
    return null;
  };
  const current = () => (row < 4 ? PAGES[page][row][column] : wideAt(column).name);

  function draw() {
    const keys = PAGES[page].flatMap((line, y) => line.map((value, x) => {
      const key = document.createElement('button');
      key.textContent = value;
      return [key, y, x, 1];
    }));
    let start = 0;
    for (const [name, width, icon] of WIDE) {
      const key = document.createElement('button');
      key.className = `pk-${name}`;
      key.innerHTML = icon ? `<span class="material-symbols-outlined">${icon}</span>` : '';
      if (name === 'symbols') key.append(page === 2 ? 'àéü' : page === 3 ? 'abc' : '!?#');
      if (name === 'done') key.append(say('kb.done'));
      key.setAttribute('aria-label', say(`kb.${name}`));
      key.classList.toggle('on', name === 'shift' && page === 1);
      keys.push([key, 4, start, width]);
      start += width;
    }
    root.querySelector('.pk-keys').replaceChildren(...keys.map(([key, y, x, width]) => {
      key.type = 'button';
      key.tabIndex = -1;
      key.classList.add('pk-key');
      Object.assign(key.dataset, { row: y, column: x });
      key.style.gridColumn = `span ${width}`;
      return key;
    }));
    select();
  }

  function select() {
    const start = row < 4 ? column : wideAt(column).start;
    root.querySelectorAll('.pk-key').forEach((key) => {
      key.classList.toggle('sel', Number(key.dataset.row) === row && Number(key.dataset.column) === start);
    });
  }

  function write() {
    const secret = input.type === 'password' && !shown;
    const text = secret ? '•'.repeat(input.value.length) : input.value;
    const at = input.selectionStart ?? text.length;
    const output = root.querySelector('.pk-text');
    const caret = document.createElement('i');
    output.replaceChildren(text.slice(0, at), caret, text.slice(at));
    output.classList.toggle('empty', !text);
    output.dataset.hint = input.placeholder || '';
    const eye = root.querySelector('.pk-eye');
    eye.hidden = input.type !== 'password';
    eye.textContent = shown ? 'visibility_off' : 'visibility';
    caret.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  function put(text) {
    const [from, to] = [input.selectionStart ?? input.value.length, input.selectionEnd ?? input.value.length];
    if (input.maxLength > 0 && input.value.length - (to - from) + text.length > input.maxLength) { cue('playEdge'); return; }
    input.setRangeText(text, from, to, 'end');
    input.dispatchEvent(new Event('input', { bubbles: true }));
    cue('playStep', 1);
  }

  function erase() {
    let [from, to] = [input.selectionStart ?? input.value.length, input.selectionEnd ?? input.value.length];
    if (from === to) from -= 1;
    if (from < 0) { cue('playEdge'); return; }
    input.setRangeText('', from, to, 'end');
    input.dispatchEvent(new Event('input', { bubbles: true }));
    cue('playStep', 1);
  }

  function caret(step) {
    const at = Math.min(input.value.length, Math.max(0, (step < 0 ? input.selectionStart : input.selectionEnd) + step));
    input.setSelectionRange(at, at);
    write();
  }

  function turn(next) { page = next; draw(); cue('playMove'); }

  function press() {
    const key = current();
    if (key === 'shift') turn(page === 1 ? 0 : 1);
    else if (key === 'symbols') turn(page === 2 ? 3 : page === 3 ? 0 : 2);
    else if (key === 'erase') erase();
    else if (key === 'done') { done(); return; }
    else {
      put(key === 'space' ? ' ' : key);
      if (page === 1) { page = 0; draw(); }    // una sola maiuscola, come sul telefono
    }
    select();
  }

  function move(direction) {
    if (direction === 'up' || direction === 'down') row = (row + (direction === 'down' ? 1 : 4)) % 5;
    else {
      const wide = row === 4 ? wideAt(column) : { start: column, width: 1 };
      column = direction === RIGHT ? (wide.start + wide.width) % 10 : (wide.start + 9) % 10;
    }
    select();
    cue('playMove', direction === LEFT || direction === 'up' ? -1 : 1);
  }

  // Conferma come il tasto Invio: chi cerca o salva una chiave non deve cercare il pulsante.
  function done() {
    const field = input;
    close();
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    cue('playSelect');
  }

  function open(field) {
    if (!isText(field)) return false;
    if (input === field) return true;
    if (input) close(false);
    if (!root) build();
    input = field;
    [page, row, column, shown] = [0, 1, 0, false];
    if (document.activeElement !== field) field.focus();
    field.addEventListener('input', write);
    field.addEventListener('keyup', write);
    field.addEventListener('blur', closeOnBlur);
    const label = field.getAttribute('aria-label') || field.closest('[data-row]')?.querySelector('.srow-label')?.textContent || '';
    root.querySelector('.pk-label').textContent = label;
    root.setAttribute('aria-label', say('kb.title'));
    root.querySelector('.pk-eye').title = say('kb.show');
    const help = root.querySelector('.pk-help');
    help.replaceChildren(...['type', 'erase', 'space', 'shift', 'caret', 'done', 'exit'].map((name) => {
      const item = document.createElement('span');
      PadIcons.write(item, say(`kb.help.${name}`));
      return item;
    }));
    draw();
    write();
    root.classList.add('on');
    document.documentElement.classList.add('typing');
    cue('playOpen');
    return true;
  }

  function closeOnBlur() { setTimeout(() => { if (input && document.activeElement !== input && document.hasFocus()) close(false); }, 0); }

  function close(blur = true) {
    if (!input) return;
    const field = input;
    input = null;
    field.removeEventListener('input', write);
    field.removeEventListener('keyup', write);
    field.removeEventListener('blur', closeOnBlur);
    root.classList.remove('on');
    document.documentElement.classList.remove('typing');
    if (blur) field.blur();
  }

  window.PadKeyboard = {
    open, close, isText,
    get target() { return input; },
    // Tutti i comandi del controller, finche' e' aperta. Restituisce false se e' chiusa.
    action(name) {
      if (!input) return false;
      if (['up', 'down', LEFT, RIGHT].includes(name)) move(name);
      else if (name === 'a') press();
      else if (name === 'b') { close(); cue('playBack'); }
      else if (name === 'x') erase();
      else if (name === 'y') put(' ');
      else if (name === 'lb') caret(-1);
      else if (name === 'rb') caret(1);
      else if (name === 'lt') turn(page === 1 ? 0 : 1);
      else if (name === 'rt') turn(page === 2 ? 3 : page === 3 ? 0 : 2);
      else if (name === 'start') done();
      return true;
    },
  };
})();
