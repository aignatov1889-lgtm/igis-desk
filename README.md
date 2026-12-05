# IGIS Desk

Программа удалённого доступа для команды IGIS: Windows и macOS, свой сервер связи.
Основа: открытый [RustDesk](https://github.com/rustdesk/rustdesk) (на нём же сделан RuDesktop).
Сборку и смену бренда выполняют GitHub Actions по рецептам
[rdgen](https://github.com/bryangerlach/rdgen).

В самой программе, в меню «Пуск» и в «Программах» она называется **IGISDesk**, одним словом:
RustDesk подставляет имя в команды реестра и служб Windows и в пути службы macOS без кавычек,
поэтому имя с пробелом ломает установку службы. `igis/make_secrets.py` такое имя не пропустит.

## Что в репозитории

| Путь | Что это |
|---|---|
| `igis/config.json` | Все настройки: название, сервер, ключ, права, цвета |
| `igis/icon.png` | Иконка для Windows и внутри программы |
| `igis/icon-mac.png` | Иконка для Dock в macOS (плитка 824 px с полями, как у системных программ) |
| `igis/tray-mac.png` | Значок в строке меню macOS (силуэт: система рисует его одним цветом) |
| `igis/logo.png` | Логотип на главном экране программы |
| `igis/*.svg`, `igis/render_icons.sh` | Исходники картинок и скрипт, который делает из них PNG |
| `igis/make_secrets.py` | Превращает `config.json` в параметры сборки |
| `.github/workflows/build-windows.yml` | Сборка для Windows: `IGISDesk.exe` и `IGISDesk.msi` |
| `.github/workflows/build-macos.yml` | Сборка для macOS: `IGISDesk-aarch64.dmg` (Apple M) и `IGISDesk-x86_64.dmg` (Intel) |
| `server/install.sh` | Установка сервера связи на VPS одной командой |
| `server/docker-compose.yml` | То же через Docker (вместо `install.sh`) |
| `tools/sync_from_rdgen.py` | Собирает workflows из rdgen и закрепляет все сторонние actions на конкретных коммитах |

## Как собрать

1. Поставьте сервер (см. ниже) и впишите в `igis/config.json` два поля, которые он выдаст:
   `"serverIP"` и `"key"`.
2. На GitHub откройте **Actions** → **IGIS Desk - Windows** → **Run workflow** → **Run workflow**.
   Затем то же самое для **IGIS Desk - macOS**.
3. Когда запуски станут зелёными, готовые файлы появятся в **Releases** (релиз `v1.5.3-igis`)
   и в разделе **Artifacts** внизу страницы запуска.

Если `serverIP` и `key` пустые, получится пробная сборка: программа ходит через публичный
сервер RustDesk, на странице запуска появляется предупреждение, а файлы публикуются отдельно,
в пре-релиз `v1.5.3-igis-test`.

## Сервер связи

На чистом VPS с Ubuntu 22.04/24.04 и белым IPv4:

```bash
curl -fsSL https://raw.githubusercontent.com/aignatov1889-lgtm/igis-desk/main/server/install.sh | sudo bash
```

Скрипт ставит `hbbs` и `hbbr` (RustDesk Server 1.1.16) как службы
`igis-desk-hbbs` / `igis-desk-hbbr`, открывает порты 21115–21119/tcp и 21116/udp
и в конце печатает `serverIP` и `key`. Подключиться к серверу смогут только
программы, собранные с этим ключом.

Секретный ключ сервера лежит в `/var/lib/igis-desk-server/id_ed25519` —
сохраните копию. Если он пропадёт, программу придётся пересобрать с новым ключом.

## Установка у сотрудников

- **Windows:** запустите `IGISDesk.msi` (ставится как служба, доступ без человека за компьютером)
  или `IGISDesk.exe` (можно запускать без установки).
- **macOS:** откройте `.dmg`, перетащите IGISDesk в «Программы». Программа не подписана
  сертификатом Apple, поэтому после первого запуска откройте «Системные настройки» →
  «Конфиденциальность и безопасность» и нажмите «Всё равно открыть». Там же разрешите ей
  «Запись экрана и системного звука», «Универсальный доступ» и «Мониторинг ввода».

## Обновление

- Новая версия RustDesk: в запуске workflow укажите другой `version` (git-тег RustDesk),
  когда rdgen начнёт её поддерживать.
- Свежие рецепты rdgen: `git clone https://github.com/bryangerlach/rdgen /tmp/rdgen && python3 tools/sync_from_rdgen.py /tmp/rdgen`.
  Скрипт заодно заново закрепляет actions на коммитах, на которые сейчас указывают их теги.
- Новая иконка: поправьте `igis/icon.svg` или `igis/tray-mac.svg`, запустите `igis/render_icons.sh`
  и закоммитьте PNG.

## Лицензии

RustDesk распространяется по AGPL-3.0, rdgen — по GPL-3.0; workflows этого репозитория
сделаны из rdgen и распространяются по GPL-3.0 (см. `LICENSE` и `NOTICE.md`).
