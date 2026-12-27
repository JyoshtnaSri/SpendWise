import json
import re
from datetime import date
from html import unescape

import pytest

from app.finance.analytics import budget_warning
from app.extensions import db
from app.models import Category, CategoryBudget, MonthlyBudget, Transaction, User
from tests.helpers import csrf_token, register_user


@pytest.mark.parametrize(
    ("spent", "limit", "warning"),
    [
        (7499, 10000, None),
        (7500, 10000, "75% used"),
        (9000, 10000, "90% used"),
        (10000, 10000, "Over budget"),
        (12500, 10000, "Over budget"),
        (100, 0, None),
    ],
)
def test_budget_warning_thresholds(spent, limit, warning):
    assert budget_warning(spent, limit) == warning


def _add_financial_data(app, username="riya"):
    with app.app_context():
        user = User.query.filter_by(username=username).one()
        food = Category.query.filter_by(user_id=user.id, name="Food").one()
        salary = Category.query.filter_by(user_id=user.id, name="Salary").one()
        db.session.add_all(
            [
                Transaction(
                    user_id=user.id,
                    category_id=food.id,
                    type="expense",
                    amount_minor=123456,
                    currency_code="INR",
                    transaction_date=date(2026, 12, 12),
                    payment_method="upi",
                    notes="Groceries",
                ),
                Transaction(
                    user_id=user.id,
                    category_id=salary.id,
                    type="income",
                    amount_minor=2500000,
                    currency_code="INR",
                    transaction_date=date(2026, 12, 10),
                    payment_method="bank_transfer",
                ),
                MonthlyBudget(
                    user_id=user.id, month=date(2026, 12, 1), amount_minor=500000, currency_code="INR"
                ),
                CategoryBudget(
                    user_id=user.id,
                    category_id=food.id,
                    month=date(2026, 12, 1),
                    amount_minor=250000,
                    currency_code="INR",
                ),
            ]
        )
        db.session.commit()


def test_dashboard_uses_actual_data_and_local_chart_script(client, app):
    register_user(client)
    _add_financial_data(app)

    response = client.get("/dashboard?period=month")
    assert response.status_code == 200
    assert "₹25,000.00".encode() in response.data
    assert "₹1,234.56".encode() in response.data
    assert b"data-chart-empty=\"category\"" in response.data
    assert b"/static/js/chart.umd.js" in response.data
    assert b"cdn.jsdelivr.net" not in response.data

    match = re.search(
        rb'<script id="dashboard-chart-data" type="application/json">(.*?)</script>',
        response.data,
    )
    assert match is not None
    chart_data = json.loads(unescape(match.group(1).decode()))
    assert chart_data["categoryValues"] == [123456]
    assert chart_data["cashflowValues"] == [2500000, 123456]
    assert len(chart_data["monthlyLabels"]) == 6
    assert chart_data["monthlyLabels"][-1] == "Dec 2026"


def test_dashboard_is_user_scoped(client, app):
    register_user(client, username="first")
    _add_financial_data(app, "first")
    other_client = app.test_client()
    register_user(other_client, username="second")

    response = other_client.get("/dashboard")
    assert response.status_code == 200
    assert "₹25,000.00".encode() not in response.data
    assert "₹1,234.56".encode() not in response.data


def test_tour_completion_and_restart_persist_per_user(client, app):
    register_user(client)
    first = client.get("/dashboard")
    assert b"Welcome to SpendWise" in first.data
    assert b"data-tour-next" in first.data
    assert b"data-tour-back" in first.data
    assert b"data-tour-skip" in first.data
    assert b"data-tour-done" in first.data
    assert b"SpendWise Companion" in first.data
    token = csrf_token(client, "/dashboard")
    assert client.post("/onboarding/complete", data={"csrf_token": token}).status_code == 200

    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        assert user.tour_completed is True
    assert b"Welcome to SpendWise" not in client.get("/dashboard").data

    restart_token = csrf_token(client, "/settings")
    restart = client.post(
        "/settings/tour/restart", data={"csrf_token": restart_token}
    )
    assert restart.status_code == 302
    assert b"Welcome to SpendWise" in client.get("/dashboard").data
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        assert user.tour_completed is False


def test_budget_forms_save_actual_user_budgets(client, app):
    register_user(client)
    budget_token = csrf_token(client, "/budgets")
    overall = client.post(
        "/budgets/overall",
        data={"csrf_token": budget_token, "month": "2026-12", "amount": "9000.00"},
    )
    assert overall.status_code == 302

    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        food = Category.query.filter_by(user_id=user.id, name="Food").one()
        food_id = food.id

    category_token = csrf_token(client, "/budgets")
    category_budget = client.post(
        "/budgets/category",
        data={
            "csrf_token": category_token,
            "month": "2026-12",
            "amount": "2500.00",
            "category_id": str(food_id),
        },
    )
    assert category_budget.status_code == 302
    response = client.get("/budgets?month=2026-12")
    assert "₹9,000.00".encode() in response.data
    assert b"Food" in response.data
    assert "₹2,500.00".encode() in response.data


def test_dashboard_budget_warning_uses_actual_transaction_totals(client, app):
    register_user(client)
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        food = Category.query.filter_by(user_id=user.id, name="Food").one()
        db.session.add(
            CategoryBudget(
                user_id=user.id,
                category_id=food.id,
                month=date(2026, 12, 1),
                amount_minor=10000,
                currency_code="INR",
            )
        )
        db.session.add(
            Transaction(
                user_id=user.id,
                category_id=food.id,
                type="expense",
                amount_minor=9000,
                currency_code="INR",
                transaction_date=date(2026, 12, 26),
                payment_method="upi",
            )
        )
        db.session.commit()

    response = client.get("/dashboard?period=month")
    assert response.status_code == 200
    assert b"90% used" in response.data


def test_regional_preferences_leave_existing_transaction_and_budget_values_unchanged(
    client, app
):
    register_user(client)
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        food = Category.query.filter_by(user_id=user.id, name="Food").one()
        db.session.add_all(
            [
                Transaction(
                    user_id=user.id,
                    category_id=food.id,
                    type="expense",
                    amount_minor=123456,
                    currency_code="INR",
                    transaction_date=date(2026, 12, 20),
                    payment_method="cash",
                ),
                MonthlyBudget(
                    user_id=user.id,
                    month=date(2026, 12, 1),
                    amount_minor=500000,
                    currency_code="INR",
                ),
            ]
        )
        db.session.commit()
        category_id = food.id

    saved = client.post(
        "/settings/regional",
        data={
            "csrf_token": csrf_token(client, "/settings"),
            "country_code": "US",
            "currency_code": "USD",
            "date_format": "MM-DD-YYYY",
            "timezone_name": "America/New_York",
        },
    )
    assert saved.status_code == 302
    settings_page = client.get("/settings")
    assert b'lang="en-US"' in settings_page.data
    currency_data = re.search(
        rb'data-country-currency="([^"]+)"', settings_page.data
    )
    assert currency_data is not None
    assert json.loads(unescape(currency_data.group(1).decode()))["US"] == "USD"

    new_transaction_page = client.get("/transactions/new")
    assert re.search(
        rb'<option[^>]*(?:value="USD"[^>]*selected|selected[^>]*value="USD")',
        new_transaction_page.data,
    )
    new_transaction = client.post(
        "/transactions/new",
        data={
            "csrf_token": csrf_token(client, "/transactions/new"),
            "type": "expense",
            "amount": "12.34",
            "currency_code": "USD",
            "transaction_date": "2026-12-21",
            "category_id": str(category_id),
            "payment_method": "cash",
            "notes": "New-currency purchase",
        },
    )
    assert new_transaction.status_code == 302

    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        historical = Transaction.query.filter_by(currency_code="INR").one()
        new_record = Transaction.query.filter_by(currency_code="USD").one()
        original_budget = MonthlyBudget.query.filter_by(currency_code="INR").one()
        assert (user.country_code, user.currency_code) == ("US", "USD")
        assert user.date_format == "MM-DD-YYYY"
        assert user.timezone_name == "America/New_York"
        assert (historical.amount_minor, historical.currency_code) == (123456, "INR")
        assert (new_record.amount_minor, new_record.currency_code) == (1234, "USD")
        assert original_budget.amount_minor == 500000

    usd_dashboard = client.get("/dashboard?period=month")
    assert b"$12.34" in usd_dashboard.data
    assert b"1,234.56" not in usd_dashboard.data
    historical_page = client.get("/transactions?period=all&currency=ALL")
    assert b"$12.34" in historical_page.data
    assert b"12-20-2026" in historical_page.data
    inr_budgets = client.get("/budgets?month=2026-12&currency=INR")
    assert b'value="5000.00"' in inr_budgets.data
    assert b"3,765.44" in inr_budgets.data


def test_dashboard_custom_and_last_month_filters(client):
    register_user(client)
    assert client.get("/dashboard?period=last_month").status_code == 200
    custom = client.get("/dashboard?period=custom&from=2026-12-01&to=2026-12-20")
    assert custom.status_code == 200
    assert b"01-12-2026" in custom.data
    invalid = client.get("/dashboard?period=custom&from=2026-12-25&to=2026-01-01")
    assert invalid.status_code == 200
    assert b"Choose a valid range" in invalid.data