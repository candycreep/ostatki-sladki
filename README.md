# Остатки сладки

Учебный проект по дисциплине «Технологии разработки программных систем».

Сервис для небольших пекарен: к концу дня пекарня выставляет нераспроданную выпечку наборами со скидкой и окном выдачи, соседи видят предложения рядом, бронируют набор и забирают его по коду, оплачивая на месте. Без переписки и звонков.

## Ссылки

| Что | Где |
| --- | --- |
| Требования: домен, персоны, путь клиента, карта историй, бэклог, MVP | [docs/requirements.md](docs/requirements.md) |
| Прослеживаемость: требование → решение → код → проверка | [docs/traceability.md](docs/traceability.md) |
| Журнал изменений | [docs/CHANGELOG.md](docs/CHANGELOG.md) |
| Процесс команды: Scrum, GitFlow, определения готовности и завершённости | [docs/process.md](docs/process.md) |
| Персоны, CJM и USM | [Доска Miro](https://miro.com/app/board/uXjVEWLd15E=/) — [персоны](https://miro.com/app/board/uXjVEWLd15E=/?moveToWidget=3458764688207577192), CJM: [сосед](https://miro.com/app/board/uXjVEWLd15E=/?moveToWidget=3458764688207287295), [администратор](https://miro.com/app/board/uXjVEWLd15E=/?moveToWidget=3458764688207440714), [продавец](https://miro.com/app/board/uXjVEWLd15E=/?moveToWidget=3458764688207427519), [USM](https://miro.com/app/board/uXjVEWLd15E=/?moveToWidget=3458764688207207039) |
| Бэклог, эпики, истории, спринты | [Jira: проект SCRUM](https://ostatki.atlassian.net/jira/software/projects/SCRUM/boards/1) |

## Документация

| Документ | О чём |
| --- | --- |
| [Обзор архитектуры](docs/architecture/overview.md) | **Начните отсюда**: что за система, из чего, какие решения, как защищена |
| [Требования](docs/requirements.md) | Стороны, требования, критерии приёмки, атрибуты качества |
| [Прослеживаемость](docs/traceability.md) | Требование → решение → код → проверка |
| [Модель предметной области](docs/domain/) | Контексты, агрегаты, единый язык |
| [Решения](docs/adr/README.md) | Журнал архитектурных решений |
| [Диаграммы](docs/architecture/README.md) | Контекст, контейнеры, сценарий брони, модель данных |
| [Ресурсы API](docs/api/resources.md) | Операции REST: требование, коды ответов, роль |
| [Процесс](docs/process.md) | Как работает команда |
| [Журнал изменений](docs/CHANGELOG.md) | Что менялось по версиям |

## Команда

| Участник | Роль | Контакт |
| --- | --- | --- |
| Кобелев Владислав | Владелец продукта, разработчик | @candycreep |
| Иванов Дмитрий | Scrum-мастер, разработчик | @ggvcn |

## Как запустить

Для поставки из GHCR см. [развёртывание и откат](docs/runbooks/deploy.md), [разбор сбоев](docs/runbooks/troubleshooting.md) и [замеры](docs/architecture/deployment-notes.md).

Для ЛР 6А есть [инструкция для сервера](docs/runbooks/async.md). Команда `bash scripts/start_async_demo.sh` создаёт изолированный учебный стенд с собственными учётными данными и доступом через SSH-туннель. Для локальной разработки подходят команды ниже.

### Витрина и кабинет пекарни

В чистом клоне с Git, Bash, curl, OpenSSL и Docker Compose v2 запустите из корня:

```bash
bash scripts/start_web_demo.sh
```

Откройте [витрину](http://127.0.0.1:8090/), [почту Mailpit](http://127.0.0.1:8025/) и [версию API через nginx](http://127.0.0.1:8090/api/version). Порты 8080, 8025 и 8090 должны быть свободны. Скрипт использует проект `ostatki-6a`, применяет миграции и загружает примеры. При повторном запуске сохраняются ранее созданные аккаунты, брони и остатки. После 20:30 по Омску новые примеры относятся к следующему дню. Пароли для первого входа на пустой базе лежат в локальном `.env.6a-accounts`. Не публикуйте его и `.env.6a`.

Покупатель `buyer1@example.com` выбирает «Масляные круассаны», входит и получает код. Для проверки кабинета во втором профиле браузера войдите как `admin@kolosok.example.com` и выберите день выдачи. Отмена покупателем доступна до начала окна. В течение окна продавец `seller@kolosok.example.com` может выдать набор по коду. Снять другую активную бронь с причиной может администратор. Остановка с сохранением данных:

```bash
docker compose -p ostatki-6a --env-file .env.6a -f compose.yaml -f compose.demo.yaml down
```

Для разработки клиента нужен Node.js от 22.12. После запуска демонстрации команда `cd frontend && npm ci && npm run dev` откроет Vite с проксированием запросов к локальному API. Команды проверки из корня:

```bash
(cd frontend && npm ci && npm run schemas && git diff --exit-code -- src/api/schemas.js)
(cd frontend && npm run lint && npm run format:check && npm test && npm run build)
(cd frontend && npx playwright install --with-deps chromium)
bash scripts/check_web.sh
```

Последняя команда поднимает одноразовый проект на 18750 и 18751, проверяет ответы реального API, запускает Chromium и удаляет свой проект с тестовыми данными. Для других портов задайте TEST_API_PORT и TEST_WEB_PORT. Обычный запуск `npm run test:contract` без TEST_WEB_URL пропускает тест живого поставщика. Автотесты создают брони, поэтому используйте отдельную базу.

[Выбор стека](docs/adr/0008-frontend-stack.md) · [Ожидания клиента](docs/api/consumer-expectations.md) · [Доставка на стенд](docs/runbooks/deploy.md).

### Требования

- [uv](https://docs.astral.sh/uv/) 0.9 или новее — менеджер зависимостей. Ставится одной командой: `curl -LsSf https://astral.sh/uv/install.sh | sh` (macOS, Linux, WSL 2)
- Python 3.13 — ставить вручную не нужно: `uv sync` скачает версию из файла `.python-version`, если её нет в системе
- Docker с Compose — для базы данных и запуска в контейнерах. Проверка: `docker run --rm hello-world`
- Windows: репозиторий держите внутри файловой системы WSL (`~/projects/…`), а не в `/mnt/c/…` — иначе сборка и тесты замедляются в разы

### Локально

```bash
uv sync                          # окружение и зависимости строго по uv.lock
cp .env.example .env             # локальная конфигурация; .env в репозиторий не попадает
docker compose -f compose.yaml -f compose.local.yaml up -d --wait db broker cache mailpit
uv run alembic upgrade head      # схема — только миграциями
docker compose exec -T db psql -U ostatki -d ostatki < seeds/01_bakeries.sql
docker compose exec -T db psql -U ostatki -d ostatki < seeds/02_accounts.sql
uv run python -m ostatki         # API на http://localhost:8080
```

Для обработки событий запусти во втором терминале из того же каталога `uv run python -m ostatki.workers`.

Проверка: `curl -i http://localhost:8080/health` → `200` и `{"status":"ok"}`. Описание API — `http://localhost:8080/docs`.

Порт базы в `compose.yaml` наружу не публикуется: в контейнерах сервис ходит к ней по имени `db`. Дополнение `compose.local.yaml` открывает её только этой машине и на порту 55432 — `5432` на машине разработчика часто занят своим PostgreSQL. Сервис создаёт пул соединений при старте: без доступной базы он не запускается и пишет об этом в журнал.

### Полностью в контейнерах

```bash
cp .env.example .env             # если ещё не создан: Compose берёт из него LOG_LEVEL, ENVIRONMENT, APP_VERSION
docker compose up -d --build --wait api db cache mailpit broker
docker compose up -d --build --no-deps worker
docker compose exec -T db psql -U ostatki -d ostatki < seeds/01_bakeries.sql
docker compose exec -T db psql -U ostatki -d ostatki < seeds/02_accounts.sql
curl -s http://localhost:8080/health
curl -s http://localhost:8080/version
```

Данные для разработки — две пекарни с точками выдачи в Омске, два покупателя и сотрудники — загружаются повторно без ошибок (`ON CONFLICT DO NOTHING`). Идентификаторы постоянные, на них ссылаются примеры.

### Миграции

Схема базы меняется **только** миграциями: [`migrations/versions/`](migrations/versions/), SQL руками (`ADR-0006`). Руками в базе схему не правят — расхождение всплывёт у другого участника или в конвейере.

```bash
uv run alembic upgrade head      # применить все
uv run alembic downgrade -1      # откатить одну
uv run alembic current           # текущая версия
uv run alembic history           # цепочка версий
uv run alembic revision -m "что меняется"   # новая миграция по шаблону: SQL пишется руками
```

Адрес базы — из `DATABASE_URL`, как у сервиса; в `alembic.ini` его нет. Миграцию, уже слитую в `develop`, не переписывают — изменение делается новой миграцией. Расхождения схемы с моделью ЛР 2Г, планы запросов и приём «расширяй-затем-сжимай» — в [`docs/architecture/data-notes.md`](docs/architecture/data-notes.md).

Версия в образе — из аргумента сборки. Чтобы `/version` показывал метку Git: `APP_VERSION=$(git describe --tags --always) docker compose up -d --build`.

Остановить: `docker compose down` — данные базы сохраняются в томе `pgdata`. `docker compose down -v` удаляет и том: база начнётся с нуля.

### Тесты

```bash
uv run pytest                                               # весь набор
uv run pytest --cov=src/ostatki --cov-report=term-missing   # с покрытием; порог в конвейере — 70 %
uv run pytest tests/unit tests/contract  # без Docker
bash scripts/check_async.sh              # одноразовое окружение для проверки отказов
```

Тесты не читают ни переменные окружения машины, ни ваш `.env`: каждый идёт в пустом временном каталоге с явными настройками (`tests/conftest.py`).

Уровни описаны в [стратегии](docs/testing/strategy.md). Сценарии с брокером и кешем запускаются отдельно в задании Async delivery and fault recovery. Интеграционные тесты (`tests/integration/test_postgres_*.py`, `tests/integration/test_migrations.py`) поднимают PostgreSQL 17 в контейнере через Testcontainers — нужен работающий Docker. Контейнер один на весь прогон, миграции применяются один раз, изоляция между тестами хранилища — откатом транзакции.

### Проверки качества

```bash
uv run ruff format --check .     # формат
uv run ruff check .              # линтер
uv run mypy src/ tests/          # типы
```

Конвейер дополнительно проверяет границы слоёв по `ADR-0003` (задание `boundaries`: в `domain/`, `services/`, `ports/` нет каркаса, драйверов и адаптеров) и совпадение глоссария с кодом (задание `language`: каждое имя из [единого языка](docs/domain/ubiquitous-language.md) есть в `src/`, запрещённых слов в именах классов нет).

Формат и линтер — ещё и при каждом коммите, хуками `pre-commit`: `uvx pre-commit install` (один раз после клонирования). Типы проверяет конвейер.

## Конфигурация

Все настройки — переменные окружения; локально их удобно держать в `.env` (образец — `.env.example`). Проверяются один раз при старте: при ошибке сервис не запускается и называет поле.

| Переменная | Обязательна | По умолчанию | Назначение |
| --- | --- | --- | --- |
| `DATABASE_URL` | да | — | Адрес PostgreSQL, `postgresql://пользователь:пароль@хост:порт/база` |
| `BROKER_URL` | да | — | AMQP-адрес RabbitMQ |
| `CACHE_URL` | да | — | Адрес Valkey, схема redis:// |
| `JWT_SECRET` | да | — | Секрет подписи длиной от 32 символов |
| `SMTP_HOST`, `SMTP_PORT` | нет | mailpit, 1025 | Отправка на учебный SMTP |
| `CACHE_TTL_SECONDS` | нет | 5 | Срок жизни списка рядом, 1–60 с |
| `PREFETCH`, `MAX_ATTEMPTS` | нет | 8, 3 | Лимит выдачи сообщений и число попыток |
| `PORT` | нет | `8080` | Порт сервиса, 1–65535 |
| `LOG_LEVEL` | нет | `info` | `debug` / `info` / `warning` / `error` |
| `ENVIRONMENT` | нет | `development` | `development` / `test` / `production`. В `development` журнал читается глазами, если вывод идёт в терминал; в остальных случаях — одна строка JSON на запись |
| `APP_VERSION` | нет | `0.0.0-dev` | Версия для `/version`; в образ подставляется при сборке |

Сервис **не стартует**, если `DATABASE_URL` не задана или имеет не тот вид, если значение не того типа (`PORT=abc`, `PORT=70000`, `LOG_LEVEL=verbose`) или если в `.env` встретилось неизвестное имя (`LOG_LEVL=info`). Опечатка в имени **переменной окружения** — в оболочке, в `compose.yaml`, в конвейере — **не** обнаруживается: из окружения читаются только объявленные имена, остальные молча игнорируются. Сверяйте имена с этой таблицей.

## Журнал

Журнал идёт в стандартный вывод: одна запись — один объект JSON с полями `timestamp` (UTC), `level`, `event`. Записи обращения дополнительно несут `request_id`, `method`, `path`, `status_code`, `duration_ms`. Идентификатор запроса возвращается в заголовке ответа `X-Request-Id`; если клиент прислал свой — используется он. Найти все записи одного обращения:

```bash
docker compose logs --no-log-prefix api | grep '"request_id": "<id из заголовка>"'
```

Почта, пароли, маркеры доступа, адреса покупателей и коды выдачи в журнал не пишутся — только идентификаторы (`NFR-05`).

## Как устроен репозиторий

```text
.
├── README.md
├── pyproject.toml           # зависимости и настройки ruff, mypy, pytest
├── uv.lock                  # зафиксированные версии всех зависимостей — коммитится
├── .python-version          # версия Python проекта
├── .env.example             # перечень переменных окружения с пояснениями
├── Dockerfile               # образ сервиса
├── compose.yaml             # сервис, миграции и PostgreSQL одной командой
├── compose.local.yaml       # открыть базу этой машине для запуска сервиса на хосте
├── alembic.ini              # настройка Alembic; адрес базы — из DATABASE_URL
├── migrations/              # миграции схемы, SQL руками
├── seeds/                   # данные для разработки, загружаются повторно без ошибок
├── src/ostatki/             # код сервиса API
│   ├── __main__.py          # точка входа: python -m ostatki
│   ├── app.py               # сборка приложения FastAPI
│   ├── config.py            # настройки из окружения и их проверка
│   ├── logging.py           # структурный журнал
│   ├── domain/booking/      # предметная область: значения, агрегаты, правила, ошибки — без каркаса
│   ├── ports/               # интерфейсы, нужные сценариям: хранилища, часы, коды, события
│   ├── services/            # сценарии публикации и брони, правила допуска брони
│   └── adapters/            # реализации портов; http/ — обработчики и корень композиции
├── tests/                   # тесты: pytest, без базы и сети
├── docs/
│   ├── requirements.md      # что строим и для кого: требования с идентификаторами
│   ├── traceability.md      # требование → решение → код → проверка
│   ├── process.md           # как работает команда
│   ├── CHANGELOG.md         # что менялось по версиям
│   ├── tech-debt.md         # записанный технический долг
│   ├── refactoring-notes.md # рефакторинг модуля 08: аудит, швы, паттерны, было и стало
│   ├── domain/              # модель предметной области: события, контексты, агрегаты, единый язык
│   ├── adr/                 # записи об архитектурных решениях
│   ├── architecture/        # обзор архитектуры и диаграммы
│   ├── api/                 # перечень ресурсов и операций REST
│   └── templates/           # формы документов
└── .github/
    ├── pull_request_template.md
    └── workflows/ci.yml     # проверки документов и кода в конвейере
```

Каталоги кода — по записи о стиле [`ADR-0003`](docs/adr/0003-architecture-style.md): предметная область — `domain/`, интерфейсы для сценариев — `ports/`, сценарии — `services/`, реализации портов — `adapters/`, входной адаптер HTTP и корень композиции — `adapters/http/`. Что куда может зависеть, проверяет задание конвейера `boundaries`.

## Как вносить изменения

1. Возьми карточку в Jira из колонки «Готово к работе» и переведи её в «В работе».
2. Создай ветку от `develop`: `feature/SCRUM-<номер>-<кратко>`.
3. Коммиты и название запроса на слияние начинай с ключа карточки: `SCRUM-12: выдача кода брони`.
4. Открой запрос на слияние в `develop`, заполни чек-лист из шаблона и попроси ревью у второго участника.

Подробности — в [docs/process.md](docs/process.md).
