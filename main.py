#!/usr/bin/env python3
"""Трей-приложение для управления HTTP-прокси на Android-устройствах через ADB."""

# Copyright (C) 2026 <ваше имя>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

import os

os.environ["PYSTRAY_BACKEND"] = "appindicator"

import subprocess
import threading
import time
from pathlib import Path

import pystray
import tomli_w
from PIL import Image, ImageDraw

# ============ КОНФИГ ============
DEFAULT_CONFIG = {
    "proxy": {"address": "192.168.0.209:8888"},
    "adb": {"bin": "adb", "timeout": 8},
    "ui": {"poll_interval": 3},
}


def config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "android-proxy-tray" / "config.toml"


def load_config() -> dict:
    path = config_path()
    cfg = {k: dict(v) for k, v in DEFAULT_CONFIG.items()}  # глубокий клон

    if not path.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if tomli_w is not None:
                with path.open("wb") as f:
                    tomli_w.dump(cfg, f)
                print(f"[config] создан {path}")
            else:
                # без tomli-w просто не создаём файл
                print(f"[config] файл не найден, используются значения по умолчанию")
        except Exception as exc:
            print(f"[config] не удалось создать {path}: {exc}")
        return cfg

    try:
        with path.open("rb") as f:
            user = tomllib.load(f)
    except Exception as exc:
        print(f"[config] ошибка чтения {path}: {exc}, беру дефолты")
        return cfg

    for section, values in user.items():
        if isinstance(values, dict):
            cfg.setdefault(section, {}).update(values)
    return cfg


def save_config(cfg: dict) -> bool:
    if tomli_w is None:
        print("[config] tomli-w не установлен — сохранение невозможно")
        return False
    path = config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            tomli_w.dump(cfg, f)
        return True
    except Exception as exc:
        print(f"[config] ошибка записи {path}: {exc}")
        return False


CFG = load_config()
PROXY_ADDRESS = CFG["proxy"]["address"]
ADB_BIN = CFG["adb"]["bin"]
ADB_TIMEOUT = int(CFG["adb"]["timeout"])
POLL_INTERVAL = int(CFG["ui"]["poll_interval"])
# ===============================


# ---------- ADB helpers ----------
def adb_cmd(*args, serial=None, timeout=ADB_TIMEOUT):
    """Выполнить adb-команду. serial=None → без -s (для общих команд)."""
    cmd = [ADB_BIN]
    if serial:
        cmd += ["-s", serial]
    cmd += list(args)
    try:
        res = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
        if res.returncode != 0:
            print(f"[adb error] {' '.join(cmd)}\n{res.stderr.strip()}")
            return None
        return res.stdout.strip()
    except FileNotFoundError:
        print(f"[error] adb не найден: {ADB_BIN}")
        return None
    except subprocess.TimeoutExpired:
        print(f"[error] Таймаут: {' '.join(cmd)}")
        return None


def list_devices():
    """Вернуть список серийников устройств в состоянии device."""
    out = adb_cmd("devices")
    if not out:
        return []
    serials = []
    for line in out.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            serials.append(parts[0])
    return serials


def get_proxy_state(serial):
    """True — прокси включён, False — выключен, None — ошибка связи."""
    value = adb_cmd("shell", "settings", "get", "global", "http_proxy", serial=serial)
    if value is None:
        return None
    value = value.strip()
    if value in ("null", ":0", "0.0.0.0:0", ""):
        return False
    return True


def set_proxy(serial, enabled: bool):
    if enabled:
        return (
            adb_cmd(
                "shell",
                "settings",
                "put",
                "global",
                "http_proxy",
                PROXY_ADDRESS,
                serial=serial,
            )
            is not None
        )
    return (
        adb_cmd("shell", "settings", "put", "global", "http_proxy", ":0", serial=serial)
        is not None
    )


def ask_proxy_address(current: str) -> str | None:
    """Показать диалог ввода адреса. Вернуть строку или None, если отменили."""
    try:
        import tkinter as tk
        from tkinter import simpledialog
    except ImportError:
        print("[ui] tkinter не установлен (pacman -S tk)")
        return None

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    value = simpledialog.askstring(
        "Android Proxy",
        "Адрес прокси (host:port):",
        initialvalue=current,
        parent=root,
    )
    root.destroy()
    if value is None:
        return None
    value = value.strip()
    return value or None


# ---------- Иконка ----------
def make_icon(enabled: bool) -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    color = (60, 180, 90, 255) if enabled else (150, 150, 150, 255)
    draw.ellipse((4, 4, size - 4, size - 4), fill=color)
    draw.line((24, 18, 24, 46), fill=(255, 255, 255, 255), width=6)
    draw.arc((24, 18, 46, 38), start=-90, end=90, fill=(255, 255, 255, 255), width=6)
    return img


# ---------- Приложение ----------
class ProxyTrayApp:
    def __init__(self):
        # serial -> bool|None ; None значит «неизвестно»
        self.states: dict[str, bool | None] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()

        self.icon = pystray.Icon(
            "android_proxy",
            icon=make_icon(False),
            title="Android Proxy",
            menu=self._build_menu(),
        )

    # ---------- меню ----------
    def _device_submenu(self, serial: str) -> pystray.Menu:
        state = self.states.get(serial)
        label = {True: "ВКЛ", False: "ВЫКЛ", None: "?"}[state]
        return pystray.Menu(
            pystray.MenuItem(
                f"[{serial}]  прокси: {label}",
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Включить прокси",
                self._make_toggle(serial, True),
                enabled=lambda i: state is not True,
            ),
            pystray.MenuItem(
                "Выключить прокси",
                self._make_toggle(serial, False),
                enabled=lambda i: state is not False,
            ),
        )

    def _build_menu(self) -> pystray.Menu:
        overall = any(v is True for v in self.states.values())
        any_off = any(v is not True for v in self.states.values())
        any_on = any(v is True for v in self.states.values())
        devices = list(self.states.keys())

        items: list[pystray.MenuItem] = [
            pystray.MenuItem(
                f"Итого: {'ВКЛ' if overall else 'ВЫКЛ'}",
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
        ]

        if len(devices) == 1:
            # ---- Одно устройство: плоское меню ----
            serial = devices[0]
            state = self.states.get(serial)
            label = {True: "ВКЛ", False: "ВЫКЛ", None: "?"}[state]
            items += [
                pystray.MenuItem(
                    f"Устройство: {serial} ({label})",
                    None,
                    enabled=False,
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    "Включить прокси",
                    self._make_toggle(serial, True),
                    enabled=lambda i: self.states.get(serial) is not True,
                ),
                pystray.MenuItem(
                    "Выключить прокси",
                    self._make_toggle(serial, False),
                    enabled=lambda i: self.states.get(serial) is not False,
                ),
            ]
        elif len(devices) >= 2:
            # ---- Несколько устройств: подменю ----
            device_items = [
                pystray.MenuItem(serial, self._device_submenu(serial))
                for serial in devices
            ]
            items += [
                pystray.MenuItem("Устройства", pystray.Menu(*device_items)),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    "Включить на всех",
                    self._on_enable_all,
                    enabled=lambda i: any_off,
                ),
                pystray.MenuItem(
                    "Выключить на всех",
                    self._on_disable_all,
                    enabled=lambda i: any_on,
                ),
            ]
        else:
            # ---- Нет устройств ----
            items += [
                pystray.MenuItem("(нет устройств)", None, enabled=False),
            ]

        items += [
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Обновить статус", self._on_refresh),
            pystray.MenuItem("Обновить список устройств", self._on_rescan),
            pystray.MenuItem(
                f"Адрес прокси: {PROXY_ADDRESS}",
                self._on_edit_proxy,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Выход", self._on_quit),
        ]
        return pystray.Menu(*items)

    def _on_edit_proxy(self, icon, item):
        global PROXY_ADDRESS
        new_addr = ask_proxy_address(PROXY_ADDRESS)
        if not new_addr or new_addr == PROXY_ADDRESS:
            return
        PROXY_ADDRESS = new_addr
        CFG["proxy"]["address"] = new_addr
        if save_config(CFG):
            print(f"[config] адрес прокси сохранён: {new_addr}")
        else:
            print(f"[config] адрес изменён в памяти, но не сохранён на диск")
        self._refresh_ui()

        for serial, state in list(self.states.items()):
            if state is True:
                set_proxy(serial, True)

    # ---------- действия ----------
    def _make_toggle(self, serial: str, enabled: bool):
        def handler(icon, item):
            ok = set_proxy(serial, enabled)
            if ok:
                with self._lock:
                    self.states[serial] = enabled
                self._refresh_ui()

        return handler

    def _on_enable_all(self, icon, item):
        for serial in list(self.states.keys()):
            if self.states.get(serial) is not True and set_proxy(serial, True):
                with self._lock:
                    self.states[serial] = True
        self._refresh_ui()

    def _on_disable_all(self, icon, item):
        for serial in list(self.states.keys()):
            if self.states.get(serial) is not False and set_proxy(serial, False):
                with self._lock:
                    self.states[serial] = False
        self._refresh_ui()

    def _on_refresh(self, icon, item):
        self._poll_once()
        self._refresh_ui()

    def _on_rescan(self, icon, item):
        self._rescan_devices()
        self._poll_once()
        self._refresh_ui()

    def _on_quit(self, icon, item):
        self._stop.set()
        icon.stop()

    # ---------- состояние ----------
    def _refresh_ui(self):
        with self._lock:
            overall = any(v is True for v in self.states.values())
        self.icon.icon = make_icon(overall)
        self.icon.title = (
            f"Android Proxy: ВКЛ ({PROXY_ADDRESS})"
            if overall
            else "Android Proxy: ВЫКЛ"
        )
        self.icon.menu = self._build_menu()

    def _rescan_devices(self):
        devices = list_devices()
        with self._lock:
            for d in devices:
                self.states.setdefault(d, None)
            # удалить устройства, которых больше нет
            for d in list(self.states.keys()):
                if d not in devices:
                    del self.states[d]

    def _poll_once(self):
        with self._lock:
            serials = list(self.states.keys())
        for serial in serials:
            state = get_proxy_state(serial)
            if state is not None:
                with self._lock:
                    self.states[serial] = state

    def _poll_loop(self):
        while not self._stop.is_set():
            try:
                self._poll_once()
                self._refresh_ui()
            except Exception as exc:  # noqa: BLE001
                print(f"[poll error] {exc}")
            self._stop.wait(POLL_INTERVAL)

    # ---------- запуск ----------
    def run(self):
        self._rescan_devices()
        self._poll_once()
        self._refresh_ui()
        threading.Thread(target=self._poll_loop, daemon=True).start()
        self.icon.run()


if __name__ == "__main__":
    ProxyTrayApp().run()
