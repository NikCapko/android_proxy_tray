# android-proxy-tray

Трей-приложение для Linux и macOS, которое управляет HTTP-прокси
на подключённых Android-устройствах через `adb`.

Иконка в системном трее (на macOS — в строке меню) показывает, включён ли
прокси хотя бы на одном устройстве, а через контекстное меню можно
включать/выключать прокси как на конкретном устройстве, так и на всех
сразу. Адрес прокси хранится в конфиг-файле и меняется прямо из трея.

## Возможности

- 📡 Автоматическое обнаружение устройств через `adb devices`.
- 🟢 Иконка зелёная, если прокси активен **хотя бы на одном**
  устройстве, серая — если ни на одном. Одинаково на Linux и macOS.
- 🖱️ Управление из трея:
  - одно устройство → плоское меню «Включить / Выключить прокси
    на устройстве»;
  - несколько устройств → подменю «Устройства» с отдельными пунктами
    для каждого, плюс «Включить / Выключить на всех устройствах»;
  - нет устройств → пункты неактивны, показывается «(нет устройств)».
- ⚙️ Адрес прокси хранится в `~/.config/android-proxy-tray/config.toml`
  и меняется из меню без перезапуска.
- 🔄 Фоновый опрос статуса (раз в 3 секунды) — если прокси включили
  вручную на телефоне, иконка это подхватит.
- ➕ Пункт «Обновить список устройств» — на случай подключения/отключения
  телефона без перезапуска приложения.
- ▶️ Запуск/остановка внешнего скрипта прокси (mitmproxy, squid, ssh -D и т.п.)
  из трея; путь к скрипту задаётся в конфиге или через меню. На macOS можно
  выбрать и `.app`-бандл (например, Charles.app).
- 🌐 Кнопка «Подставить IP компьютера» в диалоге адреса прокси.
- 📝 Пункт «Открыть конфиг» — открывает `config.toml` в `$VISUAL` / `$EDITOR`
  (или `xdg-open` / `open -t` как фолбэк). Если файла нет — он создаётся.
- 🔁 Пункт «Перечитать конфиг» — применяет правки из файла без перезапуска.
- 🍎 **macOS:** иконка в строке меню (цветная, как на Linux), нативные
  диалоги через AppleScript (`osascript`).

## Требования

Общее для обеих платформ:

- **Python 3.11+** (используется встроенный `tomllib` и синтаксис `bool | None`).
- **ADB** (`adb`) и настроенная отладка: включённая USB-отладка на телефоне
  и авторизация компьютера (`adb devices` показывает `device`, а не
  `unauthorized`).

### Linux

- Дистрибутив с GTK/AppIndicator (проверено на Arch Linux).
- **AppIndicator** и **PyGObject** — для отображения иконки в трее.
- **tk** — для диалогов ввода адреса и выбора файла.

```bash
sudo pacman -S android-tools python-gobject gtk3 libappindicator-gtk3 tk
```

> **GNOME:** иконки AppIndicator без расширения не видны.
> Установите расширение **AppIndicator and KStatusNotifierItem Support**
> (AUR: `gnome-shell-extension-appindicator`).
>
> **KDE / XFCE / Cinnamon / MATE:** работают «из коробки».

### macOS

- macOS с Python 3.11+ из Homebrew: системный `/usr/bin/python3` слишком
  старый (3.9).
- **PyObjC** (`pyobjc-framework-Cocoa`) — бэкенд `darwin` для `pystray`.
- `tkinter` не нужен: диалоги реализованы через `osascript` (AppleScript).

```bash
brew install android-platform-tools python@3.13
```

> `adb` из Homebrew находится в `/opt/homebrew/bin/adb` (Apple Silicon)
> или `/usr/local/bin/adb` (Intel). Приложение умеет само находить `adb`
> в этих каталогах, даже если `PATH` урезан (Finder, `.app`, launchd).
> Нестандартный путь можно задать в `[adb] bin`.

## Установка

```bash
git clone <URL_РЕПОЗИТОРИЯ> android-proxy-tray
cd android-proxy-tray
```

### Виртуальное окружение

Проект использует `venv`, созданный командой:

```bash
python -m venv .venv
```

На macOS используйте Python из Homebrew (системный 3.9 не подойдёт):

```bash
python3.13 -m venv .venv
```

Активируйте окружение:

```bash
source .venv/bin/activate
```

Установите Python-зависимости из `requirements.txt`. Маркеры `sys_platform`
внутри файла сами выбирают платформенный бэкенд трея, поэтому команда
одинакова для Linux и macOS:

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

| Пакет       | Зачем                                                       |
|-------------|-------------------------------------------------------------|
| `pystray`   | иконка в трее и меню                                        |
| `Pillow`    | обработка изображений и запасная отрисовка иконки           |
| `resvg-py`  | растеризация SVG-иконок из `icons/`                         |
| `PyGObject` | бэкенд AppIndicator; только Linux (модуль `gi`)             |
| `pyobjc-framework-Cocoa` | бэкенд `darwin`; только macOS                   |
| `tomli-w`   | **запись** конфига. Чтение работает и без него (`tomllib`) |

> **Почему `PyGObject` ставится через pip, а не берётся из системы?**
> В `venv` по умолчанию системные пакеты не видны, поэтому `import gi`
> из `pystray` падает с `ModuleNotFoundError: No module named 'gi'`.
> Установка `PyGObject` в само окружение решает проблему.
> На macOS `PyGObject` не нужен.
>
> Если сборка `PyGObject` из исходников не устраивает — пересоздайте
> окружение с доступом к системным пакетам:
>
> ```bash
> rm -rf .venv
> python -m venv .venv --system-site-packages
> source .venv/bin/activate
> pip install -r requirements.txt
> ```
> (тогда `python-gobject` из `pacman` будет виден внутри `venv`).

## Конфигурация

Файл конфига:

```
~/.config/android-proxy-tray/config.toml
```

(путь одинаковый на Linux и macOS, учитывает `$XDG_CONFIG_HOME`,
если он задан).

**Файл создаётся автоматически** при первом запуске со значениями
по умолчанию. Все поля опциональны: если чего-то не хватает, берётся
значение из `DEFAULT_CONFIG` в `main.py`.

Адрес прокси по умолчанию определяется при первом запуске: берётся
IP-адрес этого компьютера в локальной сети и порт `8888`
(например, `192.168.1.42:8888`). Если определить IP не удалось,
используется `127.0.0.1:8888`.

### Пример

```toml
[proxy]
address = "192.168.1.42:8888"
launcher = "/home/user/bin/start-mitm.sh"
launcher_args = ["--listen-port", "8888"]
launcher_cwd = "/home/user"

[adb]
bin = "adb"
timeout = 8

[ui]
poll_interval = 3
```

### Поля

| Секция | Ключ            | По умолчанию            | Описание                                        |
|--------|-----------------|-------------------------|-------------------------------------------------|
| `proxy`| `address`       | IP компьютера + `:8888` | Адрес HTTP-прокси в формате `host:port`         |
| `proxy`| `launcher`      | `""`                    | Путь к программе прокси-сервера; `""` = выключено |
| `proxy`| `launcher_args` | `[]`                    | Аргументы командной строки для лаунчера         |
| `proxy`| `launcher_cwd`  | `""`                    | Рабочий каталог лаунчера; `""` = текущий        |
| `adb`  | `bin`           | `adb`                   | Имя команды или полный путь к `adb`             |
| `adb`  | `timeout`       | `8`                     | Таймаут adb-команды, сек                        |
| `ui`   | `poll_interval` | `3`                     | Интервал опроса, сек                            |

### Смена адреса из трея

В меню есть пункт **«Адрес прокси: …»** — по клику открывается диалог
ввода (`tkinter` на Linux, нативный AppleScript-диалог на macOS).
Кнопка «Подставить IP компьютера» на macOS переоткрывает диалог с уже
подставленным адресом. После подтверждения:

1. адрес применяется в памяти сразу;
2. записывается в `config.toml` (если установлен `tomli-w`);
3. тултип иконки обновляется.

> **Важно:** смена адреса **не переключает** прокси автоматически.
> Если прокси уже включён на устройстве, в нём останется старый адрес —
> выключите и включите прокси заново (или используйте «Выключить
> на всех устройствах» → «Включить на всех устройствах»), чтобы
> применить новый адрес.

Если отредактировать `config.toml` вручную, приложение подхватит
изменения **только при следующем запуске**. Меняйте адрес через меню
или перезапускайте приложение.

### Редактирование конфига

Пункт **«Открыть конфиг»** запускает редактор для
`~/.config/android-proxy-tray/config.toml`. Редактор выбирается так:

1. `$VISUAL` (например, `code --wait`, `nvim`);
2. `$EDITOR` (например, `vim`, `nano`);
3. macOS: `open -t` — открыть в редакторе по умолчанию;
4. Linux: `xdg-open` — системный ассоциатор файлов;
5. Linux: `gio open` — фолбэк для минимальных окружений.

Редактор запускается отвязанно (`start_new_session=True`) и не блокирует трей.
Если конфиг-файла нет — он создаётся из значений по умолчанию.

После правки нажмите **«Перечитать конфиг»**, чтобы применить изменения
без перезапуска. Это касается `address`, `launcher`, `launcher_args`,
`launcher_cwd`, `adb.*` и `ui.poll_interval`.

> Запущенный процесс лаунчера при перечитывании конфига **не перезапускается** —
> остановите и запустите его вручную, если изменили `launcher*`.

## Запуск

```bash
source .venv/bin/activate
python main.py
```

В трее (на macOS — в строке меню) появится иконка. Левый клик — меню,
правый — тоже меню (поведение зависит от DE; на macOS меню открывается
кликом по иконке). Пункт **«Выход»** закрывает приложение.

> На macOS иконка находится в строке меню и выглядит так же, как на Linux:
> зелёный круг — прокси включён, серый — выключен. Статус также виден
> в меню и тултипе.

### Проверка перед запуском

```bash
adb devices
```

Должно вывести что-то вроде:

```
List of devices attached
emulator-5554	device
R58M12345	device
```

Если устройство в состоянии `unauthorized` — разблокируйте телефон
и подтвердите отпечаток компьютера.

## Сборка бинарника

Бинарник собирается через [PyInstaller](https://pyinstaller.org/).
Кросс-компиляции нет: Linux-файл собирается на Linux, macOS — на macOS
(под архитектуру текущей машины). Скрипт `build.py` одинаковый для обеих
платформ.

```bash
source .venv/bin/activate
pip install -r requirements-build.txt
python build.py
```

Результат в `dist/`: на macOS по умолчанию — `.app` без консоли, на
Linux — исполняемый файл:

```
dist/android-proxy-tray-macos-arm64.app
dist/android-proxy-tray-linux-x86_64
```

SVG-иконки из `icons/` и `resvg-py` упаковываются внутрь, поэтому готовый
файл не зависит от исходников.

| Опция        | Что делает                                                   |
|--------------|--------------------------------------------------------------|
| `--onedir`   | каталог с файлами вместо одного файла (быстрее стартует)     |
| `--windowed` | без консоли, на macOS — `.app` (поведение по умолчанию)      |
| `--console`  | консольный бинарник — для отладки запуском из терминала      |
| `--name ИМЯ` | своё имя артефакта вместо `android-proxy-tray-<os>-<arch>`   |

Запуск собранного файла:

```bash
# macOS
open dist/android-proxy-tray-macos-arm64.app

# Linux
./dist/android-proxy-tray-linux-x86_64
```

> На Linux на целевой машине по-прежнему нужны системные GTK/AppIndicator
> и `adb` — как и при запуске из исходников.

### Запуск без терминала

**macOS.** `python build.py` по умолчанию собирает `.app`, поэтому
приложение запускается двойным кликом в Finder без терминала:

```bash
pip install -r requirements-build.txt
python build.py
open dist/android-proxy-tray-macos-arm64.app   # или двойной клик в Finder
```

Консольная сборка осталась для отладки: `python build.py --console`
печатает логи в stdout и открывает Terminal при двойном клике.

В `Info.plist` бандла скрипт выставляет `LSUIElement = True`, поэтому
приложение живёт только в строке меню и не показывает иконку в Dock.
Иконка самого `.app` (Finder, «Программы», окно выбора файлов) берётся
из зелёной `icons/tray-on.svg`: скрипт генерирует из неё `.icns` через
`iconutil`. Бандл подписывается ad-hoc (без сертификата); при переносе
на другой Mac Gatekeeper может попросить открыть его через контекстное
меню → **«Открыть»**, либо:

```bash
xattr -dr com.apple.quarantine /Applications/android-proxy-tray-macos-arm64.app
```

**Логи.** У `.app` нет консоли, поэтому все сообщения `print()`
дублируются в файл:

- macOS — `~/Library/Logs/android-proxy-tray.log`;
- Linux — `$XDG_STATE_HOME/android-proxy-tray/android-proxy-tray.log`
  (по умолчанию `~/.local/state/...`).

При размере больше 5 МиБ файл переименовывается в `...log.1`, старый
`.1` удаляется. Из терминала сообщения видны как обычно.

**Linux.** Собранный файл не требует терминала: запускайте его из
файлового менеджера или добавьте ярлык
`~/.local/share/applications/android-proxy-tray.desktop`:

```ini
[Desktop Entry]
Type=Application
Name=Android Proxy Tray
Exec=/полный/путь/android-proxy-tray-linux-x86_64
Icon=/полный/путь/icons/tray-on.svg
Terminal=false
Categories=Utility;
```

**Автозапуск.** И на Linux, и на macOS собранный файл можно указать
в systemd/launchd из раздела «Автозапуск» вместо `.venv/bin/python
main.py`. Для Linux это сам бинарник, для macOS-бандла — файл внутри
`...app/Contents/MacOS/android-proxy-tray-macos-arm64`. Тогда приложение
стартует при входе в систему, без терминала и Finder.

## Использование

### Одно устройство

```
Итого: ВКЛ
─────────────
Устройство: emulator-5554 (ВКЛ)
─────────────
Включить прокси на устройстве   (неактивно)
Выключить прокси на устройстве
─────────────
Адрес прокси: 192.168.1.42:8888
Прокси-сервер: /home/user/bin/start-mitm.sh
Запустить прокси-сервер
─────────────
Обновить статус
Обновить список устройств
Открыть конфиг
Перечитать конфиг
─────────────
Выход
```

### Несколько устройств

```
Итого: ВКЛ
─────────────
Устройства        ▸
  emulator-5554   ▸
  R58M12345       ▸
─────────────
Включить на всех устройствах
Выключить на всех устройствах
─────────────
Адрес прокси: 192.168.1.42:8888
Прокси-сервер: /home/user/bin/start-mitm.sh
Запустить прокси-сервер
─────────────
Обновить статус
Обновить список устройств
Открыть конфиг
Перечитать конфиг
─────────────
Выход
```

### Нет устройств

```
Итого: ВЫКЛ
─────────────
(нет устройств)
─────────────
Адрес прокси: 192.168.1.42:8888
Прокси-сервер: /home/user/bin/start-mitm.sh
Запустить прокси-сервер
─────────────
Обновить статус
Обновить список устройств
Открыть конфиг
Перечитать конфиг
─────────────
Выход
```

### Диалог ввода адреса

Пункт «Адрес прокси: …» открывает системный диалог (`tkinter`) с текущим
значением. Введите `host:port` (например, `192.168.1.42:8888`) и
подтвердите. Отмена — ничего не меняется.

### Запуск прокси-сервера

Пункт **«Запустить прокси-сервер»** запускает программу, указанную в
`[proxy] launcher`, с аргументами из `launcher_args` и в каталоге
`launcher_cwd`. Процесс работает в фоне, его stdout/stderr подавляются.

- Пока процесс жив, пункт меню называется **«Остановить прокси-сервер»**.
- При остановке завершается **вся группа процессов** лаунчера: `SIGTERM`
  всей группе, через 5 сек — `SIGKILL`. Поэтому если `launcher` — это
  скрипт-обёртка, запускающий настоящий прокси-процесс как потомка,
  завершаются и обёртка, и этот процесс; он не остаётся работать в фоне.
- При выходе из приложения лаунчер также останавливается.
- Если скрипт завершился сам — при следующем обновлении меню пункт
  снова станет «Запустить прокси-сервер».
- Если скрипт не задан — пункт неактивен.

Лаунчер запускается в отдельной сессии (`start_new_session=True`),
поэтому переживает закрытие терминала, из которого стартовало приложение
(но не закрытие самого приложения).

**macOS и `.app`-бандлы:** в `launcher` можно указать приложение,
например `/Applications/Charles.app`. Оно запускается через `open -a`,
аргументы передаются после `--args`, `launcher_cwd` при этом не
используется. Состояние определяется по процессу приложения, а
«Остановить прокси-сервер» сначала пытается закрыть его штатно (AppleScript
`quit`; macOS может один раз спросить разрешение на управление
приложением), затем — `SIGTERM`/`SIGKILL`.

## Как это работает

Для каждого устройства выполняется:

```bash
# чтение статуса
adb -s <SERIAL> shell settings get global http_proxy

# включение
adb -s <SERIAL> shell settings put global http_proxy "<адрес из конфига>"

# выключение
adb -s <SERIAL> shell settings put global http_proxy :0
```

Значения `null`, `:0`, `0.0.0.0:0` и пустая строка трактуются как
«прокси выключен». Любая другая строка — «включён».

Список устройств берётся из `adb devices` (только строки со статусом
`device`, то есть авторизованные и подключённые).

## Автозапуск

### Linux (systemd --user)

Создайте `~/.config/systemd/user/android-proxy-tray.service`:

```ini
[Unit]
Description=Android Proxy Tray
After=graphical-session.target

[Service]
WorkingDirectory=%h/Projects/android-proxy-tray
ExecStart=%h/Projects/android-proxy-tray/.venv/bin/python %h/Projects/android-proxy-tray/main.py
Restart=on-failure

[Install]
WantedBy=default.target
```

> Замените пути на свои. Важно: `ExecStart` указывает на Python
> **из venv** (`.venv/bin/python`) — иначе `gi` и `pystray`
> не найдутся.

Включите и запустите:

```bash
systemctl --user daemon-reload
systemctl --user enable --now android-proxy-tray.service
```

Логи:

```bash
journalctl --user -u android-proxy-tray -f
```

### macOS (launchd)

Создайте `~/Library/LaunchAgents/com.local.android-proxy-tray.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.local.android-proxy-tray</string>
    <key>ProgramArguments</key>
    <array>
        <string>/Users/USER/Projects/android-proxy-tray/.venv/bin/python</string>
        <string>/Users/USER/Projects/android-proxy-tray/main.py</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <false/>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    </dict>
    <key>StandardOutPath</key>
    <string>/Users/USER/Library/Logs/android-proxy-tray.log</string>
    <key>StandardErrorPath</key>
    <string>/Users/USER/Library/Logs/android-proxy-tray.log</string>
</dict>
</plist>
```

> Замените `/Users/USER/...` на свои пути. В `PATH` должны быть каталоги
> с `adb` и программами лаунчера: у `launchd` своё, урезанное окружение.
> `ProgramArguments` указывает на Python **из venv**, иначе `pystray`
> и `pyobjc` не найдутся.

Загрузите агент (нужна графическая сессия, не SSH):

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.local.android-proxy-tray.plist
launchctl kickstart -k gui/$(id -u)/com.local.android-proxy-tray
```

Логи:

```bash
tail -f ~/Library/Logs/android-proxy-tray.log
```

Выгрузить:

```bash
launchctl bootout gui/$(id -u)/com.local.android-proxy-tray
```

## Устранение неполадок

### `ImportError: this platform is not supported: No module named 'gi'` (Linux)

`pystray` не видит PyGObject. Решения:

1. Установить в venv: `pip install PyGObject`.
2. Либо пересоздать venv с `--system-site-packages` (см. раздел «Установка»).

### `ImportError: this platform is not supported: No module named 'AppKit'` (macOS)

Не установлен PyObjC — он нужен бэкенду `darwin` для `pystray`:

```bash
source .venv/bin/activate
pip install pyobjc-framework-Cocoa
```

### `UnicodeEncodeError: 'latin-1' codec can't encode characters...` (Linux)

`pystray` выбрал XOrg-бэкенд, который не умеет в UTF-8 в заголовке окна.
В `main.py` бэкенд выбирается по платформе (`appindicator` на Linux,
`darwin` на macOS) — убедитесь, что эта логика идёт **до**
`import pystray` и что установлены `libappindicator-gtk3` + `PyGObject`.

### Иконка не появляется в трее

- **GNOME:** установите расширение AppIndicator.
- Linux: проверьте, что `libappindicator-gtk3` установлен.
- macOS: иконка находится в **строке меню** (справа), а не в Dock.
- Запустите `python main.py` из терминала — в консоли будут ошибки.

### Диалог «Адрес прокси» не открывается

**Linux:** `tkinter` не установлен. Поставьте пакет:

```bash
sudo pacman -S tk
```

В консоли при этом будет строка `[ui] tkinter не установлен (pacman -S tk)`.

**macOS:** диалоги работают через `osascript` и не требуют `tkinter`.
Если диалог не появляется, запустите `python main.py` из терминала —
там будет строка `[ui] osascript: ...` с причиной.

### «Адрес изменён в памяти, но не сохранён на диск»

Не установлен `tomli-w` (нужен для записи TOML). Установите:

```bash
source .venv/bin/activate
pip install tomli-w
```

Или отредактируйте `~/.config/android-proxy-tray/config.toml` вручную —
при следующем запуске значение подхватится.

### `adb: more than one device/emulator`

Это нормально: приложение всегда передаёт `-s <SERIAL>`, кроме
команды `adb devices`. Если ошибка возникает в самом приложении —
проверьте, что серийник устройства не пропал из `adb devices`
(нажмите «Обновить список устройств»).

### Прокси «включён», но не работает

`settings put global http_proxy` меняет системную настройку,
но не все приложения её уважают (некоторые игнорируют глобальный прокси).
Кроме того, после `settings put ... :0` на некоторых прошивках
изменение применяется не сразу — помогает перезагрузка устройства
или переключение авиарежима.

### Кнопка «Подставить IP компьютера» подставляет неверный IP

Используется UDP-трюк (`connect("8.8.8.8", 80)` + `getsockname()`),
который выбирает IP по маршруту по умолчанию. Если у вас несколько
сетевых интерфейсов (VPN, docker0, Wi-Fi + Ethernet) и нужный не
является маршрутом по умолчанию — подставьте IP вручную.
Узнать: `ip -4 addr show scope global` (Linux) или
`ifconfig | grep "inet "` / «Системные настройки → Сеть» (macOS).

### «Запустить прокси-сервер» не срабатывает

- Проверьте, что путь в `[proxy] launcher` абсолютный и файл исполняемый
  (`chmod +x`).
- На macOS для `.app` в `launcher` должен быть путь к бандлу
  (`/Applications/Charles.app`), он запускается через `open -a`.
- Запустите скрипт вручную из терминала — ошибки видны там, приложение
  их подавляет.
- Логи: `journalctl --user -u android-proxy-tray -f` (Linux/systemd)
  или `tail -f ~/Library/Logs/android-proxy-tray.log` (macOS/launchd).

### macOS: `Permission denied: '/Applications/...app/'`

`.app` — это каталог (бандл), а не исполняемый файл, поэтому запустить его
напрямую нельзя. Укажите в `[proxy] launcher` путь к бандлу, например
`/Applications/Charles.app` — приложение запустит его через `open -a`.
Не указывайте внутренний бинарник и путь с хвостовым `/`.

### «Остановить прокси-сервер» не останавливает прокси

Если в `[proxy] launcher` указана **обёртка** (шелл-скрипт, который сам
запускает настоящую программу), раньше `SIGTERM` получала только обёртка,
а дочерний процесс продолжал работать. Теперь приложение завершает всю
группу процессов лаунчера, поэтому достаточно указать путь к обёртке
как есть — менять её на `exec` не нужно.

На macOS для `.app`-бандлов работает другая ветка: приложение просит
систему закрыть его штатно (AppleScript `quit`), затем добивает
`pkill`/`pkill -9`.

Проверить, что процесс действительно завершился:

```bash
pgrep -a -f '<имя_процесса_прокси>'   # пусто = всё остановлено
```

Если процесс остался, посмотрите консоль/лог: там будут строки
`[launcher] SIGTERM группе …` и `[launcher] остановлен`. Если между ними
есть `[launcher] SIGKILL группе …`, значит процесс не завершился по
`SIGTERM` (например, игнорирует сигнал) и был принудительно убит через
5 секунд.

### «Открыть конфиг» ничего не открывает

- Проверьте `echo $VISUAL $EDITOR` — если обе пусты, используется
  `open -t` (macOS) или `xdg-open` (Linux).
- Linux: убедитесь, что `xdg-open` установлен (`pacman -S xdg-utils`).
- Запустите `python main.py` из терминала — там будет строка
  `[config] открываю: ...` или причина ошибки.

### «Перечитать конфиг» не применяет изменения

- Смотрите в консоль: `[config] ошибка чтения ...` — значит TOML битый.
- `launcher*` применяются к **следующему** запуску лаунчера; текущий процесс
  не перезапускается.

### macOS: `adb: command not found` при запуске из Finder/.app или launchd

Finder и `launchd` не читают `~/.zshrc` и дают процессу урезанный `PATH`,
поэтому `adb` из Homebrew может не найтись. Приложение ищет его само:
`PATH` → `ANDROID_HOME` / `ANDROID_SDK_ROOT` → `/opt/homebrew/bin`,
`/usr/local/bin` → `~/Library/Android/sdk/platform-tools`.

Если `adb` лежит в другом месте, пропишите абсолютный путь в конфиге:

```toml
[adb]
bin = "/opt/homebrew/bin/adb"
```

Затем перезапустите приложение или выберите «Перечитать конфиг».

### macOS: используются не те Python/пакеты

Системный `/usr/bin/python3` — это Python 3.9, проект требует 3.11+.
Убедитесь, что venv создан на Python из Homebrew
(`python3.13 -m venv .venv`), и запускайте приложение через
`.venv/bin/python`.

## Структура проекта

```
android-proxy-tray/
├── main.py          # всё приложение
├── build.py         # сборка бинарника через PyInstaller
├── icons/           # SVG-иконки трея (ВКЛ/ВЫКЛ)
├── requirements.txt # Python-зависимости для pip
├── requirements-build.txt # зависимости для сборки
├── README.md
├── LICENSE          # GPL-3.0
├── .gitignore       # .venv/, __pycache__/, *.pyc
└── .venv/           # виртуальное окружение (не коммитить)
```

Конфиг создаётся отдельно:

```
~/.config/android-proxy-tray/config.toml
```

## Лицензия

Проект распространяется под лицензией **GNU General Public License v3.0
(или любой более поздней версии)**.

Полный текст — в файле [`LICENSE`](LICENSE).

```
android-proxy-tray
Copyright (C) 2026 NikCapko

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
```
