#!/usr/bin/env python3
"""Сборка исполняемого файла android-proxy-tray через PyInstaller.

PyInstaller не умеет кросс-компиляцию: на Linux получается Linux-бинарник,
на macOS — macOS-бинарник (под архитектуру текущей машины). Запускайте
скрипт на целевой платформе.

Примеры:

    python build.py                  # macOS: .app без терминала; Linux: бинарник
    python build.py --console        # консольный бинарник (отладка)
    python build.py --onedir         # каталог вместо одного файла
    python build.py --name mytray    # своё имя артефакта
"""

# Copyright (C) 2026 NikCapko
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

import argparse
import os
import platform
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
MAIN = ROOT / "main.py"
ICONS = ROOT / "icons"

# Размеры, которые iconutil ждёт в .iconset (логический размер, масштаб).
ICNS_SIZES = ((16, 1), (16, 2), (32, 1), (32, 2), (128, 1), (128, 2),
              (256, 1), (256, 2), (512, 1), (512, 2))


def fail(message: str) -> None:
    """Напечатать ошибку и завершить сборку."""
    print(f"[build] {message}", file=sys.stderr)
    raise SystemExit(1)


def os_tag() -> str:
    """Короткое имя платформы для артефакта."""
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    fail(f"неподдерживаемая платформа: {sys.platform} (нужны Linux или macOS)")


def arch_tag() -> str:
    """Нормализованное имя архитектуры для артефакта."""
    machine = platform.machine().lower()
    return {
        "x86_64": "x86_64",
        "amd64": "x86_64",
        "arm64": "arm64",
        "aarch64": "arm64",
    }.get(machine, machine or "unknown")


def check_environment() -> None:
    """Убедиться, что исходники и PyInstaller на месте."""
    for path in (MAIN, ICONS):
        if not path.exists():
            fail(f"не найден обязательный путь: {path}")
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        fail(
            "PyInstaller не установлен. Установите зависимости сборки:\n"
            "    pip install -r requirements-build.txt"
        )


def build(onedir: bool, windowed: bool, name: str) -> Path:
    """Запустить PyInstaller и вернуть путь к артефакту."""
    # Убрать артефакт другого типа с тем же именем: PyInstaller с --noconfirm
    # перезаписывает только свой (файл или .app), второй остался бы лежать.
    plain_artifact = DIST_DIR / name
    app_artifact = DIST_DIR / f"{name}.app"
    if windowed and sys.platform == "darwin":
        if plain_artifact.is_file():
            plain_artifact.unlink()
        elif plain_artifact.is_dir():
            shutil.rmtree(plain_artifact)
    elif app_artifact.is_dir():
        shutil.rmtree(app_artifact)

    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name",
        name,
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR / "work"),
        "--specpath",
        str(BUILD_DIR),
        # SVG-иконки должны попасть в бандл: main.py ищет их рядом с собой.
        "--add-data",
        f"{ICONS}{os.pathsep}icons",
        # resvg-py импортируется внутри функции — подстрахуемся от анализатора.
        "--hidden-import",
        "resvg_py",
    ]

    if sys.platform == "darwin":
        args += ["--hidden-import", "pystray._darwin"]
    else:
        args += ["--hidden-import", "pystray._appindicator"]

    args.append("--onedir" if onedir else "--onefile")
    if windowed:
        args.append("--windowed")
        if sys.platform == "darwin":
            args += ["--osx-bundle-identifier", "com.local.android-proxy-tray"]
            icns = make_macos_icns()
            if icns is not None:
                args += ["--icon", str(icns)]

    args.append(str(MAIN))

    print(f"[build] платформа: {os_tag()}-{arch_tag()}")
    print(f"[build] запуск: {' '.join(args)}")
    try:
        subprocess.run(args, cwd=ROOT, check=True)
    except subprocess.CalledProcessError as exc:
        fail(f"PyInstaller завершился с кодом {exc.returncode}")

    artifact = DIST_DIR / name
    if windowed and sys.platform == "darwin":
        # PyInstaller кладёт рядом и голый windowed-бинарник; для запуска
        # двойным кликом он не нужен, оставляем только .app.
        if artifact.is_file():
            artifact.unlink()
        elif artifact.is_dir():
            shutil.rmtree(artifact)
        artifact = DIST_DIR / f"{name}.app"
        make_background_app(artifact)
    if not artifact.exists():
        fail(f"артефакт не найден: {artifact}")
    return artifact


def make_macos_icns() -> Path | None:
    """Сгенерировать .icns для .app из зелёной иконки icons/tray-on.svg."""
    try:
        import resvg_py
    except ImportError:
        print(
            "[build] предупреждение: resvg-py не установлен, "
            "у .app не будет иконки"
        )
        return None

    iconset = BUILD_DIR / "app.iconset"
    try:
        if iconset.exists():
            shutil.rmtree(iconset)
        iconset.mkdir(parents=True)
        for size, scale in ICNS_SIZES:
            pixels = size * scale
            suffix = f"{size}x{size}" + ("@2x" if scale == 2 else "")
            png = resvg_py.svg_to_bytes(
                svg_path=str(ICONS / "tray-on.svg"),
                width=pixels,
                height=pixels,
                skip_system_fonts=True,
            )
            (iconset / f"icon_{suffix}.png").write_bytes(png)
        icns = BUILD_DIR / "android-proxy-tray.icns"
        subprocess.run(
            ["iconutil", "-c", "icns", str(iconset), "-o", str(icns)],
            check=True,
            capture_output=True,
        )
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"[build] предупреждение: не удалось создать .icns: {exc}")
        return None
    return icns


def make_background_app(app: Path) -> None:
    """Убрать .app из Dock: трей-приложению нужна только строка меню."""
    plist_path = app / "Contents" / "Info.plist"
    try:
        info = plistlib.loads(plist_path.read_bytes())
        info["LSUIElement"] = True
        plist_path.write_bytes(plistlib.dumps(info))
    except (OSError, ValueError) as exc:
        print(f"[build] предупреждение: не удалось обновить {plist_path}: {exc}")
        return
    # Правка Info.plist ломает подпись бандла — подписываем ad-hoc заново.
    result = subprocess.run(
        ["codesign", "--force", "--deep", "--sign", "-", str(app)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(
            "[build] предупреждение: не удалось переподписать .app: "
            f"{result.stderr.strip()}"
        )


def describe(artifact: Path) -> str:
    """Размер артефакта в мегабайтах (для каталога — суммарно)."""
    if artifact.is_file():
        size = artifact.stat().st_size
    else:
        size = sum(p.stat().st_size for p in artifact.rglob("*") if p.is_file())
    return f"{size / (1024 * 1024):.1f} МиБ"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Сборка бинарника android-proxy-tray через PyInstaller.",
    )
    parser.add_argument(
        "--onedir",
        action="store_true",
        help="собрать каталог с файлами вместо одного исполняемого файла",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--windowed",
        action="store_true",
        help="собрать без консоли; на macOS — .app-бандл (по умолчанию)",
    )
    mode.add_argument(
        "--console",
        action="store_true",
        help="собрать консольный бинарник (для отладки через терминал)",
    )
    parser.add_argument(
        "--name",
        help="имя артефакта (по умолчанию android-proxy-tray-<os>-<arch>)",
    )
    opts = parser.parse_args()

    check_environment()
    # На macOS по умолчанию собираем .app: двойной клик не открывает Terminal.
    windowed = opts.windowed or (sys.platform == "darwin" and not opts.console)
    name = opts.name or f"android-proxy-tray-{os_tag()}-{arch_tag()}"
    artifact = build(opts.onedir, windowed, name)
    print(f"[build] готово: {artifact} ({describe(artifact)})")
    if artifact.is_file():
        print(f"[build] запуск: ./{artifact.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
