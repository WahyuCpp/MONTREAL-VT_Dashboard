"""SQLAlchemy ORM models for MONTREAL-VT database tables."""
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()

LEGACY_READING_TABLES = (
    "MONTREAL_VT_reading_data",
    "montreal_vt_reading_data",
)


def _utc_now() -> datetime:
    """Return timezone-aware UTC timestamp for default column values."""
    return datetime.now(timezone.utc)


class AccelerometerReading(Base):
    """High-frequency 3-axis accelerometer readings table."""

    __tablename__ = "accelerometer_readings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    machine_id = Column(String(50), nullable=False, default="MOTOR_001", index=True)
    source_file = Column(String(255), nullable=True)
    timestamp = Column(String(32), nullable=False, index=True)
    x = Column(Float, nullable=False, default=0.0)
    y = Column(Float, nullable=False, default=0.0)
    z = Column(Float, nullable=False, default=0.0)
    fault_label = Column(String(10), nullable=False, default="A", index=True)
    created_at = Column(DateTime, default=_utc_now)

    __table_args__ = (
        Index("idx_accel_machine_timestamp", "machine_id", "timestamp"),
        Index("idx_accel_fault_timestamp", "fault_label", "timestamp"),
    )

    def to_dict(self):
        """Serialize accelerometer reading to dictionary."""
        return {
            "id": self.id,
            "machine_id": self.machine_id,
            "source_file": self.source_file,
            "timestamp": self.timestamp,
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "fault_label": self.fault_label,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class MonitoringReading(Base):
    """Motor electrical current and casing temperature monitoring table."""

    __tablename__ = "monitoring_readings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    machine_id = Column(String(50), nullable=False, default="MOTOR_001", index=True)
    source_file = Column(String(255), nullable=True)
    timestamp = Column(String(32), nullable=False, index=True)
    current = Column(Float, nullable=False, default=0.0)
    temperature = Column(Float, nullable=False, default=0.0)
    fault_label = Column(String(10), nullable=False, default="A", index=True)
    created_at = Column(DateTime, default=_utc_now)

    __table_args__ = (
        Index("idx_mon_machine_timestamp", "machine_id", "timestamp"),
        Index("idx_mon_fault_timestamp", "fault_label", "timestamp"),
    )

    def to_dict(self):
        """Serialize monitoring reading to dictionary."""
        return {
            "id": self.id,
            "machine_id": self.machine_id,
            "source_file": self.source_file,
            "timestamp": self.timestamp,
            "current": self.current,
            "temperature": self.temperature,
            "fault_label": self.fault_label,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class UserAuth(Base):
    """User authentication table for planned dashboard login."""

    __tablename__ = "user_auth"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(120), unique=True, nullable=True, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(30), nullable=False, default="operator")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=_utc_now)
    last_login_at = Column(DateTime, nullable=True)

    def to_dict(self):
        """Serialize user auth metadata (excluding password_hash)."""
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "role": self.role,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_login_at": self.last_login_at.isoformat() if self.last_login_at else None,
        }
