# Data Management Step 2: Connections

Spec: `docs/data_management/design.md` sections 7.2 to 7.4 and 7.13. Built 2026-11-30, test first.

## Built
- AES-256-GCM encryption bound to each connection ID.
- PostgreSQL adapter: unpooled, read-only session, verified TLS by default.
- Add, edit, test, enable, disable, delete; every change and test audited.
- Own database refused; optional `ALLOWED_DB_HOSTS`; the checked IP address is the one dialled.
- Overview, Connections and Audit log screens.

## Decisions
- A saved password must be entered again when host, port, username, engine or TLS settings change.
- The service refuses connections only to its own database address and port.
- A test of unsaved settings is audited as `connection.test_unsaved`.

## Open items
- No command to re-encrypt stored passwords after a key change; only the current key is configured.
- Only the first address a host name resolves to is tried.
- Tests of connections are not rate limited.
- Litestar reports deprecation warnings for path and query parameter style.
