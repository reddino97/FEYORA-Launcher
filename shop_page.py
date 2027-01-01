"""Le pagine dei negozi dentro FEYORA, comandate dal controller (Linux).

Steam, Epic Games, Xbox e Instant Gaming si aprono sul sito vero, sopra la pagina di FEYORA: si legge la scheda del
gioco, si guardano immagini e prezzi. Qui non si accede e non si paga: accesso, carrello e cassa non
si aprono, perche' una password o una carta vanno scritte soltanto nel client del negozio o nel
browser dell'utente. Per quello c'e' il pulsante Acquista di FEYORA.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse

import image_search

EVENTS = {"close", "private"}
ANSWER = 8              # secondi: un blocco entro questo tempo e' la risposta al tasto premuto
WIDTH = 1380            # le pagine sono fatte per questa larghezza: il resto e' ingrandimento
# Accesso, carrello, cassa e account: mai dentro FEYORA.
PRIVATE = re.compile(r"/(login|signin|sign-in|join|cart|panier|user|checkout|purchase|payment|account|wishlist|auth|id)(/|$)", re.I)

SCRIPT = r"""
(() => {
  const send = (event) => webkit.messageHandlers.feyora.postMessage(JSON.stringify({ event }));
  const box = (el) => el.getBoundingClientRect();
  const PRESS = 'a[href], button, select, summary, input:is([type="checkbox"], [type="radio"], [type="button"], [type="submit"]), '
    + '[role]:is([role="button"], [role="tab"], [role="option"], [role="menuitem"], [role="combobox"], [role="checkbox"], [role="radio"], [role="link"])';
  let chosen = null, editing = null;

  // Menu, ricerca, pie' di pagina e inviti a installare: sul divano servono solo a perdersi.
  const style = document.createElement('style');
  style.textContent = `#global_header, [data-featuretarget="store-menu-v7"], .uhf-header__container, #store_header, #store_nav_area, .responsive_header, #footer, #footer_spacer, #appLinkBanner, .game_page_autocollapse_ctn .collapse_link,
    .open_desktop_app, :has(> [data-featuretarget="open-in-desktop-client"]), #ignoreBtn, #shareEmbedRow, .rightcol.game_meta_data #shareEmbedRow,
    #headerArea, #uhf-header, #uhfHeader, .uhf-footer, footer, egs-navigation, [data-testid="footer"], #egs-navigation { display: none !important; }
    html { scroll-behavior: auto !important; scrollbar-width: none; } ::-webkit-scrollbar { display: none; }`;
  const ring = document.createElement('div');
  ring.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;box-sizing:border-box;display:none;'
    + 'border:4px solid #24b9d2;border-radius:12px;box-shadow:0 0 0 3px rgba(6,8,18,.85);transition:left .12s,top .12s,width .12s,height .12s';
  // Le finestrelle dei siti stanno sopra a tutto: il contorno le segue nello stesso strato.
  ring.popover = 'manual';
  ring.style.cssText += ';margin:0;padding:0;background:none;inset:auto;overflow:visible';
  let layer = null;
  function raise() {
    const open = dialog() || null;
    if (!ring.isConnected) { document.documentElement.append(ring); layer = undefined; }
    if (open === layer) return;
    layer = open;
    try { if (ring.matches(':popover-open')) ring.hidePopover(); ring.showPopover(); } catch (e) { /* resta nella pagina */ }
  }
  const dress = () => { if (!style.isConnected) document.documentElement.append(style); };
  dress();

  function reachable(el) {
    if (el.disabled || el.getAttribute('aria-hidden') === 'true') return false;
    const r = box(el);
    if (r.width < 20 || r.height < 14 || r.bottom < 8 || r.top > innerHeight - 8) return false;
    const left = Math.max(r.left, 0), right = Math.min(r.right, innerWidth), top = Math.max(r.top, 0), bottom = Math.min(r.bottom, innerHeight);
    if (right - left < 12 || bottom - top < 10) return false;
    const seen = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
    return Boolean(seen) && (el.contains(seen) || seen.contains(el) && seen.childElementCount < 4);
  }
  const shown = (el) => { const r = box(el); return r.width > 60 && r.height > 40 && r.top < innerHeight && r.bottom > 0 && getComputedStyle(el).visibility !== 'hidden'; };
  // Una finestra aperta (eta', menu) ha la precedenza sul resto.
  const dialog = () => [...document.querySelectorAll('dialog[open], [role="dialog"], [aria-modal="true"], [role="listbox"]')].reverse().find(shown);
  function choices() {
    const open = dialog();
    const found = [...(open || document).querySelectorAll(PRESS)].filter(reachable);
    if (open && !found.length) return [...document.querySelectorAll(PRESS)].filter(reachable);
    // Un collegamento dentro l'altro conta una volta sola.
    return found.filter((el) => !found.some((other) => other !== el && other.contains(el) && box(other).height < box(el).height * 2));
  }
  function show(el) {
    chosen = el || null;
    if (!el || !el.isConnected || !reachable(el)) { ring.style.display = 'none'; return; }
    const r = box(el);
    raise();
    Object.assign(ring.style, { display: 'block', left: `${r.left - 6}px`, top: `${r.top - 6}px`, width: `${r.width + 12}px`, height: `${r.height + 12}px`,
      borderColor: editing ? '#d8f04a' : '#24b9d2' });
  }
  // Si parte dal centro dello schermo, dove c'e' il gioco, non dal primo collegamento in alto.
  // Una richiesta sui cookie viene prima, e mai partendo da "Accetta".
  function first(list) {
    const banner = ['#wcpConsentBannerCtrl', '#cookiePrefPopup', '#onetrust-banner-sdk'].map((name) => document.querySelector(name)).find((el) => el && shown(el));
    const answers = banner ? list.filter((el) => banner.contains(el) && el.matches('button, [role="button"]')) : [];
    return answers.length ? answers[Math.min(1, answers.length - 1)] : middle(list);
  }
  const middle = (list) => [...list].sort((a, b) => Math.abs(box(a).top - innerHeight * .4) - Math.abs(box(b).top - innerHeight * .4) || box(a).left - box(b).left)[0];

  function nearest(dir, list) {
    const r = box(chosen), sideways = dir === 'left' || dir === 'right', sign = dir === 'left' || dir === 'up' ? -1 : 1;
    let best = null, least = Infinity;
    for (const el of list) {
      if (el === chosen) continue;
      const q = box(el);
      const ahead = (sideways ? (sign > 0 ? q.left - r.right : r.left - q.right) : (sign > 0 ? q.top - r.bottom : r.top - q.bottom));
      const center = (sideways ? q.left + q.width / 2 - r.left - r.width / 2 : q.top + q.height / 2 - r.top - r.height / 2) * sign;
      if (center < 6) continue;
      // Quanto si sovrappongono sull'altro asse: cio' che e' di fronte vince su cio' che e' di lato.
      const aside = sideways ? Math.max(0, q.top - r.bottom, r.top - q.bottom) : Math.max(0, q.left - r.right, r.left - q.right);
      if (sideways && aside > 40) continue;
      const score = Math.max(0, ahead) + aside * 2 + center * .05;
      if (score < least) { least = score; best = el; }
    }
    return best;
  }

  const roll = (amount, smooth) => {
    const open = dialog();
    const inner = open && [open, ...open.querySelectorAll('*')].find((el) => el.scrollHeight > el.clientHeight + 20 && /auto|scroll/.test(getComputedStyle(el).overflowY));
    (inner || window).scrollBy({ top: amount, behavior: smooth ? 'smooth' : 'auto' });
  };

  function move(dir) {
    if (editing) {
      if (dir === 'up' || dir === 'down') {
        const at = editing.selectedIndex + (dir === 'down' ? 1 : -1);
        if (at >= 0 && at < editing.options.length) {
          editing.selectedIndex = at;
          for (const name of ['input', 'change']) editing.dispatchEvent(new Event(name, { bubbles: true }));
        }
      } else finish();
      return;
    }
    let list = choices();
    const step = dir === 'down' ? 1 : dir === 'up' ? -1 : 0;
    if (!chosen || !list.includes(chosen)) { if (list.length) show(first(list)); else if (step) roll(step * innerHeight * .45); return; }
    const before = chosen;
    let next = nearest(dir, list);
    const far = next && step && (step > 0 ? box(next).top - box(chosen).bottom : box(chosen).top - box(next).bottom) > innerHeight * .45;
    if (step && (!next || far || (step > 0 ? box(next).bottom > innerHeight - 60 : box(next).top < 60))) {
      roll(step * innerHeight * (next && !far ? .35 : .5));
      list = choices();
      if (!next || far || !list.includes(next)) next = list.includes(chosen) ? nearest(dir, list) : first(list);
    }
    show(next && next.isConnected ? next : before);
  }

  function finish() { editing = null; show(chosen); }

  function press() {
    if (editing) { finish(); return; }
    if (!chosen || !choices().includes(chosen)) { show(first(choices())); return; }
    if (chosen instanceof HTMLSelectElement) { editing = chosen; show(chosen); return; }
    // Questo carrello non sarebbe quello dell'utente: si compra con il pulsante Acquista.
    if (chosen.matches('[href*="addToCart" i], [id^="btn_add_to_cart"], [id^="btn_add_to_cart"] *')) { send('private'); return; }
    const r = box(chosen), target = chosen;
    const at = { bubbles: true, cancelable: true, composed: true, view: window, button: 0, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 };
    for (const [Kind, name] of [[PointerEvent, 'pointerdown'], [MouseEvent, 'mousedown'], [PointerEvent, 'pointerup'], [MouseEvent, 'mouseup']]) {
      target.dispatchEvent(new Kind(name, { ...at, pointerType: 'mouse', isPrimary: true }));
    }
    target.click();
  }

  // I cookie facoltativi si rifiutano, riconoscendo il pulsante dal nome interno. Mai un altro:
  // se un negozio lo cambia, la richiesta resta sullo schermo e risponde l'utente.
  const refused = new Set();
  function refuseCookies() {
    for (const name of ['#rejectAllButton', '#onetrust-reject-all-handler']) {
      const button = document.querySelector(name);
      if (button && !refused.has(name) && reachable(button)) { refused.add(name); button.click(); }
    }
  }

  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') { event.preventDefault(); send('close'); } }, true);
  addEventListener('scroll', () => { if (chosen) show(chosen); }, { passive: true, capture: true });
  setInterval(() => {
    dress();
    refuseCookies();
    if (document.hidden) return;
    const list = choices();
    if (!editing) show(list.includes(chosen) ? chosen : first(list));
  }, 250);
  globalThis.feyora = { move, press, page: (step) => roll(step * innerHeight * .8, true) };
})();
"""


def _parts(address: str):
    parts = urllib.parse.urlsplit(str(address or ""))
    return parts.scheme, (parts.hostname or "").lower(), parts.path


def private(address: str) -> bool:
    """Accesso, carrello, cassa: si fanno nel client del negozio o nel browser."""
    try:
        _scheme, host, path = _parts(address)
    except ValueError:
        return False
    return host.startswith(("login.", "checkout.", "account.", "payment")) or PRIVATE.search(path) is not None


def allowed(address: str) -> bool:
    """Le pagine che si possono aprire qui: le vetrine, mai accesso, carrello o pagamento."""
    try:
        scheme, host, path = _parts(address)
    except ValueError:
        return False
    if scheme != "https":
        return False
    # Epic controlla in silenzio se c'e' gia' un accesso, poi torna alla scheda del gioco.
    if (host, path) in (("www.epicgames.com", "/id/api/login"), ("store.epicgames.com", "/auth/login"),
                        ("store.epicgames.com", "/auth/callback")):
        return True
    if PRIVATE.search(path):
        return False
    return (host in ("store.steampowered.com", "store.epicgames.com", "www.xbox.com", "xbox.com", "apps.microsoft.com",
                     "www.instant-gaming.com")
            or host in ("www.microsoft.com", "microsoft.com") and re.search(r"/(store|p|d)/", path) is not None)


class ShopPane(image_search.WebPane):
    script, folder, listener = SCRIPT, "shops", "shopEvent"

    def allowed(self, address: str) -> bool:
        return allowed(address)

    def read(self, text: str) -> dict | None:
        try:
            event = json.loads(text)["event"]
        except (ValueError, KeyError, TypeError):
            return None
        return {"event": event} if isinstance(event, str) and event in EVENTS else None

    pressed = 0.0
    home = ""               # la scheda da cui si e' partiti: da li' "indietro" chiude

    def passes(self, address: str, _target) -> bool:
        # Anche i riquadri interni: la cassa di Epic si apre proprio in uno di quelli.
        return address in ("about:blank", "about:srcdoc") or self.allowed(address)

    def run(self, call: str) -> None:
        if call == "press()" and self.view:
            self.pressed = time.monotonic()
            self.home = self.home or _parts(self.view.get_uri())[1:]
        super().run(call)

    def prepare(self, view, _webkit) -> None:
        view.set_is_muted(True)         # i filmati partono da soli, e sotto c'e' la musica di FEYORA
        view.connect("size-allocate", self._fit)

    def _fit(self, view, area) -> None:
        level = round(max(1.0, area.width / WIDTH), 2)
        if abs(view.get_zoom_level() - level) > .01:
            view.set_zoom_level(level)

    def back(self) -> None:
        here = _parts(self.view.get_uri())[1:] if self.view else ""
        self.home = self.home or here
        if self.view and here != self.home and self.view.can_go_back():
            self.view.go_back()
        else:
            self.notify({"event": "close"})

    def refused(self, address: str) -> None:
        # Il resto (pubblicita', siti di altri) si ferma in silenzio.
        if private(address) and time.monotonic() - self.pressed < ANSWER:
            self.notify({"event": "private"})

    def open(self, address: str, header: int, footer: int) -> None:
        self.home = ""
        self.load(address, header, footer)


class Shop(image_search.PaneCommands):
    pane_class = ShopPane

    def check(self, address="", header=0, footer=0):
        address = str(address)
        return (address, image_search.margin(header), image_search.margin(footer)) if allowed(address) else None

    def command(self, name: str, *options) -> bool:
        if name == "back":
            if not self.pane:
                return False
            self._later(self.pane.back)
            return True
        if name in ("lt", "rt"):
            if self.pane:
                self._later(lambda: self.pane.run(f"page({1 if name == 'rt' else -1})"))
            return True
        return super().command(name, *options)
