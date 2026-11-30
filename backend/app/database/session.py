from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import DATA_DIR, settings


def _ensure_sqlite_dir(db_url: str) -> None:
    if db_url.startswith("sqlite:///"):
        raw_path = db_url.replace("sqlite:///", "", 1)
        if raw_path and raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)


_ensure_sqlite_dir(settings.database_url)

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args, future=True)

if settings.database_url.startswith("sqlite"):
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from sqlalchemy import text
    from app.models import collateral, document, policy  # noqa: F401

    Base.metadata.create_all(bind=engine)
    # Safe additive migration for existing SQLite databases
    with engine.begin() as conn:
        for table in ("policies", "policy_versions"):
            cols = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()}
            if "fallback_action" not in cols:
                conn.execute(
                    text(f"ALTER TABLE {table} ADD COLUMN fallback_action VARCHAR(32) NOT NULL DEFAULT 'NO_MATCH'")
                )
        cv_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(collateral_verifications)")).fetchall()}
        if cv_cols:
            if "ownership_verification_status" not in cv_cols:
                conn.execute(
                    text("ALTER TABLE collateral_verifications ADD COLUMN ownership_verification_status VARCHAR(32) NOT NULL DEFAULT 'unverified'")
                )
            if "ownership_verified_by" not in cv_cols:
                conn.execute(
                    text("ALTER TABLE collateral_verifications ADD COLUMN ownership_verified_by VARCHAR(120)")
                )
        # Ensure composite unique index exists on existing SQLite databases without dropping data
        dups = conn.execute(
            text(
                "SELECT policy_id, version_number, COUNT(*) AS cnt "
                "FROM policy_versions GROUP BY policy_id, version_number HAVING cnt > 1"
            )
        ).fetchall()
        if not dups:
            conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_policy_version_number "
                    "ON policy_versions (policy_id, version_number)"
                )
            )
