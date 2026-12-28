// type-as-you-speak — GNOME Shell panel extension.
//
// Mirrors the KDE Plasma applet (applet/contents/ui/main.qml) one-for-one:
// the same status candidate chain, the same `tays status --json` polling and
// failure rotation, the same grey/red icon pair, the same menu wording. The
// level meter reads the level.json the runtime publishes while a session is
// live (the applet's meter instead consumes the Plasma-only meter_url the
// status JSON exposes); the shell theme only styles BarLevel inside sliders,
// so stylesheet.css gives the bar its own. One deliberate divergence: the
// standalone EGN route can carry this extension without the app installed,
// so the menu distinguishes "not installed" from "stopped" and offers the
// installation page instead of controls that cannot work (#420).

import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {BarLevel} from 'resource:///org/gnome/shell/ui/barLevel.js';

import {Extension, gettext as _} from 'resource:///org/gnome/shell/extensions/extension.js';

// Adaptive status polling (#440): fast while a session runs — the icon and
// status line need to stay live — backed off while stopped, because most
// wall-clock time is idle. An action the extension issued itself refreshes
// immediately; `tays status --json` stays the one contract.
const STATUS_INTERVAL_FAST_MS = 2000;
const STATUS_INTERVAL_SLOW_MS = 15000;
const METER_INTERVAL_MS = 250;      // level.json is published at 4 Hz
const LEVEL_STALE_S = 0.7;          // status.py's LEVEL_STALE_S
const ACTION_TIMEOUT_MS = 20000;    // the applet's busy watchdog

// Where the menu sends a user whose app is not installed: the docs site's
// installation landing page, which lists every distro path and the planned
// channels. Stable URL (the docs site serves flat .html pages); opening it
// uses the shell's default-URI handler, never a spawned command (#420).
const INSTALL_URL = 'https://iller7.github.io/type-as-you-speak/install.html';

// The applet's i18n uses Qt's %1 placeholders; GJS gettext has no sprintf,
// so substitute by position.
function fmt(msgid, ...args) {
    return _(msgid).replace(/%(\d)/g, (match, n) =>
        args[n - 1] === undefined ? match : String(args[n - 1]));
}

export default class TaysExtension extends Extension {
    constructor(metadata) {
        super(metadata);
        this._button = null;
    }

    enable() {
        this._destroyed = false;
        this._running = false;
        this._statusOk = false;
        this._phase = 'stopped';
        this._detail = '';
        this._version = '';
        this._lastError = '';
        this._busy = false;            // a start/stop/settings/monitor command in flight
        this._statusRunning = false;
        this._cmdIndex = 0;
        this._menuOpen = false;
        this._actionGen = 0;
        this._statusTimer = null;
        this._meterTimer = null;
        this._watchdogTimer = null;
        this._actionProc = null;
        // Provisional until the first presence probe below; the menu is
        // built once and _updateUi() shows or hides entries per state.
        this._installed = true;

        this._idleIcon = new Gio.FileIcon({
            file: Gio.File.new_for_path(`${this.path}/icons/type-as-you-speak-idle.svg`),
        });
        this._activeIcon = new Gio.FileIcon({
            file: Gio.File.new_for_path(`${this.path}/icons/type-as-you-speak-active.svg`),
        });
        // The runtime publishes the level file under the XDG state dir
        // (state_files.py's level_file): $XDG_STATE_HOME/type-as-you-speak/level.json.
        this._levelPath =
            `${GLib.get_user_state_dir()}/type-as-you-speak/level.json`;

        this._button = new PanelMenu.Button(0.5, 'type-as-you-speak', false);
        this._icon = new St.Icon({gicon: this._idleIcon, style_class: 'system-status-icon'});
        this._button.add_child(this._icon);

        const menu = this._button.menu;
        this._statusItem = new PopupMenu.PopupMenuItem(_('● Stopped'), {reactive: false});
        this._errorItem = new PopupMenu.PopupMenuItem('', {reactive: false});
        this._errorItem.visible = false;
        this._meterSeparator = new PopupMenu.PopupSeparatorMenuItem();
        this._meterSeparator.visible = false;
        this._meterRow = new St.BoxLayout({style_class: 'tays-meter-row', x_expand: true});
        this._meter = new BarLevel({x_expand: true});
        this._meterRow.add_child(this._meter);

        this._toggleItem = new PopupMenu.PopupMenuItem(_('Start'));
        this._toggleItem.connect('activate', () => this._toggle());
        // Cancel (#458) sits beside Stop and shows only while a session runs:
        // Stop finalises the session, Cancel discards it (nothing typed).
        this._cancelItem = new PopupMenu.PopupMenuItem(_('Cancel dictation'));
        this._cancelItem.connect('activate', () => this._cancel());
        this._cancelItem.visible = false;
        this._monitorItem = new PopupMenu.PopupMenuItem(_('Monitor'));
        this._monitorItem.connect('activate', () => this._runMonitor());
        this._settingsItem = new PopupMenu.PopupMenuItem(_('Settings'));
        this._settingsItem.connect('activate', () => this._runSettings());
        // Version disclosure (#18-B): the build this extension resolved,
        // the applet's version corner (#416) parity — shown once the first
        // status poll has reported one.
        this._versionItem = new PopupMenu.PopupMenuItem('', {reactive: false});
        // Shown only while no status candidate exists: the entry replaces
        // the session controls the standalone route cannot serve yet (#420).
        this._installItem = new PopupMenu.PopupMenuItem(_('Install tays Dictation…'));
        this._installItem.connect('activate', () => this._openInstallPage());
        this._installItem.visible = false;

        menu.addMenuItem(this._statusItem);
        menu.addMenuItem(this._errorItem);
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        // The meter row is a raw St widget in the menu box — non-interactive,
        // so the menu's own item tracking skips it.
        menu.box.add_child(this._meterRow);
        menu.addMenuItem(this._meterSeparator);
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        menu.addMenuItem(this._installItem);
        menu.addMenuItem(this._toggleItem);
        menu.addMenuItem(this._cancelItem);
        menu.addMenuItem(this._monitorItem);
        menu.addMenuItem(this._settingsItem);
        menu.addMenuItem(this._versionItem);

        menu.connect('open-state-changed', (_menu, isOpen) => {
            this._menuOpen = isOpen;
            if (isOpen) {
                this._pollStatus();    // the applet refreshes on expand
            } else {
                this._meter.value = 0; // the applet clears samples on close
            }
            this._updateMeterTimer();
        });

        Main.panel.addToStatusArea(this.uuid, this._button);
        this._armStatusTimer();
        // Correct the provisional state before the first paint: the
        // standalone route can load the extension without the app.
        this._probeInstalled();
        this._updateUi();
        // Prime the status immediately: the back-off interval must not
        // delay the first state after enable (#440).
        this._pollStatus();
    }

    disable() {
        this._destroyed = true;
        for (const key of ['_statusTimer', '_meterTimer', '_watchdogTimer']) {
            if (this[key] !== null) {
                GLib.source_remove(this[key]);
                this[key] = null;
            }
        }
        if (this._actionProc !== null) {
            this._actionProc.force_exit();
            this._actionProc = null;
        }
        if (this._button !== null) {
            // The menu is a separate top-level actor: destroy it before the
            // button it belongs to.
            this._button.menu.destroy();
            this._button.destroy();
            this._button = null;
        }
    }

    // ----- command resolution (mirrors the applet's candidateCommands) --------
    // Stable-first, mirroring the Python launcher contract (#469): the
    // ~/.local/bin/tays link wins, then the managed snapshot's
    // interpreter-adjacent python, then PATH. Three distinct commands,
    // tried in order and rotated on failure.
    _candidates() {
        const home = GLib.get_home_dir();
        return [
            [`${home}/.local/bin/tays`],
            [`${home}/.local/share/type-as-you-speak/venv/bin/python`,
                '-m', 'type_as_you_speak'],
            ['tays'],
        ];
    }

    _baseCommand() {
        const list = this._candidates();
        return list[this._cmdIndex % list.length];
    }

    // ----- installation presence -----------------------------------------------
    // The standalone EGN route can carry the extension without the app, and
    // "no such command" must not read as "stopped". Probe the same candidates
    // the poll rotates — a stat per absolute path, one PATH lookup for the
    // bare name — and flip the menu shape only when the answer changes. Both
    // probes are cheap local checks; no subprocess is spawned here.
    _probeInstalled() {
        let installed = false;
        try {
            for (const cmd of this._candidates()) {
                const exe = cmd[0];
                installed = exe.startsWith('/')
                    ? Gio.File.new_for_path(exe).query_exists(null)
                    : GLib.find_program_in_path(exe) !== null;
                if (installed)
                    break;
            }
        } catch (e) {
            // A failing probe must not masquerade as "not installed": keep
            // the previous state and let the status poll resolve it.
            return false;
        }
        if (installed === this._installed)
            return false;
        if (!installed) {
            // The app went away mid-session: drop the live state so the
            // icon and meter stop reporting a session that cannot exist.
            this._running = false;
            this._phase = 'stopped';
            this._detail = '';
            this._statusOk = false;
            this._lastError = '';
            log('type-as-you-speak: no status candidate exists — menu offers the installation page');
        } else {
            // Coming back from "not installed": drop any stale install-page
            // error so the menu starts clean.
            this._lastError = '';
            log('type-as-you-speak: installation detected — resuming status poll');
        }
        this._installed = installed;
        this._updateUi();
        this._updateMeterTimer();
        return true;
    }

    // ----- status polling ------------------------------------------------------
    // Adaptive interval (#440): fast while a session runs, backed off while
    // stopped. GLib.timeout_add cannot change its interval, so the source is
    // re-armed whenever the running state flips.
    _statusIntervalMs() {
        return this._running ? STATUS_INTERVAL_FAST_MS : STATUS_INTERVAL_SLOW_MS;
    }

    _armStatusTimer() {
        if (this._statusTimer !== null) {
            GLib.source_remove(this._statusTimer);
            this._statusTimer = null;
        }
        this._statusTimer = GLib.timeout_add(
            GLib.PRIORITY_DEFAULT,
            this._statusIntervalMs(),
            () => this._pollStatus(),
        );
    }

    _pollStatus() {
        if (this._destroyed || this._busy || this._statusRunning)
            return true;
        // Re-probe every tick: the standalone route can load without the app,
        // and installing it later must re-activate the menu with no restart.
        // A flip already refreshes the UI inside _probeInstalled().
        this._probeInstalled();
        if (!this._installed) {
            // Nothing to spawn — the menu shows the installation entry.
            return true;
        }
        this._statusRunning = true;
        const argv = [...this._baseCommand(), 'status', '--json'];
        let proc;
        try {
            proc = Gio.Subprocess.new(argv,
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE);
        } catch (e) {
            // A candidate exists but cannot spawn (e.g. not executable) —
            // same failure shape as a poll that returns nothing: rotate.
            this._statusRunning = false;
            this._handleStatus('');
            return true;
        }
        proc.communicate_utf8_async(null, null, (p, res) => {
            this._statusRunning = false;
            if (this._destroyed)
                return;
            let stdout = '';
            let stderr = '';
            try {
                [, stdout, stderr] = p.communicate_utf8_finish(res);
            } catch (e) {
                stdout = '';
                stderr = '';
            }
            // The applet pulls the JSON line out of the payload (keys:
            // "stdout", "stderr", "exit code", "exit status"); status only
            // ever prints it on stdout, but the scan mirrors both streams.
            this._handleStatus(this._jsonLine(stdout) || this._jsonLine(stderr));
        });
        return true;
    }

    _jsonLine(text) {
        for (const line of String(text ?? '').split('\n')) {
            const value = line.trim();
            if (value.length === 0 || value.charAt(0) !== '{')
                continue;
            try {
                JSON.parse(value);
                return value;
            } catch (e) {
                // not JSON — keep scanning
            }
        }
        return '';
    }

    _handleStatus(json) {
        let st = null;
        if (json.length > 0) {
            try {
                st = JSON.parse(json);
            } catch (e) {
                st = null;
            }
        }
        if (st !== null) {
            const was = this._running;
            this._statusOk = true;
            this._running = !!st.running;
            // Pass the status contract's state through (#797): the display
            // below handles every vocabulary phase explicitly — collapsing
            // here is how "processing" used to render as "Preparing".
            this._phase = this._running ? (st.state || 'preparing') : 'stopped';
            this._detail = this._describe(st);
            this._version = st.version || '';
            if (was !== this._running) {
                log(`type-as-you-speak: ${this._running ? 'RUNNING' : 'stopped'} — ${this._detail}`);
                // The adaptive interval follows the running state: re-arm
                // the poll timer so it cannot stay on the wrong cadence (#440).
                this._armStatusTimer();
            }
        } else {
            if (this._statusOk) {
                log('type-as-you-speak: status poll failed — trying next candidate');
            }
            this._statusOk = false;
            this._detail = '';
            this._cmdIndex = (this._cmdIndex + 1) % this._candidates().length;
        }
        this._updateUi();
        this._updateMeterTimer();
    }

    _describe(st) {
        const model = st.model || '?';
        const dev = String(st.device || '?');
        let where;
        if (dev === 'cuda' || dev === 'rocm') {
            where = (st.gpu ? `${st.gpu} ` : '') + `(${dev.toUpperCase()})`;
        } else if (dev === 'cpu') {
            where = st.cpu ? `${st.cpu} (CPU)` : _('CPU');
        } else {
            where = dev + (st.cpu ? ` — ${st.cpu}` : '');
        }
        let line;
        if (st.running) {
            line = fmt(_('%1 on %2'), model, where);
        } else {
            line = fmt(_('%1 · %2'), model, where);
        }
        // Source-first wiring disclosure (issue #469): the status JSON
        // carries install_path, wired_checkout and wiring_mismatch — name
        // the wired checkout, and warn when it disagrees with the install
        // this session actually runs from.
        if (st.wired_checkout) {
            if (st.wiring_mismatch) {
                line += fmt(_(' — WARNING: source-first wiring points at %1 but this runs from %2'),
                            st.wired_checkout, st.install_path);
            } else {
                line += fmt(_(' — source-first: %1'), st.wired_checkout);
            }
        }
        return line;
    }

    // ----- actions (mirrors the applet's toggle / monitor / settings) ---------
    _toggle() {
        if (this._busy)
            return;
        this._runAction(_('Start/Stop'), ['toggle']);
    }

    _cancel() {
        // Cancel (#458): the discard twin of Stop — the session drops pending
        // audio and held text, nothing is typed. The CLI owns the semantics.
        if (this._busy)
            return;
        this._runAction(_('Cancel dictation'), ['cancel']);
    }

    _runMonitor() {
        if (this._busy)
            return;
        this._runAction(_('Monitor'), ['monitor', '--detach']);
    }

    _runSettings() {
        // The same window as Monitor, opened on the Settings tab.
        if (this._busy)
            return;
        this._runAction(_('Settings'), ['monitor', '--settings', '--detach']);
    }

    // Hand the user off to their browser for the installation page. This is
    // the shell's sanctioned default-URI launch — deliberately not a spawned
    // helper command or a privileged spawn, which EGN review rejects inside
    // the shell (#420).
    _openInstallPage() {
        try {
            Gio.AppInfo.launch_default_for_uri(INSTALL_URL, null);
        } catch (e) {
            // No default handler for the URI (headless, broken mime setup):
            // surface it in the menu instead of throwing inside the shell.
            this._lastError = fmt(_('%1 failed (%2).'), _('Open installation page'), e.message ?? e);
            log(`type-as-you-speak: ${this._lastError}`);
            this._updateUi();
        }
    }

    _runAction(what, args) {
        this._busy = true;
        const gen = ++this._actionGen;
        const argv = [...this._baseCommand(), ...args];
        let proc;
        try {
            proc = Gio.Subprocess.new(argv,
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE);
        } catch (e) {
            // The command does not exist — the applet reports the same
            // failure shape with no exit code.
            this._busy = false;
            this._reportActionFailure(what, -1, '');
            this._updateUi();
            return;
        }
        this._actionProc = proc;
        this._watchdogTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ACTION_TIMEOUT_MS, () => {
            this._watchdogTimer = null;
            if (gen !== this._actionGen || !this._busy)
                return false;
            log('type-as-you-speak: command timed out — clearing busy');
            this._busy = false;
            proc.force_exit();
            return false;
        });
        proc.communicate_utf8_async(null, null, (p, res) => {
            if (this._watchdogTimer !== null) {
                GLib.source_remove(this._watchdogTimer);
                this._watchdogTimer = null;
            }
            // The watchdog already reported, or the extension went away —
            // a killed process also breaks get_exit_status, so stay out.
            if (this._destroyed || gen !== this._actionGen || !this._busy)
                return;
            this._busy = false;
            this._actionProc = null;
            let exit = -1;
            let stderr = '';
            try {
                [, , stderr] = p.communicate_utf8_finish(res);
                exit = p.get_exit_status();
            } catch (e) {
                // The streams broke mid-read; the applet treats a missing
                // exit code as -1.
            }
            if (exit === 0) {
                this._lastError = '';
                log(`type-as-you-speak: ${what} ok`);
            } else {
                this._reportActionFailure(what, exit, String(stderr ?? ''));
            }
            this._updateUi();
            // The action just changed the state: refresh at once so the
            // back-off interval cannot delay the menu's own feedback (#440).
            this._pollStatus();
        });
    }

    _reportActionFailure(what, exit, stderr) {
        let msg = '';
        const trimmed = stderr.trim();
        if (trimmed.length > 0) {
            const lines = trimmed.split('\n');
            msg = ` — ${lines[lines.length - 1].slice(0, 120)}`;
        }
        this._lastError = fmt(_('%1 failed (exit code %2).'), what, exit) + msg;
        log(`type-as-you-speak: ${what} exit=${exit}`);
    }

    // ----- the level meter -----------------------------------------------------
    // Polled only while the menu is open and a session is live (the applet's
    // LevelReader runs under the same condition). The file is small and local;
    // a read failure or a stale sample simply rests the bar at zero.
    _updateMeterTimer() {
        const want = this._menuOpen && this._running && !this._destroyed;
        if (want) {
            if (this._meterTimer === null) {
                this._meterTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, METER_INTERVAL_MS, () => this._readLevel());
                this._readLevel();
            }
        } else {
            if (this._meterTimer !== null) {
                GLib.source_remove(this._meterTimer);
                this._meterTimer = null;
            }
            this._meter.value = 0;
        }
    }

    _readLevel() {
        if (this._destroyed) {
            this._meterTimer = null;
            return false;
        }
        const file = Gio.File.new_for_path(this._levelPath);
        file.load_contents_async(null, (f, res) => {
            if (this._destroyed)
                return;
            let level = 0;
            try {
                const [, contents] = f.load_contents_finish(res);
                const data = JSON.parse(new TextDecoder().decode(contents));
                const now = Date.now() / 1000.0;
                // The validity window status.py applies: a 0–1 level, a
                // sample no older than LEVEL_STALE_S.
                if (typeof data.level === 'number' && data.level >= 0 && data.level <= 1 &&
                    -0.001 <= now - data.ts && now - data.ts <= LEVEL_STALE_S) {
                    level = data.level;
                }
            } catch (e) {
                // absent, unreadable or malformed — rest at zero
            }
            this._meter.value = level;
        });
        return true;
    }

    // ----- look ------------------------------------------------------------------
    _updateUi() {
        this._statusItem.label.text = this._popupStatus();
        this._errorItem.label.text = this._lastError;
        this._errorItem.visible = this._lastError.length > 0;
        this._toggleItem.label.text = this._running ? _('Stop') : _('Start');
        // While nothing is installed the session controls cannot work, so
        // the menu offers the installation entry instead (#420).
        this._toggleItem.visible = this._installed;
        // Cancel (#458) only while a session runs — beside Stop, whose words
        // it must not be confused with.
        this._cancelItem.visible = this._installed && this._running;
        this._monitorItem.visible = this._installed;
        this._settingsItem.visible = this._installed;
        this._installItem.visible = !this._installed;
        // #18-B: the build identity, visible only once a version has been
        // reported (a failed poll keeps the last known one).
        this._versionItem.label.text = this._version ? 'v' + this._version : '';
        this._versionItem.visible = this._version.length > 0;
        this._icon.gicon = this._running ? this._activeIcon : this._idleIcon;
        this._meterRow.visible = this._running;
        this._meterSeparator.visible = this._running;
        // PanelMenu.Button has no tooltip API in current shells; the
        // accessible name carries the applet's tooltip text. (St exposes
        // accessible_name/accessible_role only — verified against the
        // 45–51 St sources; there is no accessible_description.)
        this._button.accessible_name = this._tooltipText();
    }

    _popupStatus() {
        if (!this._installed)
            return _('● Not installed');
        if (this._running) {
            if (this._phase === 'listening')
                return fmt(_('● Listening — %1'), this._detail);
            if (this._phase === 'ready')
                return fmt(_('● Ready — %1'), this._detail);
            if (this._phase === 'processing')
                return fmt(_('● Processing — %1'), this._detail);
            return fmt(_('● Preparing — %1'), this._detail);
        }
        return this._statusOk
            ? fmt(_('● Stopped — %1'), this._detail)
            : _('● Stopped');
    }

    _tooltipText() {
        if (!this._installed)
            return _('Not installed');
        if (this._running) {
            if (this._phase === 'listening')
                return fmt(_('Listening — %1'), this._detail);
            if (this._phase === 'ready')
                return fmt(_('Ready — %1'), this._detail);
            if (this._phase === 'processing')
                return fmt(_('Processing — %1'), this._detail);
            return fmt(_('Preparing — %1'), this._detail);
        }
        return this._statusOk
            ? fmt(_('Stopped — %1'), this._detail)
            : _('Stopped (status unavailable)');
    }
}