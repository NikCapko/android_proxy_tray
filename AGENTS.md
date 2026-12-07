# AGENTS.md

Инструкции для AI-агентов и контрибьюторов, работающих с этим репозиторием.

## Что это за проект

Трей-приложение для Linux и macOS, управляющее HTTP-прокси на
Android-устройствах через `adb`. Иконка в трее отражает суммарное
состояние, меню позволяет включать/выключать прокси на одном устройстве
или на всех сразу, менять адрес прокси, запускать/останавливать внешний
процесс прокси (mitmproxy, squid, `ssh -D` и т.п.) и редактировать конфиг.

Весь код — в одном файле `main.py` (~700 строк). Документация для
пользователя — в `README.md` (на русском). Лицензия — GPL-3.0-or-later.

## Стек и окружение

- Python 3.11+ (используются `tomllib`, синтаксис `bool | None`,
  `str | None`).
- Зависимости: `pystray`, `Pillow`, `resvg-py` (растеризация SVG-иконок),
  `PyGObject` (модуль `gi`, бэкенд AppIndicator, **только Linux**),
  `pyobjc-framework-Cocoa` (бэкенд `darwin`, **только macOS**), `tomli-w`
  (запись TOML; чтение работает без него).
- Системные пакеты: Linux — `android-tools` (adb), `gtk3`,
  `libappindicator-gtk3`, `tk` (диалоги tkinter). macOS —
  `android-platform-tools` и Python 3.11+ из Homebrew; диалоги
  реализованы через `osascript`, `tkinter` не нужен.

Зависимости перечислены в `requirements.txt` (с маркерами `sys_platform`
для Linux/macOS-бэкендов трея) и продублированы таблицей в `README.md`.
Файла `pyproject.toml` нет. Не добавляйте новые файлы зависимостей без
необходимости; если меняете пакеты — обновите `requirements.txt` и README.
Для сборки бинарника есть отдельный `requirements-build.txt` (`pyinstaller`);
его не нужно ставить для обычного запуска из исходников.

## Запуск, проверка и сборка

```bash
source .venv/bin/activate
python main.py
```

В репозитории нет тестов, линтеров и CI. Минимальная проверка после правок:

```bash
python -m py_compile main.py        # синтаксис
python main.py                      # ручной запуск, иконка в трее
adb devices                         # должно быть хотя бы одно устройство в состоянии device
```

Сборка бинарника (PyInstaller, только на целевой платформе — Linux или
macOS; кросс-компиляции нет):

```bash
pip install -r requirements-build.txt
python build.py           # macOS: .app без терминала; Linux: бинарник
python build.py --console # консольный бинарник (для отладки)
python build.py --onedir  # каталог вместо одного файла
```

`build.py` передаёт PyInstaller `--add-data icons:icons`, поэтому SVG
иконки попадают в бандл. Не удаляйте эту опцию: без неё приложение
уйдёт на запасную отрисовку иконки через Pillow.

На macOS `--windowed` (поведение по умолчанию) создаёт `.app`; скрипт
выставляет в его `Info.plist` `LSUIElement = True` (иконка только в
строке меню, без Dock), генерирует `.icns` приложения из
`icons/tray-on.svg` (зелёная иконка) через `iconutil` и переподписывает
бандл ad-hoc — правка plist ломает исходную подпись. Голый бинарник,
который PyInstaller кладёт рядом, скрипт удаляет, чтобы в `dist/`
остался только `.app`. Для отладочного запуска из терминала есть
`--console`.

Для GUI-проверок нужны реальные `adb`, бэкенд трея (AppIndicator на
Linux, Cocoa на macOS) и настроенная графическая сессия — в headless- или
SSH-окружении приложение не запустится. В таком случае явно сообщайте
пользователю, что ручная проверка не выполнена. На macOS используйте
Python 3.11+ из Homebrew (системный `/usr/bin/python3` — 3.9).

## Структура `main.py`

Файл разбит комментариями-разделителями (`# ============ КОНФИГ ============`,
`# ---------- ADB helpers ----------` и т.п.). Порядок:

1. `IS_MACOS` и `os.environ["PYSTRAY_BACKEND"]` (`appindicator` на Linux,
   `darwin` на macOS) — **обязательно до** `import pystray`, иначе
   XOrg-бэкенд упадёт на кириллице в заголовке, а на macOS не найдётся
   `gi`.
2. `get_local_ip()` и `default_proxy_address()` — определяют адрес прокси
   по умолчанию (IP компьютера + `:8888`, фолбэк `127.0.0.1:8888`) и
   поэтому стоят **до** `DEFAULT_CONFIG`.
3. `DEFAULT_CONFIG` — единственный источник дефолтов.
4. Конфиг: `config_path()`, `load_config()`, `save_config()`,
   `ensure_config_file()`. Путь —
   `$XDG_CONFIG_HOME/android-proxy-tray/config.toml` (по умолчанию
   `~/.config/...`; на macOS путь тот же).
5. Функции-помощники: `resolve_adb_bin()`, `adb_cmd()`, `list_devices()`,
   `get_proxy_state()`, `set_proxy()`, `call_on_main_thread()`, а также
   macOS-хелперы `is_macos_app()`, `macos_app_running()`,
   `macos_app_bundle_id()`. Логи: `log_path()`, класс `_Tee` и
   `setup_file_logging()`; вызов стоит до `CFG = load_config()`, чтобы
   все дальнейшие `print()` попали в файл.
6. Диалоги и внешние процессы: `ask_proxy_address()`, `ask_file_path()`
   (на Linux — tkinter, на macOS — `osascript`/AppleScript),
   `open_in_editor()`.
7. `make_icon(enabled)` — растеризует SVG из `icons/` через `resvg-py`
   (результат кэшируется); если модуля или файла нет, запасной вариант
   рисуется через Pillow. Иконка одинаковая на Linux и macOS: зелёный
   круг — ВКЛ, серый — ВЫКЛ.
8. Класс `ProxyTrayApp` — состояние, меню, действия, лаунчер, цикл опроса.
9. Точка входа `if __name__ == "__main__": ProxyTrayApp().run()`.

### Важные особенности реализации

- Настройки хранятся в **модульных глобалах** (`PROXY_ADDRESS`,
  `PROXY_LAUNCHER`, `LAUNCHER_ARGS`, `LAUNCHER_CWD`, `ADB_BIN`,
  `ADB_TIMEOUT`, `POLL_INTERVAL`) и меняются через `global` в обработчиках
  меню. `CFG` — тот же объект, который потом пишется в файл
  (`CFG.clear()` + `CFG.update()` при перечитывании). При добавлении новых
  настроек обновляйте все четыре места: `DEFAULT_CONFIG`, инициализацию
  глобалов, `_on_reload_config`, `DEFAULT_CONFIG`-ветку в
  `ensure_config_file` (ручная запись TOML без `tomli-w`).
- `self.states: dict[serial, bool | None]` под `self._lock`; `None`
  означает «неизвестно» и показывается как `?`.
- Меню **пересобирается целиком** в `_refresh_ui()` (иконка + `title` +
  `menu`), но только когда изменился отпечаток `self._ui_key` (состояния,
  адрес, лаунчер). Не мутируйте пункты меню на месте — меняйте
  `self.states` и вызывайте `_refresh_ui()`. Обработчики замыкают
  актуальный `state`, поэтому проверки доступности в `enabled=`
  дополнительно читают `self.states`.
- Фоновый поток `_poll_loop()` опрашивает `adb` каждые `POLL_INTERVAL`
  секунд и останавливается через `self._stop` (`threading.Event`).
  Обновление UI из потока идёт через `call_on_main_thread()`: на macOS
  AppKit можно трогать только из главного потока.
- Иконка цветная на обеих платформах: бэкенд `darwin` в `pystray`
  вставляет PNG как есть и **не** делает его template-изображением.
  Не переводите иконку в монохром/template — тогда состояния не будут
  различаться цветом.
- Поток опроса запускается из `_setup()`, который передаётся в
  `icon.run(setup=...)`: setup вызывается после готовности цикла событий
  и сам выставляет `icon.visible = True`.
- `adb_cmd()` возвращает `None` при ошибке, вызывает `print` с префиксом
  `[adb error]`/`[error]` и никогда не бросает исключений. Ошибки не
  пробрасываются в UI.
- `resolve_adb_bin()` разворачивает имя `adb` из конфига в полный путь:
  `PATH` → `ANDROID_HOME`/`ANDROID_SDK_ROOT` → `/opt/homebrew/bin`,
  `/usr/local/bin` → `~/Library/Android/sdk/platform-tools` и
  `~/Android/Sdk/platform-tools`. Это нужно, потому что при запуске из
  Finder/`.app` и из launchd у процесса урезанный `PATH`. Вызывается при
  инициализации `ADB_BIN` и в `_on_reload_config`; в конфиг развёрнутый
  путь не пишется.
- `set_proxy()` всегда передаёт `-s <serial>`; только `adb devices`
  вызывается без серийника.
- Состояния «выключено»: `null`, `:0`, `0.0.0.0:0`, пустая строка.
  Включение — `settings put global http_proxy <address>`, выключение —
  `settings put global http_proxy :0`.
- Лаунчер прокси живёт в `self.launcher_proc` под `self._launcher_lock`,
  запускается с `start_new_session=True`, при выходе получает `SIGTERM`,
  через 5 с — `SIGKILL`. При перечитывании конфига запущенный процесс
  **не** перезапускается.
- macOS `.app`-бандлы (например, `/Applications/Charles.app`) — отдельная
  ветка лаунчера: запуск `open -a` (аргументы через `--args`,
  `launcher_cwd` игнорируется), состояние через `macos_app_running()`
  (`pgrep -f` по `<бандл>/Contents/MacOS/`), остановка — AppleScript
  `quit` по `CFBundleIdentifier` из `macos_app_bundle_id()`, затем
  `pkill`/`pkill -9`. Хвостовой `/` убирается
  `normalize_launcher_path()` при загрузке конфига, перечитывании и выборе
  файла.
- Внешние редакторы и лаунчер запускаются через `subprocess.Popen` с
  подавленным выводом; ошибки логируются, но не всплывают в UI.

## Соглашения по коду

- Язык: **комментарии, docstring'и, строки интерфейса и сообщения логов —
  на русском**. Идентификаторы — на английском, стиль `snake_case`.
  (Сообщения коммитов в истории — на английском.)
- Форматирование — как в файле: 4 пробела, длина строки ~88 символов,
  двойные кавычки, f-строки.
- Логи — только `print()` с тегом в квадратных скобках в начале:
  `[config]`, `[adb error]`, `[error]`, `[ui]`, `[launcher]`,
  `[poll error]`. `setup_file_logging()` подменяет `sys.stdout`/
  `sys.stderr` на `_Tee` и дублирует всё в файл:
  `~/Library/Logs/android-proxy-tray.log` на macOS,
  `$XDG_STATE_HOME/android-proxy-tray/android-proxy-tray.log`
  (по умолчанию `~/.local/state/...`) на Linux. Это нужно, потому что
  у windowed-`.app` нет консоли. При размере > 5 МиБ файл
  переименовывается в `...log.1`.
- Ошибки внешних вызовов обрабатываются локально (`try/except` с
  печатью причины); приложение не должно падать из-за `adb`, редактора
  или лаунчера.
- Кириллица в UI — норма, но помните про `PYSTRAY_BACKEND`
  (см. «Устранение неполадок» в README). На macOS используется бэкенд
  `darwin`, на Linux — `appindicator`; переключать вручную не нужно.
- Новые файлы `.py` начинайте с docstring и блока лицензии GPL-3.0+
  (шапка уже есть в `main.py` — копируйте её, заменив копирайт).
- Не добавляйте зависимости, которые нельзя поставить через `pip` в
  `venv` без пояснения в README. Новые пакеты вносите в
  `requirements.txt`.

## Конфиг и данные

- Конфиг создаётся при первом запуске; отсутствующие ключи берутся из
  `DEFAULT_CONFIG`.
- Если меняете схему конфига — обновите `DEFAULT_CONFIG`,
  `ensure_config_file()` (ручной TOML-фолбэк), разделы «Конфигурация» и
  «Поля» в `README.md`.
- Не коммитьте `config.toml`, `.venv/`, `__pycache__/`.
  (В текущем `.gitignore` перечислены `__pycache__`, `.idea`, `build/`,
  `dist/`, `*.spec`, `*.toc`; каталог `.venv/` там не указан, хотя
  README утверждает обратное — если трогаете `.gitignore`, приведите
  его в соответствие с README.)

## Область изменений

- Проект однопроцессный и однопользовательский: не нужно добавлять
  демонизацию, БД, плагины или async-фреймворки без явной просьбы.
- Сохраняйте обратную совместимость конфига и пунктов меню; при
  изменении поведения обновляйте соответствующий раздел `README.md`
  (README — основная пользовательская документация).
