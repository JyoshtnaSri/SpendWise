import pytest
from flask_migrate import upgrade

from app import create_app
from app.extensions import db


@pytest.fixture
def app(tmp_path):
    test_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret-key",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'test.sqlite3').as_posix()}",
            "DATA_DIR": tmp_path,
        }
    )

    with test_app.app_context():
        upgrade(directory="migrations")
    yield test_app
    with test_app.app_context():
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()