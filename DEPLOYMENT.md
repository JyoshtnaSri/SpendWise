# SpendWise — Production Deployment & Backup Guide

SpendWise runs as a local-first SQLite app on your computer, and also supports persistent PostgreSQL hosting behind Gunicorn and HTTPS.

> **Important:** Do **not** deploy SpendWise with SQLite on an ephemeral hosting filesystem (free web containers reset local files on restart/redeploy). `config.py` intentionally blocks SQLite when `SPENDWISE_ENV=production` unless you explicitly opt in with a mounted persistent disk (`SPENDWISE_ALLOW_SQLITE_PROD=1`).

---

## 1. Local SQLite Backup & Restore (Windows PowerShell)

Always back up your live database **before** running `flask --app run.py db upgrade`:

```powershell
$db = Join-Path $env:LOCALAPPDATA "SpendWise\spendwise.sqlite3"
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
Copy-Item $db (Join-Path $env:LOCALAPPDATA "SpendWise\backup-$stamp.sqlite3")
```

To restore a backup, stop the app and copy the chosen backup file back over `spendwise.sqlite3`.

---

## 2. Apply Migrations Safely (Local)

```powershell
& '.venv\Scripts\python.exe' -m flask --app run.py db upgrade
& '.venv\Scripts\python.exe' -m flask --app run.py db current
```

Expected head revision: `e7a2b9c4d108` (additive tables `recurring_transactions` and `recurring_occurrences` chained after `d480a1c95e31`).

---

## 3. Public Deployment Blueprint (Render + PostgreSQL)

> Note: No hosting account or CLI is connected in this workspace, so deployment has **not** been executed yet.

1. Push your code to a private or public GitHub repository (verify `.env`, `*.sqlite3`, `*.key`, and backups are ignored by `.gitignore`).
2. Sign in to [Render](https://render.com) and create a new **Blueprint** pointing to your repository (it reads `render.yaml`).
3. Confirm the free/starter plan settings before approving (be aware Render free PostgreSQL databases may expire after a trial period depending on current provider terms).
4. Render sets `DATABASE_URL`, generates a strong `SECRET_KEY`, runs `flask --app run.py db upgrade`, starts Gunicorn, and checks `/healthz`.
5. After deployment, open your `https://<your-service>.onrender.com` URL and verify:
   - `/healthz` returns `{"status": "ok"}`
   - Registration, login, and logout work over HTTPS
   - Creating a transaction persists after a service restart
   - Recurring transactions, budgets, goals, reports, CSV export, and Companion all work.

### SQLite → PostgreSQL Note
Historical SQLite migrations in `migrations/versions/` include SQLite-specific triggers (`BEGIN ... RAISE(ABORT, ...) END`). Before running `flask db upgrade` on a fresh PostgreSQL database, verify those earlier revisions handle PostgreSQL dialect checks (or guard SQLite-only trigger SQL with `op.get_bind().dialect.name == "sqlite"`). Always test migrations against a disposable PostgreSQL database before pointing real users at it.

---

## 4. Scheduled Processing of Recurring Transactions

Recurring schedules **never** run silently on page refresh. Users can click **Process due** inside `/recurring`, or in production you can run a daily cron job:

```bash
flask --app run.py process-recurring
```

The command is safe and idempotent (`UNIQUE(recurring_id, scheduled_date)` prevents duplicates).
