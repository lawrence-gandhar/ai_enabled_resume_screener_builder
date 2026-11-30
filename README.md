# ai_enabled_resume_screener_builder

Services run in Docker. So far there is one: **Data Management**: admin login, dashboard,
PostgreSQL connections with encrypted passwords and testing, and an audit log. Choosing
tables, building queries and pipelines are not built yet.

## Run

```bash
python3 scripts/init_env.py      # once: creates .env (random secrets; PostgreSQL is postgres / 1234)
docker compose up -d --build
```

Open http://localhost:8000 and log in with `ADMIN_USERNAME` and `ADMIN_PASSWORD` from `.env`.

- Stop: `docker compose down`. Data stays in the volumes.
- `docker compose down -v` also deletes the data.
- Changing `POSTGRES_PASSWORD` after the first start does not change the stored database password.
- Back up `ENCRYPTION_KEY` separately from the database.

## Add a database connection

Open **Connections**, choose **Add connection**, fill in the form, **Test connection**, then save.

- For a database on this computer use the host `host.docker.internal`. It must accept
  connections from Docker, not only from `127.0.0.1`.
- Encryption is verified by default. Choose another setting for a server without TLS.
- Use a database account that can only read.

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
