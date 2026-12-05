import os
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "grocery_tracker.db"
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}")

if DATABASE_URL.startswith("sqlite"):
    db_file = make_url(DATABASE_URL).database
    if db_file and db_file != ":memory:" and not db_file.startswith("file:"):
        Path(db_file).expanduser().parent.mkdir(parents=True, exist_ok=True)

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def ensure_sqlite_columns() -> None:
    """Safely add newly introduced columns to existing SQLite tables without data loss."""
    if not DATABASE_URL.startswith("sqlite"):
        return

    migrations: dict[str, list[tuple[str, str]]] = {
        "grocery_items": [
            ("expiry_scanned", "BOOLEAN DEFAULT 0 NOT NULL"),
            ("storage_instructions", "TEXT"),
        ],
        "product_catalog_cache": [
            ("storage_location", "VARCHAR(50) DEFAULT 'pantry' NOT NULL"),
            ("storage_instructions", "TEXT"),
        ],
    }

    with engine.begin() as conn:
        for table_name, cols in migrations.items():
            table_check = conn.execute(
                text(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name=:tname"
                ),
                {"tname": table_name},
            ).fetchone()
            if not table_check:
                continue

            existing_rows = conn.execute(
                text(f"PRAGMA table_info({table_name})")
            ).fetchall()
            existing_names = {row[1] for row in existing_rows}

            for col_name, col_sql in cols:
                if col_name not in existing_names:
                    conn.execute(
                        text(
                            f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_sql}"
                        )
                    )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
