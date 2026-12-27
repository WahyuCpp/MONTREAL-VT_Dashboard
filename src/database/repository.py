"""Database repository for separated accelerometer, monitoring, and user auth tables."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import pandas as pd
from sqlalchemy import desc, func, text
from sqlalchemy.engine import Engine

from src.database.connection import get_engine, get_session
from src.database.models import (
    AccelerometerReading,
    Base,
    LEGACY_READING_TABLES,
    MonitoringReading,
    UserAuth,
)
from src.utils.logger import get_logger

logger = get_logger("database_repo", "database.log")


def drop_legacy_reading_tables(engine: Engine) -> None:
    """Drop the legacy single-table MONTREAL_VT_reading_data if it exists."""
    with engine.begin() as conn:
        for table_name in LEGACY_READING_TABLES:
            conn.execute(text(f"DROP TABLE IF EXISTS `{table_name}`"))


class ReadingRepository:
    """Repository handling CRUD operations across separated MONTREAL-VT tables."""

    def __init__(self):
        # Ensure legacy table is removed and new schema tables exist on active engine
        engine, _ = get_engine()
        drop_legacy_reading_tables(engine)
        Base.metadata.create_all(bind=engine)

    def insert_batch(self, readings: List[Dict[str, Any]]) -> int:
        """Batch insert sensor readings into accelerometer and monitoring tables.

        Args:
            readings: List of reading dictionaries.

        Returns:
            Number of inserted sample pairs.
        """
        if not readings:
            return 0

        now = datetime.now(timezone.utc)
        accel_rows: List[Dict[str, Any]] = []
        monitoring_rows: List[Dict[str, Any]] = []

        for r in readings:
            created_at = r.get("created_at") or now
            common = {
                "machine_id": r.get("machine_id", "MOTOR_001"),
                "source_file": r.get("source_file"),
                "timestamp": str(r.get("timestamp", "")),
                "fault_label": str(r.get("fault_label", "A")),
                "created_at": created_at,
            }
            accel_rows.append({
                **common,
                "x": float(r.get("x", 0.0)),
                "y": float(r.get("y", 0.0)),
                "z": float(r.get("z", 0.0)),
            })
            monitoring_rows.append({
                **common,
                "current": float(r.get("current", 0.0)),
                "temperature": float(r.get("temperature", 0.0)),
            })

        session = get_session()
        try:
            session.bulk_insert_mappings(AccelerometerReading, accel_rows)
            session.bulk_insert_mappings(MonitoringReading, monitoring_rows)
            session.commit()
            return len(readings)
        except Exception as e:
            session.rollback()
            logger.error("Failed to insert batch of %d records: %s", len(readings), e)
            raise e
        finally:
            session.close()

    @staticmethod
    def _apply_filters(
        query,
        model,
        machine_id: Optional[str] = None,
        fault_label: Optional[str] = None,
        source_file: Optional[str] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
    ):
        if machine_id:
            query = query.filter(model.machine_id == machine_id)
        if fault_label:
            query = query.filter(model.fault_label == fault_label)
        if source_file:
            query = query.filter(model.source_file == source_file)
        if start_time:
            query = query.filter(model.timestamp >= start_time)
        if end_time:
            query = query.filter(model.timestamp <= end_time)
        return query

    def get_latest_readings(
        self,
        limit: int = 100,
        machine_id: Optional[str] = None,
        fault_label: Optional[str] = None,
        source_file: Optional[str] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        table: str = "combined",
    ) -> List[Dict[str, Any]]:
        """Retrieve newest records from accelerometer, monitoring, or combined view."""
        session = get_session()
        try:
            if table == "accelerometer":
                q = self._apply_filters(
                    session.query(AccelerometerReading),
                    AccelerometerReading,
                    machine_id,
                    fault_label,
                    source_file,
                    start_time,
                    end_time,
                )
                return [r.to_dict() for r in q.order_by(desc(AccelerometerReading.id)).limit(limit).all()]

            if table == "monitoring":
                q = self._apply_filters(
                    session.query(MonitoringReading),
                    MonitoringReading,
                    machine_id,
                    fault_label,
                    source_file,
                    start_time,
                    end_time,
                )
                return [r.to_dict() for r in q.order_by(desc(MonitoringReading.id)).limit(limit).all()]

            # Combined view: fetch latest from both tables and merge
            accel_q = self._apply_filters(
                session.query(AccelerometerReading),
                AccelerometerReading,
                machine_id,
                fault_label,
                source_file,
                start_time,
                end_time,
            )
            mon_q = self._apply_filters(
                session.query(MonitoringReading),
                MonitoringReading,
                machine_id,
                fault_label,
                source_file,
                start_time,
                end_time,
            )
            accel_rows = accel_q.order_by(desc(AccelerometerReading.id)).limit(limit).all()
            mon_rows = mon_q.order_by(desc(MonitoringReading.id)).limit(limit).all()

            mon_by_key: Dict[tuple, MonitoringReading] = {}
            for m in mon_rows:
                key = (m.machine_id, m.source_file, m.timestamp, m.fault_label)
                if key not in mon_by_key:
                    mon_by_key[key] = m

            combined: List[Dict[str, Any]] = []
            for idx, a in enumerate(accel_rows):
                key = (a.machine_id, a.source_file, a.timestamp, a.fault_label)
                m = mon_by_key.get(key) or (mon_rows[idx] if idx < len(mon_rows) else None)
                row = a.to_dict()
                row["current"] = m.current if m else None
                row["temperature"] = m.temperature if m else None
                combined.append(row)
            return combined
        finally:
            session.close()

    def get_table_counts(self) -> Dict[str, int]:
        """Return row counts for each separated table."""
        session = get_session()
        try:
            accel_count = session.query(func.count(AccelerometerReading.id)).scalar() or 0
            mon_count = session.query(func.count(MonitoringReading.id)).scalar() or 0
            user_count = session.query(func.count(UserAuth.id)).scalar() or 0
            return {
                "accelerometer_readings": accel_count,
                "monitoring_readings": mon_count,
                "user_auth": user_count,
            }
        finally:
            session.close()

    def get_total_count(self, table: str = "combined") -> int:
        """Count stored readings for the requested table or across sensor tables."""
        counts = self.get_table_counts()
        if table == "accelerometer":
            return counts["accelerometer_readings"]
        if table == "monitoring":
            return counts["monitoring_readings"]
        return counts["accelerometer_readings"] + counts["monitoring_readings"]

    def get_distinct_metadata(self) -> Dict[str, List[str]]:
        """Return distinct machines, classes, and source files for filtering UI."""
        session = get_session()
        try:
            machines = {
                m[0] for m in session.query(AccelerometerReading.machine_id).distinct().all() if m[0]
            } | {
                m[0] for m in session.query(MonitoringReading.machine_id).distinct().all() if m[0]
            }
            faults = {
                f[0] for f in session.query(AccelerometerReading.fault_label).distinct().all() if f[0]
            } | {
                f[0] for f in session.query(MonitoringReading.fault_label).distinct().all() if f[0]
            }
            files = {
                sf[0] for sf in session.query(AccelerometerReading.source_file).distinct().all() if sf[0]
            } | {
                sf[0] for sf in session.query(MonitoringReading.source_file).distinct().all() if sf[0]
            }
            return {
                "machines": sorted(machines),
                "fault_labels": sorted(faults),
                "source_files": sorted(files),
            }
        finally:
            session.close()

    def export_to_csv(
        self,
        target_path: str | Path,
        machine_id: Optional[str] = None,
        fault_label: Optional[str] = None,
        limit: int = 10000,
        table: str = "combined",
    ) -> Path:
        """Export stored records to a CSV file."""
        records = self.get_latest_readings(
            limit=limit, machine_id=machine_id, fault_label=fault_label, table=table
        )
        records.reverse()
        df = pd.DataFrame(records)
        out_path = Path(target_path).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out_path, index=False)
        logger.info("Exported %d records (%s) to %s", len(df), table, out_path)
        return out_path

    def delete_historical_data(self, confirm: bool = False) -> int:
        """Delete historical records from accelerometer and monitoring tables.

        Never runs on application exit; requires manual user invocation.
        """
        if not confirm:
            raise PermissionError("Explicit confirmation required to delete historical data.")

        session = get_session()
        try:
            accel_deleted = session.query(AccelerometerReading).delete()
            mon_deleted = session.query(MonitoringReading).delete()
            session.commit()
            total_deleted = accel_deleted + mon_deleted
            logger.warning(
                "USER ACTION: Deleted %d accelerometer and %d monitoring records from database.",
                accel_deleted,
                mon_deleted,
            )
            return total_deleted
        except Exception as e:
            session.rollback()
            logger.error("Failed to delete historical records: %s", e)
            raise e
        finally:
            session.close()
