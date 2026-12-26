from sqlalchemy import create_engine
from collections.abc import Generator
from sqlalchemy import text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    """Shared base for application models; business models are deferred."""


engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_user_session(user_id: str) -> Generator[Session, None, None]:
    """Yield a session with transaction-local RLS identity; fail closed on setup errors."""
    with SessionLocal() as session:
        with session.begin():
            session.execute(text("SELECT set_config('app.user_id', :user_id, true)"), {"user_id": user_id})
            yield session
