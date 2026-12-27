# SpendWise

SpendWise is a local-first personal finance application for recording income and expenses, organizing transactions, reviewing actual-data dashboards and budgets, and getting deterministic rule-based guidance from a built-in offline helper. Private transaction and budget data remains in the local SQLite database.

## Technology and currency

- Python 3.12, Flask, SQLAlchemy, SQLite, Flask-Login, Flask-WTF, Werkzeug, and Flask-Migrate
- Jinja HTML templates, CSS, JavaScript, locally bundled Chart.js 4.5.1 (MIT); pytest
- New accounts default to India and INR. Currency metadata defines the supported currency's minor-unit precision, so records are stored as integer minor units and formatted in the selected locale.
- User preferences include country, preferred currency, date format, and IANA time zone. Currency, date, and time-zone changes affect future defaults and presentation only; saved transaction currencies and budget values are not converted or rewritten.
- Calendar dates and date filters use each user's selected time zone; on Windows, the `tzdata` package supplies the IANA timezone database.

## Implemented workflows

- Register, sign in using username or email, sign out, and change password.
- Registration lets users select a country and preferred currency and creates default income and expense categories. Categories can be created, edited (including icon and colour), archived, and restored; linked historical records prevent permanent deletion.
- Add, edit, and delete income and expense transactions with date, currency, category, payment method, and optional notes. Each transaction retains its recorded currency; archived categories remain available when editing their historical transactions.
- Quick Add Expense uses today's local date and a short form.
- Duplicate date/amount/category/payment-method matches show a warning and require an explicit confirmation; they are not automatically rejected.
- Search, filter, and paginate transaction history by date range, type, category, payment method, currency, and text.
- Today, This Week, This Month, All Time, and custom date-range views are available.
- A dashboard provides date filters, actual income/expense/net totals, category breakdowns, daily/monthly trends, recent activity, and overall/category budget progress.
- Monthly overall and expense-category budgets can be created and updated by currency from the Budgets page; calculations never combine unlike currencies.
- The first dashboard visit shows a per-user walkthrough. It can be skipped and restarted in Settings.
- The SpendWise Companion uses fixed keyword rules and user-scoped SQL aggregates. It supports category/month spending, budget status, month comparison, trend, savings and discretionary-limit suggestions, and budget-aware meal-price comparison. Answers state their data/rule basis; no AI model, external API, conversation-history table, or live menu lookup is used.
- Light/dark theme, collapsible desktop sidebar, responsive mobile navigation, and password visibility controls are available.

## Local data and security

On Windows, the SQLite database, generated persistent signing key, and pre-migration safety backups are stored under `%LOCALAPPDATA%\SpendWise`, outside this repository and OneDrive. The key is generated once and reused across restarts. `SPENDWISE_DATA_DIR`, `SPENDWISE_DATABASE_URL`, and `SECRET_KEY` are optional environment overrides; keep any overridden data directory and secret outside Git.

Passwords are stored only as Werkzeug password hashes. State-changing forms use CSRF protection. Routes scope private data to the authenticated owner, and SQLite triggers additionally reject transactions or category budgets that reference another user's category or the wrong category type. Do not commit `.env`, keys, database files, backups, receipt uploads, or exports. `.gitignore` excludes these private artifacts.

Dashboard figures, chart series, category analysis, and budget progress are calculated from the signed-in user's saved records in the selected currency. Companion suggestions are deterministic heuristics, not personalized financial advice. The savings suggestion uses a fixed share of recorded positive monthly net cash flow; discretionary guidance cannot account for bills or commitments not entered in SpendWise. Meal guidance never invents prices, menus, availability, nutrition, or dietary claims; provided prices are compared only with actual saved budget data in the selected currency.

The onboarding completion state is stored on the signed-in user's account. Theme and sidebar-collapse preferences use this browser's local storage. Companion prompts are sent to the local Flask route for the current request and are not persisted.

SpendWise runs locally by default and does not provide remote access or multi-device synchronization. The Flask development server is for local use, not public production hosting.

## Setup and run

Install dependencies in the existing virtual environment:

```powershell
& '.venv\Scripts\python.exe' -m pip install -r requirements.txt
```

Apply pending migrations without deleting or recreating the database:

```powershell
& '.venv\Scripts\python.exe' -m flask --app run.py db upgrade
```

Start the local development server:

```powershell
& '.venv\Scripts\python.exe' -m flask --app run.py run --host 127.0.0.1
```

Then open `http://127.0.0.1:5000`. First-time accounts receive a guided tour; budget and dashboard features are available from the sidebar. Run tests with:

```powershell
& '.venv\Scripts\python.exe' -m pytest
```

Schema changes must be new, additive migrations. Back up the database before applying migrations to personal data. Never use `db.drop_all()`, delete the SQLite database, or downgrade a migration as a routine schema update.

## Scope and AI assistance disclosure

Recurring transactions, receipt attachments, automated backup reminders, offline transaction synchronization, and remote hosting are not yet implemented. This application does not connect to banks or verify account balances.

Savings goals (with contribution tracking and currency locking), advanced reports (with monthly income vs expenses, category share, daily trend, and month-to-month comparison), CSV exports, a dedicated offline Companion page, and the redesigned brand UI with original SVG logo assets are now implemented.

GitHub Copilot and Antigravity assisted with project planning, implementation, and test generation. The Companion is not generative AI and does not call any AI or external service. The student should review and understand the implementation and test results before relying on or submitting the project.