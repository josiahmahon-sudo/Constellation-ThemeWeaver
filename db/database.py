import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from db.models import Base

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "themeweaver.db")
DB_URL = f"sqlite:///{os.path.abspath(DB_PATH)}"

engine = create_engine(DB_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    Base.metadata.create_all(bind=engine)
    _migrate()


def _migrate():
    """Apply additive column migrations for existing SQLite databases."""
    migrations = [
        ("themes", "rice_reach", "REAL"),
        ("themes", "rice_impact", "REAL"),
        ("themes", "rice_confidence", "REAL"),
        ("themes", "rice_effort", "REAL"),
        ("themes", "rice_score", "REAL"),
        ("mockups", "story_id", "INTEGER"),
    ]
    with engine.connect() as conn:
        for table, column, col_type in migrations:
            try:
                conn.execute(
                    __import__("sqlalchemy").text(
                        f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"
                    )
                )
                conn.commit()
            except Exception:
                pass  # column already exists


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
