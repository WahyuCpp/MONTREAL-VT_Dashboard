"""Tests for separated accelerometer, monitoring, and user_auth database tables."""
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

import src.database.repository as repo_module
from src.database.models import (
    AccelerometerReading,
    Base,
    MonitoringReading,
    UserAuth,
)
from src.database.repository import ReadingRepository


def _create_isolated_repo(tmp_path, monkeypatch):
    """Create a ReadingRepository backed by a temporary SQLite database."""
    db_path = tmp_path / "test_separated.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    # Seed legacy table first to verify it gets dropped on init
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE MONTREAL_VT_reading_data (id INTEGER PRIMARY KEY)"))

    monkeypatch.setattr(repo_module, "get_engine", lambda: (engine, "SQLite Test"))
    monkeypatch.setattr(repo_module, "get_session", lambda: SessionFactory())

    repo = ReadingRepository()
    return repo, engine


def test_separated_tables_and_legacy_drop(tmp_path, monkeypatch):
    """Verify legacy table is dropped and separated tables have expected columns."""
    _, engine = _create_isolated_repo(tmp_path, monkeypatch)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    assert "MONTREAL_VT_reading_data" not in tables
    assert "montreal_vt_reading_data" not in tables
    assert {"accelerometer_readings", "monitoring_readings", "user_auth"}.issubset(tables)

    accel_cols = {c["name"] for c in inspector.get_columns("accelerometer_readings")}
    assert accel_cols == {
        "id",
        "machine_id",
        "source_file",
        "timestamp",
        "x",
        "y",
        "z",
        "fault_label",
        "created_at",
    }

    mon_cols = {c["name"] for c in inspector.get_columns("monitoring_readings")}
    assert mon_cols == {
        "id",
        "machine_id",
        "source_file",
        "timestamp",
        "current",
        "temperature",
        "fault_label",
        "created_at",
    }

    user_cols = {c["name"] for c in inspector.get_columns("user_auth")}
    assert user_cols == {
        "id",
        "username",
        "email",
        "password_hash",
        "role",
        "is_active",
        "created_at",
        "last_login_at",
    }


def test_repository_insert_query_export_delete(tmp_path, monkeypatch):
    """Verify batch insert splits data into accelerometer and monitoring tables."""
    repo, _ = _create_isolated_repo(tmp_path, monkeypatch)

    samples = [
        {
            "machine_id": "MOTOR_001",
            "source_file": "healthy_01.csv",
            "timestamp": "2026-12-27T12:00:00",
            "x": 0.11,
            "y": -0.05,
            "z": 9.81,
            "current": 0.45,
            "temperature": 42.3,
            "fault_label": "A",
        },
        {
            "machine_id": "MOTOR_002",
            "source_file": "inner_01.csv",
            "timestamp": "2026-12-27T12:00:01",
            "x": 1.25,
            "y": 0.85,
            "z": 10.12,
            "current": 0.78,
            "temperature": 55.1,
            "fault_label": "C",
        },
    ]

    inserted = repo.insert_batch(samples)
    assert inserted == 2

    counts = repo.get_table_counts()
    assert counts["accelerometer_readings"] == 2
    assert counts["monitoring_readings"] == 2
    assert counts["user_auth"] == 0

    accel_rows = repo.get_latest_readings(table="accelerometer")
    assert len(accel_rows) == 2
    assert "x" in accel_rows[0] and "current" not in accel_rows[0]

    mon_rows = repo.get_latest_readings(table="monitoring")
    assert len(mon_rows) == 2
    assert "current" in mon_rows[0] and "x" not in mon_rows[0]

    combined_rows = repo.get_latest_readings(table="combined", machine_id="MOTOR_002")
    assert len(combined_rows) == 1
    assert combined_rows[0]["x"] == 1.25
    assert combined_rows[0]["current"] == 0.78
    assert combined_rows[0]["temperature"] == 55.1

    meta = repo.get_distinct_metadata()
    assert meta["machines"] == ["MOTOR_001", "MOTOR_002"]
    assert meta["fault_labels"] == ["A", "C"]

    csv_path = repo.export_to_csv(tmp_path / "export.csv", table="monitoring")
    assert csv_path.exists()

    deleted = repo.delete_historical_data(confirm=True)
    assert deleted == 4
    assert repo.get_total_count() == 0
