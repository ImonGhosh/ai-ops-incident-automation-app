import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import models  # noqa: F401
from app.db.base import Base


@pytest.fixture()
def db_session(tmp_path):
    database_path = tmp_path / "backend-test.sqlite3"
    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


class FakeQueueService:
    def __init__(self, message_id: str = "test-message-id") -> None:
        self.message_id = message_id
        self.messages = []

    def send_message(self, payload):
        self.messages.append(payload)
        return self.message_id


@pytest.fixture()
def fake_queue():
    return FakeQueueService()

