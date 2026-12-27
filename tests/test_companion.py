from datetime import date

from app.extensions import db
from app.finance.companion import answer_question
from app.models import Category, CategoryBudget, MonthlyBudget, Transaction, User
from tests.helpers import csrf_token, register_user


def _seed_companion_data(app):
    with app.app_context():
        user = User(
            username="riya", email="riya@example.test", password_hash="test-hash"
        )
        db.session.add(user)
        db.session.flush()
        food = Category(user_id=user.id, name="Food", type="expense", is_default=True)
        salary = Category(user_id=user.id, name="Salary", type="income", is_default=True)
        db.session.add_all([food, salary])
        db.session.flush()
        db.session.add_all(
            [
                Transaction(
                    user_id=user.id,
                    category_id=food.id,
                    type="expense",
                    amount_minor=100000,
                    currency_code="INR",
                    transaction_date=date(2026, 12, 12),
                    payment_method="upi",
                ),
                Transaction(
                    user_id=user.id,
                    category_id=salary.id,
                    type="income",
                    amount_minor=5000000,
                    currency_code="INR",
                    transaction_date=date(2026, 12, 1),
                    payment_method="bank_transfer",
                ),
                Transaction(
                    user_id=user.id,
                    category_id=food.id,
                    type="expense",
                    amount_minor=200000,
                    currency_code="INR",
                    transaction_date=date(2026, 11, 12),
                    payment_method="cash",
                ),
                MonthlyBudget(
                    user_id=user.id, month=date(2026, 12, 1), amount_minor=1000000, currency_code="INR"
                ),
                CategoryBudget(
                    user_id=user.id,
                    category_id=food.id,
                    month=date(2026, 12, 1),
                    amount_minor=500000,
                    currency_code="INR",
                ),
            ]
        )
        db.session.commit()
        return user.id


def test_companion_classifies_category_month_budget_and_savings(app):
    with app.app_context():
        user_id = _seed_companion_data(app)
        today = date(2026, 12, 26)

        category = answer_question(user_id, "How much did I spend on Food?", today)
        assert category["intent"] == "category_analysis"
        assert "₹1,000.00" in category["answer"]

        monthly = answer_question(user_id, "How much did I spend this month?", today)
        assert monthly["intent"] == "monthly_summary"
        assert "₹50,000.00 income" in monthly["answer"]

        budget = answer_question(user_id, "Am I overspending?", today)
        assert budget["intent"] == "budget_status"
        assert "overall" in budget["answer"]
        assert "Food" in budget["answer"]

        savings = answer_question(user_id, "How much can I save this month?", today)
        assert savings["intent"] == "savings_suggestion"
        assert "20%" in savings["answer"]
        assert "20% deterministic rule" in savings["basis"]


def test_companion_compares_months_detects_trend_and_limits_meal_prices(app):
    with app.app_context():
        user_id = _seed_companion_data(app)
        today = date(2026, 12, 26)

        comparison = answer_question(user_id, "Compare this month with last month", today)
        assert comparison["intent"] == "compare_months"
        assert "periods differ" in comparison["answer"]

        trend = answer_question(user_id, "Show my spending trend", today)
        assert trend["intent"] == "trend"
        assert "last 7 days" in trend["answer"]

        meal = answer_question(
            user_id,
            "I'm craving KFC. What should I order? Menu prices ₹250 and ₹4,500",
            today,
        )
        assert meal["intent"] == "meal_limit"
        assert "₹250.00 fit within the remaining limit" in meal["answer"]
        assert "live restaurant menus" in meal["answer"]
        assert "nutrition or dietary advice" in meal["answer"]


def test_companion_handles_unsupported_and_discretionary_questions(app):
    with app.app_context():
        user_id = _seed_companion_data(app)
        today = date(2026, 12, 26)
        unsupported = answer_question(user_id, "Tell me tomorrow's stock prices", today)
        assert unsupported["intent"] == "unsupported"
        assert "analyze saved spending" in unsupported["answer"]

        affordable = answer_question(user_id, "Can I afford to go out?", today)
        assert affordable["intent"] == "discretionary_limit"
        assert "unrecorded" in affordable["answer"]


def test_companion_spending_analysis_is_user_scoped(app):
    with app.app_context():
        owner_id = _seed_companion_data(app)
        other = User(username="other", email="other@example.test", password_hash="test-hash")
        db.session.add(other)
        db.session.flush()
        db.session.add_all(
            [
                Category(user_id=other.id, name="Food", type="expense", is_default=True),
                Category(user_id=other.id, name="Salary", type="income", is_default=True),
            ]
        )
        db.session.commit()
        other_id = other.id

        owner_answer = answer_question(owner_id, "Where is my money going?", date(2026, 12, 26))
        other_answer = answer_question(other_id, "Where is my money going?", date(2026, 12, 26))
        assert "₹1,000.00" in owner_answer["answer"]
        assert "expense transactions recorded" in other_answer["answer"]


def test_companion_summary_and_budget_are_scoped_to_requested_currency(app):
    with app.app_context():
        user_id = _seed_companion_data(app)
        food_id = Category.query.filter_by(user_id=user_id, name="Food").one().id
        db.session.add_all(
            [
                Transaction(
                    user_id=user_id,
                    category_id=food_id,
                    type="expense",
                    amount_minor=1234,
                    currency_code="USD",
                    transaction_date=date(2026, 12, 12),
                    payment_method="cash",
                ),
                MonthlyBudget(
                    user_id=user_id,
                    month=date(2026, 12, 1),
                    amount_minor=5000,
                    currency_code="USD",
                ),
            ]
        )
        db.session.commit()

        summary = answer_question(
            user_id, "How much did I spend this month?", date(2026, 12, 26), "USD", "US"
        )
        budget = answer_question(
            user_id, "Am I overspending?", date(2026, 12, 26), "USD", "US"
        )

        assert "12.34 expenses" in summary["answer"]
        assert "1,000.00" not in summary["answer"]
        assert "37.66 remaining" in budget["answer"]
        assert "5,000.00" not in budget["answer"]


def test_companion_endpoint_is_authenticated_csrf_protected_and_ephemeral(client, app):
    register_user(client)
    response = client.post(
        "/companion/ask",
        json={"question": "Where is my money going?"},
    )
    assert response.status_code == 400

    token = csrf_token(client, "/dashboard")
    response = client.post(
        "/companion/ask",
        json={"question": "Where is my money going?"},
        headers={"X-CSRFToken": token},
    )
    assert response.status_code == 200
    assert response.json["intent"] == "category_analysis"
    with app.app_context():
        table_names = db.inspect(db.engine).get_table_names()
        assert "companion_messages" not in table_names
        assert "companion_conversations" not in table_names