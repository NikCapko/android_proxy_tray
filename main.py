#!/usr/bin/env python3
"""Трей-приложение для управления HTTP-прокси на Android через ADB."""

import os
import subprocess
import threading
import time

os.environ["PYSTRAY_BACKEND"] = "appindicator"
import pystray
from PIL import Image, ImageDraw

# ============ НАСТРОЙКИ ============
PROXY_ADDRESS = "192.168.0.209:8888"
ADB_BIN = "adb"  # или полный путь, например "/usr/bin/adb"
DEVICE_SERIAL = None  # например "emulator-5554" или None, если одно устройство
POLL_INTERVAL = 3  # секунд между проверками статуса
# ===================================


def adb_cmd(*args, timeout=10):
    """Выполнить adb-команду и вернуть stdout (str) или None при ошибке."""
    cmd = [ADB_BIN]
    if DEVICE_SERIAL:
        cmd += ["-s", DEVICE_SERIAL]
    cmd += list(args)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode != 0:
            print(f"[adb error] {' '.join(cmd)}\n{result.stderr.strip()}")
            return None
        return result.stdout.strip()
    except FileNotFoundError:
        print(f"[error] adb не найден: {ADB_BIN}")
        return None
    except subprocess.TimeoutExpired:
        print(f"[error] Таймаут команды: {' '.join(cmd)}")
        return None


def is_proxy_enabled():
    """Проверить, установлен ли прокси на устройстве."""
    value = adb_cmd("shell", "settings", "get", "global", "http_proxy")
    if not value:
        return False
    value = value.strip()
    # Android возвращает "null", ":0" или "0.0.0.0:0" когда прокси выключен
    if value in ("null", ":0", "0.0.0.0:0", ""):
        return False
    return True


def enable_proxy():
    return (
        adb_cmd("shell", "settings", "put", "global", "http_proxy", PROXY_ADDRESS)
        is not None
    )


def disable_proxy():
    # Надёжный способ — установить :0. При желании можно заменить на delete.
    return adb_cmd("shell", "settings", "put", "global", "http_proxy", ":0") is not None


def make_icon(enabled: bool) -> Image.Image:
    """Нарисовать иконку: зелёная — прокси включён, серая — выключен."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    color = (60, 180, 90, 255) if enabled else (150, 150, 150, 255)
    draw.ellipse((4, 4, size - 4, size - 4), fill=color)
    # Буква "P" как намёк на proxy
    draw.line((24, 18, 24, 46), fill=(255, 255, 255, 255), width=6)
    draw.arc((24, 18, 46, 38), start=-90, end=90, fill=(255, 255, 255, 255), width=6)
    return img


class ProxyTrayApp:
    def __init__(self):
        self.enabled = False
        self.icon = pystray.Icon(
            "android_proxy",
            icon=make_icon(False),
            title="Android Proxy: проверка...",
            menu=self._build_menu(),
        )
        self._stop = threading.Event()

    def _build_menu(self):
        return pystray.Menu(
            pystray.MenuItem(
                lambda item: f"Статус: {'ВКЛ' if self.enabled else 'ВЫКЛ'}",
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Включить прокси", self._on_enable, enabled=lambda i: not self.enabled
            ),
            pystray.MenuItem(
                "Выключить прокси", self._on_disable, enabled=lambda i: self.enabled
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Обновить статус", self._on_refresh),
            pystray.MenuItem("Выход", self._on_quit),
        )

    # ---------- обработчики меню ----------
    def _on_enable(self, icon, item):
        if enable_proxy():
            self._update_state(True)

    def _on_disable(self, icon, item):
        if disable_proxy():
            self._update_state(False)

    def _on_refresh(self, icon, item):
        self._update_state(is_proxy_enabled())

    def _on_quit(self, icon, item):
        self._stop.set()
        icon.stop()

    # ---------- состояние ----------
    def _update_state(self, enabled: bool):
        self.enabled = enabled
        self.icon.icon = make_icon(enabled)
        self.icon.title = (
            f"Android Proxy: ВКЛ ({PROXY_ADDRESS})"
            if enabled
            else "Android Proxy: ВЫКЛ"
        )
        # Пересобрать меню, чтобы обновились enabled-флаги пунктов
        self.icon.menu = self._build_menu()

    def _poll_loop(self):
        while not self._stop.is_set():
            try:
                self._update_state(is_proxy_enabled())
            except Exception as exc:  # noqa: BLE001
                print(f"[poll error] {exc}")
            self._stop.wait(POLL_INTERVAL)

    def run(self):
        # Первичная проверка + фоновый опрос
        self._update_state(is_proxy_enabled())
        threading.Thread(target=self._poll_loop, daemon=True).start()
        self.icon.run()


if __name__ == "__main__":
    ProxyTrayApp().run()
