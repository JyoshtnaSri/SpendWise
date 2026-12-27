import secrets
import sqlite3
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import Engine, event
from werkzeug.middleware.proxy_fix import ProxyFix

from app.extensions import csrf, db, login_manager, migrate
from app.models import User
from config import Config


@event.listens_for(Engine, "connect")
def _configure_sqlite_connection(connection, _connection_record):
    if not isinstance(connection, sqlite3.Connection):
        return

    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def _load_or_create_secret(data_dir: Path) -> str:
    secret_path = data_dir / "secret.key"
    try:
        return secret_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        secret = secrets.token_urlsafe(48)
        try:
            with secret_path.open("x", encoding="utf-8") as secret_file:
                secret_file.write(secret)
        except FileExistsError:
            return secret_path.read_text(encoding="utf-8").strip()
        return secret


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    if not app.config.get("TESTING"):
        if app.config.get("IS_PRODUCTION"):
            if not app.config.get("SECRET_KEY"):
                raise RuntimeError("SECRET_KEY must be set in production.")
            if (
                app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite")
                and not app.config.get("ALLOW_SQLITE_IN_PROD")
            ):
                raise RuntimeError(
                    "SQLite is blocked in production by default to prevent ephemeral data loss. "
                    "Set DATABASE_URL to PostgreSQL (or SPENDWISE_ALLOW_SQLITE_PROD=1 for persistent disk)."
                )
        else:
            data_dir = Path(app.config["DATA_DIR"])
            data_dir.mkdir(parents=True, exist_ok=True)
            if not app.config.get("SECRET_KEY"):
                app.config["SECRET_KEY"] = _load_or_create_secret(data_dir)

    if app.config.get("TRUST_PROXY"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    login_manager.init_app(app)
    csrf.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message_category = "warning"
    login_manager.session_protection = "strong"

    @app.context_processor
    def inject_locale():
        from app.finance.currencies import COUNTRIES, CURRENCIES, currency_meta_map

        country = COUNTRIES.get(current_user.country_code) if current_user.is_authenticated else None
        active_currency = (
            CURRENCIES.get(current_user.currency_code)
            if current_user.is_authenticated
            else CURRENCIES.get("INR")
        )
        return {
            "html_lang": country.locale.replace("_", "-") if country else "en",
            "user_country": country,
            "user_currency_info": active_currency,
            "currency_meta_map": currency_meta_map(),
        }

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    from app.auth import bp as auth_bp
    from app.finance import bp as finance_bp
    from app.finance import routes as finance_routes

    app.register_blueprint(auth_bp)
    app.register_blueprint(finance_bp)

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )
        return response

    @app.route("/healthz", methods=["GET", "OPTIONS"])
    def healthz():
        allowed_origin = app.config.get("GATEWAY_ORIGIN") or ""
        req_origin = (request.headers.get("Origin") or "").rstrip("/")
        if request.method == "OPTIONS":
            response = app.make_response(("", 204))
        else:
            response = jsonify({"status": "ok"})
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        if allowed_origin and req_origin == allowed_origin:
            response.headers["Access-Control-Allow-Origin"] = allowed_origin
            response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Accept"
            response.headers["Vary"] = "Origin"
        return response

    @app.cli.command("process-recurring")
    def process_recurring_command():
        """Idempotently generate due transactions from active recurring schedules."""
        from app.finance.recurring import process_due_schedules

        result = process_due_schedules()
        print(
            f"Created {result['created']} transaction(s), "
            f"skipped {result['skipped']}, updated {result['schedules_updated']} schedule(s)."
        )

    @app.get("/")
    def index():
        if current_user.is_authenticated:
            return redirect(url_for("finance.dashboard"))
        return redirect(url_for("auth.login"))

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/error.html", code=403, title="Access denied", message="You don't have permission to view this page."), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors/error.html", code=404, title="Page not found", message="The page you're looking for doesn't exist or may have moved."), 404

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return render_template("errors/error.html", code=500, title="Something went wrong", message="An unexpected error occurred on this device. Your saved data is safe."), 500

    return app