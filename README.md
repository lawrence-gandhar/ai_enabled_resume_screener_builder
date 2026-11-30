# ai_enabled_resume_screener_builder

Services run in Docker. So far there is one: **Data Management** (foundation only: admin
login, status page, audit, shared UI components). Connecting to databases is not built yet.

## Run

```bash
python3 scripts/init_env.py      # once: creates .env with random secrets
docker compose up -d --build
```

Open http://localhost:8000 and log in with `ADMIN_USERNAME` and `ADMIN_PASSWORD` from `.env`.

- Stop: `docker compose down`. Data stays in the volumes.
- `docker compose down -v` also deletes the data.
- Changing `POSTGRES_PASSWORD` after the first start does not change the stored database password.
- Back up `ENCRYPTION_KEY` separately from the database.

## Test

Requires Python 3.12.

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e shared/ui_kit -e "services/data_management[test]"
(cd shared/ui_kit && pytest) && (cd services/data_management && pytest)
```

## Layout

| Path | Contents |
|---|---|
| `services/<service>/` | One service each |
| `shared/ui_kit/` | Reusable components, one folder each with template and CSS |
| `docs/<module>/` | Module design and plans |
| `system_designs/` | System and data flow diagrams |
