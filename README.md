# android-proxy-tray

Трей-приложение для Linux (Arch Linux), которое управляет HTTP-прокси
на подключённых Android-устройствах через `adb`.

Иконка в системном трее показывает, включён ли прокси хотя бы на одном
устройстве, а через контекстное меню можно включать/выключать прокси
как на конкретном устройстве, так и на всех сразу.

## Возможности

- 📡 Автоматическое обнаружение устройств через `adb devices`.
- 🟢 Иконка зелёная, если прокси активен **хотя бы на одном** устройстве,
  серая — если ни на одном.
- 🖱️ Управление из трея:
  - одно устройство → плоское меню «Включить / Выключить прокси»;
  - несколько устройств → подменю «Устройства» с отдельными пунктами
    для каждого, плюс «Включить на всех» / «Выключить на всех»;
  - нет устройств → пункты неактивны, показывается «(нет устройств)».
- 🔄 Фоновый опрос статуса (раз в 3 секунды) — если прокси включили
  вручную на телефоне, иконка это подхватит.
- ➕ Пункт «Обновить список устройств» — на случай подключения/отключения
  телефона без перезапуска приложения.

## Требования

- **Arch Linux** (или другой дистрибутив с GTK/AppIndicator).
- **Python 3.10+** (используется синтаксис `bool | None`).
- **ADB** из пакета `android-tools`.
- **AppIndicator** и **PyGObject** — для отображения иконки в трее.
- Настроенный ADB: включённая USB-отладка на телефоне и авторизация
  компьютера (`adb devices` показывает `device`, а не `unauthorized`).

### Системные пакеты

```bash
sudo pacman -S android-tools python-gobject gtk3 libappindicator-gtk3
```

> **GNOME:** иконки AppIndicator без расширения не видны.
> Установите расширение **AppIndicator and KStatusNotifierItem Support**
> (AUR: `gnome-shell-extension-appindicator`).
>
> **KDE / XFCE / Cinnamon / MATE:** работают «из коробки».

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

Активируйте окружение:

```bash
source .venv/bin/activate
```

Установите Python-зависимости:

```bash
pip install --upgrade pip
pip install pystray pillow PyGObject
```

> **Почему `PyGObject` ставится через pip, а не берётся из системы?**
> В `venv` по умолчанию системные пакеты не видны, поэтому `import gi`
> из `pystray` падает с `ModuleNotFoundError: No module named 'gi'`.
> Установка `PyGObject` в само окружение решает проблему.
>
> Если сборка `PyGObject` из исходников не устраивает — пересоздайте
> окружение с доступом к системным пакетам:
>
> ```bash
> rm -rf .venv
> python -m venv .venv --system-site-packages
> source .venv/bin/activate
> pip install pystray pillow
> ```
> (тогда `python-gobject` из `pacman` будет виден внутри `venv`).

## Настройка

Все параметры — в начале файла `main.py`:

```python
PROXY_ADDRESS  = "192.168.0.209:8888"   # адрес HTTP-прокси
ADB_BIN        = "adb"                  # путь к adb (если не в PATH — полный путь)
POLL_INTERVAL  = 3                      # интервал опроса статуса, сек
ADB_TIMEOUT    = 8                      # таймаут одной adb-команды, сек
```

## Запуск

```bash
source .venv/bin/activate
python main.py
```

В трее появится иконка. Левый клик — меню, правый — тоже меню
(поведение зависит от DE). Пункт **«Выход»** закрывает приложение.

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

## Использование

### Одно устройство

```
Итого: ВКЛ
─────────────
Устройство: emulator-5554 (ВКЛ)
─────────────
Включить прокси        (неактивно)
Выключить прокси
─────────────
Обновить статус
Обновить список устройств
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
Включить на всех
Выключить на всех
─────────────
Обновить статус
Обновить список устройств
─────────────
Выход
```

### Нет устройств

```
Итого: ВЫКЛ
─────────────
(нет устройств)
─────────────
Обновить статус
Обновить список устройств
─────────────
Выход
```

## Как это работает

Для каждого устройства выполняется:

```bash
# чтение статуса
adb -s <SERIAL> shell settings get global http_proxy

# включение
adb -s <SERIAL> shell settings put global http_proxy "192.168.0.209:8888"

# выключение
adb -s <SERIAL> shell settings put global http_proxy :0
```

Значения `null`, `:0`, `0.0.0.0:0` и пустая строка трактуются как
«прокси выключен». Любая другая строка — «включён».

Список устройств берётся из `adb devices` (только строки со статусом
`device`, то есть авторизованные и подключённые).

## Автозапуск (systemd --user)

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

## Устранение неполадок

### `ImportError: this platform is not supported: No module named 'gi'`

`pystray` не видит PyGObject. Решения:

1. Установить в venv: `pip install PyGObject`.
2. Либо пересоздать venv с `--system-site-packages` (см. раздел «Установка»).

### `UnicodeEncodeError: 'latin-1' codec can't encode characters...`

`pystray` выбрал XOrg-бэкенд, который не умеет в UTF-8 в заголовке окна.
В `main.py` уже стоит `os.environ["PYSTRAY_BACKEND"] = "appindicator"` —
убедитесь, что эта строка идёт **до** `import pystray` и что установлены
`libappindicator-gtk3` + `PyGObject`.

### Иконка не появляется в трее

- **GNOME:** установите расширение AppIndicator.
- Проверьте, что `libappindicator-gtk3` установлен.
- Запустите `python main.py` из терминала — в консоли будут ошибки.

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

## Структура проекта

```
android-proxy-tray/
├── main.py          # всё приложение
├── README.md
└── .venv/           # виртуальное окружение (не коммитить)
```

## Лицензия

Проект распространяется под лицензией **GNU General Public License v3.0
(или любой более поздней версии)**.

Полный текст — в файле [`LICENSE`](LICENSE).
