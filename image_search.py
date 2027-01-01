"""Google Immagini dentro FEYORA, comandata dal controller.

Google non ha un servizio da interrogare: risponde solo a un browser. Qui la sua pagina vera si apre
sopra quella di FEYORA, nella stessa finestra. I cookie facoltativi vengono rifiutati. L'utente sceglie
un'immagine, FEYORA ne riprende l'indirizzo originale. Solo Linux, dove la finestra e' GTK; altrove si
apre il browser.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.parse

import artwork
import paths

WORLD = "feyora"            # separato dagli script della pagina
EVENTS = {"picked", "missing", "close"}
# Che cosa cercare e quali immagini: per le tessere la loro forma, per lo sfondo quelle grandi.
KINDS = {"cover": ("game cover", {"imgar": "t"}), "wide": ("game cover", {"imgar": "w"}),
         "background": ("game wallpaper", {"imgar": "w", "imgsz": "l"})}

SCRIPT = r"""
(() => {
  const send = (event, data = {}) => webkit.messageHandlers.feyora.postMessage(JSON.stringify({ event, ...data }));
  const own = /(^|\.)(google\.[a-z.]+|gstatic\.com|googleusercontent\.com)$/;
  const box = (el) => el.getBoundingClientRect();
  let chosen = null, last = null, wait = 0, pulse = null;

  const ring = document.createElement('div');
  ring.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;box-sizing:border-box;display:none;'
    + 'border:5px solid #24b9d2;border-radius:18px;box-shadow:0 0 0 3px #060812';

  // Visibile e non coperto da altro.
  function reachable(el) {
    const r = box(el);
    if (r.width < 24 || r.height < 16) return false;
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return false;
    const top = document.elementFromPoint(x, y);
    let near = el;
    for (let i = 0; i < 3 && near.parentElement; i++) near = near.parentElement;
    return Boolean(top) && (near.contains(top) || top.contains(el));
  }
  const isResult = (el) => { const r = box(el); return el.naturalWidth > 60 && r.width >= 110 && r.height >= 60; };
  // Le immagini; con una richiesta aperta (i cookie) solo i pulsanti di quella.
  function dialog() {
    const open = document.elementFromPoint(innerWidth / 2, innerHeight / 2)?.closest('[role="dialog"], [aria-modal="true"]');
    return open && ![...open.querySelectorAll('img')].some(isResult) ? open : null;
  }
  function choices() {
    const open = dialog();
    const images = open ? [] : [...document.images].filter((el) => isResult(el) && reachable(el));
    if (images.length) return images;
    return [...(open || document).querySelectorAll('button, a[href], [role="button"], input:not([type="hidden"])')].filter(reachable);
  }

  function show(el) {
    chosen = el;
    if (!el || !el.isConnected) { ring.style.display = 'none'; return; }
    const r = box(el);
    if (!ring.isConnected) document.documentElement.append(ring);
    Object.assign(ring.style, { display: 'block', left: `${r.left - 6}px`, top: `${r.top - 6}px`,
      width: `${r.width + 12}px`, height: `${r.height + 12}px` });
  }
  function first(list) {
    const large = dialog() ? list.filter((el) => box(el).width >= 150) : [];     // le risposte, non la lingua
    return [...(large.length ? large : list)].sort((a, b) => box(a).top - box(b).top || box(a).left - box(b).left)[0];
  }

  function nearest(dir, list) {
    const r = box(chosen), sideways = dir === 'left' || dir === 'right', sign = dir === 'left' || dir === 'up' ? -1 : 1;
    let best = null, least = Infinity;
    for (const el of list) {
      if (el === chosen) continue;
      const q = box(el);
      const dx = q.left + q.width / 2 - r.left - r.width / 2, dy = q.top + q.height / 2 - r.top - r.height / 2;
      const ahead = (sideways ? dx : dy) * sign, aside = Math.abs(sideways ? dy : dx);
      if (ahead < 8 || (sideways && aside > Math.max(r.height, q.height))) continue;
      const score = ahead + aside * 2.5;
      if (score < least) { least = score; best = el; }
    }
    return best;
  }

  function move(dir) {
    let list = choices();
    if (!chosen || !list.includes(chosen)) { show(first(list)); return; }
    let next = nearest(dir, list);
    const step = dir === 'down' ? 1 : dir === 'up' ? -1 : 0;
    if (step && (!next || (step > 0 && box(next).bottom > innerHeight - 20) || (step < 0 && box(next).top < 20))) {
      window.scrollBy(0, step * innerHeight * .45);
      list = choices();
      next = next && next.isConnected ? next : nearest(dir, list);
    }
    show(next || chosen);
  }

  const address = (img) => { try { return new URL(img.currentSrc || img.src); } catch (e) { return null; } };
  function original(shape) {
    return [...document.images].filter((img) => {
      const url = address(img), r = box(img);
      return url && /^https?:$/.test(url.protocol) && !own.test(url.hostname) && img.complete && img.naturalWidth > 200
        && r.width > 200 && r.right > 0 && r.left < innerWidth && img.src !== last?.url
        && Math.abs(img.naturalWidth / img.naturalHeight / shape - 1) < .04;
    }).sort((a, b) => b.naturalWidth - a.naturalWidth)[0];
  }
  const give = (found) => send('picked', { url: found.url, width: found.width, height: found.height });

  // Google mostra l'originale nel riquadro a lato poco dopo il clic: prima ci sono la sua
  // miniatura e, per un attimo, l'immagine scelta prima (last).
  function pick(img) {
    stop();
    pulse = ring.animate([{ opacity: 1 }, { opacity: .3 }, { opacity: 1 }], { duration: 900, iterations: Infinity });
    const shape = img.naturalWidth / img.naturalHeight, started = Date.now();
    wait = setInterval(() => {
      const found = original(shape);
      if (found) {
        stop();
        last = { img, url: found.src, width: found.naturalWidth, height: found.naturalHeight };
        give(last);
      } else if (Date.now() - started > 9000) { stop(); send('missing'); }
    }, 150);
  }
  function stop() { clearInterval(wait); pulse?.cancel(); }

  document.addEventListener('click', (event) => {
    const img = document.elementsFromPoint(event.clientX, event.clientY).find((el) => el instanceof HTMLImageElement && isResult(el) && reachable(el))
      || (event.target instanceof HTMLImageElement && isResult(event.target) ? event.target : null);
    if (!img) return;
    show(img);
    const url = address(img);
    if (last && last.img === img) {          // un secondo clic chiuderebbe il riquadro
      event.preventDefault(); event.stopImmediatePropagation(); give(last);
    } else if (url && /^https?:$/.test(url.protocol) && !own.test(url.hostname) && img.naturalWidth > 200) {
      event.preventDefault(); event.stopImmediatePropagation();
      give({ url: url.href, width: img.naturalWidth, height: img.naturalHeight });
    } else pick(img);
  }, true);
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') { event.preventDefault(); send('close'); } }, true);
  addEventListener('scroll', () => { if (chosen) show(chosen); }, { passive: true, capture: true });

  function press() {
    if (!chosen || !choices().includes(chosen)) { show(first(choices())); return; }
    const r = box(chosen), at = { bubbles: true, cancelable: true, view: window, button: 0, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 };
    const target = chosen;
    if (target instanceof HTMLInputElement) target.focus();
    for (const name of ['mousedown', 'mouseup', 'click']) target.dispatchEvent(new MouseEvent(name, at));
  }

  // "Rifiuta tutto", riconosciuto dal nome interno, uguale in ogni lingua. Mai un altro pulsante:
  // se Google lo cambia, la richiesta resta sullo schermo e risponde l'utente.
  let refused = false;
  function refuseCookies() {
    const button = document.querySelector('button#W0wltc');
    if (!button || refused || !reachable(button)) return;
    refused = true;
    button.click();
  }

  // La pagina si riempie un po' alla volta, e le richieste spariscono: una scelta c'e' sempre.
  setInterval(() => {
    refuseCookies();
    if (document.hidden) return;
    const list = choices();
    show(list.includes(chosen) ? chosen : first(list));
  }, 200);
  globalThis.feyora = { move, press };
})();
"""


def search_url(query: str, kind: str, language: str = "it") -> str:
    words, only = KINDS[kind]
    return "https://www.google.com/search?" + urllib.parse.urlencode(
        {"udm": 2, "hl": language, "q": f"{query} {words}", **only})


def allowed(url: str) -> bool:
    """Le sole pagine che si possono aprire qui: la ricerca e la richiesta sui cookie."""
    parts = urllib.parse.urlsplit(url or "")
    if parts.scheme != "https":
        return False
    labels = (parts.hostname or "").split(".")
    # www.google.com, consent.google.com, www.google.it, www.google.co.uk
    return (len(labels) >= 3 and labels[0] in ("www", "consent") and labels[1] == "google"
            and (labels[2:] == ["com"] or (len(labels) == 3 and len(labels[2]) == 2)
                 or (len(labels) == 4 and labels[2] in ("co", "com") and len(labels[3]) == 2)))


def _site(host: str) -> str:
    """Il nome del sito senza i server delle immagini: cdn-3.img.nintendo.com -> nintendo.com."""
    labels = host.split(".")
    return ".".join(labels[-3 if len(labels) > 2 and len(labels[-2]) <= 3 else -2:])


def read_event(text: str, kind: str) -> dict | None:
    """Il messaggio della pagina, accettato solo se ha la forma prevista."""
    try:
        data = json.loads(text)
        event = data["event"]
        if event not in EVENTS:
            return None
        if event != "picked":
            return {"event": event}
        url, width, height = str(data["url"]), int(data["width"]), int(data["height"])
        host = urllib.parse.urlsplit(url).hostname
    except (ValueError, KeyError, TypeError):
        return None
    if not host or not url.startswith(("https://", "http://")) or len(url) > 4096:
        return None
    return {"event": event, "url": url, "width": width, "height": height,
            "source": f"Google · {_site(host)}",
            "sharp": artwork.is_sharp(kind, (width, height))}


class WebPane:
    """Un sito vero sopra la pagina di FEYORA. Tutti i metodi vanno chiamati nel ciclo GTK."""

    script, folder, listener = "", "", ""       # script iniettato, cartella dei cookie, chi ascolta

    def __init__(self, window, page, notify=None):
        self.window, self.page = window, page      # Gtk.Window e la WebView di FEYORA
        self.notify = notify or self._tell
        self.overlay = self.view = None
        self.address = ""

    def allowed(self, address: str) -> bool:
        raise NotImplementedError

    def read(self, text: str) -> dict | None:
        """Il messaggio della pagina, se ha la forma prevista."""
        raise NotImplementedError

    def prepare(self, view, webkit) -> None:
        """Impostazioni proprie di una vista appena creata."""

    def passes(self, address: str, target) -> bool:
        """Se la pagina puo' andare a quell'indirizzo; "target" e' il riquadro indicato dal collegamento."""
        return bool(target) or self.allowed(address)

    def refused(self, address: str) -> None:
        """L'utente ha scelto un collegamento che qui non si apre."""

    def _tell(self, message: dict) -> None:
        self.page.evaluate_javascript(f"{self.listener}({json.dumps(message)})", -1, None, None, None, None)

    def _build(self):
        from gi.repository import Gdk, Gtk, WebKit2 as webkit      # versione gia' scelta da pywebview

        child = self.window.get_child()
        if isinstance(child, Gtk.Overlay):
            self.overlay = child
        else:
            self.overlay = Gtk.Overlay()
            self.window.remove(child)
            self.overlay.add(child)
            self.window.add(self.overlay)
            self.overlay.show()
        # Cookie propri, conservati: la risposta data al sito non va ripetuta ogni volta.
        folder = os.path.join(paths.DATA_DIR, self.folder)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        context = webkit.WebContext.new_with_website_data_manager(webkit.WebsiteDataManager(
            base_data_directory=folder, base_cache_directory=os.path.join(folder, "cache")))
        context.get_cookie_manager().set_persistent_storage(
            os.path.join(folder, "cookies.sqlite"), webkit.CookiePersistentStorage.SQLITE)
        manager = webkit.UserContentManager()
        manager.connect("script-message-received::feyora", self._on_message)
        manager.register_script_message_handler_in_world("feyora", WORLD)
        manager.add_script(webkit.UserScript.new_for_world(
            self.script, webkit.UserContentInjectedFrames.TOP_FRAME,
            webkit.UserScriptInjectionTime.END, WORLD, None, None))
        view = webkit.WebView(web_context=context, user_content_manager=manager)
        view.set_background_color(Gdk.RGBA(.02, .03, .07, 1))
        view.connect("decide-policy", self._on_navigation, webkit)
        view.connect("permission-request", lambda _view, request: request.deny() or True)
        view.connect("create", lambda *_: None)
        view.connect("context-menu", lambda *_: True)
        view.connect("load-changed", self._on_load, webkit)
        view.connect("load-failed", self._on_failed, webkit)
        view.connect("web-process-terminated", lambda *_: self._give_up())
        view.set_no_show_all(True)
        self.prepare(view, webkit)
        self.overlay.add_overlay(view)
        self.view = view

    def load(self, address: str, header: int, footer: int) -> None:
        if self.view and self.address == address:
            self._show()
            return
        if not self.view:
            self._build()
        self.view.set_margin_top(header)
        self.view.set_margin_bottom(footer)     # la riga dei tasti di FEYORA resta visibile
        self.address = address
        self.view.load_uri(address)

    def _show(self) -> None:
        self.view.show()
        self.page.grab_focus()          # tasti e tastiera restano a FEYORA
        self.notify({"event": "ready"})

    def hide(self) -> None:
        if self.view:
            self.view.hide()
        self.page.grab_focus()

    def end(self) -> None:
        if self.view:
            view, self.view, self.address = self.view, None, ""
            self.overlay.remove(view)
            view.destroy()
            self.page.grab_focus()

    def run(self, call: str) -> None:
        if self.view and self.view.get_visible():
            self.view.evaluate_javascript(f"feyora.{call}", -1, WORLD, None, None, None)

    def _give_up(self) -> None:
        self.end()
        self.notify({"event": "failed"})

    def _on_message(self, _manager, result) -> None:
        message = self.read(result.get_js_value().to_string())
        if message and self.view and self.view.get_visible():
            self.notify(message)

    def _on_navigation(self, _view, decision, kind, webkit):
        if kind == webkit.PolicyDecisionType.RESPONSE:
            return False
        action = decision.get_navigation_action()
        address = action.get_request().get_uri()
        if kind == webkit.PolicyDecisionType.NEW_WINDOW_ACTION or not self.passes(address, action.get_frame_name()):
            decision.ignore()
            self.refused(address)
            return True
        return False

    def _on_load(self, view, event, webkit) -> None:
        if view is self.view and event == webkit.LoadEvent.COMMITTED and not view.get_visible():
            self._show()

    def _on_failed(self, view, _event, address, error, webkit):
        cancelled = error.matches(webkit.network_error_quark(), webkit.NetworkError.CANCELLED)
        policy = error.domain == "WebKitPolicyError"
        if view is self.view and not cancelled and not policy:
            logging.warning("Pagina non aperta (%s): %s", self.folder, error.message)
            self._give_up()
        return True


class GooglePane(WebPane):
    script, folder, listener = SCRIPT, "google", "googleEvent"
    kind = "cover"

    def allowed(self, address: str) -> bool:
        return allowed(address)

    def read(self, text: str) -> dict | None:
        return read_event(text, self.kind)

    def open(self, query: str, kind: str, language: str, footer: int) -> None:
        self.kind = kind
        self.load(search_url(query, kind, language), 0, footer)


class PaneCommands:
    """Quello che la pagina di FEYORA puo' chiedere, da qualsiasi thread."""

    pane_class = None

    def __init__(self, window):
        self.window = window            # la finestra di pywebview
        self.pane = None

    def _later(self, work) -> None:
        from gi.repository import GLib

        def step():
            try:
                work()
            except Exception:
                logging.exception("Finestra web")
                if self.pane:
                    self.pane._give_up()
            return False
        GLib.idle_add(step)

    def _open(self, *options) -> None:
        if not self.pane:
            from webview.platforms.gtk import BrowserView
            page = BrowserView.instances[self.window.uid].webview
            self.pane = self.pane_class(self.window.native, page)
        self.pane.open(*options)

    def check(self, *options) -> tuple | None:
        """Cio' che serve ad aprire, controllato; None se non si puo'."""
        raise NotImplementedError

    def command(self, name: str, *options) -> bool:
        if name == "open":
            checked = self.check(*options)
            if checked is None:
                return False
            self._later(lambda: self._open(*checked))
        elif self.pane and name in ("left", "right", "up", "down"):
            self._later(lambda: self.pane.run(f"move({json.dumps(name)})"))
        elif self.pane and name == "press":
            self._later(lambda: self.pane.run("press()"))
        elif self.pane and name == "hide":
            self._later(self.pane.hide)
        elif self.pane and name == "end":
            self._later(self.pane.end)
        return True


class ImageSearch(PaneCommands):
    pane_class = GooglePane

    def check(self, query="", kind="cover", language="it", footer=0):
        query = " ".join(str(query).split())[:120]
        if not query or kind not in KINDS:
            return None
        return query, kind, str(language)[:2], margin(footer)


def margin(pixels) -> int:
    return min(400, max(0, int(pixels)))
