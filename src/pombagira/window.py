"""The app: choose the models, press play, talk. Runs on the system's Python, which has GTK.

It holds no AI itself. Play starts engine.py in the project's own environment and the two
exchange one JSON object per line. Closing the window ends the engine and the microphone.
"""

import json
import math
import os
import re
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gsk, Gtk, Pango  # noqa: E402

from . import config, routines, spending  # noqa: E402
from .catalog import EFFORT, PLANNERS, PRICES  # noqa: E402
from .config import tr  # noqa: E402
from .progress import Progress  # noqa: E402

SCRIPTS = config.ROOT / "scripts"
EXTENSIONS = "org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell.Extensions"
ACTIVE = 1         # GNOME's word for an extension that is running
LANGUAGES = ["auto", "pt-BR", "en-US"]
SILENCES = [30, 300, 1800, 0]      # seconds
OPENAI = config.DEFAULTS["brain"]["base_url"]
DOWNLOADS = os.environ | {"MODELS_DIR": str(config.MODELS)}
SERVER_KEY = "POMBA_SERVER_KEY"
OTHER = len(PLANNERS)          # position of "Another server" in the list


def usd(value):
    return f"US$ {value:.4f}" if value < 1 else f"US$ {value:.2f}"


def short(tokens):
    """1234 -> 1.2k"""
    for size, letter in ((1e6, "M"), (1e3, "k")):
        if tokens >= size * 0.9995:
            return f"{tokens / size:.1f}{letter}"
    return str(tokens)


def size(count):
    """812 MB, 2.6 GB, in the way the person's language writes it."""
    text = f"{count / 1e9:.1f} GB" if count >= 0.9995e9 else f"{count / 1e6:.0f} MB"
    return text.replace(".", ",") if config.PORTUGUESE else text


def price_of(sums):
    """A server without a known price shows no price, never a wrong zero."""
    if sums["unpriced"] and sums["unpriced"] == sums["calls"]:
        return tr("No price", "Sem preço")
    return usd(sums["dollars"]) + (" +" if sums["unpriced"] else "")


def usage_of(sums):
    return tr(f"{sums['calls']} calls · {short(sums['input'])} tokens in · {short(sums['output'])} out",
              f"{sums['calls']} chamadas · {short(sums['input'])} tokens de entrada · {short(sums['output'])} de saída")


CSS = """
.play { min-width: 104px; min-height: 104px; border-radius: 999px; padding: 0;
        background: #a90229; color: white; box-shadow: 0 3px 14px alpha(black, .3); }
.play:hover { background: #bd0c35; }
.play:active { background: #8c0020; }
.play:disabled { background: alpha(currentColor, .14); color: alpha(currentColor, .5); box-shadow: none; }
.play image { -gtk-icon-size: 40px; }
.play.logo { background: none; }
.play.logo:hover { filter: brightness(1.12); }
.play.logo:active { filter: brightness(.88); }
.play.logo:disabled { filter: grayscale(1) opacity(.5); }
.headline { font-size: 21px; font-weight: 700; }
.said { font-weight: 600; }
.turn { padding: 12px 14px; }
.ready { color: @success_color; }
"""

TRY = [("Open text and the browser.", "Abre o texto e o navegador."),
       ("Put the text on the left, and the browser on the right.", "Coloca o texto na esquerda e o navegador na direita."),
       ("Search for tomorrow's weather, actually, the weekend's.", "Pesquisa a previsão de amanhã, na verdade, do fim de semana."),
       ("Write a short summary in the text file.", "Escreve um resumo curto no arquivo de texto."),
       ("Drag the beach photo into the Trip folder.", "Arrasta a foto beach para a pasta Trip.")]


class Rose(Gtk.Widget):
    """Petals behind the play button. They open with the voice."""

    def __init__(self):
        super().__init__(width_request=260, height_request=190, can_target=False)
        self.mode, self.level, self.open, self.turn, self.before = "idle", 0.0, 0.0, 0.0, 0
        self.tick = 0

    def set_mode(self, mode):
        self.mode = mode
        if mode != "listening":
            self.level = 0.0
        if not self.tick:
            self.before = 0
            self.tick = self.add_tick_callback(self.step)

    def step(self, _widget, clock):
        now = clock.get_frame_time()
        passed = min((now - self.before) / 1e6, 0.1) if self.before else 0.0
        self.before = now
        calm = not self.get_settings().get_property("gtk-enable-animations")
        target = {"idle": 0.0, "loading": 0.25, "listening": 0.3 + 0.7 * min(1.0, self.level), "busy": 0.45}[self.mode]
        self.open += (target - self.open) * (1.0 if calm else min(1.0, passed * 9))
        if not calm:
            self.turn += passed * {"idle": 0.0, "loading": 0.5, "listening": 0.15, "busy": 1.1}[self.mode]
        self.queue_draw()
        if self.mode == "idle" and abs(self.open) < 0.005 or calm and self.mode != "listening":
            self.tick = 0
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def do_snapshot(self, snapshot):
        middle_x, middle_y = self.get_width() / 2, self.get_height() / 2
        for n, alpha in ((2, 0.13), (1, 0.20), (0, 0.32)):
            radius = 54 + (5 + 5 * n) * 0.6 + self.open * (9 + 9 * n)
            wave = 0.035 + 0.05 * self.open
            angle = self.turn * (1 if n % 2 else -1) + n * 0.6
            path = Gsk.PathBuilder()
            for i in range(120):
                a = i * math.tau / 120
                r = radius * (1 + wave * math.cos(5 * (a + angle)))
                point = (middle_x + r * math.cos(a), middle_y + r * math.sin(a))
                path.line_to(*point) if i else path.move_to(*point)
            path.close()
            color = Gdk.RGBA()
            color.red, color.green, color.blue, color.alpha = 0.66, 0.01, 0.16, alpha
            snapshot.append_fill(path.to_path(), Gsk.FillRule.WINDING, color)


def keep_recent(path, size=400_000):
    """Every run is kept, so a problem can be read after the next play. Only the newest part stays."""
    try:
        if path.stat().st_size > size:
            path.write_bytes(path.read_bytes()[-size // 2:])
    except FileNotFoundError:
        pass


class Engine:
    """Runs engine.py and hands its events to the window, on the window's thread."""

    def __init__(self, on_event, on_end, remember=False):
        env = os.environ | {"PYTHONPATH": str(config.ROOT / "src"), "POMBA_REMEMBER": "1" if remember else ""}
        self.log = config.HOME / "runs.log"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        keep_recent(self.log)
        ours, theirs = config.wire()
        with open(os.open(self.log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a") as log:
            log.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} play\n")
            log.flush()
            self.process = subprocess.Popen(
                [str(config.VENVS / "app/bin/python"), "-u", "-m", "pombagira.engine"], env=env,
                stdin=theirs, stdout=theirs, stderr=log, start_new_session=True)
        theirs.close()
        self.events = ours.makefile("r", encoding="utf-8")
        self.orders = ours.makefile("w", encoding="utf-8")
        ours.close()     # the two files keep the socket open
        self.on_event, self.on_end = on_event, on_end
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.events:
            GLib.idle_add(self.on_event, json.loads(line))
        self.process.wait()
        GLib.idle_add(self.on_end)

    def send(self, order, **more):
        try:
            self.orders.write(json.dumps({"do": order} | more) + "\n")
            self.orders.flush()
        except (BrokenPipeError, ConnectionError, ValueError):
            pass

    def quit(self):
        self.send("quit")
        threading.Thread(target=self._make_sure, daemon=True).start()

    def _make_sure(self):
        try:
            self.process.wait(14)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(self.process.pid, signal.SIGKILL)   # whatever is left of our own group
        except ProcessLookupError:
            pass


class Job:
    """A script in the background. `on_end(ok, last words)` runs on the window's thread, and so does
    `on_line(line)` for each line it prints, when given."""

    def __init__(self, command, on_end, on_line=None):
        self.cancelled = False
        self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if on_line else subprocess.DEVNULL,
                                        stderr=subprocess.STDOUT if on_line else subprocess.PIPE, text=True, errors="replace",
                                        start_new_session=True, env=DOWNLOADS)

        def wait():
            words = error = ""
            for line in self.process.stdout if on_line else self.process.stderr:
                words = line.strip() or words
                if not error and words.lower().startswith("error:"):
                    error = words      # uv explains an error in more lines after it
                if on_line:
                    GLib.idle_add(lambda text=line.rstrip("\n"): on_line(text) and False)
            ok = self.process.wait() == 0
            GLib.idle_add(on_end, ok, (error or words).split("\r")[-1])
        threading.Thread(target=wait, daemon=True).start()

    def cancel(self):
        self.cancelled = True
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


class Status(Gtk.Stack):
    """The end of a row: installed, a button to start, or the progress with a way to stop."""

    def __init__(self, button, stop):
        super().__init__(valign=Gtk.Align.CENTER, hhomogeneous=False, vhomogeneous=False)
        ready = Gtk.Image(icon_name="object-select-symbolic", css_classes=["ready"], tooltip_text=tr("Installed", "Instalado"))
        self.button = Gtk.Button(label=button)
        self.button.connect("clicked", lambda _b: self.start())
        going = Gtk.Box(spacing=8)
        self.bar = Gtk.ProgressBar(valign=Gtk.Align.CENTER, width_request=90)
        self.percent = Gtk.Label(css_classes=["numeric", "caption"], width_chars=4)
        halt = Gtk.Button(icon_name="process-stop-symbolic", css_classes=["flat", "circular"], tooltip_text=stop)
        halt.connect("clicked", lambda _b: self.halt())
        for child in (self.bar, self.percent, halt):
            going.append(child)
        self.add_named(ready, "ready")
        self.add_named(self.button, "missing")
        self.add_named(going, "going")

    def fill(self, fraction):
        self.bar.set_fraction(min(1.0, fraction))
        self.percent.set_label(f"{min(100, int(100 * fraction))}%")


class ModelStatus(Status):
    """One model. Its row says how much has arrived."""

    installed = False

    def __init__(self, name, window):
        super().__init__(tr("Download", "Baixar"), tr("Pause the download", "Pausar o download"))
        self.name, self.window, self.job, self.timer, self.have, self.total = name, window, None, 0, 0, 0

    def update(self, have, total):
        self.have, self.total, self.installed = have, total, have >= total
        self.fill(have / total)
        if not self.job:
            self.button.set_label(tr("Download", "Baixar") if not have else tr("Resume", "Continuar"))
            self.set_visible_child_name("ready" if self.installed else "missing")

    @property
    def news(self):
        """What the row says while it downloads, else ''."""
        if not self.job or not self.total:
            return ""
        if self.total - self.have < 100:      # the script holds back a byte of each file it has not checked
            return tr("Checking the files…", "Conferindo os arquivos…")
        return tr(f"Downloading: {size(self.have)} of {size(self.total)}", f"Baixando: {size(self.have)} de {size(self.total)}")

    def start(self):
        self.job = Job([str(SCRIPTS / "download-models.sh"), self.name], self.ended)
        self.set_visible_child_name("going")
        self.timer = GLib.timeout_add(1000, self.window.refresh_models)
        self.window.refresh()

    def halt(self):
        self.window.queue.clear()
        if self.job:
            self.job.cancel()

    def ended(self, ok, words):
        GLib.source_remove(self.timer)
        cancelled, self.job = self.job.cancelled, None
        if not ok:
            self.window.queue.clear()
            if not cancelled:
                self.window.toast(words.removeprefix("Error: ") or tr("The download stopped", "O download parou"))
        self.window.refresh_models()
        self.window.next_download()


class PackagesStatus(Status):
    """The programs the models run on. Its row names what is being downloaded or installed."""

    NAMES = {"uv": ("package installer", "instalador de pacotes"), "python": ("Python 3.13", "Python 3.13"),
             "dexter": ("Dexter, for the mouse", "Dexter, para o mouse"),
             "dexter-server": ("packages for the mouse", "pacotes do mouse"),
             "app": ("packages for the screen and keyboard", "pacotes da tela e do teclado"),
             "speech": ("packages for speech", "pacotes da fala"),
             "extension": ("GNOME extension", "extensão do GNOME")}

    def __init__(self, window):
        super().__init__(tr("Install", "Instalar"), tr("Pause the installation", "Pausar a instalação"))
        self.window = window

    def start(self):
        self.window.install()

    def halt(self):
        if self.window.setup_job:
            self.window.setup_job.cancel()

    @staticmethod
    def news(progress):
        step = tr(*PackagesStatus.NAMES.get(progress.step, ("starting", "começando")))
        if progress.package:
            return tr(f"Downloading {step}: {progress.package}, {size(progress.got)} of {size(progress.total)}",
                      f"Baixando {step}: {progress.package}, {size(progress.got)} de {size(progress.total)}")
        return tr(f"Installing {step}…", f"Instalando {step}…")


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Pombagira", default_width=480, default_height=840,
                         width_request=360, height_request=480)
        self.settings = config.load()
        self.engine, self.state, self.closing = None, "setup", False
        self.queue, self.progress, self.setup_timer = [], None, 0      # models to download next, the installation
        self.setup_error = ""
        self.setup_job, self.quiet, self.turn, self.trouble = None, False, None, ""
        self.session, self.session_rows = None, []
        self.why, self.fix, self.bridge_state, self.shell = "", None, "missing", ""
        self.gnome_asks, self.no_stand_in = False, False      # GNOME's own dialog is open; it came to nothing

        self.banner = Adw.Banner()
        self.banner.connect("button-clicked", lambda _b: self.banner_action())
        self.rose = Rose()
        self.logo = Gtk.Image(icon_name=config.APP_ID, pixel_size=104)    # the play button is the app's logo
        self.play = Gtk.Button(child=self.logo, css_classes=["play", "logo"],
                               halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.play.set_cursor(Gdk.Cursor.new_from_name("pointer"))   # the hand: it reads as a button, not a picture
        self.play.connect("clicked", lambda _b: self.play_or_stop())
        orb = Gtk.Overlay(child=self.rose)
        orb.add_overlay(self.play)
        self.headline = Gtk.Label(css_classes=["headline"], wrap=True, justify=Gtk.Justification.CENTER, lines=3,
                                  ellipsize=Pango.EllipsizeMode.END, max_width_chars=34)
        self.caption = Gtk.Label(css_classes=["dim-label"], wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=46)
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_bottom=18, margin_start=18, margin_end=18)
        for child in (orb, self.headline, self.caption):
            hero.append(child)

        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vhomogeneous=False, overflow=Gtk.Overflow.VISIBLE)
        self.pages.add_named(self.build_setup(), "setup")
        self.pages.add_named(self.build_loading(), "loading")
        self.pages.add_named(self.build_live(), "live")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(hero)
        body.append(self.pages)
        clamp = Adw.Clamp(child=body, maximum_size=560, margin_start=14, margin_end=14, margin_bottom=20)
        self.scroll = Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        self.views = Adw.ViewStack()
        self.views.add_titled_with_icon(self.scroll, "home", tr("Assistant", "Assistente"), "audio-input-microphone-symbolic")
        self.views.add_titled_with_icon(self.build_routines(), "routines", tr("Routines", "Rotinas"), "view-list-bullet-symbolic")
        self.views.add_titled_with_icon(self.build_costs(), "costs", tr("Costs", "Custos"), "accessories-calculator-symbolic")
        self.views.connect("notify::visible-child", lambda *_: (self.refresh_costs(), self.refresh_routines()))
        self.toasts = Adw.ToastOverlay(child=self.views)
        view = Adw.ToolbarView(content=self.toasts)
        header = Adw.HeaderBar()
        header.set_title_widget(Adw.ViewSwitcher(stack=self.views, policy=Adw.ViewSwitcherPolicy.WIDE))
        view.add_top_bar(header)
        view.add_top_bar(self.banner)
        self.set_content(view)
        self.connect("close-request", self.on_close)
        self.connect("notify::is-active", lambda *_: self.is_active() and self.state == "setup" and self.refresh())
        self.refresh_models()
        self.refresh_costs()
        self.set_state("setup")

    # ---- pages

    def build_setup(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        brain = self.settings["brain"]
        self.installation = Adw.PreferencesGroup(title=tr("Installation", "Instalação"), visible=False)
        self.packages = PackagesStatus(self)
        self.packages_row = Adw.ActionRow(title=tr("Packages", "Pacotes"), subtitle_lines=2)
        self.packages_row.add_suffix(self.packages)
        self.installation.add(self.packages_row)
        models = Adw.PreferencesGroup(title=tr("Models", "Modelos"))
        names = [f"{name}, {tr(en, pt)}" for _id, name, en, pt, _e, _p in PLANNERS]
        self.planner = Adw.ComboRow(title=tr("Thinking", "Raciocínio"), subtitle="Online",
                                    model=Gtk.StringList.new(names + [tr("Another server…", "Outro servidor…")]))
        ids = [p[0] for p in PLANNERS]
        ours = brain["base_url"] == OPENAI and brain["model"] in ids
        self.planner.set_selected(ids.index(brain["model"]) if ours else OTHER)
        self.address = Adw.EntryRow(title=tr("Server address", "Endereço do servidor"), show_apply_button=True,
                                    text="http://localhost:11434/v1" if ours else brain["base_url"])
        self.model = Adw.EntryRow(title=tr("Model name", "Nome do modelo"), show_apply_button=True,
                                  text="" if ours else brain["model"])
        self.key = Adw.PasswordEntryRow(show_apply_button=True)
        self.fast = Adw.SwitchRow(title=tr("Fast mode", "Modo rápido"), active=brain["tier"] == "priority",
                                  subtitle=tr("Steadier speed, twice the price", "Velocidade mais estável, dobro do preço"))
        self.gpu = config.nvidia()
        self.speech = ModelStatus("speech", self)
        speech = Adw.ActionRow(title=tr("Speech", "Fala"))
        self.speech_about = (tr("Nemotron 3.5, on this computer, 2.6 GB",
                                "Nemotron 3.5, neste computador, 2,6 GB") if self.gpu else
                             tr("Nemotron 3.5, on this computer's processor (no NVIDIA card: a little slower), 2.6 GB",
                                "Nemotron 3.5, no processador deste computador (sem placa NVIDIA: um pouco mais lenta), 2,6 GB"))
        speech.add_suffix(self.speech)
        self.dexter = ModelStatus("dexter", self)
        mouse = Adw.ActionRow(title="Mouse")
        self.mouse_about = (tr("Dexter 0.8B, on this computer, 4.5 GB", "Dexter 0.8B, neste computador, 4,5 GB") if self.gpu else
                            tr("Needs an NVIDIA graphics card. Without it, clicks go by the names on the screen",
                               "Precisa de uma placa de vídeo NVIDIA. Sem ela, os cliques são pelos nomes na tela"))
        self.mouse_on = Gtk.Switch(valign=Gtk.Align.CENTER, active=self.settings["mouse_model"] and self.gpu,
                                   sensitive=self.gpu, tooltip_text=tr("Use this model", "Usar este modelo"))
        self.dexter.set_visible(self.gpu)
        mouse.add_suffix(self.dexter)
        mouse.add_suffix(self.mouse_on)
        self.speech_row, self.mouse_row = speech, mouse
        for row in (self.planner, self.address, self.model, self.key, self.fast, speech, mouse):
            models.add(row)

        voice = Adw.PreferencesGroup(title=tr("Voice", "Voz"))
        self.language = Adw.ComboRow(title=tr("You speak", "Você fala"), model=Gtk.StringList.new(
            [tr("Any language", "Qualquer idioma"), "Português", "English"]))
        self.language.set_selected(LANGUAGES.index(self.settings["language"]) if self.settings["language"] in LANGUAGES else 0)
        self.language.set_subtitle(tr("Choosing one is more accurate", "Escolher um é mais preciso"))
        voice.add(self.language)
        self.silence = Adw.ComboRow(title=tr("Pause after silence", "Pausar após silêncio"), model=Gtk.StringList.new(
            [tr("30 seconds", "30 segundos"), tr("5 minutes", "5 minutos"), tr("30 minutes", "30 minutos"), tr("Never", "Nunca")]))
        idle = self.settings["idle_seconds"]
        self.silence.set_selected(SILENCES.index(idle) if idle in SILENCES else 1)
        voice.add(self.silence)
        self.screens = Adw.PreferencesGroup(title=tr("Screens", "Telas"))
        self.screens_row = Adw.ActionRow(title=tr("Which screen is which", "Qual tela é qual"))
        show = Gtk.Button(label=tr("Show numbers", "Mostrar números"), valign=Gtk.Align.CENTER)
        show.connect("clicked", lambda _b: self.show_screens())
        self.screens_row.add_suffix(show)
        self.screens.add(self.screens_row)
        monitors = Gdk.Display.get_default().get_monitors()
        monitors.connect("items-changed", lambda *_: self.count_screens())
        page.append(self.installation)
        page.append(models)
        page.append(voice)
        page.append(self.screens)
        self.count_screens()

        self.planner.connect("notify::selected", lambda *_: self.changed())
        self.language.connect("notify::selected", lambda *_: self.changed())
        self.silence.connect("notify::selected", lambda *_: self.changed())
        self.fast.connect("notify::active", lambda *_: self.changed())
        self.mouse_on.connect("notify::active", lambda *_: self.changed())
        self.address.connect("apply", lambda _r: self.changed())
        self.model.connect("apply", lambda _r: self.changed())
        self.key.connect("apply", lambda _r: self.save_key())
        return page

    def build_loading(self):
        group = Adw.PreferencesGroup()
        self.steps = {}
        for name, title in (("planner", tr("Thinking model", "Modelo de raciocínio")),
                            ("screen", tr("Your screen", "Sua tela")),
                            ("speech", tr("Speech model", "Modelo de fala"))):
            row = Adw.ActionRow(title=title)
            mark = Gtk.Stack(valign=Gtk.Align.CENTER)
            mark.add_named(Adw.Spinner(), "wait")
            mark.add_named(Gtk.Image(icon_name="object-select-symbolic", css_classes=["ready"]), "ok")
            mark.add_named(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]), "fail")
            row.add_suffix(mark)
            group.add(row)
            self.steps[name] = (row, mark)
        return group

    def build_live(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        self.later = Gtk.Label(css_classes=["dim-label", "caption"], visible=False,
                               label=tr("The mouse model is still loading. Everything else is ready.",
                                        "O modelo do mouse ainda está carregando. O resto está pronto."))
        page.append(self.later)
        self.deaf = Gtk.Label(css_classes=["warning"], visible=False, wrap=True, justify=Gtk.Justification.CENTER,
                              label=tr("I hear almost nothing. Check the microphone in Settings, Sound.",
                                       "Quase não ouço nada. Verifique o microfone em Configurações, Som."))
        page.append(self.deaf)
        self.turns = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, visible=False)
        self.total = Gtk.Button(css_classes=["flat", "numeric"], halign=Gtk.Align.CENTER, visible=False,
                                tooltip_text=tr("Show the costs", "Mostrar os custos"))
        self.total.connect("clicked", lambda _b: self.views.set_visible_child_name("costs"))
        page.append(self.total)
        page.append(self.turns)
        ideas = Adw.PreferencesGroup(title=tr("Try saying", "Experimente dizer"))
        for en, pt in TRY:
            row = Adw.ActionRow(title=tr(en, pt), use_markup=False)
            ideas.add(row)
        self.sample = Gtk.Button(label=tr("Create photo", "Criar foto"), valign=Gtk.Align.CENTER,
                                 tooltip_text=tr("Creates beach.jpg and an empty Trip folder in your Pictures",
                                                 "Cria beach.jpg e uma pasta Trip vazia nas suas Imagens"))
        self.sample.connect("clicked", lambda _b: self.create_sample())
        row.add_suffix(self.sample)
        page.append(ideas)
        self.listening = False
        return page

    def build_routines(self):
        page = Adw.PreferencesPage()
        self.routine_group = Adw.PreferencesGroup(title=tr("Routines", "Rotinas"), description=tr(
            'Arrange your windows and say "save this layout as work". After any request you can also say '
            '"save this as a routine called mornings". Then "run work".',
            'Arrume as janelas e diga "salva esse layout como trabalho". Depois de qualquer pedido, também dá para '
            'dizer "guarda isso como rotina manhã". Depois, "roda o trabalho".'))
        page.add(self.routine_group)
        self.no_routines = Adw.ActionRow(title=tr("No routines yet", "Nenhuma rotina ainda"), css_classes=["dim-label"])
        self.routine_group.add(self.no_routines)
        self.routine_rows = []
        try:      # a routine saved by voice shows up here at once
            self.routines_watch = Gio.File.new_for_path(str(routines.FILE)).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.routines_watch.connect("changed", lambda *_: self.refresh_routines())
        except GLib.Error:
            self.routines_watch = None
        self.refresh_routines()
        return page

    def refresh_routines(self):
        for row in self.routine_rows:
            self.routine_group.remove(row)
        self.routine_rows = []
        live = self.state == "live"
        table = routines.load()
        self.no_routines.set_visible(not table)
        for name, steps in table.items():
            count = len(steps)
            row = Adw.ExpanderRow(title=GLib.markup_escape_text(name),
                                  subtitle=tr(f"{count} step{'s' * (count != 1)}", f"{count} passo{'s' * (count != 1)}"))
            run = Gtk.Button(icon_name="media-playback-start-symbolic", css_classes=["flat"], valign=Gtk.Align.CENTER,
                             sensitive=live, tooltip_text=tr("Run", "Rodar") if live else tr("Press play first", "Aperte o play antes"))
            run.connect("clicked", lambda _b, n=name: self.run_routine(n))
            drop = Gtk.Button(icon_name="user-trash-symbolic", css_classes=["flat"], valign=Gtk.Align.CENTER,
                              tooltip_text=tr("Delete", "Apagar"))
            drop.connect("clicked", lambda _b, n=name: self.delete_routine(n))
            row.add_suffix(run)
            row.add_suffix(drop)
            for step in steps:
                row.add_row(Adw.ActionRow(title=GLib.markup_escape_text(step), title_lines=0))
            self.routine_group.add(row)
            self.routine_rows.append(row)

    def run_routine(self, name):
        if self.state != "live" or not self.engine:
            return
        self.engine.send("run", text=tr(f"run routine {name}", f"roda a rotina {name}"))
        self.views.set_visible_child_name("home")

    def delete_routine(self, name):
        dialog = Adw.AlertDialog(heading=tr(f'Delete "{name}"?', f'Apagar "{name}"?'),
                                 body=tr("Its steps are lost.", "Os passos dela se perdem."))
        dialog.add_response("cancel", tr("Cancel", "Cancelar"))
        dialog.add_response("delete", tr("Delete", "Apagar"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("cancel")

        def answered(_dialog, response):
            if response == "delete":
                routines.remove(name)
                self.refresh_routines()
        dialog.connect("response", answered)
        dialog.present(self)

    def build_costs(self):
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title=tr("Spending", "Gasto"), description=tr(
            "Tokens used × price of the model. A request stopped midway can cost a little more than shown.",
            "Tokens usados × preço do modelo. Um pedido interrompido pode custar um pouco mais do que aparece."))
        self.cost_rows = {}
        for key, title in (("session", tr("Current session", "Sessão atual")), ("today", tr("Today", "Hoje")),
                           ("month", tr("This month", "Este mês")), ("total", "Total")):
            row, number = Adw.ActionRow(title=title), Gtk.Label(css_classes=["title-3", "numeric"])
            row.add_suffix(number)
            group.add(row)
            self.cost_rows[key] = (row, number)
        page.add(group)
        self.sessions = Adw.PreferencesGroup(title=tr("By session", "Por sessão"))
        page.add(self.sessions)
        prices = Adw.PreferencesGroup(title=tr("Price", "Preço"), description="developers.openai.com/api/docs/pricing")
        self.price = Adw.ActionRow(use_markup=False)
        prices.add(self.price)
        page.add(prices)
        return page

    def refresh_costs(self):
        try:
            sums, sessions = spending.summary(self.session), spending.sessions()
        except (sqlite3.Error, OSError) as e:
            print(f"spending: {e}", file=sys.stderr)
            return
        for key, (row, number) in self.cost_rows.items():
            number.set_label(price_of(sums[key]))
            row.set_subtitle(usage_of(sums[key]))
        ours = sums["session"]
        self.total.set_visible(ours["calls"] > 0)
        self.total.set_label(tr("This session: ", "Nesta sessão: ") + f"{short(ours['input'] + ours['output'])} tokens · {price_of(ours)}")
        for row in self.session_rows:
            self.sessions.remove(row)
        self.session_rows = []
        for one in sessions:
            begin, end = datetime.fromtimestamp(one["from"]), datetime.fromtimestamp(one["to"])
            now = tr("  (current)", "  (atual)") if one["id"] == self.session else ""
            row = Adw.ActionRow(title=f"{begin:%d/%m %H:%M} → {end:%H:%M}{now}", subtitle=usage_of(one))
            row.add_suffix(Gtk.Label(label=price_of(one), css_classes=["numeric"]))
            self.session_rows.append(row)
        if not sessions:
            self.session_rows.append(Adw.ActionRow(title=tr("Nothing spent yet", "Nenhum gasto ainda")))
        for row in self.session_rows:
            self.sessions.add(row)
        brain = self.settings["brain"]
        price, factor = PRICES.get(brain["model"]), 2 if brain["tier"] == "priority" else 1
        self.price.set_title(brain["model"] or tr("Another server", "Outro servidor"))
        if price:
            new, cached, out = (f"${p * factor:.2f}" for p in price)
            self.price.set_subtitle(tr(f"Per million tokens: {new} in, {cached} repeated, {out} out",
                                       f"Por milhão de tokens: {new} entrada, {cached} repetidos, {out} saída")
                                    + (tr(" (Fast mode)", " (Modo rápido)") if factor == 2 else ""))
        else:
            self.price.set_subtitle(tr("Price unknown, only tokens are counted", "Preço desconhecido, só os tokens são contados"))

    # ---- settings

    def custom(self):
        return self.planner.get_selected() == OTHER

    def key_name(self):
        return SERVER_KEY if self.custom() else "OPENAI_API_KEY"

    def changed(self):
        """Saves every change at once, so there is no Save button to forget."""
        if self.quiet:
            return
        brain = self.settings["brain"]
        if self.custom():
            brain |= {"api": "chat", "base_url": self.address.get_text().strip(), "model": self.model.get_text().strip(),
                      "tier": "", "effort": "", "key_env": SERVER_KEY}
        else:
            model = PLANNERS[self.planner.get_selected()][0]
            brain |= {"api": "responses", "base_url": OPENAI, "model": model, "effort": EFFORT[model],
                      "tier": "priority" if self.fast.get_active() else "default", "key_env": "OPENAI_API_KEY"}
        self.settings["language"] = LANGUAGES[self.language.get_selected()]
        self.settings["idle_seconds"] = SILENCES[self.silence.get_selected()]
        if self.gpu:      # without a card the switch is off, but the choice is kept for when there is one
            self.settings["mouse_model"] = self.mouse_on.get_active()
        config.save(self.settings)
        self.trouble = ""
        self.refresh()
        self.refresh_costs()

    def count_screens(self):
        count = Gdk.Display.get_default().get_monitors().get_n_items()
        self.screens.set_visible(count > 1)
        self.screens_row.set_subtitle(tr(f"{count} screens, counted from the left. Say: open the browser on screen 2",
                                         f"{count} telas, contadas da esquerda. Diga: abre o navegador na tela 2"))

    def show_screens(self):
        if self.bridge_state == "standin":
            self.toast(tr("The numbers can show after your next login", "Os números aparecem depois do seu próximo login"))
            return

        def done(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error as e:
                self.toast(tr("Update the GNOME extension first", "Atualize a extensão do GNOME antes")
                           if "UnknownMethod" in e.message else
                           tr("The GNOME extension is not running", "A extensão do GNOME não está rodando"))
        Gio.bus_get_sync(Gio.BusType.SESSION).call(
            "local.pombagira.Bridge", "/local/pombagira/Bridge", "local.pombagira.Bridge", "ShowScreens",
            None, GLib.VariantType("(s)"), Gio.DBusCallFlags.NO_AUTO_START, 3000, None, done)

    def save_key(self):
        value = self.key.get_text().strip()
        if not value:
            return
        config.save_secret(self.key_name(), value)
        self.key.set_text("")
        self.trouble = ""
        self.toast(tr("Key saved on this computer", "Chave salva neste computador"))
        self.refresh()

    # ---- what is missing

    def extension(self):
        """'ok', 'standin' (Window Control does its work until the next login), 'old' (GNOME finds the new one at the next
        login), 'outdated' (an older copy is installed), 'missing', or 'unsupported' (this GNOME is not one the extension is
        made for: no log out helps)."""
        name = config.EXTENSION.name
        try:
            self.shell = Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
                "org.gnome.Shell", "/org/gnome/Shell", "org.freedesktop.DBus.Properties", "Get",
                GLib.Variant("(ss)", ("org.gnome.Shell", "ShellVersion")), GLib.VariantType("(v)"),
                Gio.DBusCallFlags.NONE, 1500).unpack()[0]
        except GLib.Error:
            self.shell = ""
        if self.shell and not config.shell_supported(self.shell):
            return "unsupported"
        # The user's copy wins over the one the package puts in the system, as in GNOME itself.
        folders = [Path(d) / "gnome-shell/extensions" / name for d in (GLib.get_user_data_dir(), *GLib.get_system_data_dirs())]
        folder = next((f for f in folders if (f / "extension.js").exists()), folders[0])
        try:
            wanted = json.loads((config.EXTENSION / "metadata.json").read_text())["version"]
            on_disk = json.loads((folder / "metadata.json").read_text())["version"]
        except (OSError, ValueError, KeyError):
            on_disk = wanted = 0
        if on_disk < wanted:      # logging out would only load the old copy again
            return "outdated" if (folder / "extension.js").exists() else "missing"
        try:
            version = Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
                "local.pombagira.Bridge", "/local/pombagira/Bridge", "local.pombagira.Bridge", "Version",
                None, GLib.VariantType("(u)"), Gio.DBusCallFlags.NO_AUTO_START, 1500).unpack()[0]
            return "ok" if version >= wanted else "old"
        except GLib.Error as e:
            if "UnknownMethod" in e.message:
                return "old"
        installed = (folder / "extension.js").exists()
        enabled = name in Gio.Settings.new("org.gnome.shell").get_strv("enabled-extensions")
        if not (installed and enabled):
            return "missing"
        return "standin" if self.gnome("GetExtensionInfo", config.STAND_IN).get("state") == ACTIVE else "old"

    def gnome(self, method, uuid):
        """What GNOME answers about one extension. Empty when it does not know it."""
        try:
            return Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
                *EXTENSIONS, method, GLib.Variant("(s)", (uuid,)), None, Gio.DBusCallFlags.NONE, 3000).unpack()[0]
        except GLib.Error:
            return {}

    def add_stand_in(self):
        """GNOME finds our extension only at the next login. Those it installs itself from extensions.gnome.org run at once,
        so Window Control does the work until then. GNOME asks the person first, in a dialog of its own."""
        def ended(added):
            self.gnome_asks = False
            self.no_stand_in = not added or self.extension() == "old"
            self.refresh()

        def done(bus, result):
            try:
                answer = bus.call_finish(result).unpack()[0]
            except GLib.Error as e:
                answer = e.message.split(": ", 1)[-1]
                self.toast(tr("GNOME could not install Window Control: ", "O GNOME não conseguiu instalar o Window Control: ") + answer)
            if answer == "successful":
                GLib.timeout_add_seconds(1, lambda: ended(True) and False)      # it needs a moment to start
            else:
                config.STAND_IN_MARK.unlink(missing_ok=True)
                ended(False)
        config.STAND_IN_MARK.parent.mkdir(parents=True, exist_ok=True)
        there = self.gnome("GetExtensionInfo", config.STAND_IN)
        if there:
            if there.get("state") != ACTIVE and not config.STAND_IN_MARK.exists():
                config.STAND_IN_MARK.write_text("off")      # the person's own, which they had turned off
            self.gnome("EnableExtension", config.STAND_IN)
            GLib.timeout_add_seconds(1, lambda: ended(True) and False)
            return
        config.STAND_IN_MARK.touch()        # before the answer: closing this window must not leave the extension behind
        self.gnome_asks = True
        Gio.bus_get_sync(Gio.BusType.SESSION).call(
            *EXTENSIONS, "InstallRemoteExtension", GLib.Variant("(s)", (config.STAND_IN,)), None, Gio.DBusCallFlags.NONE,
            GLib.MAXINT, None, done)        # as long as the person takes to answer
        self.refresh()

    def programs(self):
        need = ["app/bin/python", "speech/bin/python"] + (["dexter-server/bin/dexter-server"] if self.mouse_on.get_active() else [])
        whole = not (config.VENVS / ".installing").exists()      # a stopped installation leaves this behind
        return whole and all((config.VENVS / n).exists() for n in need) and not config.moved()

    def refresh_models(self):
        def look():
            out = subprocess.run([str(SCRIPTS / "download-models.sh"), "--status"], capture_output=True, text=True,
                                 env=DOWNLOADS).stdout
            GLib.idle_add(show, out)

        def show(out):
            for line in out.splitlines():
                name, have, total = line.split()
                (self.speech if name == "speech" else self.dexter).update(int(have), int(total))
            self.refresh()
        threading.Thread(target=look, daemon=True).start()
        return GLib.SOURCE_CONTINUE

    def refresh(self):
        custom, has_key = self.custom(), bool(config.secret(self.key_name()))
        self.address.set_visible(custom)
        self.model.set_visible(custom)
        self.fast.set_visible(not custom)
        self.planner.set_subtitle(tr("On the server you choose", "No servidor que você escolher") if custom else "Online")
        name = tr("Server key, if it needs one", "Chave do servidor, se precisar") if custom else tr("OpenAI key", "Chave da OpenAI")
        self.key.set_title(name + (tr(" (saved, type to replace)", " (salva, digite para trocar)") if has_key else ""))
        if self.state != "setup":
            return
        self.bridge_state = self.extension()
        programs = self.programs()
        self.show_installation(programs)
        busy = self.gnome_asks or self.setup_job or self.speech.job or self.dexter.job
        self.banner.set_revealed(not busy and (not programs or self.bridge_state not in ("ok", "standin")))
        if self.bridge_state == "unsupported":
            self.banner.set_title(tr(f"GNOME {self.shell} is not supported yet", f"O GNOME {self.shell} ainda não é suportado"))
            self.banner.set_button_label(None)
        elif not programs:
            self.banner.set_title(tr("One click installs everything it needs", "Um clique instala tudo o que falta"))
            self.banner.set_button_label(tr("Install", "Instalar"))
        elif self.bridge_state == "missing":
            self.banner.set_title(tr("The GNOME extension needs to be turned on", "A extensão do GNOME precisa ser ligada"))
            self.banner.set_button_label(tr("Turn On", "Ligar"))
        elif self.bridge_state == "outdated":
            self.banner.set_title(tr("Pombagira was updated: its GNOME extension needs updating too",
                                     "A Pombagira foi atualizada: a extensão do GNOME também precisa ser"))
            self.banner.set_button_label(tr("Update", "Atualizar"))
        elif self.bridge_state == "old" and not self.no_stand_in:
            self.banner.set_title(tr("Last step: GNOME asks to install Window Control. Press Install there",
                                     "Último passo: o GNOME pergunta se instala o Window Control. Aperte Instalar lá"))
            self.banner.set_button_label(tr("Turn On", "Ligar"))
        elif self.bridge_state == "old":
            self.banner.set_title(tr("Last step: log out once. GNOME only finds new extensions at login",
                                     "Último passo: saia da sessão uma vez. O GNOME só acha extensões novas ao entrar"))
            self.banner.set_button_label(tr("Log Out…", "Sair…"))
        # What is missing, and what pressing play does about it. The button never looks dead: it helps.
        fix = None
        versions = ", ".join(str(v) for v in config.shells())
        if self.gnome_asks:
            why = tr("Press Install in GNOME's window", "Aperte Instalar na janela do GNOME")
        elif self.setup_job:
            why = tr("Installing the packages…", "Instalando os pacotes…")
        elif self.bridge_state == "unsupported":
            why = tr(f"Pombagira works on GNOME {versions}. This computer has GNOME {self.shell}",
                     f"A Pombagira funciona no GNOME {versions}. Este computador tem o GNOME {self.shell}")
        elif not programs:
            why, fix = tr("Install the packages to begin", "Instale os pacotes para começar"), self.banner_action
        elif self.bridge_state == "missing":
            why, fix = tr("Turn on the GNOME extension to begin", "Ligue a extensão do GNOME para começar"), self.banner_action
        elif self.bridge_state == "outdated":
            why, fix = tr("Update the GNOME extension to begin", "Atualize a extensão do GNOME para começar"), self.banner_action
        elif self.speech.job:
            why = tr("Downloading the speech model…", "Baixando o modelo de fala…")
        elif self.dexter.job:
            why = tr("Downloading the mouse model…", "Baixando o modelo do mouse…")
        elif not self.speech.installed:
            why, fix = tr("Download the speech model to begin", "Baixe o modelo de fala para começar"), self.speech.button
        elif self.mouse_on.get_active() and not self.dexter.installed:
            why, fix = tr("Download the mouse model, or turn it off", "Baixe o modelo do mouse, ou desligue-o"), self.dexter.button
        elif custom and not (self.address.get_text().strip().startswith(("http://", "https://")) and self.model.get_text().strip()):
            why, fix = (tr("Fill in the server address and the model name", "Preencha o endereço do servidor e o nome do modelo"),
                        self.address)
        elif not custom and not has_key:
            why, fix = tr("Add your OpenAI key to begin", "Adicione sua chave da OpenAI para começar"), self.key
        elif self.bridge_state == "old":
            why, fix = (tr("Log out and back in, then press play", "Saia da sessão, entre de novo e aperte o play") if self.no_stand_in else
                        tr("One last step to begin", "Um último passo para começar")), self.banner_action
        else:
            why = ""
        self.why, self.fix = why, fix
        self.play.set_tooltip_text(why or tr("Play", "Começar"))
        self.headline.set_label(self.trouble or why or tr("Press play and talk", "Aperte o play e fale"))
        self.caption.set_visible(self.gnome_asks or not why and not self.trouble)
        about = tr("Pombagira opens apps, arranges windows, searches, writes and uses the mouse for you.",
                   "A Pombagira abre apps, organiza janelas, pesquisa, escreve e usa o mouse por você.")
        if self.gnome_asks:
            about = tr("Window Control moves the windows for Pombagira until your next login. Then Pombagira's own extension "
                       "takes over and removes it.", "O Window Control move as janelas para a Pombagira até o seu próximo login. "
                       "Aí a extensão da própria Pombagira assume e o remove.")
        elif self.bridge_state == "standin":
            about += "\n" + tr("Super+I and the other shortcuts start at your next login.",
                               "O Super+I e os outros atalhos começam no seu próximo login.")
        self.caption.set_label(about)

    def show_installation(self, programs):
        """The rows about what is on this computer. The models are grey until their packages are there."""
        self.installation.set_visible(not programs)
        self.packages.set_visible_child_name("going" if self.setup_job else "missing")
        self.packages.button.set_sensitive(self.bridge_state != "unsupported")
        stopped = (config.VENVS / ".installing").exists()
        self.packages.button.set_label(tr("Continue", "Continuar") if stopped else tr("Install", "Instalar"))
        if self.progress:
            self.packages.fill(self.progress.fraction)
            self.packages_row.set_subtitle(GLib.markup_escape_text(PackagesStatus.news(self.progress)))
        elif self.setup_error:
            self.packages_row.set_subtitle(GLib.markup_escape_text(tr("Stopped: ", "Parou: ") + self.setup_error))
        else:
            self.packages_row.set_subtitle(tr("Python and PyTorch, about 8 GB. The models come next",
                                              "Python e PyTorch, uns 8 GB. Os modelos vêm em seguida") if self.gpu else
                                           tr("Python and PyTorch, for speech. The speech model comes next",
                                              "Python e PyTorch, para a fala. O modelo de fala vem em seguida"))
        for row, status, about in ((self.speech_row, self.speech, self.speech_about), (self.mouse_row, self.dexter, self.mouse_about)):
            row.set_sensitive(programs)
            row.set_subtitle(status.news or about)

    def install(self):
        """Everything that is missing, in one go: packages, the GNOME extension, then the models."""
        if self.setup_job:
            return
        # Will ours only run after a login? Then ask now, while the person is here, and not after the downloads.
        if self.bridge_state in ("old", "outdated") or (self.bridge_state == "missing" and
                                                        not self.gnome("GetExtensionInfo", config.EXTENSION.name)):
            self.add_stand_in()
        command = f'"{SCRIPTS}/install-extension.sh"'
        self.queue, self.setup_error = [], ""
        log = config.HOME / "setup.log"      # what went wrong can be read, and sent, later
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("")

        def on_line(line):
            with log.open("a") as f:
                f.write(line + "\n")
            if self.progress:
                self.progress.feed(line)
        if not self.programs():
            command = f'"{SCRIPTS}/setup.sh" && echo "== extension: GNOME extension" && ' + command
            self.progress = Progress()
            self.setup_timer = GLib.timeout_add(500, lambda: self.show_installation(False) or GLib.SOURCE_CONTINUE)
            self.queue = [self.speech] + ([self.dexter] if self.mouse_on.get_active() else [])
        self.setup_job = Job(["bash", "-c", command], self.setup_ended, on_line)
        self.refresh()

    def next_download(self):
        while self.queue and self.state == "setup":
            status = self.queue.pop(0)
            if not status.installed and not status.job:
                status.start()
                return

    def banner_action(self):
        if self.bridge_state == "old" and self.programs():
            if not self.no_stand_in:
                self.add_stand_in()
                return
            Gio.bus_get_sync(Gio.BusType.SESSION).call(   # GNOME itself asks to confirm
                "org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager", "Logout",
                GLib.Variant("(u)", (0,)), None, Gio.DBusCallFlags.NONE, -1, None, None)
            return
        self.install()

    def setup_ended(self, ok, words):
        cancelled, self.setup_job, self.progress = self.setup_job.cancelled, None, None
        if self.setup_timer:
            GLib.source_remove(self.setup_timer)
            self.setup_timer = 0
        if not ok:
            self.queue.clear()
            if not cancelled:
                self.setup_error = re.sub("^error: ", "", words, flags=re.IGNORECASE) or tr("see setup.log", "veja o setup.log")
                self.toast(tr("The installation stopped. Details are in ~/.config/pombagira/setup.log",
                              "A instalação parou. Os detalhes estão em ~/.config/pombagira/setup.log"))
        self.refresh()
        self.next_download()
        for later in (1, 4):      # GNOME needs a moment to start the extension
            GLib.timeout_add_seconds(later, lambda: self.refresh() and False)

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text), timeout=6))

    # ---- play

    def set_state(self, state):
        self.state = state
        self.refresh_routines()      # a routine runs only while Pombagira is on
        # Until GNOME's Share, nothing listens or sees: the logo stays (a click cancels), not the stop square.
        self.set_button(state == "live", cancel=state == "loading")
        self.pages.set_visible_child_name("setup" if state in ("setup", "stopping") else state)
        self.pages.set_sensitive(state != "stopping")
        self.play.set_sensitive(state != "stopping")
        self.rose.set_mode("loading" if state == "loading" else "idle")
        self.caption.set_visible(True)
        self.scroll.get_vadjustment().set_value(0)
        if state == "setup":
            self.refresh()
        elif state == "stopping":
            self.headline.set_label(tr("Stopping…", "Parando…"))
            self.caption.set_label("")

    def set_button(self, running, cancel=False):
        """One button: play makes it listen, stop ends everything. While it starts, the logo cancels."""
        if running:
            self.play.set_icon_name("media-playback-stop-symbolic")
            self.play.remove_css_class("logo")
        else:
            self.play.set_child(self.logo)
            self.play.add_css_class("logo")
        name = tr("Stop", "Parar") if running else tr("Cancel", "Cancelar") if cancel else tr("Play", "Começar")
        self.play.set_tooltip_text(name)
        self.play.update_property([Gtk.AccessibleProperty.LABEL], [name])

    def play_or_stop(self, remember=False):
        if self.state == "live" and not self.listening:   # paused by the shortcut or by silence
            self.engine.send("listen")
            return
        if self.state in ("loading", "live"):
            self.set_state("stopping")
            self.engine.quit()
            return
        self.trouble = ""
        self.refresh()
        if self.state != "setup":
            return
        if self.why:
            self.present()
            if remember:          # the shortcut only shows what is missing; a log out or a download needs a click
                return
            if isinstance(self.fix, Gtk.Widget):
                self.fix.grab_focus()
                self.toast(self.why)
            elif self.fix:
                self.fix()
            else:
                self.toast(self.why)
            return
        for _row, mark in self.steps.values():
            mark.set_visible_child_name("wait")
        while (row := self.turns.get_first_child()):
            self.turns.remove(row)
        self.turns.set_visible(False)
        self.total.set_visible(False)
        self.turn = None
        self.sample.set_visible(not self.sample_files())
        self.banner.set_revealed(False)
        self.set_state("loading")
        self.headline.set_label(tr("Getting ready…", "Preparando…"))
        self.caption.set_label(tr("This takes a few seconds", "Isso leva alguns segundos"))
        self.engine = Engine(self.on_event, self.on_end, remember)

    def on_event(self, event):
        kind = event["event"]
        if kind == "fatal":
            self.trouble = self.explain(event["text"])
        elif self.state not in ("loading", "live"):
            return
        elif kind == "session":
            self.session = event["id"]
            self.refresh_costs()
        elif kind == "step":
            self.steps[event["id"]][1].set_visible_child_name(event["state"])
            if event["id"] == "screen":
                waiting = event["state"] == "wait"
                self.headline.set_label(tr("Choose your screen", "Escolha sua tela") if waiting else tr("Getting ready…", "Preparando…"))
                self.caption.set_label(tr('In GNOME\'s window: turn on "Allow Remote Interaction", click the monitor I should '
                                          "control, then press Share",
                                          'Na janela do GNOME: ligue "Permitir interação remota", clique no monitor que vou '
                                          "controlar e aperte Compartilhar")
                                       if waiting else tr("This takes a few seconds", "Isso leva alguns segundos"))
        elif kind == "mouse":
            self.later.set_visible(event["state"] == "wait")
            if event["state"] == "fail":
                self.toast(tr("The mouse model did not start. Everything else works.",
                              "O modelo do mouse não iniciou. O resto funciona."))
            elif event["state"] == "forgotten":
                self.toast(tr('The mouse is off this time. Keep "Remember This Selection" on when you share.',
                              'O mouse fica desligado desta vez. Deixe "Lembrar esta seleção" ligado ao compartilhar.'))
        elif kind == "ready":
            self.set_state("live")
            self.later.set_visible(False)
            self.set_listening(False)
        elif kind == "listening":
            self.set_listening(event["on"])
        elif kind == "pill" and self.state == "live":
            self.on_pill(event)
        elif kind == "request":
            self.add_turn(event["text"])
        elif kind == "result":
            self.finish_turn(event)

    def set_listening(self, on):
        self.listening = on
        self.loudest, self.since = 0.0, GLib.get_monotonic_time()
        self.deaf.set_visible(False)
        self.set_button(on)
        key = self.settings["talk_key"].replace("<", "").replace(">", "+").title()
        self.caption.set_label(tr("Move the mouse to stop me while I work. The shortcuts start at your next login.",
                                  "Mexa o mouse para me parar enquanto trabalho. Os atalhos começam no seu próximo login.")
                               if self.bridge_state == "standin" else
                               tr(f"{key} pauses or resumes. Esc stops everything.", f"{key} pausa ou continua. Esc para tudo."))
        self.rose.set_mode("listening" if on else "idle")
        self.headline.set_label(tr("I'm listening", "Estou ouvindo") if on else tr("Paused", "Em pausa"))

    def on_pill(self, event):
        state, text = event["state"], event["text"]
        if state == "listening":
            # A working microphone shows some sound within ten seconds, even in a quiet room with a person in it.
            self.loudest = max(self.loudest, event["level"])
            self.deaf.set_visible(self.loudest < 0.04 and GLib.get_monotonic_time() - self.since > 10e6)
            self.rose.level = event["level"]
            self.rose.set_mode("listening")
            self.headline.set_label(text if text and text != "Listening…" else tr("I'm listening", "Estou ouvindo"))
        elif state in ("thinking", "acting"):
            self.rose.set_mode("busy")
            if text:
                self.headline.set_label(text)
        elif state == "ask":
            self.rose.set_mode("idle")
            self.headline.set_label(text + "\n" + tr('Say "yes" or "no"', 'Diga "sim" ou "não"'))
        elif state in ("done", "error"):
            self.rose.set_mode("listening" if self.listening else "idle")
            self.headline.set_label(text)

    def add_turn(self, text):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, css_classes=["turn"])
        said = Gtk.Label(label=text, css_classes=["said"], xalign=0, wrap=True, selectable=False)
        answer = Gtk.Label(label=tr("Working…", "Fazendo…"), css_classes=["dim-label"], xalign=0, wrap=True)
        box.append(said)
        box.append(answer)
        self.turns.prepend(Gtk.ListBoxRow(child=box, activatable=False))
        while self.turns.get_row_at_index(30):
            self.turns.remove(self.turns.get_row_at_index(30))
        self.turns.set_visible(True)
        self.turn = answer

    def finish_turn(self, event):
        numbers = f"{event['seconds']:.1f} s" if event["seconds"] >= 0.1 else tr("instantly", "na hora")
        if event["tokens"]:
            numbers += f" · {short(event['tokens'])} tokens"
            numbers += f" · {usd(event['dollars'])}" if event["dollars"] is not None else ""
        if self.turn:
            self.turn.set_label(f"{event['text']}  ({numbers})")
            self.turn.set_css_classes(["dim-label"] if event["ok"] else ["error"])
            self.turn = None
        self.refresh_costs()

    def explain(self, problem):
        known = {
            "no-key": tr("Add your OpenAI key to begin", "Adicione sua chave da OpenAI para começar"),
            "bad-key": tr("The server refused the key. Type a new one below.", "O servidor recusou a chave. Digite uma nova abaixo."),
            "speech-failed": tr("The speech model did not start", "O modelo de fala não iniciou"),
            "switch-off": tr('"Allow Remote Interaction" was off, so I cannot control the screen. Press play and turn it on.',
                             '"Permitir interação remota" estava desligada, então não consigo controlar a tela. Aperte o play e ligue.'),
            "no-monitor": tr("Share was pressed before a monitor was clicked. Press play, click the monitor I should control, then Share.",
                             "Compartilhar foi apertado antes de clicar num monitor. Aperte o play, clique no monitor que vou controlar e depois em Compartilhar."),
            "share-cancelled": tr("No screen was chosen. Press play to choose one.", "Nenhuma tela foi escolhida. Aperte o play para escolher."),
            "share-failed": tr("GNOME could not share the screen. Press play to try again.",
                               "O GNOME não conseguiu compartilhar a tela. Aperte o play para tentar de novo."),
            "share-ended": tr("Screen sharing ended, so I stopped. Press play to start again.",
                              "O compartilhamento de tela terminou, então parei. Aperte o play para recomeçar."),
            "no-extension": tr("The GNOME extension is not running", "A extensão do GNOME não está ativa"),
            "old-extension": tr("Log out and back in, then press play", "Saia da sessão, entre de novo e aperte o play"),
            "not-allowed": tr("GNOME did not let Pombagira control the desktop. Press play yourself to start it.",
                              "O GNOME não deixou a Pombagira controlar a área de trabalho. Aperte o play você mesmo para começar."),
            "bridge-taken": tr("Another program took the GNOME extension's place. Log out and back in.",
                               "Outro programa tomou o lugar da extensão do GNOME. Saia da sessão e entre de novo."),
        }
        if problem.startswith("planner-offline"):
            return tr("Cannot reach the thinking model. Check the internet or the server address.",
                      "Não consigo acessar o modelo de raciocínio. Verifique a internet ou o endereço do servidor.")
        return known.get(problem) or problem

    def on_end(self):
        if self.state in ("loading", "live") and not self.trouble:
            self.trouble = tr(f"Pombagira stopped unexpectedly. Details are in {self.engine.log}",
                              f"A Pombagira parou de repente. Os detalhes estão em {self.engine.log}")
        self.engine = None
        if self.closing:
            self.get_application().quit()
        elif not self.get_visible():       # started by the shortcut, with no window
            if self.trouble:
                self.set_state("setup")
                self.present()
            else:
                app = self.get_application()
                self.on_close(self)
                self.destroy()       # close() does nothing to a window never shown
                app.quit()
        else:
            self.set_state("setup")

    def on_close(self, _window):
        for job in (self.speech.job, self.dexter.job, self.setup_job):
            if job:
                job.cancel()
        if not self.engine:
            return False
        if not self.closing:
            self.closing = True
            self.set_visible(False)
            self.state = "stopping"
            self.engine.quit()
            GLib.timeout_add_seconds(16, self.get_application().quit)
        return True

    # ---- sample files

    def sample_files(self):
        pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        return bool(pictures) and (Path(pictures) / "beach.jpg").exists() and (Path(pictures) / "Trip").is_dir()

    def create_sample(self):
        def ended(ok, words):
            self.sample.set_visible(not ok)
            self.toast(tr("Created beach.jpg and Trip in Pictures", "beach.jpg e Trip criados em Imagens") if ok else words)
        Job([str(SCRIPTS / "demo-files.sh")], ended)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=config.APP_ID)
        self.play_on_start = False

    def do_startup(self):
        Adw.Application.do_startup(self)
        style = Gtk.CssProvider()
        style.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(str(config.ROOT / "data" / "icons"))
        Gtk.Window.set_default_icon_name(config.APP_ID)
        desktop = Path(GLib.get_user_data_dir()) / "applications" / f"{config.APP_ID}.desktop"
        if desktop.exists() and f'"{config.ROOT}/scripts/pomba"' not in desktop.read_text():
            subprocess.Popen([str(SCRIPTS / "install-app.sh")], stdout=subprocess.DEVNULL)   # the folder moved: fix the icon
        play = Gio.SimpleAction.new("play", None)    # scripts/pomba --play: the global shortcut
        play.connect("activate", lambda *_: self.play())
        self.add_action(play)
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(number, lambda *_: GLib.idle_add(self.leave))

    def leave(self):
        window = self.get_active_window()
        window.close() if window else self.quit()
        return GLib.SOURCE_REMOVE

    def do_activate(self):
        if self.play_on_start:          # the shortcut: no window, only the pill
            self.play_on_start = False
            self.play()
            return
        window = (self.get_windows() or [None])[0] or Window(self)
        window.present()

    def play(self):
        """The shortcut: play or stop, without showing the window. GNOME's remembered choice skips its dialog."""
        window = (self.get_windows() or [None])[0]
        if window:
            window.play_or_stop(remember=True)
        else:
            window = Window(self)

            def start():
                window.play_or_stop(remember=True)
                if not window.engine:      # something is missing: the window says what
                    window.present()
                return GLib.SOURCE_REMOVE
            GLib.timeout_add(500, start)


def main():
    GLib.set_prgname(config.APP_ID)
    GLib.set_application_name("Pombagira")
    app = App()
    if "--play" in sys.argv[1:]:
        app.register(None)
        if app.get_is_remote():          # already open: the open window presses play
            app.activate_action("play", None)
            app.get_dbus_connection().flush_sync(None)   # the order must leave before this process does
            return 0
        app.play_on_start = True
    return app.run(sys.argv[:1])


if __name__ == "__main__":
    sys.exit(main())
