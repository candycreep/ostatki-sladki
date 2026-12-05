# Данные для разработки

Загружаются после миграций и повторно без ошибок:

```bash
docker compose exec -T db psql -U ostatki -d ostatki < seeds/01_bakeries.sql
docker compose exec -T db psql -U ostatki -d ostatki < seeds/02_accounts.sql
```

Идентификаторы постоянные: на них ссылаются примеры в документации и в описании API.

## Учебные пароли — только для локальной среды

В базе — только хеши Argon2id (`seeds/02_accounts.sql`); ограничение `accounts_password_is_argon2id` не даст положить туда что-то другое. Открытые пароли записаны здесь, чтобы войти в локальном окружении. Они опубликованы в истории Git, поэтому считаются скомпрометированными и **нигде, кроме локальной машины разработчика, не применяются**: на стенде учётные записи заводит оператор со своими паролями (`FR-31`).

| Почта | Роль | Пекарня | Пароль |
| --- | --- | --- | --- |
| `buyer1@example.com` | покупатель | — | `buyer1-dev-password` |
| `buyer2@example.com` | покупатель | — | `buyer2-dev-password` |
| `admin@kolosok.example.com` | администратор | Колосок | `kolosok-admin-dev-password` |
| `seller@kolosok.example.com` | продавец | Колосок | `kolosok-seller-dev-password` |
| `admin@hlebnitsa.example.com` | администратор | Хлебница | `hlebnitsa-admin-dev-password` |

Хеш для нового пароля:

```bash
uv run python -c "from argon2 import PasswordHasher; print(PasswordHasher().hash(input()))"
```
