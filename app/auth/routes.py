from urllib.parse import urlsplit

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from app.auth import bp
from app.extensions import db
from app.finance.currencies import COUNTRIES, COUNTRY_LIST
from app.forms import LoginForm, PasswordChangeForm, RegistrationForm, country_date_format
from app.models import Category, User


DEFAULT_CATEGORIES = {
    "expense": [
        ("Food", "🍜", "#F97316"),
        ("Shopping", "🛍️", "#EC4899"),
        ("Transport", "🚗", "#3B82F6"),
        ("Education", "🎓", "#8B5CF6"),
        ("Health", "🩺", "#14B8A6"),
        ("Bills", "🧾", "#EAB308"),
        ("Other", "📦", "#64748B"),
    ],
    "income": [
        ("Salary", "💼", "#10B981"),
        ("Gift", "🎁", "#F43F5E"),
        ("Scholarship", "🏅", "#6366F1"),
        ("Other", "✨", "#0EA5E9"),
    ],
}


def _safe_next_url(candidate: str | None) -> str | None:
    if not candidate:
        return None
    parsed = urlsplit(candidate)
    if parsed.scheme or parsed.netloc or not candidate.startswith("/"):
        return None
    return candidate


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("finance.dashboard"))

    form = RegistrationForm()
    country_currencies = {
        country.code: country.default_currency for country in COUNTRY_LIST
    }
    if form.validate_on_submit():
        country = COUNTRIES[form.country_code.data]
        user = User(
            username=form.username.data.strip().lower(),
            email=form.email.data.strip().lower(),
            full_name=form.full_name.data.strip() or None,
            country_code=country.code,
            currency_code=form.currency_code.data,
            timezone_name=country.timezone,
            date_format=country_date_format(country.code),
            password_hash="",
        )
        user.set_password(form.password.data)
        db.session.add(user)
        for category_type, items in DEFAULT_CATEGORIES.items():
            for name, icon, color in items:
                db.session.add(
                    Category(
                        user=user,
                        name=name,
                        type=category_type,
                        icon=icon,
                        color=color,
                        is_default=True,
                    )
                )
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("That username or email is already registered.", "error")
            return render_template(
                "auth/register.html", form=form, country_currencies=country_currencies
            ), 409

        login_user(user)
        flash("Your SpendWise account is ready.", "success")
        return redirect(url_for("finance.dashboard"))

    return render_template(
        "auth/register.html", form=form, country_currencies=country_currencies
    )


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("finance.dashboard"))

    form = LoginForm()
    if form.validate_on_submit():
        identity = form.identity.data.strip().lower()
        user = User.query.filter(
            or_(func.lower(User.username) == identity, func.lower(User.email) == identity)
        ).first()
        if user is None or not user.check_password(form.password.data):
            flash("Username/email or password is incorrect.", "error")
        else:
            login_user(user, remember=form.remember.data, fresh=True)
            flash("Welcome back.", "success")
            return redirect(
                _safe_next_url(request.args.get("next"))
                or url_for("finance.dashboard")
            )

    return render_template("auth/login.html", form=form)


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/password", methods=["GET", "POST"])
@login_required
def change_password():
    form = PasswordChangeForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            form.current_password.errors.append("Current password is incorrect.")
        else:
            current_user.set_password(form.new_password.data)
            db.session.commit()
            logout_user()
            flash("Password changed. Sign in with your new password.", "success")
            return redirect(url_for("auth.login"))

    return render_template("auth/password.html", form=form)