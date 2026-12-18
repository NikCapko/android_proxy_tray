#!/usr/bin/env bash
# Сборка автономного бинарника android_proxy_tray из main.py через PyInstaller.
#
# Использование:
#   ./build.sh                 # собрать и установить в /home/nikolay/bin
#   DEST_DIR=~/bin ./build.sh  # установить в другой каталог
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"

APP_NAME="android_proxy_tray"
DEST_DIR="${DEST_DIR:-/home/nikolay/bin}"

# Собираем интерпретатором из venv проекта, если он есть:
# PyInstaller должен видеть pystray, gi и tomli-w.
if [[ -x .venv/bin/python ]]; then
    PYTHON=.venv/bin/python
else
    PYTHON=python
fi

if ! "$PYTHON" -c "import PyInstaller" >/dev/null 2>&1; then
    echo "PyInstaller не установлен в $PYTHON" >&2
    echo "Установите: $PYTHON -m pip install pyinstaller" >&2
    exit 1
fi

echo "Сборка $APP_NAME..."
rm -rf build dist
"$PYTHON" -m PyInstaller \
    --onefile \
    --noconfirm \
    --clean \
    --add-data "icons:icons" \
    --name "$APP_NAME" \
    main.py

if [[ ! -x "dist/$APP_NAME" ]]; then
    echo "Ошибка: dist/$APP_NAME не создан" >&2
    exit 1
fi

mkdir -p "$DEST_DIR"

# Устанавливаем через временный файл + mv: замена работающего бинарника
# не падает с ETXTBSY («Text file busy»).
tmp="$(mktemp "$DEST_DIR/.${APP_NAME}.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
install -m 0755 "dist/$APP_NAME" "$tmp"
mv -f "$tmp" "$DEST_DIR/$APP_NAME"
trap - EXIT

echo "Готово: $DEST_DIR/$APP_NAME"
