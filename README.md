<img src="icon.png" width="96" align="right" alt="">

# NetScanner: Сканер локальной сети

Находит устройства в локальной сети, показывает их IP- и MAC-адреса, имена и время отклика, формирует отчёт Excel и сообщает в Telegram, если устройство пропало.

![NetScanner](docs/screenshot.png)

## Что умеет

- **Работа в фоне**: при закрытии окна сканер уходит в трей (на macOS остаётся в Dock) и продолжает мониторинг. В меню значка есть «Начать / Остановить мониторинг». О пропаже устройства приходит уведомление Windows и сообщение в Telegram
- **Автозапуск** вместе с системой и галочка «Начинать мониторинг сразу при запуске»: сеть под наблюдением всегда, даже после перезагрузки
- Таблицу можно растянуть, перетащив полосу с точками, или скрыть журнал. Столбцы сортируются щелчком по заголовку
- **Производитель устройства по MAC-адресу** (Apple, Samsung, TP-Link, Xiaomi, Synology…): встроенная база IEEE на 35 000 записей, работает без интернета. Телефоны с включённым «частным адресом» отмечаются как «Случайный MAC»
- Сеть определяется автоматически, её можно указать вручную (`192.168.1.0/24`)
- Находит и телефоны, которые не отвечают на ping: дополнительно проверяет порты и ARP-таблицу
- Двойной щелчок по устройству даёт ему имя, после чего оно находится под наблюдением
- Мониторинг: оповещения о пропаже, возвращении и новых устройствах
- Защита от ложных тревог: устройство считается пропавшим после N проверок подряд без ответа
- Отчёт Excel со списком устройств, производителями и журналом событий

## Возможности интерфейса

- 6 языков: English, Русский, Українська, Deutsch, Español, Français. По умолчанию выбирается язык системы, сменить его можно в меню слева.
- Светлая, тёмная или системная тема.
- История всех операций хранится в локальной базе SQLite.
- Работает на Windows, macOS и Linux.
- Уведомления в Telegram. Укажите токен бота и ID чата в «Настройках» и нажмите «Отправить тест».

  Как получить: в Telegram откройте [@BotFather](https://t.me/BotFather), отправьте `/newbot` и скопируйте токен. Затем напишите своему боту любое сообщение, откройте `https://api.telegram.org/bot<ТОКЕН>/getUpdates` и скопируйте число из `"chat":{"id": ...}`.

## Установка

### Вариант 1. Готовая программа

Скачайте архив для своей системы на странице **Releases** этого репозитория, распакуйте его и запустите `NetScanner`.

> Windows может показать предупреждение SmartScreen, потому что программа не подписана. Нажмите «Подробнее», затем «Выполнить в любом случае».
> На macOS при первом запуске нажмите на программу правой кнопкой мыши и выберите «Открыть».

### Вариант 2. Из исходников (Python 3.10+)

```bash
git clone https://github.com/Cr1stal17/net-scanner.git
cd net-scanner
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py              # окно программы
python app.py --lang en    # сразу на нужном языке
```

> На Linux для окна может понадобиться Tk: `sudo apt install python3-tk`.

## Командная строка

Всё то же самое доступно без окна, например для запуска по расписанию:

```bash
python netscan.py                                   # сеть определяется автоматически
python netscan.py --net 192.168.1.0/24 --excel report.xlsx
python netscan.py --monitor --interval 60 --tg-token ТОКЕН --tg-chat ЧАТ
python netscan.py --monitor --watch devices.json    # следить только за важными (см. devices.example.json)
```

> MAC-адреса видны только для устройств в той же подсети, через роутер они не передаются.

Справка: `python netscan.py -h`. Язык сообщений задаётся флагом `--lang ru|en|uk|de|es|fr`.

## Где хранятся данные

Настройки, история, названия устройств и настройки Telegram лежат в файле `data.db`:

| Система | Папка |
|---|---|
| Windows | `%APPDATA%\NetScanner` |
| macOS | `~/Library/Application Support/NetScanner` |
| Linux | `~/.local/share/netscanner` |

Путь можно задать переменной окружения `NETSCANNER_DATA`.

## Обновления

Программа сама, не чаще раза в день, проверяет на GitHub, не вышла ли новая версия. Если вышла, она покажет, что нового, и предложит обновиться:
- **Обновить сейчас**: загрузка, проверка целостности (SHA-256), замена и перезапуск. Настройки и данные сохраняются;
- **Позже**: спросит снова при следующей проверке;
- **Пропустить эту версию**: больше не напоминать о ней.

Проверить вручную или отключить автопроверку можно в «Настройках» → «Обновления». Работает и для готовой программы (EXE / .app), и для запуска из исходников (`python app.py`).

### Как выпустить новую версию

1. Внесите изменения и поменяйте номер в `app.py`: `APP_NAME, VERSION = "NetScanner", "1.6.1"`.
2. Загрузите и поставьте метку версии:
   ```bash
   git commit -am "Что изменилось"
   git push
   git tag v1.6.1 && git push origin v1.6.1
   ```
3. GitHub Actions прогонит тесты, соберёт программу для Windows, macOS и Linux и опубликует выпуск (вкладка **Releases**). Установленные программы сами предложат обновиться.

Метка должна совпадать с версией в `app.py`, иначе сборка остановится с понятной ошибкой.

## Автотесты

```bash
pip install -r requirements-dev.txt
pytest                # на Linux без экрана: xvfb-run -a pytest
```

Тесты проверяют логику программы, все 6 языков и открытие окна. GitHub запускает их сам на Windows, macOS и Linux после каждого пуша (вкладка **Actions**), и перед каждой сборкой EXE.

## Сборка EXE

```bash
pip install pyinstaller
python build.py          # dist/NetScanner.exe (Windows), dist/NetScanner.app (macOS), dist/NetScanner (Linux)
python build.py --cli    # дополнительно консольная версия NetScanner-cli
```

PyInstaller собирает программу только для той системы, на которой его запускают. Чтобы получить версии для всех трёх систем сразу, используйте GitHub Actions.

## Публикация на GitHub

```bash
git init
git add .
git commit -m "NetScanner 1.6.0"
git branch -M main
git remote add origin https://github.com/Cr1stal17/net-scanner.git
git push -u origin main
git tag v1.6.0 && git push origin v1.6.0   # запускает сборку и выпуск
```

После пуша тега GitHub Actions соберёт программу для Windows, macOS и Linux и приложит архивы к релизу. Ход сборки виден на вкладке **Actions**.

## Структура проекта

| Файл | Назначение |
|---|---|
| `app.py` | Окно программы (CustomTkinter) |
| `netscan.py` | Логика и версия для командной строки |
| `gui_common.py` | Общие элементы интерфейса: меню, журнал, история, настройки |
| `db.py` | Локальная база SQLite |
| `i18n.py`, `translations.py` | Языки интерфейса |
| `build.py` | Сборка EXE через PyInstaller |
| `tests/` | Автотесты (pytest) |
| `.github/workflows/tests.yml` | Запуск тестов на трёх системах |
| `.github/workflows/build.yml` | Автосборка для трёх систем |

---

## English

**NetScanner**: finds devices on the local network (IP, MAC, name, response time), exports to Excel and alerts in Telegram when a device disappears.

Interface in 6 languages (EN, RU, UK, DE, ES, FR), light/dark theme, SQLite history, Windows/macOS/Linux.

```bash
pip install -r requirements.txt
python app.py            # GUI
python netscan.py -h       # command line
python build.py          # single-file executable via PyInstaller
```
Push a tag like `v1.0.0` to let GitHub Actions build Windows, macOS and Linux versions and attach them to a release.
