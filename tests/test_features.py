from datetime import date

from app.extensions import db
from app.finance.companion import answer_question
from app.models import Category, GoalContribution, MonthlyBudget, SavingsGoal, Transaction, User
from tests.helpers import csrf_token, register_user


def test_savings_goal_lifecycle_currency_lock_and_isolation(client, app):
    register_user(client, username="alice")

    create_token = csrf_token(client, "/goals/new")
    created = client.post(
        "/goals/new",
        data={
            "csrf_token": create_token,
            "name": "Laptop Fund",
            "target_amount": "1000.00",
            "currency_code": "USD",
            "start_date": "2026-12-01",
            "target_date": "2027-06-01",
        },
    )
    assert created.status_code == 302
    with app.app_context():
        goal = SavingsGoal.query.one()
        goal_id = goal.id
        assert goal.currency_code == "USD"
        assert goal.target_minor == 100000
        assert goal.status == "active"

    # Contribute partial amount
    contrib_token = csrf_token(client, f"/goals/{goal_id}")
    client.post(
        f"/goals/{goal_id}/contribute",
        data={
            "csrf_token": contrib_token,
            "amount": "400.00",
            "contribution_date": "2026-12-10",
            "note": "Initial deposit",
        },
    )
    with app.app_context():
        goal = db.session.get(SavingsGoal, goal_id)
        assert goal.status == "active"
        assert GoalContribution.query.filter_by(goal_id=goal_id).one().currency_code == "USD"

    # Currency stays locked once contributions exist even if client sends INR
    edit_token = csrf_token(client, f"/goals/{goal_id}/edit")
    client.post(
        f"/goals/{goal_id}/edit",
        data={
            "csrf_token": edit_token,
            "name": "Laptop Fund Updated",
            "target_amount": "1000.00",
            "currency_code": "INR",
            "start_date": "2026-12-01",
            "target_date": "2027-06-01",
        },
    )
    with app.app_context():
        goal = db.session.get(SavingsGoal, goal_id)
        assert goal.name == "Laptop Fund Updated"
        assert goal.currency_code == "USD"

    # Reaching target automatically marks goal completed
    client.post(
        f"/goals/{goal_id}/contribute",
        data={
            "csrf_token": csrf_token(client, f"/goals/{goal_id}"),
            "amount": "600.00",
            "contribution_date": "2026-12-15",
            "note": "Final deposit",
        },
    )
    with app.app_context():
        assert db.session.get(SavingsGoal, goal_id).status == "completed"

    # Another user cannot access or delete the goal
    other = app.test_client()
    register_user(other, username="bob")
    assert other.get(f"/goals/{goal_id}").status_code == 404
    assert other.post(
        f"/goals/{goal_id}/delete",
        data={"csrf_token": csrf_token(other, "/goals")},
    ).status_code == 404


def test_csv_export_respects_currency_and_neutralizes_formulas(client, app):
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
                    amount_minor=12345,
                    currency_code="INR",
                    transaction_date=date(2026, 12, 12),
                    payment_method="upi",
                    notes="=SUM(A1:A2)",
                ),
                Transaction(
                    user_id=user.id,
                    category_id=food.id,
                    type="expense",
                    amount_minor=500,
                    currency_code="JPY",
                    transaction_date=date(2026, 12, 12),
                    payment_method="cash",
                    notes="Ramen",
                ),
            ]
        )
        db.session.commit()

    exported = client.get("/transactions/export?period=all&currency=INR")
    assert exported.status_code == 200
    assert exported.mimetype == "text/csv"
    text = exported.data.decode("utf-8-sig")
    assert "123.45,INR" in text
    assert "'=SUM(A1:A2)" in text
    assert "Ramen" not in text

    exported_jpy = client.get("/transactions/export?period=all&currency=JPY")
    text_jpy = exported_jpy.data.decode("utf-8-sig")
    assert "500,JPY" in text_jpy
    assert "500.00" not in text_jpy


def test_reports_page_is_currency_scoped_and_uses_local_chartjs(client, app):
    register_user(client)
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        food = Category.query.filter_by(user_id=user.id, name="Food").one()
        salary = Category.query.filter_by(user_id=user.id, name="Salary").one()
        db.session.add_all(
            [
                Transaction(
                    user_id=user.id,
                    category_id=salary.id,
                    type="income",
                    amount_minor=500000,
                    currency_code="INR",
                    transaction_date=date(2026, 12, 5),
                    payment_method="bank_transfer",
                ),
                Transaction(
                    user_id=user.id,
                    category_id=food.id,
                    type="expense",
                    amount_minor=150000,
                    currency_code="INR",
                    transaction_date=date(2026, 12, 8),
                    payment_method="upi",
                ),
                Transaction(
                    user_id=user.id,
                    category_id=food.id,
                    type="expense",
                    amount_minor=2500,
                    currency_code="USD",
                    transaction_date=date(2026, 12, 9),
                    payment_method="credit_card",
                ),
            ]
        )
        db.session.commit()

    page = client.get("/reports?period=month&currency=INR")
    assert page.status_code == 200
    assert b"/static/js/chart.umd.js" in page.data
    assert b"cdn.jsdelivr.net" not in page.data
    assert "₹5,000.00".encode() in page.data
    assert "₹1,500.00".encode() in page.data
    assert "$25.00".encode() not in page.data


def test_companion_page_and_currency_override_note_excluded_currencies(client, app):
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
                    amount_minor=9900,
                    currency_code="USD",
                    transaction_date=date(2026, 12, 12),
                    payment_method="credit_card",
                ),
                Transaction(
                    user_id=user.id,
                    category_id=food.id,
                    type="expense",
                    amount_minor=10000,
                    currency_code="INR",
                    transaction_date=date(2026, 12, 12),
                    payment_method="upi",
                ),
            ]
        )
        db.session.commit()
        uid = user.id

        ans = answer_question(uid, "Where is my money going?", date(2026, 12, 26), "INR", "IN")
        assert "USD" in ans["basis"]
        assert "excluded" in ans["basis"]

    assert client.get("/companion?currency=USD").status_code == 200
    token = csrf_token(client, "/companion")
    resp = client.post(
        "/companion/ask",
        json={"question": "How much did I spend this month?", "currency_code": "USD"},
        headers={"X-CSRFToken": token},
    )
    assert resp.status_code == 200
    assert resp.json["currency_code"] == "USD"
    assert "99.00 expenses" in resp.json["answer"]


def test_brand_assets_and_overall_budget_delete(client, app):
    register_user(client)
    for path in (
        "/static/img/favicon.svg",
        "/static/img/spendwise-icon.svg",
        "/static/img/spendwise-logo-dark.svg",
        "/static/img/spendwise-logo-light.svg",
    ):
        resp = client.get(path)
        assert resp.status_code == 200
        assert b"<svg" in resp.data

    token = csrf_token(client, "/budgets")
    client.post(
        "/budgets/overall",
        data={
            "csrf_token": token,
            "month": "2026-12",
            "currency_code": "INR",
            "amount": "8000.00",
        },
    )
    with app.app_context():
        budget_id = MonthlyBudget.query.one().id

    deleted = client.post(
        f"/budgets/overall/{budget_id}/delete",
        data={"csrf_token": csrf_token(client, "/budgets")},
    )
    assert deleted.status_code == 302
    with app.app_context():
        assert MonthlyBudget.query.count() == 0
