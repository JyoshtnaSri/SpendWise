from datetime import date

from app.extensions import db
from app.models import Category, Transaction, User
from tests.helpers import csrf_token, register_user


def test_category_create_edit_delete(client, app):
    register_user(client)
    token = csrf_token(client, "/categories/new")
    created = client.post(
        "/categories/new",
        data={"csrf_token": token, "name": "Books", "type": "expense"},
    )
    assert created.status_code == 302

    with app.app_context():
        category = Category.query.filter_by(name="Books").one()
        category_id = category.id

    token = csrf_token(client, f"/categories/{category_id}/edit")
    edited = client.post(
        f"/categories/{category_id}/edit",
        data={"csrf_token": token, "name": "Course materials"},
    )
    assert edited.status_code == 302
    with app.app_context():
        assert db.session.get(Category, category_id).name == "Course materials"

    token = csrf_token(client, "/categories")
    deleted = client.post(
        f"/categories/{category_id}/delete", data={"csrf_token": token}
    )
    assert deleted.status_code == 302
    with app.app_context():
        assert db.session.get(Category, category_id) is None


def test_default_category_can_be_customized_and_archived(client, app):
    register_user(client)
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        category_id = Category.query.filter_by(user_id=user.id, name="Food").one().id

    edit_token = csrf_token(client, f"/categories/{category_id}/edit")
    edited = client.post(
        f"/categories/{category_id}/edit",
        data={"csrf_token": edit_token, "name": "Everyday meals", "type": "expense", "icon": "🍜", "color": "#E76F51"},
    )
    assert edited.status_code == 302
    response = client.post(
        f"/categories/{category_id}/archive",
        data={"csrf_token": csrf_token(client, "/categories")},
        follow_redirects=True,
    )
    assert b"archived" in response.data
    response = client.get("/categories?archived=1")
    assert b"Everyday meals" in response.data


def test_category_with_transactions_cannot_be_deleted(client, app):
    register_user(client)
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        category = Category(user_id=user.id, name="Books", type="expense")
        db.session.add(category)
        db.session.commit()
        category_id = category.id

    client.post(
        "/transactions/new",
        data={
            "csrf_token": csrf_token(client, "/transactions/new"),
            "type": "expense",
            "amount": "12.00",
            "currency_code": "INR",
            "transaction_date": "2026-12-20",
            "category_id": str(category_id),
            "payment_method": "upi",
            "notes": "Textbook",
        },
    )
    response = client.post(
        f"/categories/{category_id}/delete",
        data={"csrf_token": csrf_token(client, "/categories")},
        follow_redirects=True,
    )
    assert b"category is in use" in response.data
    with app.app_context():
        assert db.session.get(Category, category_id) is not None


def test_archived_category_keeps_historical_transaction_editable_and_restorable(client, app):
    register_user(client)
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        category = Category.query.filter_by(user_id=user.id, name="Food").one()
        transaction = Transaction(
            user_id=user.id,
            category_id=category.id,
            type="expense",
            amount_minor=1234,
            currency_code="INR",
            transaction_date=date(2026, 12, 20),
            payment_method="cash",
        )
        db.session.add(transaction)
        db.session.commit()
        category_id = category.id
        transaction_id = transaction.id

    archived = client.post(
        f"/categories/{category_id}/archive",
        data={"csrf_token": csrf_token(client, "/categories")},
    )
    assert archived.status_code == 302
    edit_page = client.get(f"/transactions/{transaction_id}/edit")
    assert edit_page.status_code == 200
    assert b"Food (archived)" in edit_page.data

    edited = client.post(
        f"/transactions/{transaction_id}/edit",
        data={
            "csrf_token": csrf_token(client, f"/transactions/{transaction_id}/edit"),
            "type": "expense",
            "amount": "12.34",
            "currency_code": "INR",
            "transaction_date": "2026-12-20",
            "category_id": str(category_id),
            "payment_method": "cash",
            "notes": "Kept in history",
        },
    )
    assert edited.status_code == 302
    with app.app_context():
        transaction = db.session.get(Transaction, transaction_id)
        assert transaction.currency_code == "INR"
        assert transaction.amount_minor == 1234
        assert transaction.category_id == category_id

    restored = client.post(
        f"/categories/{category_id}/restore",
        data={"csrf_token": csrf_token(client, "/categories")},
    )
    assert restored.status_code == 302
    with app.app_context():
        assert db.session.get(Category, category_id).is_archived is False


def test_user_cannot_access_another_users_category(client, app):
    register_user(client, username="first")
    with app.app_context():
        first = User.query.filter_by(username="first").one()
        category = Category(user_id=first.id, name="Private", type="expense")
        db.session.add(category)
        db.session.commit()
        category_id = category.id

    other_client = app.test_client()
    register_user(other_client, username="second")
    assert other_client.get(f"/categories/{category_id}/edit").status_code == 404