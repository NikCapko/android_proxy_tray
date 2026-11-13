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

import shutil
import socket
import subprocess
import threading
import tomllib
from pathlib import Path

import pystray
import tomli_w
from PIL import Image, ImageDraw

# ============ КОНФИГ ============
DEFAULT_CONFIG = {
    "proxy": {
        "address": "192.168.0.209:8888",
        "launcher": "",  # путь к исполняемому файлу-скрипту; "" = выключено
        "launcher_args": [],  # список аргументов
        "launcher_cwd": "",  # рабочий каталог; "" = текущий
    },
    "adb": {"bin": "adb", "timeout": 8},
    "ui": {"poll_interval": 3},
}


def config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "android-proxy-tray" / "config.toml"


def load_config() -> dict:
    path = config_path()
    cfg = {k: dict(v) for k, v in DEFAULT_CONFIG.items()}

    if not path.exists():
        try:
            ensure_config_file()
        except Exception as exc:
            print(f"[config] не удалось создать {path}: {exc}")
        return cfg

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
PROXY_LAUNCHER = CFG["proxy"].get("launcher", "")
LAUNCHER_ARGS = list(CFG["proxy"].get("launcher_args", []))
LAUNCHER_CWD = CFG["proxy"].get("launcher_cwd", "") or None
ADB_BIN = CFG["adb"]["bin"]
ADB_TIMEOUT = int(CFG["adb"]["timeout"])
POLL_INTERVAL = int(CFG["ui"]["poll_interval"])
# ===============================


def get_local_ip() -> str | None:
    """IP в локальной сети, через который виден телефон (UDP-трюк)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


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
    """Диалог ввода host:port + кнопка подстановки локального IP."""
    try:
        import tkinter as tk
    except ImportError:
        print("[ui] tkinter не установлен (pacman -S tk)")
        return None

    root = tk.Tk()
    root.title("Адрес прокси")
    root.attributes("-topmost", True)
    root.resizable(False, False)

    tk.Label(root, text="Адрес прокси (host:port):").grid(
        row=0, column=0, columnspan=3, sticky="w", padx=10, pady=(10, 2)
    )
    entry = tk.Entry(root, width=32)
    entry.insert(0, current)
    entry.grid(row=1, column=0, columnspan=3, padx=10, sticky="we")
    entry.focus_set()
    entry.selection_range(0, tk.END)

    def insert_local_ip():
        ip = get_local_ip()
        if not ip:
            print("[ui] не удалось определить локальный IP")
            return
        # подставляем только host, порт оставляем как в текущем поле
        text = entry.get().strip()
        port = "8888"
        if ":" in text:
            port = text.rsplit(":", 1)[1] or port
        entry.delete(0, tk.END)
        entry.insert(0, f"{ip}:{port}")

    result = {"value": None}

    def on_ok():
        result["value"] = entry.get().strip() or None
        root.destroy()

    def on_cancel():
        root.destroy()

    tk.Button(root, text="Подставить IP компьютера", command=insert_local_ip).grid(
        row=2, column=0, columnspan=3, padx=10, pady=(6, 0), sticky="we"
    )
    tk.Button(root, text="Отмена", command=on_cancel).grid(
        row=3, column=0, padx=10, pady=10, sticky="we"
    )
    tk.Button(root, text="OK", command=on_ok).grid(
        row=3, column=1, columnspan=2, padx=10, pady=10, sticky="we"
    )

    root.bind("<Return>", lambda e: on_ok())
    root.bind("<Escape>", lambda e: on_cancel())
    root.mainloop()
    return result["value"]


def ask_file_path(title: str, initial: str = "") -> str | None:
    """Диалог выбора исполняемого файла. None = отмена."""
    try:
        from tkinter import Tk, filedialog
    except ImportError:
        print("[ui] tkinter не установлен (pacman -S tk)")
        return None

    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    path = filedialog.askopenfilename(
        title=title,
        initialfile=initial or None,
        filetypes=[
            ("Исполняемые и скрипты", "*.sh *.py *"),
            ("Все файлы", "*"),
        ],
    )
    root.destroy()
    if not path:
        return None
    return path


def open_in_editor(path: Path) -> bool:
    """Открыть файл в $VISUAL / $EDITOR / xdg-open. True — если удалось запустить."""
    editors: list[list[str]] = []
    for env in ("VISUAL", "EDITOR"):
        value = os.environ.get(env, "").strip()
        if value:
            # Поддержка значений вида "code --wait" или "vim"
            editors.append(value.split())
            break
    if not editors:
        # Фолбэк — системный ассоциатор
        if shutil.which("xdg-open"):
            editors.append(["xdg-open"])
        elif shutil.which("gio"):
            editors.append(["gio", "open"])
        else:
            print("[config] не найден ни $VISUAL/$EDITOR, ни xdg-open/gio")
            return False

    cmd = editors[0] + [str(path)]
    try:
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        print(f"[config] открываю: {' '.join(cmd)}")
        return True
    except FileNotFoundError:
        print(f"[config] редактор не найден: {cmd[0]}")
        return False
    except OSError as exc:
        print(f"[config] ошибка запуска редактора: {exc}")
        return False


def ensure_config_file() -> Path:
    """Создать config.toml из DEFAULT_CONFIG, если его нет. Вернуть путь."""
    path = config_path()
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    if tomli_w is None:
        # без tomli-w пишем хотя бы минимальный текст
        path.write_text(
            "# config для android-proxy-tray\n"
            "# tomli-w не установлен — файл создан вручную\n"
            "[proxy]\n"
            f'address = "{DEFAULT_CONFIG["proxy"]["address"]}"\n'
            'launcher = ""\n'
            "launcher_args = []\n"
            'launcher_cwd = ""\n'
            "\n[adb]\n"
            f'bin = "{DEFAULT_CONFIG["adb"]["bin"]}"\n'
            f"timeout = {DEFAULT_CONFIG['adb']['timeout']}\n"
            "\n[ui]\n"
            f"poll_interval = {DEFAULT_CONFIG['ui']['poll_interval']}\n",
            encoding="utf-8",
        )
        print(f"[config] создан (без tomli-w): {path}")
    else:
        with path.open("wb") as f:
            tomli_w.dump(DEFAULT_CONFIG, f)
        print(f"[config] создан: {path}")
    return path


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

        self.launcher_proc: subprocess.Popen | None = None
        self._launcher_lock = threading.Lock()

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

            pystray.MenuItem(
                f"Адрес прокси: {PROXY_ADDRESS}",
                self._on_edit_proxy,
            ),
            pystray.MenuItem(
                f"Скрипт прокси: {PROXY_LAUNCHER or '(не задан)'}",
                self._on_edit_launcher,
            ),
            pystray.MenuItem(
                "Остановить прокси"
                if self._is_launcher_running()
                else "Запустить прокси",
                self._on_stop_launcher
                if self._is_launcher_running()
                else self._on_start_launcher,
                enabled=lambda i: bool(PROXY_LAUNCHER) or self._is_launcher_running(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Обновить статус", self._on_refresh),
            pystray.MenuItem("Обновить список устройств", self._on_rescan),
            pystray.MenuItem("Открыть конфиг", self._on_open_config),
            pystray.MenuItem("Перечитать конфиг", self._on_reload_config),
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
        self._stop_launcher()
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

    # ---------- лаунчер прокси ----------
    def _is_launcher_running(self) -> bool:
        with self._launcher_lock:
            return self.launcher_proc is not None and self.launcher_proc.poll() is None

    def _start_launcher(self):
        global PROXY_LAUNCHER
        if not PROXY_LAUNCHER:
            print("[launcher] путь не задан — откройте «Настройки прокси…»")
            return
        if self._is_launcher_running():
            print("[launcher] уже запущен")
            return
        cmd = [PROXY_LAUNCHER, *LAUNCHER_ARGS]
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=LAUNCHER_CWD,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,  # отвязать от нашего процесса
            )
        except FileNotFoundError:
            print(f"[launcher] файл не найден: {PROXY_LAUNCHER}")
            return
        except OSError as exc:
            print(f"[launcher] ошибка запуска: {exc}")
            return
        with self._launcher_lock:
            self.launcher_proc = proc
        print(f"[launcher] запущен PID={proc.pid}: {' '.join(cmd)}")
        self._refresh_ui()

    def _stop_launcher(self):
        with self._launcher_lock:
            proc = self.launcher_proc
            self.launcher_proc = None
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        except Exception as exc:
            print(f"[launcher] ошибка остановки: {exc}")
        print("[launcher] остановлен")
        self._refresh_ui()

    def _on_start_launcher(self, icon, item):
        self._start_launcher()

    def _on_stop_launcher(self, icon, item):
        self._stop_launcher()

    def _on_edit_launcher(self, icon, item):
        global PROXY_LAUNCHER, LAUNCHER_ARGS, LAUNCHER_CWD
        path = ask_file_path(
            "Путь к скрипту/программе прокси",
            initial=PROXY_LAUNCHER,
        )
        if path is None:
            return
        PROXY_LAUNCHER = path.strip()
        CFG["proxy"]["launcher"] = PROXY_LAUNCHER
        if save_config(CFG):
            print(f"[config] launcher сохранён: {PROXY_LAUNCHER or '(пусто)'}")
        self._refresh_ui()

    def _on_reload_config(self, icon, item):
        global PROXY_ADDRESS, PROXY_LAUNCHER, LAUNCHER_ARGS, LAUNCHER_CWD
        global ADB_BIN, ADB_TIMEOUT, POLL_INTERVAL
        new_cfg = load_config()
        PROXY_ADDRESS  = new_cfg["proxy"]["address"]
        PROXY_LAUNCHER = new_cfg["proxy"].get("launcher", "")
        LAUNCHER_ARGS  = list(new_cfg["proxy"].get("launcher_args", []))
        LAUNCHER_CWD   = new_cfg["proxy"].get("launcher_cwd", "") or None
        ADB_BIN        = new_cfg["adb"]["bin"]
        ADB_TIMEOUT    = int(new_cfg["adb"]["timeout"])
        POLL_INTERVAL  = int(new_cfg["ui"]["poll_interval"])
        # заменяем глобальный CFG, чтобы последующие save_config писали поверх
        CFG.clear()
        CFG.update(new_cfg)
        print("[config] перечитан")
        self._refresh_ui()

    def _on_open_config(self, icon, item):
        try:
            path = ensure_config_file()
        except Exception as exc:
            print(f"[config] не удалось создать {path}: {exc}")
            return
        open_in_editor(path)

    # ---------- запуск ----------
    def run(self):
        self._rescan_devices()
        self._poll_once()
        self._refresh_ui()
        threading.Thread(target=self._poll_loop, daemon=True).start()
        self.icon.run()


if __name__ == "__main__":
    ProxyTrayApp().run()
