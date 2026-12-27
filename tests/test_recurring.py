from datetime import date

from app.extensions import db
from app.finance.recurring import advance_date, process_due_schedules
from app.models import Category, RecurringOccurrence, RecurringTransaction, Transaction, User
from tests.helpers import csrf_token, register_user


def test_advance_date_handles_month_end_and_leap_years():
    # Month-end clamping preserves anchor day 31
    assert advance_date(date(2026, 1, 31), "monthly", anchor_day=31) == date(2026, 2, 28)
    assert advance_date(date(2026, 2, 28), "monthly", anchor_day=31) == date(2026, 3, 31)
    assert advance_date(date(2026, 3, 31), "monthly", anchor_day=31) == date(2026, 4, 30)
    # Leap year handling
    assert advance_date(date(2024, 2, 29), "yearly", anchor_day=29, anchor_month=2) == date(2025, 2, 28)
    assert advance_date(date(2024, 1, 31), "monthly", anchor_day=31) == date(2024, 2, 29)
    # Daily & weekly
    assert advance_date(date(2026, 12, 31), "daily") == date(2027, 1, 1)
    assert advance_date(date(2026, 12, 20), "weekly") == date(2026, 12, 27)


def test_recurring_lifecycle_idempotent_processing_and_currency_lock(client, app):
    register_user(client, username="rina")
    with app.app_context():
        user = User.query.filter_by(username="rina").one()
        bills = Category.query.filter_by(user_id=user.id, name="Bills").one()
        bills_id = bills.id
        user_id = user.id

    token = csrf_token(client, "/recurring/new")
    created = client.post(
        "/recurring/new",
        data={
            "csrf_token": token,
            "type": "expense",
            "amount": "15.00",
            "currency_code": "USD",
            "category_id": str(bills_id),
            "payment_method": "credit_card",
            "frequency": "monthly",
            "start_date": "2026-10-15",
            "end_date": "",
            "notes": "Streaming plan",
        },
    )
    assert created.status_code == 302

    with app.app_context():
        schedule = RecurringTransaction.query.one()
        schedule_id = schedule.id
        assert schedule.currency_code == "USD"
        assert schedule.amount_minor == 1500
        assert schedule.next_run_date == date(2026, 10, 15)

        # Processing twice as of 2026-12-26 generates exactly 3 entries (Oct, Nov, Dec)
        first = process_due_schedules(user_id=user_id, as_of=date(2026, 12, 26))
        second = process_due_schedules(user_id=user_id, as_of=date(2026, 12, 26))
        assert first["created"] == 3
        assert second["created"] == 0
        assert Transaction.query.filter_by(user_id=user_id, currency_code="USD").count() == 3
        assert RecurringOccurrence.query.filter_by(recurring_id=schedule_id).count() == 3

    # Currency stays locked after generation even if user changes preferred currency or submits INR
    client.post(
        f"/recurring/{schedule_id}/edit",
        data={
            "csrf_token": csrf_token(client, f"/recurring/{schedule_id}/edit"),
            "type": "expense",
            "amount": "16.00",
            "currency_code": "INR",
            "category_id": str(bills_id),
            "payment_method": "credit_card",
            "frequency": "monthly",
            "start_date": "2026-10-15",
            "end_date": "",
            "notes": "Streaming plan updated",
        },
    )
    with app.app_context():
        schedule = db.session.get(RecurringTransaction, schedule_id)
        assert schedule.currency_code == "USD"
        assert schedule.amount_minor == 1600

    # Deleting the schedule keeps all previously generated transactions
    client.post(
        f"/recurring/{schedule_id}/delete",
        data={"csrf_token": csrf_token(client, "/recurring")},
    )
    with app.app_context():
        assert db.session.get(RecurringTransaction, schedule_id) is None
        assert Transaction.query.filter_by(user_id=user_id, currency_code="USD").count() == 3


def test_recurring_owner_isolation_and_pause_resume(client, app):
    register_user(client, username="owner")
    with app.app_context():
        owner = User.query.filter_by(username="owner").one()
        owner_id = owner.id
        bills = Category.query.filter_by(user_id=owner_id, name="Bills").one()
        schedule = RecurringTransaction(
            user_id=owner_id,
            category_id=bills.id,
            type="expense",
            amount_minor=50000,
            currency_code="INR",
            payment_method="upi",
            frequency="monthly",
            start_date=date(2026, 12, 1),
            next_run_date=date(2026, 12, 1),
            status="active",
        )
        db.session.add(schedule)
        db.session.commit()
        schedule_id = schedule.id

    # Pause prevents processing
    client.post(
        f"/recurring/{schedule_id}/toggle",
        data={"csrf_token": csrf_token(client, "/recurring")},
    )
    with app.app_context():
        assert db.session.get(RecurringTransaction, schedule_id).status == "paused"
        res = process_due_schedules(user_id=owner_id, as_of=date(2026, 12, 26))
        assert res["created"] == 0

    other = app.test_client()
    register_user(other, username="intruder")
    assert other.get(f"/recurring/{schedule_id}/edit").status_code == 404
    assert other.post(
        f"/recurring/{schedule_id}/delete",
        data={"csrf_token": csrf_token(other, "/recurring")},
    ).status_code == 404


def test_registration_renders_valid_country_currency_json_attribute(client):
    import json
    import re
    from html import unescape

    page = client.get("/auth/register")
    assert page.status_code == 200
    match = re.search(rb'data-country-currency="([^"]+)"', page.data)
    assert match is not None
    mapping = json.loads(unescape(match.group(1).decode()))
    assert mapping["IN"] == "INR"
    assert mapping["US"] == "USD"
    assert mapping["JP"] == "JPY"


def test_healthz_and_security_headers(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json == {"status": "ok"}
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "SAMEORIGIN"
