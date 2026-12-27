from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Category, MonthlyBudget, Transaction, User


def test_factory_uses_test_database_and_enables_csrf(app):
    assert app.config["TESTING"] is True
    assert app.config["WTF_CSRF_ENABLED"] is True
    assert app.config["SQLALCHEMY_DATABASE_URI"].endswith("test.sqlite3")


def test_user_password_is_hashed_and_verifiable(app):
    user = User(username="riya", email="riya@example.test", password_hash="")
    user.set_password("a-long-test-password")

    assert user.password_hash != "a-long-test-password"
    assert user.check_password("a-long-test-password") is True
    assert user.check_password("wrong-password") is False


def test_transaction_stores_paise_and_relationships(app):
    with app.app_context():
        user = User(username="riya", email="riya@example.test", password_hash="hash")
        category = Category(user=user, name="Food", type="expense")
        transaction = Transaction(
            user=user,
            category=category,
            type="expense",
            amount_minor=1250,
            currency_code="INR",
            transaction_date=date(2026, 12, 26),
            payment_method="upi",
            notes="Lunch",
        )
        db.session.add(transaction)
        db.session.commit()

        saved = db.session.get(Transaction, transaction.id)
        assert saved.amount_minor == 1250
        assert saved.category.name == "Food"
        assert saved.user.currency_code == "INR"
        assert saved.user.timezone_name == "Asia/Kolkata"


def test_database_rejects_invalid_payment_method(app):
    with app.app_context():
        user = User(username="riya", email="riya@example.test", password_hash="hash")
        category = Category(user=user, name="Food", type="expense")
        db.session.add(user)
        db.session.flush()
        transaction = Transaction(
            user=user,
            category=category,
            type="expense",
            amount_minor=1250,
            currency_code="INR",
            transaction_date=date(2026, 12, 26),
            payment_method="cash_app",
        )
        db.session.add(transaction)

        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_database_rejects_duplicate_monthly_budget(app):
    with app.app_context():
        user = User(username="riya", email="riya@example.test", password_hash="hash")
        db.session.add(user)
        db.session.flush()
        db.session.add_all(
            [
                MonthlyBudget(user=user, month=date(2026, 12, 1), amount_minor=100000),
                MonthlyBudget(user=user, month=date(2026, 12, 1), amount_minor=120000),
            ]
        )

        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


## README