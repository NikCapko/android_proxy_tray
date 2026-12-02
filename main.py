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

import io
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

# Бэкенд pystray выбирается до его импорта: на Linux — AppIndicator,
# на macOS — Cocoa (darwin).
IS_MACOS = sys.platform == "darwin"
if IS_MACOS:
    os.environ.setdefault("PYSTRAY_BACKEND", "darwin")
else:
    os.environ["PYSTRAY_BACKEND"] = "appindicator"

import pystray
from PIL import Image, ImageDraw

try:
    import tomli_w
except ImportError:  # чтение работает через tomllib, запись — недоступна
    tomli_w = None

if IS_MACOS:
    try:
        from PyObjCTools import AppHelper
    except ImportError:  # без pyobjc обновляем UI в текущем потоке
        AppHelper = None
else:
    try:
        import tkinter as tk
        from tkinter import Tk, filedialog
    except ImportError:  # tkinter нужен только для диалогов на Linux
        tk = None
        Tk = filedialog = None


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


def default_proxy_address() -> str:
    """Адрес прокси по умолчанию: IP этого компьютера и порт 8888."""
    ip = get_local_ip()
    if not ip:
        print("[config] не удалось определить IP — использую 127.0.0.1")
        return "127.0.0.1:8888"
    return f"{ip}:8888"


# ============ КОНФИГ ============
DEFAULT_CONFIG = {
    "proxy": {
        "address": default_proxy_address(),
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


def normalize_launcher_path(path: str) -> str:
    """Убрать хвостовой слэш (macOS-диалог отдаёт .app с ним)."""
    value = path.strip()
    if value != "/" and value.endswith("/"):
        value = value.rstrip("/")
    return value


def resolve_adb_bin(bin_name: str) -> str:
    """Развернуть имя adb в полный путь, если возможно.

    У приложений, запущенных из Finder/.app (а также из launchd), на macOS
    урезанный PATH без /opt/homebrew/bin и /usr/local/bin, поэтому ищем
    adb ещё в типовых местах Homebrew и Android SDK.
    """
    if not bin_name or os.sep in bin_name:
        return bin_name
    found = shutil.which(bin_name)
    if found:
        return found

    candidates = []
    for env_name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = os.environ.get(env_name)
        if root:
            candidates.append(Path(root) / "platform-tools" / bin_name)
    home = Path.home()
    candidates += [
        Path("/opt/homebrew/bin") / bin_name,
        Path("/usr/local/bin") / bin_name,
        home / "Library" / "Android" / "sdk" / "platform-tools" / bin_name,
        home / "Android" / "Sdk" / "platform-tools" / bin_name,
    ]
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            print(f"[adb] использую {candidate}")
            return str(candidate)
    return bin_name


LOG_MAX_BYTES = 5 * 1024 * 1024


def log_path() -> Path:
    """Путь к файлу логов приложения."""
    if IS_MACOS:
        return Path.home() / "Library" / "Logs" / "android-proxy-tray.log"
    state = os.environ.get("XDG_STATE_HOME")
    base = Path(state) if state else Path.home() / ".local" / "state"
    return base / "android-proxy-tray" / "android-proxy-tray.log"


class _Tee:
    """Дублировать вывод в консоль и в файл лога."""

    def __init__(self, stream, log_file):
        self._stream = stream
        self._log_file = log_file

    def write(self, text):
        if self._stream is not None:
            try:
                self._stream.write(text)
            except (OSError, ValueError):
                pass
        self._log_file.write(text)
        return len(text)

    def flush(self):
        if self._stream is not None:
            try:
                self._stream.flush()
            except (OSError, ValueError):
                pass
        self._log_file.flush()

    def isatty(self):
        return bool(self._stream is not None and self._stream.isatty())

    def __getattr__(self, name):
        if self._stream is None:
            raise AttributeError(name)
        return getattr(self._stream, name)


def setup_file_logging() -> None:
    """Дублировать stdout/stderr в файл: у windowed-.app нет консоли."""
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > LOG_MAX_BYTES:
            rotated = path.with_name(path.name + ".1")
            rotated.unlink(missing_ok=True)
            path.rename(rotated)
        log_file = path.open("a", encoding="utf-8", buffering=1)
    except OSError as exc:
        if sys.stderr is not None:
            print(f"[log] не удалось открыть {path}: {exc}")
        return
    sys.stdout = _Tee(sys.stdout, log_file)
    sys.stderr = _Tee(sys.stderr, log_file)
    print(f"[log] пишу в {path}")


setup_file_logging()
CFG = load_config()
PROXY_ADDRESS = CFG["proxy"]["address"]
PROXY_LAUNCHER = normalize_launcher_path(CFG["proxy"].get("launcher", ""))
LAUNCHER_ARGS = list(CFG["proxy"].get("launcher_args", []))
LAUNCHER_CWD = CFG["proxy"].get("launcher_cwd", "") or None
ADB_BIN = resolve_adb_bin(CFG["adb"]["bin"])
ADB_TIMEOUT = int(CFG["adb"]["timeout"])
POLL_INTERVAL = int(CFG["ui"]["poll_interval"])
# ===============================


def call_on_main_thread(fn):
    """Выполнить fn в главном потоке (нужно для AppKit на macOS)."""
    if not IS_MACOS:
        fn()
        return
    try:
        from PyObjCTools import AppHelper
    except ImportError:
        # pyobjc обязателен для бэкенда darwin; на всякий случай не падаем
        fn()
        return
    AppHelper.callAfter(fn)


def applescript_quote(value: str) -> str:
    """Экранировать строку для вставки в строковый литерал AppleScript."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def run_osascript(script: str) -> str | None:
    """Выполнить AppleScript. None — ошибка или отмена диалога."""
    try:
        res = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except FileNotFoundError:
        print("[ui] osascript не найден")
        return None
    except OSError as exc:
        print(f"[ui] ошибка запуска osascript: {exc}")
        return None
    if res.returncode != 0:
        err = res.stderr.strip()
        # -128 / "User canceled" — пользователь нажал «Отмена»
        if "-128" in err or "User canceled" in err:
            return None
        print(f"[ui] osascript: {err}")
        return None
    return res.stdout.strip()


def tk_install_hint() -> str:
    return "brew install python-tk" if IS_MACOS else "pacman -S tk"


# ---------- macOS .app-бандлы ----------
def is_macos_app(path: str) -> bool:
    """Является ли путь macOS .app-бандлом."""
    return IS_MACOS and Path(path.strip().rstrip("/")).suffix.lower() == ".app"


def macos_app_executable_dir(app_path: str) -> Path:
    """Каталог с исполняемым файлом внутри .app-бандла."""
    return Path(app_path.strip().rstrip("/")) / "Contents" / "MacOS"


def macos_app_running(app_path: str) -> bool:
    """Запущен ли процесс из .app-бандла (через pgrep)."""
    if not is_macos_app(app_path):
        return False
    pattern = f"^{re.escape(str(macos_app_executable_dir(app_path)))}/"
    try:
        res = subprocess.run(
            ["pgrep", "-f", pattern],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError as exc:
        print(f"[launcher] pgrep: {exc}")
        return False
    return res.returncode == 0


def macos_app_bundle_id(app_path: str) -> str | None:
    """CFBundleIdentifier приложения; None, если прочитать не удалось."""
    info = Path(app_path.strip().rstrip("/")) / "Contents" / "Info"
    try:
        res = subprocess.run(
            ["defaults", "read", str(info), "CFBundleIdentifier"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        print(f"[launcher] defaults: {exc}")
        return None
    if res.returncode != 0:
        return None
    return res.stdout.strip() or None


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
    if IS_MACOS:
        return _ask_proxy_address_macos(current)
    return _ask_proxy_address_tk(current)


def _ask_proxy_address_tk(current: str) -> str | None:
    """Диалог на tkinter (Linux)."""
    try:
        import tkinter as tk
    except ImportError:
        print(f"[ui] tkinter не установлен ({tk_install_hint()})")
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


def _ask_proxy_address_macos(current: str) -> str | None:
    """Диалог на AppleScript (macOS)."""

    def show(value: str) -> str | None:
        script = (
            'set dlg to display dialog "Адрес прокси (host:port):" '
            f'default answer "{applescript_quote(value)}" '
            'with title "Адрес прокси" '
            'buttons {"Отмена", "Подставить IP", "OK"} '
            'default button "OK"\n'
            'return (button returned of dlg) & "|" & (text returned of dlg)'
        )
        out = run_osascript(script)
        if out is None:
            return None
        button, _, text = out.partition("|")
        if button == "Подставить IP":
            ip = get_local_ip()
            if not ip:
                print("[ui] не удалось определить локальный IP")
                return show(value)
            # подставляем только host, порт оставляем как в текущем поле
            port = "8888"
            if ":" in value:
                port = value.rsplit(":", 1)[1] or port
            return show(f"{ip}:{port}")
        text = text.strip()
        return text or None

    return show(current)


def _ask_file_path_macos(title: str, initial: str) -> str | None:
    """Диалог выбора файла на AppleScript (macOS)."""
    command = f'set f to choose file with prompt "{applescript_quote(title)}"'
    if initial:
        initial_path = Path(initial)
        location = initial_path if initial_path.exists() else initial_path.parent
        command += (
            f' default location (POSIX file "{applescript_quote(str(location))}")'
        )
    return run_osascript(command + "\nreturn POSIX path of f")


def ask_file_path(title: str, initial: str = "") -> str | None:
    """Диалог выбора исполняемого файла. None = отмена."""
    if IS_MACOS:
        return _ask_file_path_macos(title, initial)
    return _ask_file_path_tk(title, initial)


def _ask_file_path_tk(title: str, initial: str) -> str | None:
    """Диалог выбора файла на tkinter (Linux)."""
    try:
        from tkinter import Tk, filedialog
    except ImportError:
        print(f"[ui] tkinter не установлен ({tk_install_hint()})")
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
    """Открыть файл в $VISUAL / $EDITOR / системном ассоциаторе."""
    editors: list[list[str]] = []
    for env in ("VISUAL", "EDITOR"):
        value = os.environ.get(env, "").strip()
        if value:
            # Поддержка значений вида "code --wait" или "vim"
            editors.append(value.split())
            break
    if not editors:
        # Фолбэк — системный ассоциатор
        if IS_MACOS and shutil.which("open"):
            editors.append(["open", "-t"])  # открыть в текстовом редакторе
        elif shutil.which("xdg-open"):
            editors.append(["xdg-open"])
        elif shutil.which("gio"):
            editors.append(["gio", "open"])
        else:
            print(
                "[config] не найден ни $VISUAL/$EDITOR, "
                "ни open/xdg-open/gio"
            )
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


# ---------- Иконка ----------
ICONS_DIR = Path(__file__).resolve().parent / "icons"
_ICON_CACHE: dict[bool, Image.Image] = {}


def _icon_svg_name(enabled: bool) -> str:
    """Имя SVG-файла с иконкой для текущего состояния."""
    return "tray-on.svg" if enabled else "tray-off.svg"


def _render_svg_icon(name: str) -> Image.Image | None:
    """Растеризовать SVG-иконку через resvg-py; None при ошибке."""
    try:
        import resvg_py
    except ImportError:
        print("[ui] resvg-py не установлен, рисую иконку встроенно")
        return None
    try:
        png = resvg_py.svg_to_bytes(
            svg_path=str(ICONS_DIR / name),
            skip_system_fonts=True,
        )
        with Image.open(io.BytesIO(png)) as img:
            return img.convert("RGBA")
    except Exception as exc:
        print(f"[ui] ошибка отрисовки {name}: {exc}")
        return None


def _draw_icon(enabled: bool) -> Image.Image:
    """Запасная отрисовка иконки через Pillow, если SVG недоступен."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    color = (60, 180, 90, 255) if enabled else (150, 150, 150, 255)
    draw.ellipse((4, 4, size - 4, size - 4), fill=color)
    draw.line((24, 18, 24, 46), fill=(255, 255, 255, 255), width=6)
    draw.arc((24, 18, 46, 38), start=-90, end=90, fill=(255, 255, 255, 255), width=6)
    return img


def make_icon(enabled: bool) -> Image.Image:
    """Иконка из SVG (icons/*.svg) с запасной отрисовкой через Pillow."""
    cached = _ICON_CACHE.get(enabled)
    if cached is None:
        cached = _render_svg_icon(_icon_svg_name(enabled))
        if cached is None:
            cached = _draw_icon(enabled)
        _ICON_CACHE[enabled] = cached
    return cached.copy()


# ---------- Приложение ----------
class ProxyTrayApp:
    def __init__(self):
        # serial -> bool|None ; None значит «неизвестно»
        self.states: dict[str, bool | None] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()

        self.launcher_proc: subprocess.Popen | None = None
        self.launcher_pgid: int | None = None
        self._launcher_lock = threading.Lock()

        # Отпечаток последнего отрисованного состояния UI: позволяет не
        # пересобирать меню на каждом тике опроса (важно для macOS, где
        # открытое нативное меню не должно подменяться).
        self._ui_key: tuple | None = None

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
                f"[{serial}]  прокси на устройстве: {label}",
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Включить прокси на устройстве",
                self._make_toggle(serial, True),
                enabled=lambda i: state is not True,
            ),
            pystray.MenuItem(
                "Выключить прокси на устройстве",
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
                    "Включить прокси на устройстве",
                    self._make_toggle(serial, True),
                    enabled=lambda i: self.states.get(serial) is not True,
                ),
                pystray.MenuItem(
                    "Выключить прокси на устройстве",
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
                    "Включить на всех устройствах",
                    self._on_enable_all,
                    enabled=lambda i: any_off,
                ),
                pystray.MenuItem(
                    "Выключить на всех устройствах",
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
                f"Прокси-сервер: {PROXY_LAUNCHER or '(не задан)'}",
                self._on_edit_launcher,
            ),
            pystray.MenuItem(
                "Остановить прокси-сервер"
                if self._is_launcher_running()
                else "Запустить прокси-сервер",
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
        launcher_running = self._is_launcher_running()
        with self._lock:
            overall = any(v is True for v in self.states.values())
            states = tuple(sorted(self.states.items()))
        key = (overall, states, PROXY_ADDRESS, PROXY_LAUNCHER, launcher_running)
        if key == self._ui_key:
            return
        self.icon.icon = make_icon(overall)
        self.icon.title = (
            f"Android Proxy: ВКЛ ({PROXY_ADDRESS})"
            if overall
            else "Android Proxy: ВЫКЛ"
        )
        self.icon.menu = self._build_menu()
        self._ui_key = key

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
                # На macOS AppKit обновляем только из главного потока
                call_on_main_thread(self._refresh_ui)
            except Exception as exc:  # noqa: BLE001
                print(f"[poll error] {exc}")
            self._stop.wait(POLL_INTERVAL)

    # ---------- лаунчер прокси ----------
    @staticmethod
    def _group_alive(pgid: int) -> bool:
        """Есть ли ещё живые процессы в группе pgid (сигнал 0)."""
        try:
            os.killpg(pgid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    @staticmethod
    def _wait_group_gone(
        pgid: int, proc: subprocess.Popen | None, timeout: float
    ) -> bool:
        """Дождаться, пока в группе не останется процессов."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if proc is not None:
                proc.poll()  # собрать статус прямого потомка, чтобы не висел зомби
            if not ProxyTrayApp._group_alive(pgid):
                return True
            time.sleep(0.1)
        return False

    def _is_launcher_running(self) -> bool:
        if is_macos_app(PROXY_LAUNCHER):
            return macos_app_running(PROXY_LAUNCHER)
        with self._launcher_lock:
            proc = self.launcher_proc
            pgid = self.launcher_pgid
        if proc is None:
            return False
        if proc.poll() is None:
            return True
        # Обёртка завершилась, но её потомки (java и т.п.) могли остаться.
        return pgid is not None and self._group_alive(pgid)

    def _start_launcher(self):
        global PROXY_LAUNCHER
        if not PROXY_LAUNCHER:
            print("[launcher] путь не задан — выберите пункт «Прокси-сервер: …»")
            return
        if self._is_launcher_running():
            print("[launcher] уже запущен")
            return
        if is_macos_app(PROXY_LAUNCHER):
            self._start_macos_app()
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
            # start_new_session=True → лидер сессии, pid совпадает с pgid
            self.launcher_pgid = proc.pid
        print(f"[launcher] запущен PID={proc.pid}: {' '.join(cmd)}")
        self._refresh_ui()

    def _start_macos_app(self):
        app = Path(PROXY_LAUNCHER.strip().rstrip("/"))
        cmd = ["open", "-a", str(app)]
        if LAUNCHER_ARGS:
            cmd += ["--args", *LAUNCHER_ARGS]
        try:
            res = subprocess.run(
                cmd, capture_output=True, text=True, timeout=15, check=False
            )
        except subprocess.TimeoutExpired:
            print(f"[launcher] таймаут открытия {app}")
            return
        except OSError as exc:
            print(f"[launcher] ошибка запуска {app}: {exc}")
            return
        if res.returncode != 0:
            print(f"[launcher] не удалось открыть {app}: {res.stderr.strip()}")
            return
        print(f"[launcher] открыт: {app}")
        self._refresh_ui()

    def _wait_app_exit(self, app: Path, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout
        while True:
            if not macos_app_running(str(app)):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.2)

    def _stop_macos_app(self):
        app = Path(PROXY_LAUNCHER.strip().rstrip("/"))
        if not macos_app_running(str(app)):
            return
        bundle_id = macos_app_bundle_id(str(app))
        if bundle_id:
            script = f'tell application id "{applescript_quote(bundle_id)}" to quit'
            try:
                subprocess.run(
                    ["osascript", "-e", script],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                print("[launcher] osascript quit: таймаут")
            except OSError as exc:
                print(f"[launcher] osascript quit: {exc}")
        if not self._wait_app_exit(app):
            pattern = f"^{re.escape(str(macos_app_executable_dir(str(app))))}/"
            try:
                subprocess.run(["pkill", "-f", pattern], check=False)
            except OSError as exc:
                print(f"[launcher] pkill: {exc}")
            if not self._wait_app_exit(app):
                try:
                    subprocess.run(["pkill", "-9", "-f", pattern], check=False)
                except OSError as exc:
                    print(f"[launcher] pkill -9: {exc}")
        print("[launcher] остановлен")
        self._refresh_ui()

    def _stop_launcher(self):
        if is_macos_app(PROXY_LAUNCHER):
            self._stop_macos_app()
        with self._launcher_lock:
            proc = self.launcher_proc
            pgid = self.launcher_pgid
            self.launcher_proc = None
            self.launcher_pgid = None

        if proc is None and pgid is None:
            return
        if pgid is None:
            pgid = proc.pid

        if not self._group_alive(pgid):
            if proc is not None:
                proc.poll()
            self._refresh_ui()
            return

        # Лаунчер может быть обёрткой (шелл-скрипт), запускающей настоящий
        # процесс (java и т.п.) как потомка. Поэтому завершаем всю группу,
        # а не только прямой дочерний процесс.
        try:
            os.killpg(pgid, signal.SIGTERM)
            print(f"[launcher] SIGTERM группе {pgid}")
        except ProcessLookupError:
            pass
        except OSError as exc:
            print(f"[launcher] ошибка остановки: {exc}")
            return

        if not self._wait_group_gone(pgid, proc, 5):
            try:
                os.killpg(pgid, signal.SIGKILL)
                print(f"[launcher] SIGKILL группе {pgid} (не завершилась за 5 с)")
            except ProcessLookupError:
                pass
            except OSError as exc:
                print(f"[launcher] ошибка SIGKILL: {exc}")
            self._wait_group_gone(pgid, proc, 2)

        print("[launcher] остановлен")
        self._refresh_ui()

    def _on_start_launcher(self, icon, item):
        self._start_launcher()

    def _on_stop_launcher(self, icon, item):
        self._stop_launcher()

    def _on_edit_launcher(self, icon, item):
        global PROXY_LAUNCHER, LAUNCHER_ARGS, LAUNCHER_CWD
        title = "Программа прокси-сервера (скрипт или файл)"
        if IS_MACOS:
            title = "Программа прокси-сервера (скрипт или .app)"
        path = ask_file_path(title, initial=PROXY_LAUNCHER)
        if path is None:
            return
        PROXY_LAUNCHER = normalize_launcher_path(path)
        CFG["proxy"]["launcher"] = PROXY_LAUNCHER
        if save_config(CFG):
            print(f"[config] launcher сохранён: {PROXY_LAUNCHER or '(пусто)'}")
        self._refresh_ui()

    def _on_reload_config(self, icon, item):
        global PROXY_ADDRESS, PROXY_LAUNCHER, LAUNCHER_ARGS, LAUNCHER_CWD
        global ADB_BIN, ADB_TIMEOUT, POLL_INTERVAL
        new_cfg = load_config()
        PROXY_ADDRESS  = new_cfg["proxy"]["address"]
        PROXY_LAUNCHER = normalize_launcher_path(
            new_cfg["proxy"].get("launcher", "")
        )
        LAUNCHER_ARGS  = list(new_cfg["proxy"].get("launcher_args", []))
        LAUNCHER_CWD   = new_cfg["proxy"].get("launcher_cwd", "") or None
        ADB_BIN        = resolve_adb_bin(new_cfg["adb"]["bin"])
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
    def _setup(self, icon):
        """Вызывается pystray после старта цикла событий (в отдельном потоке)."""
        call_on_main_thread(lambda: setattr(icon, "visible", True))
        threading.Thread(target=self._poll_loop, daemon=True).start()

    def run(self):
        self._rescan_devices()
        self._poll_once()
        self._refresh_ui()
        self.icon.run(setup=self._setup)


if __name__ == "__main__":
    ProxyTrayApp().run()
