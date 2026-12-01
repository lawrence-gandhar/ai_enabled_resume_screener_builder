# ai_enabled_resume_screener_builder

One web application, running in Docker, made of modules:

| Module | What it does |
|---|---|
| Data Management | PostgreSQL connections with encrypted passwords |
| Resume Builder | Upload PDF resumes, match them to requirements, generate CVs |

One sign-in, menu, dashboard and audit log cover both. Choosing tables, building queries and pipelines are not built yet.

## Run

```bash
python3 scripts/init_env.py      # once: creates .env (random secrets; PostgreSQL is postgres / 1234)
docker compose up -d --build
```

Open http://localhost:8000 (or your `WEB_PORT`) and log in with `ADMIN_USERNAME` and `ADMIN_PASSWORD` from `.env`.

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

## Resume Builder

1. Set `OLLAMA_URL` in `.env`, for example `http://192.168.1.20:11434`, then run `docker compose up -d`.
   The server needs the chat model (`OLLAMA_CHAT_MODEL`) and `nomic-embed-text`.
2. Upload CVs on **People** and wait until each is read. A CV is read once; CVs with the same
   email belong to one person.
3. Add a role on **Requirements**. Every CV is rated in the background, and each person gets a score
   per CV and a combined score. Criteria asked before are not asked again.
4. Open **Find matches**, expand a person, pick a CV (the best is marked **Recommended**), then
   **Download** it or **Create CV**.

**Rate now** appears if ratings are incomplete, for example after Ollama was unreachable or after
upgrading an existing installation.

Only text PDFs work; scanned pages do not. Scores support a person's decision, they do not make it.
Uploaded files and vectors stay in Docker volumes; resume text is sent to your Ollama address.

## Test

Requires Python 3.12.

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e shared/ui_kit -e shared/service_kit -e "application[test]"
(cd shared/ui_kit && pytest) && (cd application && pytest)
```

## Layout

| Path | Contents |
|---|---|
| `application/app/` | Sign-in wiring, menu, dashboard and worker |
| `application/app/modules/<module>/` | One module each; modules never import each other |
| `shared/ui_kit/` | Reusable components, one folder each with template and CSS |
| `shared/service_kit/` | Settings, logging, audit, login and web setup |
| `docs/<module>/` | Module design and plans |
| `system_designs/` | System and data flow diagrams |
