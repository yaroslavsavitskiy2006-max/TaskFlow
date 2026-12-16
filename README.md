# TaskFlow

Сервер командного трекера задач. Участники создают проекты, назначают исполнителей и обсуждают работу. Данные хранятся в PostgreSQL. Для работы с API достаточно Swagger UI или HTTP-клиента.

**Стек** · Python 3.12, FastAPI, Psycopg 3, PostgreSQL 16, PyJWT, Argon2id, pytest и Ruff.

## 1. Быстрый запуск

Нужны Docker Engine с плагином Compose v2 либо Docker Desktop, свободный порт 8000 и доступ к сети при первой сборке. Распакуйте архив и откройте терминал в каталоге `taskflow` рядом с `docker-compose.yml`.

```sh
docker compose up
```

После старта откройте [Swagger UI](http://localhost:8000/docs). Страница и её ресурсы обслуживаются самим приложением. [Проверка процесса](http://localhost:8000/health) и [готовность базы](http://localhost:8000/health/ready) при штатной работе возвращают `{"status":"ok"}`. Схема доступна по [адресу /openapi.json](http://localhost:8000/openapi.json).

В другом терминале из того же каталога можно запустить демонстрацию.

```sh
docker compose exec api python -m src.demo
```

Сценарий регистрирует двух временных пользователей с уникальными email, создаёт проект и задачу, назначает исполнителя, добавляет комментарий и завершает задачу. Два ответа 409 ожидаемы. Сначала отвергается устаревшая правка, затем запись в архивный проект. Данные примера остаются в БД. Пароли и токены в консоль не выводятся.

Команда `docker compose down` останавливает сервисы, сохраняя данные. Для повторной сборки после изменения кода используйте `docker compose up --build`. Запуск в фоне возможен через `docker compose up -d --wait`.

## 2. Работа со Swagger

1. В `POST /api/v1/auth/register` укажите `email`, `password` и `full_name`. Пароль должен содержать минимум 8 символов, букву и цифру.
2. Выполните `POST /api/v1/auth/login` с теми же email и паролем. Скопируйте значение `access_token`. В **Authorize** вставьте только значение, без слова Bearer.
3. Создайте проект через `POST /api/v1/projects` с телом `{"name":"Новый релиз"}`. Скопируйте `id` в путь `POST /api/v1/projects/{id}/tasks`. Для задачи достаточно `{"title":"Проверить сборку"}`.
4. Для `PATCH /api/v1/tasks/{id}` используйте идентификатор задачи. Последовательно отправьте `{"version":1,"status":"in_progress"}` и `{"version":2,"status":"done"}`. В ответе будет `version = 3`.

Первую роль администратора назначают существующему пользователю через консоль. Подставьте адрес своего зарегистрированного аккаунта.

```sh
docker compose run --rm api python -m src.admin user@test.local
```

Права проверяются при каждом запросе. Глобальный администратор управляет учётными записями. Доступ к проекту по-прежнему определяется членством.

## 3. Пример с curl

Пример рассчитан на Bash, curl, OpenSSL и jq. Запускайте целиком в одном терминале при работающем сервере. Случайные данные позволяют повторять демонстрацию.

```bash
set -e
base=http://localhost:8000/api/v1
email="user_$(openssl rand -hex 8)@test.local"
pass="$(openssl rand -hex 16)A9"
auth=$(jq -nc --arg email "$email" --arg password "$pass" '{email:$email,password:$password}')
json='Content-Type: application/json'

curl -fsS "$base/auth/register" -H "$json" -d "$(jq '. + {full_name:"Анна"}' <<<"$auth")"
access=$(curl -fsS "$base/auth/login" -H "$json" -d "$auth" | jq -er .access_token)
bearer="Authorization: Bearer $access"
pid=$(curl -fsS "$base/projects" -H "$json" -H "$bearer" -d '{"name":"Запуск"}' | jq -er .id)
tid=$(curl -fsS "$base/projects/$pid/tasks" -H "$json" -H "$bearer" \
  -d '{"title":"Собрать отчёт","priority":"high"}' | jq -er .id)
curl -fsS -X PATCH "$base/tasks/$tid" -H "$json" -H "$bearer" \
  -d '{"version":1,"status":"in_progress"}' | jq .
curl -fsS "$base/tasks/$tid/comments" -H "$json" -H "$bearer" -d '{"body":"Беру в работу"}' | jq .
curl -fsS "$base/projects/$pid/tasks?status=todo,in_progress&sort=-priority,created_at" -H "$bearer" | jq .
unset auth pass bearer access
```

## 4. Конфигурация

Все настройки приложения передаются в окружении. Для стандартного запуска файл `.env` необязателен. Для изменения параметров скопируйте `.env.example` в `.env` рядом с Compose и пересоздайте контейнеры. Реальные значения остаются за пределами Git.

| Переменная | Значение и назначение |
|---|---|
| `APP_PORT` | Порт на 127.0.0.1. По умолчанию 8000 |
| `JWT_SECRET` | Случайный ключ от 32 байт. При пустом значении в Compose создаётся автоматически |
| `CORS_ORIGINS` | Разрешённые источники через запятую. По умолчанию список пуст |
| `MAX_BODY_BYTES` | Лимит тела запроса. По умолчанию 1 048 576 байт |
| `POOL_SIZE` | Максимальное число соединений с БД. По умолчанию 12 |
| `DATABASE_URL` | Строка подключения при запуске Python без Docker |
| `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` | Compose передаёт параметры PostgreSQL через окружение libpq. База и роль приложения называются `taskflow` |
| `BASE_URL` | Адрес внешних HTTP-тестов и демонстрации. По умолчанию `http://localhost:8000/api/v1` для тестов |
| `TASKFLOW_TEST_LOCAL` | При значении 1 pytest запускает сервер на свободном порту. Устанавливается командой `make test` |

Том `pgdata` хранит базу, `credentials` хранит сгенерированные пароль прикладной роли и ключ JWT. Оба тома сохраняйте вместе. Порт БД наружу не публикуется. При запуске за прокси потребуется отдельно настроить доверенные адреса прокси. По умолчанию лимит входов опирается на IP соединения.

## 5. Проверки

В терминале с GNU Make выполняйте команды из корня проекта.

| Команда | Результат |
|---|---|
| `make run` | Сборка и запуск Compose |
| `make migrate` | Применение новых SQL-миграций |
| `make lint` | Проверка правил Ruff и форматирования |
| `make test` | Модульные, HTTP- и интеграционные тесты, замер p95, порог покрытия 80% |
| `make acceptance` | Только HTTP-проверки уже запущенного сервера по `BASE_URL`. Нужны зависимости для разработки |

Без Make полный набор запускается через `docker compose run --rm --build checks`. Он использует отдельную случайно названную схему PostgreSQL, которая удаляется после прогона. Для внешних проверок поднимите отдельную учебную базу, поскольку HTTP-тесты оставляют созданные данные. Не направляйте их на рабочий сервер.

### Прямой запуск без Docker

Нужны Python 3.12, PostgreSQL 14+ в UTF-8 и пользователь с правами создания схемы и таблиц. Пример для локального PostgreSQL с доступом текущего пользователя. Если база уже создана, пропустите `createdb`.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
createdb taskflow
export DATABASE_URL=postgresql:///taskflow
export JWT_SECRET="$(python -c 'import secrets; print(secrets.token_hex(40))')"
make migrate
make lint
make test
python -m uvicorn src.main:create_app --factory --no-access-log --no-proxy-headers --log-level error
```

Если `DATABASE_URL` задана, цели `test`, `lint` и `migrate` выполняются локально. В ином случае они используют Compose. Зафиксируйте ключ в собственном окружении, чтобы токены оставались действительны после перезапуска.

## 6. Устройство проекта

- `src/main.py` собирает маршруты, обработчики ошибок и жизненный цикл соединений. Бизнес-правила для каждого ресурса находятся в отдельном модуле.
- `src/access.py` проверяет членство и права. SQL-запросы используют параметры. Атомарный `UPDATE` с проверкой версии предотвращает потерю одновременных правок.
- `src/security.py` отвечает за Argon2id, JWT и ротацию refresh-токенов. Отдельная цепочка на каждый вход позволяет изолировать сессии.
- `migrations/` содержит пронумерованные SQL-файлы. `src/migrate.py` сверяет контрольные суммы и запускает миграции в транзакции до приёма подключений.
- `tests/unit`, `tests/acceptance` и `tests/integration` разделяют правила, HTTP-контракт и проверки PostgreSQL. Конфигурация CI находится в `.github/workflows/ci.yml`.

[Архитектурные решения](docs/architecture.md) · [ER-диаграмма](docs/er.svg) · [Отчёт pytest](docs/pytest.txt) · [Проверки и ограничения](docs/verification.md) · [Материалы для защиты](docs/TaskFlow.pdf)
