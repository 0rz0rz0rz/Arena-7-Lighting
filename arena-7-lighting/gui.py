#!/usr/bin/env python3
"""Control window for the Arena 7 Lighting daemon (GUI v2).

One dark, card-based PySide6 window that owns the v2 config file
(~/.config/arena-7-lighting/config.json, same path/keys as ambient.py):
every widget change writes the full config atomically (tmp + rename) and
the daemon hot-reloads on mtime, so writing is enough. A v1 file is
converted in memory on load (ambient.sanitize_v2 -> migrate_v1_to_v2) and
persisted as v2 on the first change. Service control (autostart,
start/stop, status) goes through `systemctl --user
arena-7-lighting.service`; failures show an inline message, never crash.

In an AppImage there is no systemd unit: with $APPIMAGE set (or
--child-mode), Start/Stop spawn/terminate ambient.py next to gui.py as a
child process and the status poll watches that child. --use-systemd forces
the systemd path; ARENA_CHILD_CMD (shlex-split) overrides the child
command. --selftest grabs the window offscreen to $ARENA_SELFTEST_OUT
(default /tmp/opencode/arena-gui-selftest.png) and exits.

Presets: ~/.config/arena-7-lighting/presets.json maps name -> full v2
config object; the daemon ignores that file. Loading a preset populates
the widgets and writes config.json.

Test seam: CONFIG_PATH / PRESETS_PATH are module attributes read when the
window is constructed. Point both at a temp dir (monkeypatch gui.CONFIG_PATH
and gui.PRESETS_PATH) or pass config_path= / presets_path= to AmbientGUI.
set_zone_color(i, QColor) sets a zone color without the color dialog.
child_mode=True on AmbientGUI (with ARENA_CHILD_CMD) exercises the child
path without an AppImage.
"""

import copy
import json
import os
import shlex
import subprocess
import sys

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QColorDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider, QVBoxLayout, QWidget,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ambient import CONFIG_PATH, sanitize_v2  # noqa: E402

CONFIG_DIR = os.path.dirname(CONFIG_PATH)
PRESETS_PATH = os.path.join(CONFIG_DIR, "presets.json")

SERVICE = "arena-7-lighting.service"
STATUS_POLL_MS = 3000

STYLES = [
    ("ambient", "Ambient"),
    ("static", "Static color"),
    ("cycle", "Color cycle"),
    ("breath", "Breathing"),
    ("off", "Off"),
]
STYLE_KEYS = [key for key, _ in STYLES]
ZONES = ["Left base", "Left rear", "Right base", "Right rear"]

# Dark theme: window #16161d, cards #21212b, violet accent #8b7cf6.
QSS = """
QWidget {
    background-color: #16161d;
    color: #e8e8f0;
}
QLabel { background: transparent; }
QLabel[role="muted"], QLabel[role="value"] { color: #9a9aac; }
QLabel#cardTitle { font-weight: 600; font-size: 14px; }
QLabel#zoneTitle { font-weight: 600; }
QLabel#error { color: #e06c75; }
QFrame#card {
    background-color: #21212b;
    border-radius: 10px;
}
QComboBox {
    background-color: #1b1b24;
    border: 1px solid #33333f;
    border-radius: 6px;
    padding: 4px 26px 4px 8px;
    color: #e8e8f0;
}
QComboBox:focus, QComboBox:on { border: 1px solid #8b7cf6; }
QComboBox:disabled { color: #9a9aac; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView {
    background-color: #21212b;
    border: 1px solid #33333f;
    border-radius: 6px;
    color: #e8e8f0;
    selection-background-color: #8b7cf6;
    selection-color: #16161d;
    outline: none;
}
QLineEdit {
    background-color: #1b1b24;
    border: 1px solid #33333f;
    border-radius: 6px;
    padding: 4px 8px;
    color: #e8e8f0;
    selection-background-color: #8b7cf6;
}
QLineEdit:focus { border: 1px solid #8b7cf6; }
QLineEdit:disabled { color: #9a9aac; }
QPushButton {
    background-color: #2a2a36;
    border: none;
    border-radius: 6px;
    padding: 6px 12px;
    color: #e8e8f0;
}
QPushButton:hover { background-color: #34344a; }
QPushButton:pressed { background-color: #8b7cf6; color: #16161d; }
QPushButton:disabled { color: #9a9aac; background-color: #232330; }
QPushButton#quick {
    background-color: rgba(139, 124, 246, 0.16);
    border: 1px solid rgba(139, 124, 246, 0.55);
    color: #d5cdff;
}
QPushButton#quick:hover { background-color: rgba(139, 124, 246, 0.30); }
QPushButton#quick:disabled {
    background-color: #232330;
    border: 1px solid #33333f;
    color: #9a9aac;
}
QPushButton#swatch {
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    border-radius: 14px;
    border: 2px solid #33333f;
    padding: 0px;
}
QPushButton#swatch:disabled { border: 2px solid #2a2a36; }
QCheckBox { spacing: 8px; background: transparent; }
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #33333f;
    background-color: #1b1b24;
}
QCheckBox::indicator:checked {
    background-color: #8b7cf6;
    border: 1px solid #8b7cf6;
}
QCheckBox::indicator:disabled { background-color: #2a2a36; }
QSlider::groove:horizontal {
    height: 6px;
    border-radius: 3px;
    background-color: #2e2e3a;
}
QSlider::groove:horizontal:disabled { background-color: #26262f; }
QSlider::sub-page:horizontal {
    border-radius: 3px;
    background-color: #8b7cf6;
}
QSlider::add-page:horizontal {
    border-radius: 3px;
    background-color: #2e2e3a;
}
QSlider::handle:horizontal {
    background-color: #8b7cf6;
    width: 12px;
    height: 12px;
    border: 2px solid #16161d;
    border-radius: 8px;
    margin: -6px 0px;
}
QSlider::handle:horizontal:hover {
    width: 14px;
    height: 14px;
    border-radius: 9px;
    margin: -7px 0px;
}
QSlider::handle:horizontal:disabled { background-color: #9a9aac; }
/* state after the subcontrol: "QSlider:disabled::sub-page" misparses and
   paints the whole widget */
QSlider::sub-page:horizontal:disabled { background-color: #9a9aac; }
"""


def child_mode_default(argv=None):
    """True when the daemon runs as a child process, not via systemd.

    Inside an AppImage $APPIMAGE is set; --child-mode forces the same.
    --use-systemd wins over both (for testing)."""
    argv = sys.argv if argv is None else argv
    if "--use-systemd" in argv:
        return False
    return "--child-mode" in argv or bool(os.environ.get("APPIMAGE"))


class AmbientGUI(QWidget):
    """Quick row, four zone cards, global card, presets card."""

    def __init__(self, config_path=None, presets_path=None, child_mode=None):
        super().__init__()
        self.config_path = config_path or CONFIG_PATH
        self.presets_path = presets_path or PRESETS_PATH
        self.child_mode = (child_mode_default() if child_mode is None
                           else bool(child_mode))
        self._child_proc = None
        self.cfg = self._load_config()
        self.presets = self._load_presets()
        self._writing = False  # guards against widget->config loops
        self.setWindowTitle("Arena 7 Lighting")
        self.setMinimumWidth(440)
        self._build()
        self._sync_widgets_from_config()
        self.status_label.setText("daemon: unknown")
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._poll_status)
        self._status_timer.start(STATUS_POLL_MS)
        self._poll_status()
        self.resize(480, self.sizeHint().height())

    # -- config -------------------------------------------------------------

    def _load_config(self):
        """v2 in memory. A v1 file is migrated in memory (sanitize_v2);
        the file on disk is rewritten as v2 on the first change."""
        raw = {}
        try:
            with open(self.config_path) as fh:
                raw = json.load(fh)
        except (OSError, ValueError):
            raw = {}
        return sanitize_v2(raw)

    def _write_config(self):
        if self._writing:
            return
        directory = os.path.dirname(self.config_path)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)
        tmp = self.config_path + ".tmp"
        try:
            with open(tmp, "w") as fh:
                json.dump(self.cfg, fh, indent=2)
                fh.write("\n")
            os.replace(tmp, self.config_path)
        except OSError as exc:
            self.error_label.setText("could not save config: %s" % exc)

    def _load_presets(self):
        try:
            with open(self.presets_path) as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save_presets(self):
        directory = os.path.dirname(self.presets_path)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)
        tmp = self.presets_path + ".tmp"
        try:
            with open(tmp, "w") as fh:
                json.dump(self.presets, fh, indent=2)
                fh.write("\n")
            os.replace(tmp, self.presets_path)
            return True
        except OSError as exc:
            self.error_label.setText("could not save presets: %s" % exc)
            return False

    # -- widgets --------------------------------------------------------------

    def _build(self):
        self.setStyleSheet(QSS)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        quick = QHBoxLayout()
        quick.setSpacing(8)
        for label, style in (("All Ambient", "ambient"), ("All Cycle", "cycle"),
                             ("All Off", "off")):
            btn = QPushButton(label)
            btn.setObjectName("quick")
            btn.clicked.connect(lambda _=False, s=style: self._set_all_styles(s))
            quick.addWidget(btn)
        root.addLayout(quick)

        self.zone_combos = []
        self.zone_swatches = []
        self.zone_hue_sliders = []
        self.zone_hue_values = []
        for i, name in enumerate(ZONES):
            root.addWidget(self._build_zone_card(i, name))

        root.addWidget(self._build_global_card())
        root.addWidget(self._build_presets_card())
        root.addStretch(1)

    def _build_zone_card(self, i, name):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        title = QLabel(name)
        title.setObjectName("zoneTitle")
        lay.addWidget(title)

        row = QHBoxLayout()
        row.setSpacing(8)
        combo = QComboBox()
        combo.addItems([label for _key, label in STYLES])
        combo.setCurrentIndex(STYLE_KEYS.index("ambient"))
        combo.currentIndexChanged.connect(
            lambda idx, i=i: self._on_zone_style(i, idx))
        row.addWidget(combo, 1)
        swatch = QPushButton()
        swatch.setObjectName("swatch")
        swatch.setToolTip("Pick color")
        swatch.clicked.connect(lambda _=False, i=i: self._pick_color(i))
        row.addWidget(swatch)
        lay.addLayout(row)

        hue_row = QHBoxLayout()
        hue_row.setSpacing(8)
        hue_label = QLabel("Hue offset")
        hue_label.setProperty("role", "muted")
        hue = QSlider(Qt.Horizontal)
        hue.setRange(0, 359)
        hue.valueChanged.connect(lambda v, i=i: self._on_zone_hue(i, v))
        hue_value = QLabel("0°")
        hue_value.setProperty("role", "value")
        hue_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        hue_value.setFixedWidth(40)
        hue_row.addWidget(hue_label)
        hue_row.addWidget(hue, 1)
        hue_row.addWidget(hue_value)
        lay.addLayout(hue_row)

        self.zone_combos.append(combo)
        self.zone_swatches.append(swatch)
        self.zone_hue_sliders.append(hue)
        self.zone_hue_values.append(hue_value)
        return card

    def _build_global_card(self):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        title = QLabel("Global")
        title.setObjectName("cardTitle")
        lay.addWidget(title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        self._sliders = {}
        self._value_labels = {}
        self._add_slider(grid, 0, "Brightness", 0, 100, "brightness")
        self._add_slider(grid, 1, "Update rate (CPU)", 1, 30, "fps")
        self._add_slider(grid, 2, "Smoothness", 0, 100, "smoothness")
        self.brightness_slider = self._sliders["brightness"]
        self.fps_slider = self._sliders["fps"]
        self.smooth_slider = self._sliders["smoothness"]
        lay.addLayout(grid)

        self.autostart_check = QCheckBox("Start on login (autostart)")
        self.autostart_check.toggled.connect(self._on_autostart)
        lay.addWidget(self.autostart_check)

        service = QHBoxLayout()
        service.setSpacing(8)
        self.start_btn = QPushButton("Start")
        self.stop_btn = QPushButton("Stop")
        self.start_btn.clicked.connect(lambda: self._run_service("start"))
        self.stop_btn.clicked.connect(lambda: self._run_service("stop"))
        self.status_label = QLabel("daemon: unknown")
        self.status_label.setProperty("role", "muted")
        service.addWidget(self.start_btn)
        service.addWidget(self.stop_btn)
        service.addStretch(1)
        service.addWidget(self.status_label)
        lay.addLayout(service)

        self.error_label = QLabel("")
        self.error_label.setObjectName("error")
        self.error_label.setWordWrap(True)
        lay.addWidget(self.error_label)
        return card

    def _add_slider(self, grid, row, text, lo, hi, key):
        name = QLabel(text)
        name.setProperty("role", "muted")
        grid.addWidget(name, row, 0)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(lo, hi)
        slider.valueChanged.connect(lambda v, k=key: self._on_global(k, v))
        grid.addWidget(slider, row, 1)
        value = QLabel()
        value.setProperty("role", "value")
        value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        value.setFixedWidth(34)
        grid.addWidget(value, row, 2)
        self._sliders[key] = slider
        self._value_labels[key] = value

    def _build_presets_card(self):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        title = QLabel("Presets")
        title.setObjectName("cardTitle")
        lay.addWidget(title)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self.preset_combo = QComboBox()
        self.load_btn = QPushButton("Load")
        self.load_btn.clicked.connect(self._on_load_preset)
        row1.addWidget(self.preset_combo, 1)
        row1.addWidget(self.load_btn)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.preset_name = QLineEdit()
        self.preset_name.setPlaceholderText("Preset name")
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self._on_save_preset)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self._on_delete_preset)
        row2.addWidget(self.preset_name, 1)
        row2.addWidget(self.save_btn)
        row2.addWidget(self.delete_btn)
        lay.addLayout(row2)
        return card

    def _sync_widgets_from_config(self):
        self._writing = True
        g = self.cfg["global"]
        for key, slider in self._sliders.items():
            slider.setValue(g[key])
            self._value_labels[key].setText(str(g[key]))
        self.autostart_check.setChecked(g["autostart"])
        for i, z in enumerate(self.cfg["zones"]):
            self.zone_combos[i].setCurrentIndex(STYLE_KEYS.index(z["style"]))
            self.zone_hue_sliders[i].setValue(z["hue_offset"])
            self.zone_hue_values[i].setText("%d°" % z["hue_offset"])
        self._writing = False
        self._update_zone_controls()

    def _update_zone_controls(self):
        for i, z in enumerate(self.cfg["zones"]):
            color_on = z["style"] in ("static", "breath")
            self.zone_swatches[i].setEnabled(color_on)
            self.zone_swatches[i].setStyleSheet(
                "background-color: rgb(%d, %d, %d);" % tuple(z["color"])
                if color_on else "background-color: #2e2e3a;")
            self.zone_hue_sliders[i].setEnabled(z["style"] == "cycle")

    # -- widget handlers --------------------------------------------------------

    def _on_global(self, key, value):
        if self._writing:
            return
        self.cfg["global"][key] = value
        self._value_labels[key].setText(str(value))
        self._write_config()

    def _on_zone_style(self, i, idx):
        if self._writing:
            return
        self.cfg["zones"][i]["style"] = STYLE_KEYS[idx]
        self._update_zone_controls()
        self._write_config()

    def _on_zone_hue(self, i, v):
        if self._writing:
            return
        self.cfg["zones"][i]["hue_offset"] = v
        self.zone_hue_values[i].setText("%d°" % v)
        self._write_config()

    def set_zone_color(self, i, color):
        """Set zone i's color from a QColor and write the config. Public
        seam for tests (the color dialog is interactive)."""
        self.cfg["zones"][i]["color"] = [color.red(), color.green(),
                                         color.blue()]
        self._update_zone_controls()
        self._write_config()

    def _pick_color(self, i):
        color = QColorDialog.getColor(
            QColor(*self.cfg["zones"][i]["color"]), self,
            "Pick %s color" % ZONES[i])
        if color.isValid():
            self.set_zone_color(i, color)

    def _set_all_styles(self, style):
        if self._writing:
            return
        for z in self.cfg["zones"]:
            z["style"] = style
        self._sync_widgets_from_config()
        self._write_config()

    # -- service control ---------------------------------------------------------

    def _systemctl(self, *args):
        """Run systemctl --user; return (ok, message)."""
        cmd = ["systemctl", "--user"] + list(args)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        if proc.returncode == 0:
            return True, ""
        return False, (proc.stderr.strip() or proc.stdout.strip()
                       or "exit %d" % proc.returncode)

    def _child_argv(self):
        """argv for the child ambient.py. ARENA_CHILD_CMD (shlex-split)
        overrides — probes point it at a harmless stand-in."""
        override = os.environ.get("ARENA_CHILD_CMD")
        if override:
            return shlex.split(override)
        ambient_py = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "ambient.py")
        return [sys.executable, ambient_py, "--config", self.config_path]

    def _start_child(self):
        """Spawn ambient.py as a child process; return (ok, message)."""
        if self._child_proc is not None and self._child_proc.poll() is None:
            return True, ""
        try:
            self._child_proc = subprocess.Popen(
                self._child_argv(),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            return False, str(exc)
        return True, ""

    def _stop_child(self):
        """Terminate the child ambient.py; return (ok, message)."""
        proc = self._child_proc
        self._child_proc = None
        if proc is None or proc.poll() is not None:
            return True, ""
        try:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
        except OSError as exc:
            return False, str(exc)
        return True, ""

    def _on_autostart(self, checked):
        if self._writing:
            return
        previous = self.cfg["global"]["autostart"]
        self.cfg["global"]["autostart"] = checked
        if self.child_mode:
            # no systemd unit inside an AppImage: just remember the setting
            self.error_label.setText("")
            self._write_config()
            return
        ok, msg = self._systemctl("enable" if checked else "disable", SERVICE)
        if ok:
            self.error_label.setText("")
        else:
            self._writing = True
            self.cfg["global"]["autostart"] = previous
            self.autostart_check.setChecked(previous)
            self._writing = False
            self.error_label.setText(
                "autostart %s failed: %s" % ("enable" if checked else "disable",
                                             msg))
        self._write_config()

    def _run_service(self, action):
        if self.child_mode:
            ok, msg = (self._start_child() if action == "start"
                       else self._stop_child())
        else:
            ok, msg = self._systemctl(action, SERVICE)
        self.error_label.setText("" if ok else "%s failed: %s" % (action, msg))

    def _poll_status(self):
        if self.child_mode:
            running = (self._child_proc is not None
                       and self._child_proc.poll() is None)
            state = "running" if running else "stopped"
        else:
            try:
                proc = subprocess.run(
                    ["systemctl", "--user", "is-active", SERVICE],
                    capture_output=True, text=True, timeout=5)
                state = {0: "running", 3: "stopped"}.get(proc.returncode,
                                                          "unknown")
            except (OSError, subprocess.TimeoutExpired):
                state = "unknown"
        self.status_label.setText("daemon: %s" % state)

    # -- presets --------------------------------------------------------------------

    def _refresh_presets(self, select=None):
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        self.preset_combo.addItems(sorted(self.presets))
        if select in self.presets:
            self.preset_combo.setCurrentText(select)
        elif self.preset_combo.count():
            self.preset_combo.setCurrentIndex(0)
        has = bool(self.preset_combo.count())
        self.load_btn.setEnabled(has)
        self.delete_btn.setEnabled(has)
        self.preset_combo.blockSignals(False)

    def _on_save_preset(self):
        name = self.preset_name.text().strip()
        if not name:
            self.error_label.setText("preset needs a name")
            return
        self.presets[name] = copy.deepcopy(self.cfg)
        if self._save_presets():
            self._refresh_presets(select=name)
            self.preset_name.clear()
            self.error_label.setText("")

    def _on_load_preset(self):
        name = self.preset_combo.currentText()
        if name not in self.presets:
            self.error_label.setText("no preset selected")
            return
        self.cfg = sanitize_v2(self.presets[name])
        self._sync_widgets_from_config()
        self._write_config()
        self.error_label.setText("")

    def _on_delete_preset(self):
        name = self.preset_combo.currentText()
        if name not in self.presets:
            self.error_label.setText("no preset selected")
            return
        del self.presets[name]
        self._save_presets()
        self._refresh_presets()


def main():
    app = QApplication(sys.argv)
    if "--selftest" in sys.argv:
        out = os.environ.get("ARENA_SELFTEST_OUT",
                             "/tmp/opencode/arena-gui-selftest.png")
        directory = os.path.dirname(os.path.abspath(out))
        os.makedirs(directory, exist_ok=True)
        window = AmbientGUI()
        window.show()
        app.processEvents()  # one tick of the event loop
        ok = window.grab().save(out)
        print(out)
        return 0 if ok else 1
    window = AmbientGUI()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())