from datetime import date, datetime, timedelta
from html import unescape
import re
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.extensions import db
from app.models import Category, CategoryBudget, Transaction, User
from tests.helpers import csrf_token, register_user


def _category_id(app, username="riya", name="Food"):
    with app.app_context():
        user = User.query.filter_by(username=username).one()
        return Category.query.filter_by(user_id=user.id, name=name).one().id


def _post_transaction(client, category_id, **overrides):
    values = {
        "csrf_token": csrf_token(client, "/transactions/new"),
        "type": "expense",
        "amount": "12.34",
        "currency_code": "INR",
        "transaction_date": "2026-12-20",
        "category_id": str(category_id),
        "payment_method": "upi",
        "notes": "Lunch",
    }
    values.update(overrides)
    return client.post("/transactions/new", data=values)


def test_transaction_create_edit_delete_and_paise_conversion(client, app):
    register_user(client)
    category_id = _category_id(app)
    created = _post_transaction(client, category_id, amount="1,234.56")
    assert created.status_code == 200
    assert b"Enter a positive amount" in created.data

    created = _post_transaction(client, category_id, amount="1234.56")
    assert created.status_code == 302
    with app.app_context():
        transaction = Transaction.query.one()
        transaction_id = transaction.id
        assert transaction.amount_minor == 123456

    token = csrf_token(client, f"/transactions/{transaction_id}/edit")
    edited = client.post(
        f"/transactions/{transaction_id}/edit",
        data={
            "csrf_token": token,
            "type": "expense",
            "amount": "19.05",
            "currency_code": "INR",
            "transaction_date": "2026-12-21",
            "category_id": str(category_id),
            "payment_method": "cash",
            "notes": "Updated item",
        },
    )
    assert edited.status_code == 302
    with app.app_context():
        transaction = db.session.get(Transaction, transaction_id)
        assert transaction.amount_minor == 1905
        assert transaction.notes == "Updated item"

    removed = client.post(
        f"/transactions/{transaction_id}/delete",
        data={"csrf_token": csrf_token(client, "/transactions")},
    )
    assert removed.status_code == 302
    with app.app_context():
        assert db.session.get(Transaction, transaction_id) is None


def test_quick_add_creates_expense_with_default_date(client, app):
    register_user(client)
    category_id = _category_id(app)
    response = client.post(
        "/transactions/quick-add",
        data={
            "csrf_token": csrf_token(client, "/transactions/quick-add"),
            "type": "expense",
            "amount": "8.50",
            "currency_code": "INR",
            "transaction_date": datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat(),
            "category_id": str(category_id),
            "payment_method": "upi",
            "notes": "Tea",
        },
    )

    assert response.status_code == 302
    with app.app_context():
        transaction = Transaction.query.one()
        assert transaction.type == "expense"
        assert transaction.amount_minor == 850
        assert transaction.notes == "Tea"


def test_duplicate_warning_requires_explicit_confirmation(client, app):
    register_user(client)
    category_id = _category_id(app)
    assert _post_transaction(client, category_id).status_code == 302

    warning = _post_transaction(client, category_id)
    assert warning.status_code == 200
    assert b"Possible duplicate" in warning.data
    with app.app_context():
        assert Transaction.query.count() == 1

    confirmed = _post_transaction(client, category_id, confirm_duplicate="yes")
    assert confirmed.status_code == 302
    with app.app_context():
        assert Transaction.query.count() == 2


def test_invalid_amount_and_date_are_rejected(client, app):
    register_user(client)
    category_id = _category_id(app)

    invalid_amount = _post_transaction(client, category_id, amount="0")
    assert invalid_amount.status_code == 200
    assert b"Amount must be greater than zero" in invalid_amount.data

    invalid_date = _post_transaction(client, category_id, transaction_date="not-a-date")
    assert invalid_date.status_code == 200
    assert b"Not a valid date value" in invalid_date.data
    with app.app_context():
        assert Transaction.query.count() == 0


def test_income_transactions_require_income_categories(client, app):
    register_user(client)
    salary_id = _category_id(app, name="Salary")
    response = client.post(
        "/transactions/new",
        data={
            "csrf_token": csrf_token(client, "/transactions/new"),
            "type": "income",
            "amount": "25000.00",
            "currency_code": "INR",
            "transaction_date": "2026-12-01",
            "category_id": str(salary_id),
            "payment_method": "bank_transfer",
            "notes": "Salary",
        },
    )
    assert response.status_code == 302
    with app.app_context():
        transaction = Transaction.query.one()
        assert transaction.type == "income"
        assert transaction.amount_minor == 2_500_000


def test_search_filters_custom_dates_and_pagination(client, app):
    register_user(client)
    category_id = _category_id(app)
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        for index in range(23):
            db.session.add(
                Transaction(
                    user_id=user.id,
                    category_id=category_id,
                    type="expense",
                    amount_minor=100 + index,
                    currency_code="INR",
                    transaction_date=date(2026, 12, 20),
                    payment_method="upi",
                    notes=f"needle {index}",
                )
            )
        db.session.add(
            Transaction(
                user_id=user.id,
                category_id=category_id,
                type="expense",
                amount_minor=999,
                currency_code="INR",
                transaction_date=date(2026, 12, 19),
                payment_method="upi",
                notes="needle outside",
            )
        )
        db.session.commit()

    page = client.get(
        f"/transactions?period=all&type=expense&payment_method=upi&category={category_id}&q=needle&page=2"
    )
    assert page.status_code == 200
    assert b"Page 2 of 2" in page.data
    assert b"needle" in page.data

    custom = client.get(
        "/transactions?period=custom&from=2026-12-20&to=2026-12-20&q=needle"
    )
    assert custom.status_code == 200
    assert b"needle 22" in custom.data
    assert b"needle outside" not in custom.data
    clear_link = re.search(rb'class="clear-filters" href="([^"]+)"', custom.data)
    assert clear_link is not None
    clear_response = client.get(unescape(clear_link.group(1).decode()))
    assert clear_response.status_code == 200
    assert b'name="q" value=""' in clear_response.data
    assert b"Page 1 of 2" in clear_response.data
    assert b"2026-12-20" in clear_response.data


def test_today_week_and_month_shortcuts_use_local_dates(client, app):
    register_user(client)
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        category_id = Category.query.filter_by(user_id=user.id, name="Food").one().id
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        records = [
            (today, "today item"),
            (today - timedelta(days=today.weekday() + 1), "last week item"),
            (today.replace(day=1) - timedelta(days=1), "last month item"),
        ]
        for transaction_date, note in records:
            db.session.add(
                Transaction(
                    user_id=user.id,
                    category_id=category_id,
                    type="expense",
                    amount_minor=100,
                    currency_code="INR",
                    transaction_date=transaction_date,
                    payment_method="cash",
                    notes=note,
                )
            )
        db.session.commit()

    today_page = client.get("/transactions?period=today")
    assert b"today item" in today_page.data
    assert b"last week item" not in today_page.data
    week_page = client.get("/transactions?period=week")
    assert b"today item" in week_page.data
    assert b"last week item" not in week_page.data
    month_page = client.get("/transactions?period=month")
    assert b"today item" in month_page.data
    assert b"last month item" not in month_page.data


def test_user_cannot_read_or_delete_another_users_transaction(client, app):
    register_user(client, username="first")
    with app.app_context():
        owner = User.query.filter_by(username="first").one()
        category = Category.query.filter_by(user_id=owner.id, name="Food").one()
        transaction = Transaction(
            user_id=owner.id,
            category_id=category.id,
            type="expense",
            amount_minor=500,
            currency_code="INR",
            transaction_date=date(2026, 12, 20),
            payment_method="cash",
        )
        db.session.add(transaction)
        db.session.commit()
        transaction_id = transaction.id

    other_client = app.test_client()
    register_user(other_client, username="second")
    assert other_client.get(f"/transactions/{transaction_id}/edit").status_code == 404
    deleted = other_client.post(
        f"/transactions/{transaction_id}/delete",
        data={"csrf_token": csrf_token(other_client, "/transactions")},
    )
    assert deleted.status_code == 404
    with app.app_context():
        assert db.session.get(Transaction, transaction_id) is not None


def test_database_blocks_cross_owner_and_type_mismatches(app):
    with app.app_context():
        first = User(username="first", email="first@example.test", password_hash="hash")
        second = User(username="second", email="second@example.test", password_hash="hash")
        db.session.add_all([first, second])
        db.session.flush()
        first_expense = Category(user_id=first.id, name="Food", type="expense")
        second_expense = Category(user_id=second.id, name="Food", type="expense")
        first_income = Category(user_id=first.id, name="Salary", type="income")
        db.session.add_all([first_expense, second_expense, first_income])
        db.session.commit()

        invalid_records = [
            Transaction(
                user_id=first.id,
                category_id=second_expense.id,
                type="expense",
                amount_minor=100,
                currency_code="INR",
                transaction_date=date(2026, 12, 20),
                payment_method="upi",
            ),
            Transaction(
                user_id=first.id,
                category_id=first_expense.id,
                type="income",
                amount_minor=100,
                currency_code="INR",
                transaction_date=date(2026, 12, 20),
                payment_method="upi",
            ),
            CategoryBudget(
                user_id=first.id,
                category_id=second_expense.id,
                month=date(2026, 12, 1),
                amount_minor=1000,
                currency_code="INR",
            ),
            CategoryBudget(
                user_id=first.id,
                category_id=first_income.id,
                month=date(2026, 12, 1),
                amount_minor=1000,
                currency_code="INR",
            ),
        ]
        for record in invalid_records:
            db.session.add(record)
            with pytest.raises(IntegrityError):
                db.session.flush()
            db.session.rollback()


def test_financial_records_persist_when_app_restarts(client, app, tmp_path):
    register_user(client)
    category_id = _category_id(app)
    assert _post_transaction(client, category_id, amount="45.67").status_code == 302
    second_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret-key",
            "SQLALCHEMY_DATABASE_URI": app.config["SQLALCHEMY_DATABASE_URI"],
            "DATA_DIR": tmp_path,
        }
    )
    with second_app.app_context():
        transaction = Transaction.query.one()
        assert transaction.amount_minor == 4567
        assert transaction.notes == "Lunch"