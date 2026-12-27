"""Database initialization script."""
from src.database.connection import get_engine
from src.database.models import Base
from src.database.repository import ReadingRepository, drop_legacy_reading_tables
from src.utils.logger import get_logger

logger = get_logger("init_database", "database.log")


def init_database():
    """Drop legacy single table, create separated tables, and verify connection."""
    print("=" * 60)
    print("MONTREAL-VT: Initializing Database Schema")
    print("=" * 60)

    engine, db_type = get_engine()
    print(f"Target Database Type: {db_type}")

    # Remove legacy single table and create separated tables
    drop_legacy_reading_tables(engine)
    Base.metadata.create_all(bind=engine)
    print(
        "Schema ready: Tables 'accelerometer_readings', 'monitoring_readings', "
        "and 'user_auth' created (legacy 'MONTREAL_VT_reading_data' removed)."
    )

    repo = ReadingRepository()
    counts = repo.get_table_counts()
    print(f"Current record counts: {counts}")
    print("=" * 60)
    print("Database initialization completed successfully.")


if __name__ == "__main__":
    init_database()
