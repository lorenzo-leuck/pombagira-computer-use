// Desktop bridge: opens apps and places windows, with no mouse and no AI.
//
// Every method returns JSON. Failures come back as {"ok": false, "error": "..."}.
// Open and Place answer only when the result is visible, or after a timeout, so
// the caller can trust "ok" instead of guessing.
//
// Only one program may use it at a time: the one that claimed it (see Claim). Any program of
// this user can reach the session bus, so the claim is tied to something they cannot fake from
// there: the person's own click or key, seen here in GNOME Shell.

import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import GioUnix from 'gi://GioUnix';
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const BUS_NAME = 'local.pombagira.Bridge';
const OBJ_PATH = '/local/pombagira/Bridge';
const IFACE = `
<node>
  <interface name="local.pombagira.Bridge">
    <method name="Version"><arg type="u" direction="out"/></method>
    <method name="Claim"><arg type="s" direction="out"/></method>
    <method name="Release"><arg type="s" direction="out"/></method>
    <method name="Keep">
      <arg type="s" name="secret" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="Take"><arg type="s" direction="out"/></method>
    <method name="Context"><arg type="s" direction="out"/></method>
    <method name="Open">
      <arg type="s" name="app_id" direction="in"/>
      <arg type="b" name="new_window" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="Place">
      <arg type="u" name="window" direction="in"/>
      <arg type="s" name="slot" direction="in"/>
      <arg type="i" name="monitor" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="Act">
      <arg type="u" name="window" direction="in"/>
      <arg type="s" name="action" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="Pill">
      <arg type="s" name="state" direction="in"/>
      <arg type="s" name="text" direction="in"/>
      <arg type="s" name="detail" direction="in"/>
      <arg type="d" name="level" direction="in"/>
    </method>
    <method name="ShowScreens"><arg type="s" direction="out"/></method>
    <method name="Keys">
      <arg type="as" name="accelerators" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <signal name="Key"><arg type="s" name="accelerator"/></signal>
    <signal name="Started"><arg type="s" name="app_id"/></signal>
  </interface>
</node>`;

const VERSION = 4;
const IFACE_NAME = 'local.pombagira.Bridge';
const APP_DESKTOP = 'io.github.abc_codes.Pombagira.desktop';
const PLAY_KEY = '<Super>i';        // starts and stops Pombagira; held here so the press is known to be real
const CONSENT_KEYS = ['<Super>Return', 'Escape'];
const GESTURE_MS = 20000;           // a claim must follow the person's PLAY_KEY by at most this (a cold start)
const CLICK_MS = 8000;              // or a click or key in Pombagira's own window (it starts the engine at once)
const CONSENT_MS = 20000;
const MOST_KEYS = 6;
const MODIFIER = /<(Super|Control|Primary|Ctrl|Alt)>/;
const ACCELERATOR = /^(<[A-Za-z]+>)+[A-Za-z0-9_]+$/;
const DENIED = 'org.freedesktop.DBus.Error.AccessDenied';

// Survives the extension being turned off while the screen is locked, but not a log out. The
// secret outlives the program that kept it: the next start, by the person, takes it back.
const kept = {pid: 0, start: '', secret: ''};

const STAND_IN = 'window-control@carlo9890.github.io';
const LOADED = Date.now() / 1000;   // once per login
const SETTLE_SECONDS = 5;           // by then GNOME has started the other extensions too

const OPEN_TIMEOUT_MS = 20000;
const PLACE_TIMEOUT_MS = 1500;
const POLL_MS = 15;
const TOLERANCE_PX = 2;

// Fractions of the usable screen area: x, y, width, height.
const SLOTS = {
    left: [0, 0, 0.5, 1],
    right: [0.5, 0, 0.5, 1],
    top: [0, 0, 1, 0.5],
    bottom: [0, 0.5, 1, 0.5],
    center: [0.15, 0.1, 0.7, 0.8],
};

const DEFAULTS = {
    text: 'text/plain',
    browser: 'x-scheme-handler/https',
    files: 'inode/directory',
    video: 'video/mp4',
    music: 'audio/mpeg',
    image: 'image/png',
    pdf: 'application/pdf',
    mail: 'x-scheme-handler/mailto',
};

const nowMs = () => GLib.get_monotonic_time() / 1000;
// Event times (and so window user times) are milliseconds of the same clock, cut to 32 bits.
const eventAge = time => ((Math.floor(nowMs()) - time) % 2 ** 32 + 2 ** 32) % 2 ** 32;

Gio._promisify(Gio.DBusConnection.prototype, 'call');

function readProc(pid, file) {
    try {
        const [, bytes] = GLib.file_get_contents(`/proc/${pid}/${file}`);
        return new TextDecoder().decode(bytes);
    } catch {
        return null;
    }
}

// Parent pid and start time, from /proc/PID/stat. The name in brackets may hold spaces.
function procStat(pid) {
    const stat = readProc(pid, 'stat');
    if (!stat)
        return null;
    const fields = stat.slice(stat.lastIndexOf(')') + 2).split(' ');
    return {ppid: Number(fields[1]), start: fields[19]};
}

function ancestors(pid) {
    const chain = [];
    for (let at = pid; at > 1 && chain.length < 40;) {
        chain.push(at);
        at = procStat(at)?.ppid ?? 0;
    }
    return chain;
}

// Pombagira's own window, as far as a process can tell from outside.
function isPombagiraWindow(pid) {
    return (readProc(pid, 'cmdline') ?? '').split('\0').includes('pombagira.window');
}

// Why a process may not claim the bridge whatever the person does, or null.
function refusal(pid, label) {
    label = (label ?? '').replace(/\0+$/, '');
    if (label && label !== 'unconfined' && !label.endsWith('(unconfined)'))
        return `it runs confined (${label})`;
    const cgroup = readProc(pid, 'cgroup') ?? '';
    if (/app-flatpak-|\/snap\.|\.snap-/.test(cgroup) || readProc(pid, 'root/.flatpak-info') !== null)
        return 'it runs in a sandbox';
    if (!/^TracerPid:\s*0$/m.test(readProc(pid, 'status') ?? ''))
        return 'another program is tracing it';
    return null;
}

// The hidden test session keeps the old open door, so tests can watch the desktop. A real
// session never runs headless, and its environment cannot be changed from outside.
function testSession() {
    const args = (readProc('self', 'cmdline') ?? '').split('\0');
    return GLib.getenv('POMBA_TEST_SESSION') === '1' && args.includes('--headless');
}
const rectOf = r => ({x: r.x, y: r.y, w: r.width, h: r.height});

const SCREENS_MS = 3500;
const SCREEN_BADGE = 220;

// Screens counted from the left, the way the person sees them. Pombagira's "screen 2" means the same.
function screensFromLeft() {
    const monitors = Main.layoutManager.monitors;
    return monitors.map((_m, i) => i).sort((a, b) => monitors[a].x - monitors[b].x || monitors[a].y - monitors[b].y);
}

// A big number in the middle of each screen for a few seconds. It never takes focus or clicks.
class ScreenNumbers {
    constructor() {
        this._badges = [];
        this._hideId = 0;
    }

    show() {
        this.hide();
        const order = screensFromLeft();
        for (const [n, index] of order.entries()) {
            const m = Main.layoutManager.monitors[index];
            const badge = new St.Bin({style_class: 'pomba-screen', reactive: false, can_focus: false,
                width: SCREEN_BADGE, height: SCREEN_BADGE,
                child: new St.Label({style_class: 'pomba-screen-number', text: `${n + 1}`,
                    x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER})});
            Main.layoutManager.uiGroup.add_child(badge);
            badge.set_position(Math.round(m.x + (m.width - SCREEN_BADGE) / 2), Math.round(m.y + (m.height - SCREEN_BADGE) / 2));
            this._badges.push(badge);
        }
        this._hideId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SCREENS_MS, () => {
            this._hideId = 0;
            this.hide();
            return GLib.SOURCE_REMOVE;
        });
        return order.length;
    }

    hide() {
        if (this._hideId)
            GLib.source_remove(this._hideId);
        this._hideId = 0;
        for (const badge of this._badges.splice(0))
            badge.destroy();
    }
}

const PILL_STATES = ['listening', 'thinking', 'acting', 'ask', 'done', 'error'];
const PILL_HIDE_MS = {done: 2500, error: 5000};
const BARS = 5;

// Shows what was heard and what is happening. It never takes focus or clicks.
class Pill {
    constructor() {
        this._box = new St.BoxLayout({style_class: 'pomba-pill', reactive: false, can_focus: false,
            visible: false, opacity: 0});
        this._dot = new St.Widget({style_class: 'pomba-dot', y_align: Clutter.ActorAlign.CENTER});
        this._bars = new St.BoxLayout({style_class: 'pomba-bars', y_align: Clutter.ActorAlign.CENTER});
        for (let i = 0; i < BARS; i++)
            this._bars.add_child(new St.Widget({style_class: 'pomba-bar', height: 4, y_align: Clutter.ActorAlign.CENTER}));
        this._text = new St.Label({style_class: 'pomba-text', y_align: Clutter.ActorAlign.CENTER});
        // Long sentences keep their end visible: that is the part being spoken.
        this._text.clutter_text.ellipsize = Pango.EllipsizeMode.START;
        this._detail = new St.Label({style_class: 'pomba-detail', y_align: Clutter.ActorAlign.CENTER});
        for (const child of [this._dot, this._bars, this._text, this._detail])
            this._box.add_child(child);
        Main.layoutManager.uiGroup.add_child(this._box);
        this._sizeId = this._box.connect('notify::size', () => this._place());
        this._hideId = 0;
    }

    destroy() {
        this._cancelHide();
        this._box.disconnect(this._sizeId);
        this._box.destroy();
    }

    _cancelHide() {
        if (this._hideId)
            GLib.source_remove(this._hideId);
        this._hideId = 0;
    }

    _place() {
        const m = Main.layoutManager.monitors[global.display.get_current_monitor()] ?? Main.layoutManager.primaryMonitor;
        if (m)
            this._box.set_position(Math.round(m.x + (m.width - this._box.width) / 2), Math.round(m.y + m.height - this._box.height - 72));
    }

    update(state, text, detail, level) {
        this._cancelHide();
        if (!PILL_STATES.includes(state)) {
            this._hide();
            return;
        }
        for (const s of PILL_STATES)
            this._dot.remove_style_class_name(s);
        this._dot.add_style_class_name(state);
        this._bars.visible = state === 'listening';
        this._bars.get_children().forEach((bar, i) =>
            bar.set_height(Math.round(4 + 20 * Math.min(1, level) * (1 - Math.abs(i - 2) * 0.25))));
        this._text.text = text;
        this._text.visible = text !== '';
        this._detail.text = detail;
        this._detail.visible = detail !== '';
        if (!this._box.visible || this._hiding) {
            this._hiding = false;
            this._box.visible = true;
            this._box.remove_all_transitions();
            this._box.ease({opacity: 255, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        }
        this._place();
        if (PILL_HIDE_MS[state]) {
            this._hideId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PILL_HIDE_MS[state], () => {
                this._hideId = 0;
                this._hide();
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _hide() {
        this._box.remove_all_transitions();
        this._hiding = true;
        this._box.ease({opacity: 0, duration: 160, mode: Clutter.AnimationMode.EASE_IN_QUAD,
            onComplete: () => {
                this._hiding = false;
                this._box.visible = false;
            }});
    }
}

class Bridge {
    constructor() {
        this._waits = new Set();
        this.dbus = null;
        this.pill = new Pill();
        this.screens = new ScreenNumbers();
        this._grabs = new Map();    // action id -> accelerator
        this._watch = 0;
        this._owner = null;         // unique bus name of the program that claimed the bridge
        this._testing = testSession();
        this._played = -Infinity;   // when the person last pressed PLAY_KEY
        this._claimed = -Infinity;  // when the last claim was granted: one click or key, one claim
        this._consent = null;       // {grabs: Map, finish(ok)} while the person is asked
        this._keyId = global.display.connect('accelerator-activated', (_d, action) => {
            if (action === this._playAction) {
                this._play();
                return;
            }
            const consent = this._consent?.grabs.get(action);
            if (consent) {
                this._consent.finish(consent !== 'Escape');
                return;
            }
            const accelerator = this._grabs.get(action);
            if (accelerator)
                this._signal('Key', accelerator);
        });
        this._playAction = this._grab(PLAY_KEY);
        if (!this._playAction)
            log(`pombagira bridge: ${PLAY_KEY} is already used by another shortcut, so it cannot start Pombagira`);
    }

    destroy() {
        this._setKeys([]);
        this._unwatch();
        this._consent?.finish(false);
        if (this._playAction)
            global.display.ungrab_accelerator(this._playAction);
        global.display.disconnect(this._keyId);
        this.pill.destroy();
        this.screens.hide();
        for (const wait of [...this._waits])
            wait.cancel();
    }

    _grab(accelerator) {
        const action = global.display.grab_accelerator(accelerator, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT);
        if (action === Meta.KeyBindingAction.NONE)
            return 0;
        Main.wm.allowKeybinding(Meta.external_binding_name_for_action(action),
            Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW);
        return action;
    }

    // Signals go only to the program that claimed the bridge, so nobody else learns of them.
    _signal(name, value) {
        if (!this._owner && !this._testing)
            return;
        Gio.DBus.session.emit_signal(this._testing ? null : this._owner, OBJ_PATH, IFACE_NAME, name,
            new GLib.Variant('(s)', [value]));
    }

    // ---- who may use the bridge

    _allowed(invocation) {
        if (this._testing || (this._owner && invocation.get_sender() === this._owner))
            return true;
        invocation.return_dbus_error(DENIED, this._owner
            ? 'Pombagira is already controlling this desktop'
            : 'only the program the person started may use this; call Claim first');
        return false;
    }

    _play() {
        this._played = nowMs();
        const info = GioUnix.DesktopAppInfo.new(APP_DESKTOP);
        if (!info || !info.list_actions().includes('play')) {
            this.pill.update('error', 'Pombagira is not installed for this user', 'scripts/install-app.sh', 0);
            return;
        }
        try {
            info.launch_action('play', global.create_app_launch_context(0, -1));
        } catch (e) {
            logError(e, 'pombagira bridge');
        }
    }

    // A recent click or key of the person that started this process: Pombagira's window, or PLAY_KEY.
    _gesture(chain) {
        const windows = chain.filter(isPombagiraWindow);
        if (!windows.length)
            return false;
        if (this._played > this._claimed && nowMs() - this._played < GESTURE_MS)
            return true;
        const sinceClaim = nowMs() - this._claimed;
        return this._windows().some(w => windows.includes(w.get_pid()) &&
            eventAge(w.get_user_time()) < Math.min(CLICK_MS, sinceClaim));
    }

    // Asks in the pill. Only a key pressed on this computer answers: GNOME Shell sees it before any program.
    _ask(name) {
        if (this._consent)
            return Promise.resolve(false);
        return new Promise(resolve => {
            const grabs = new Map();
            for (const key of CONSENT_KEYS) {
                const action = this._grab(key);
                if (action)
                    grabs.set(action, key);
            }
            if (grabs.size < CONSENT_KEYS.length) {
                for (const action of grabs.keys())
                    global.display.ungrab_accelerator(action);
                resolve(false);
                return;
            }
            const timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, CONSENT_MS, () => {
                consent.finish(false);
                return GLib.SOURCE_REMOVE;
            });
            const consent = {
                grabs,
                finish: ok => {
                    if (this._consent !== consent)
                        return;
                    this._consent = null;
                    GLib.source_remove(timer);
                    for (const action of grabs.keys())
                        global.display.ungrab_accelerator(action);
                    this.pill.update(ok ? 'done' : 'error', ok ? `${name} may control this computer` : 'Refused', '', 0);
                    resolve(ok);
                },
            };
            this._consent = consent;
            this.pill.update('ask', `${name} wants to control this computer`, 'Super+Enter allows · Esc refuses', 0);
        });
    }

    async _claim(sender) {
        if (this._owner === sender)
            return {ok: true};
        if (this._owner)
            throw new Error('Pombagira is already controlling this desktop');
        const reply = await Gio.DBus.session.call('org.freedesktop.DBus', '/org/freedesktop/DBus',
            'org.freedesktop.DBus', 'GetConnectionCredentials', new GLib.Variant('(s)', [sender]),
            new GLib.VariantType('(a{sv})'), Gio.DBusCallFlags.NONE, 2000, null);
        const credentials = reply.recursiveUnpack()[0];
        const pid = credentials.ProcessID;
        const label = credentials.LinuxSecurityLabel ? new TextDecoder().decode(credentials.LinuxSecurityLabel) : '';
        if (!pid || credentials.UnixUserID !== new Gio.Credentials().get_unix_user())
            throw new Error('the caller could not be identified');
        const why = refusal(pid, label);
        if (why)
            throw new Error(`refused: ${why}`);
        const start = procStat(pid)?.start;
        const chain = ancestors(pid);
        // The same process again after the screen was unlocked (the extension was off meanwhile).
        const again = kept.pid === pid && kept.start === start;
        if (!again && !this._gesture(chain)) {
            const comm = (readProc(pid, 'comm') ?? 'a program').trim();
            if (!await this._ask(`${comm} (process ${pid})`))
                throw new Error('refused: the person did not allow it');
        }
        if (this._owner)
            throw new Error('Pombagira is already controlling this desktop');
        this._claimed = nowMs();
        this._owner = sender;
        kept.pid = pid;
        kept.start = start;
        // When the program ends, its keys and its pill go with it.
        this._watch = Gio.bus_watch_name(Gio.BusType.SESSION, sender, Gio.BusNameWatcherFlags.NONE, null,
            () => this._release(true));
        return {ok: true};
    }

    _release(gone) {
        this._unwatch();
        this._setKeys([]);
        this.pill.update('idle', '', '', 0);
        this._owner = null;
        if (gone)
            kept.pid = 0;
    }

    // Resolves with the first truthy value of `check`, or null after the timeout.
    _until(check, timeoutMs) {
        return new Promise(resolve => {
            const end = nowMs() + timeoutMs;
            const wait = {};
            const finish = value => {
                if (wait.id)
                    GLib.source_remove(wait.id);
                this._waits.delete(wait);
                resolve(value);
            };
            wait.cancel = () => finish(null);
            const first = check();
            if (first) {
                resolve(first);
                return;
            }
            this._waits.add(wait);
            wait.id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, POLL_MS, () => {
                let value = null;
                try {
                    value = check();
                } catch (e) {
                    logError(e, 'pombagira bridge');
                }
                if (!value && nowMs() < end)
                    return GLib.SOURCE_CONTINUE;
                wait.id = 0;
                finish(value);
                return GLib.SOURCE_REMOVE;
            });
        });
    }

    _windows() {
        return global.get_window_actors()
            .map(actor => actor.meta_window)
            .filter(w => w && w.window_type === Meta.WindowType.NORMAL && !w.skip_taskbar);
    }

    _window(id) {
        const win = this._windows().find(w => w.get_id() === id);
        if (!win)
            throw new Error('that window is no longer open');
        return win;
    }

    _appWindows(app) {
        return app.get_windows()
            .filter(w => w.window_type === Meta.WindowType.NORMAL && !w.skip_taskbar);
    }

    _drawn(win) {
        const actor = win.get_compositor_private();
        const r = win.get_frame_rect();
        return actor?.visible && r.width > 1 && r.height > 1;
    }

    _context() {
        const favorites = AppFavorites.getAppFavorites().getFavorites().map(a => a.get_id());
        const usage = Shell.AppUsage.get_default().get_most_used().map(a => a.get_id());
        const tracker = Shell.WindowTracker.get_default();
        const system = Shell.AppSystem.get_default();
        const apps = system.get_installed().filter(i => i.should_show()).map(info => {
            const id = info.get_id();
            return {
                id,
                name: info.get_name(),
                original: info.get_string?.('Name') ?? info.get_name(),
                generic: info.get_generic_name?.() ?? '',
                keywords: info.get_keywords?.() ?? [],
                categories: (info.get_categories?.() ?? '').split(';').filter(Boolean),
                dock: favorites.indexOf(id),
                usage: usage.indexOf(id),
                running: (system.lookup_app(id)?.get_n_windows() ?? 0) > 0,
            };
        });
        const defaults = {};
        for (const [name, type] of Object.entries(DEFAULTS))
            defaults[name] = Gio.AppInfo.get_default_for_type(type, false)?.get_id() ?? null;
        const focus = global.display.focus_window;
        // Newest use first, so the first match is the one the user means.
        const windows = this._windows()
            .sort((a, b) => b.get_user_time() - a.get_user_time())
            .map(w => ({
                id: w.get_id(),
                app: tracker.get_window_app(w)?.get_id() ?? null,
                title: w.get_title() ?? '',
                pid: w.get_pid(),
                monitor: w.get_monitor(),
                focused: w === focus,
                minimized: w.minimized,
                rect: rectOf(w.get_frame_rect()),
            }));
        return {
            ok: true, apps, defaults, windows,
            monitors: Main.layoutManager.monitors.map(m => rectOf(m)),
            primary: Main.layoutManager.primaryIndex,
            current: global.display.get_current_monitor(),
        };
    }

    async _open(appId, newWindow) {
        const start = nowMs();
        const app = Shell.AppSystem.get_default().lookup_app(appId);
        if (!app)
            throw new Error(`no app called ${appId}`);
        if (Main.overview.visible)
            Main.overview.hide();

        const before = new Set(this._appWindows(app));
        const reuse = before.size > 0 && !newWindow;
        if (reuse)
            Main.activateWindow([...before].sort((a, b) => b.get_user_time() - a.get_user_time())[0]);
        else if (before.size > 0 && app.can_open_new_window())
            app.open_new_window(-1);
        else
            app.activate();
        const startedMs = nowMs() - start;
        this._signal('Started', appId);

        const win = await this._until(() => {
            const all = this._appWindows(app);
            const pool = reuse ? all : all.filter(w => !before.has(w));
            return pool.sort((a, b) => b.get_user_time() - a.get_user_time()).find(w => this._drawn(w));
        }, OPEN_TIMEOUT_MS);
        if (!win)
            throw new Error(`${app.get_name()} started, but no window appeared`);
        return {ok: true, window: win.get_id(), reused: reuse,
            started_ms: startedMs, ready_ms: nowMs() - start};
    }

    async _place(id, slot, monitor) {
        const start = nowMs();
        const win = this._window(id);
        if (monitor < 0)
            monitor = win.get_monitor();
        if (monitor >= Main.layoutManager.monitors.length)
            throw new Error('that monitor does not exist');
        if (slot !== 'full' && slot !== 'keep' && !SLOTS[slot])
            throw new Error(`unknown position ${slot}`);
        if (win.minimized)
            win.unminimize();

        if (slot === 'keep') {
            win.move_to_monitor(monitor);
            const asked = nowMs();
            let moved = 0;
            const done = await this._until(() => {
                if (win.get_monitor() === monitor)
                    return true;
                // Mutter ignores the request right after a resize. Then place it there ourselves.
                if (nowMs() - asked > 200 && nowMs() - moved > 200) {
                    moved = nowMs();
                    const area = win.get_work_area_for_monitor(monitor);
                    const r = win.get_frame_rect();
                    win.move_frame(true, area.x + Math.max(0, Math.round((area.width - r.width) / 2)),
                        area.y + Math.max(0, Math.round((area.height - r.height) / 2)));
                }
                return false;
            }, PLACE_TIMEOUT_MS);
            Main.activateWindow(win);
            return {ok: !!done, error: done ? undefined : 'the window did not change monitor',
                rect: rectOf(win.get_frame_rect()), ms: nowMs() - start};
        }
        if (slot === 'full') {
            if (win.get_monitor() !== monitor)
                win.move_to_monitor(monitor);
            win.maximize();
            Main.activateWindow(win);
            // is_maximized() turns true at once. Wait until the window has really grown.
            const full = win.get_work_area_for_monitor(monitor);
            const done = await this._until(() => {
                const r = win.get_frame_rect();
                return win.is_maximized() && win.get_monitor() === monitor &&
                    r.width >= full.width - TOLERANCE_PX && r.height >= full.height - TOLERANCE_PX;
            }, PLACE_TIMEOUT_MS);
            return {ok: !!done, error: done ? undefined : 'the window refused to maximize',
                rect: rectOf(win.get_frame_rect()), ms: nowMs() - start};
        }

        if (win.is_maximized()) {
            win.set_unmaximize_flags(Meta.MaximizeFlags.BOTH);
            win.unmaximize();
        }
        const area = win.get_work_area_for_monitor(monitor);
        const [fx, fy, fw, fh] = SLOTS[slot];
        const want = {
            x: area.x + Math.round(area.width * fx),
            y: area.y + Math.round(area.height * fy),
            w: Math.round(area.width * fw),
            h: Math.round(area.height * fh),
        };
        const near = (a, b) => Math.abs(a - b) <= TOLERANCE_PX;
        // Some apps have a minimum size. Then keep the window against the edge it was
        // sent to, so "bottom" still means the bottom.
        const spot = r => ({
            x: slot === 'right' ? want.x + want.w - Math.max(r.width, want.w) : want.x,
            y: slot === 'bottom' ? want.y + want.h - Math.max(r.height, want.h) : want.y,
        });
        let asked = 0, asks = 0;
        const result = await this._until(() => {
            const r = win.get_frame_rect();
            if (near(r.x, want.x) && near(r.y, want.y) && near(r.width, want.w) && near(r.height, want.h))
                return 'exact';
            const at = spot(r);
            if (asks >= 3 && near(r.x, at.x) && near(r.y, at.y))
                return 'edge';
            // Apps resize themselves while starting or unmaximizing, so ask again.
            if (nowMs() - asked > 150) {
                asked = nowMs();
                asks += 1;
                // Wayland applies a move with a resize only when the app changes size.
                // An app already at its minimum never does, so from then on just move it.
                if (asks < 3)
                    win.move_resize_frame(true, want.x, want.y, want.w, want.h);
                else
                    win.move_frame(true, at.x, at.y);
            }
            return false;
        }, PLACE_TIMEOUT_MS);
        win.raise();
        const got = rectOf(win.get_frame_rect());
        return {ok: !!result, exact: result === 'exact', wanted: want, rect: got, ms: nowMs() - start,
            error: result ? undefined : 'the window did not move'};
    }

    async _act(id, action) {
        const win = this._window(id);
        let done;
        switch (action) {
        case 'focus':
            Main.activateWindow(win);
            done = () => global.display.focus_window === win;
            break;
        case 'minimize':
            win.minimize();
            done = () => win.minimized;
            break;
        case 'close':
            win.delete(global.get_current_time());
            done = () => !this._windows().includes(win);
            break;
        default:
            throw new Error(`unknown action ${action}`);
        }
        const ok = await this._until(done, 2000);
        return {ok: !!ok, error: ok ? undefined
            : action === 'close' ? 'it is still open, maybe asking you to save' : `could not ${action} it`};
    }

    _reply(invocation, work) {
        Promise.resolve().then(work)
            .catch(e => ({ok: false, error: e.message}))
            .then(r => invocation.return_value(new GLib.Variant('(s)', [JSON.stringify(r)])));
    }

    _unwatch() {
        if (this._watch)
            Gio.bus_unwatch_name(this._watch);
        this._watch = 0;
    }

    // Replaces the set of grabbed shortcuts. Returns those another program already owns.
    _setKeys(wanted) {
        for (const [action, accelerator] of [...this._grabs]) {
            if (!wanted.includes(accelerator)) {
                global.display.ungrab_accelerator(action);
                this._grabs.delete(action);
            }
        }
        const taken = [];
        for (const accelerator of wanted) {
            if ([...this._grabs.values()].includes(accelerator))
                continue;
            const action = this._grab(accelerator);
            if (!action) {
                taken.push(accelerator);
                continue;
            }
            this._grabs.set(action, accelerator);
        }
        return taken;
    }

    VersionAsync(_args, invocation) {
        invocation.return_value(new GLib.Variant('(u)', [VERSION]));
    }

    ClaimAsync(_args, invocation) {
        this._reply(invocation, () => this._testing ? {ok: true} : this._claim(invocation.get_sender()));
    }

    ReleaseAsync(_args, invocation) {
        if (!this._allowed(invocation))
            return;
        this._reply(invocation, () => {
            if (this._owner === invocation.get_sender())
                this._release(true);
            return {ok: true};
        });
    }

    // Holds a secret for the owner until it ends or the person logs out (GNOME's remembered permission).
    KeepAsync([secret], invocation) {
        if (!this._allowed(invocation))
            return;
        this._reply(invocation, () => {
            kept.secret = secret.slice(0, 8192);
            return {ok: true};
        });
    }

    TakeAsync(_args, invocation) {
        if (!this._allowed(invocation))
            return;
        this._reply(invocation, () => {
            const secret = kept.secret;
            kept.secret = '';
            return {ok: true, secret};
        });
    }

    PillAsync([state, text, detail, level], invocation) {
        if (!this._allowed(invocation))
            return;
        this.pill.update(state, text, detail, level);
        invocation.return_value(null);
    }

    // Open to any program, like the screen numbers GNOME's own Settings shows: it only draws digits for a moment.
    ShowScreensAsync(_args, invocation) {
        this._reply(invocation, () => ({ok: true, screens: this.screens.show()}));
    }

    KeysAsync([accelerators], invocation) {
        if (!this._allowed(invocation))
            return;
        this._reply(invocation, () => {
            // Shortcuts with a modifier, and Esc. A plain letter would let the caller read what the person types.
            const bad = accelerators.filter(a => a !== 'Escape' && !(ACCELERATOR.test(a) && MODIFIER.test(a)));
            if (bad.length || accelerators.length > MOST_KEYS || accelerators.includes(PLAY_KEY))
                throw new Error(`these keys cannot be taken: ${bad.join(', ') || accelerators.join(', ')}`);
            const taken = this._setKeys(accelerators);
            return {ok: taken.length === 0, taken,
                error: taken.length ? `already used by another program: ${taken.join(', ')}` : undefined};
        });
    }

    ContextAsync(_args, invocation) {
        if (this._allowed(invocation))
            this._reply(invocation, () => this._context());
    }

    OpenAsync([appId, newWindow], invocation) {
        if (this._allowed(invocation))
            this._reply(invocation, () => this._open(appId, newWindow));
    }

    PlaceAsync([id, slot, monitor], invocation) {
        if (this._allowed(invocation))
            this._reply(invocation, () => this._place(id, slot, monitor));
    }

    ActAsync([id, action], invocation) {
        if (this._allowed(invocation))
            this._reply(invocation, () => this._act(id, action));
    }
}

// In the session Pombagira was installed in, GNOME does not have this extension yet, and the app has Window Control do
// its work (standin.py). Any program can use that one, so it goes as soon as this one takes over. The app left a mark:
// "off" when the person had it already, turned off, and empty when the app installed it.
async function dropStandIn() {
    const mark = Gio.File.new_for_path(`${GLib.get_user_config_dir()}/pombagira/stand-in`);
    let undo;
    try {
        const made = mark.query_info('time::modified', Gio.FileQueryInfoFlags.NONE, null).get_modification_date_time();
        if (made.to_unix() >= LOADED)
            return;         // from this session: this version is too old for the app, which is using the other one
        const [, text] = mark.load_contents(null);
        undo = new TextDecoder().decode(text) === 'off' ? 'DisableExtension' : 'UninstallExtension';
    } catch {
        return;             // no mark, as in every other session
    }
    await Gio.DBus.session.call('org.gnome.Shell', '/org/gnome/Shell', 'org.gnome.Shell.Extensions', undo,
        new GLib.Variant('(s)', [STAND_IN]), null, Gio.DBusCallFlags.NONE, -1, null);
    mark.delete(null);
}

export default class PombagiraBridge extends Extension {
    enable() {
        this._settling = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, SETTLE_SECONDS, () => {
            this._settling = 0;
            dropStandIn().catch(logError);
            return GLib.SOURCE_REMOVE;
        });
        this._bridge = new Bridge();
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this._bridge);
        this._bridge.dbus = this._dbus;
        this._dbus.export(Gio.DBus.session, OBJ_PATH);
        this._owner = Gio.bus_own_name(Gio.BusType.SESSION, BUS_NAME,
            Gio.BusNameOwnerFlags.NONE, null, null, null);
    }

    disable() {
        if (this._settling)
            GLib.source_remove(this._settling);
        this._settling = 0;
        if (this._owner)
            Gio.bus_unown_name(this._owner);
        this._owner = 0;
        this._bridge?.destroy();
        this._dbus?.unexport();
        this._dbus = null;
        this._bridge = null;
    }
}
