"""Shared modular utilities for MONTREAL-VT Monitoring Technical Documentation.

Provides reusable data retrieval, validation, sampling/timestamp analysis,
DSP benchmarking, statistical profiling, and Matplotlib visualization helpers
for notebooks 01 through 07 in ``documentation/docs_monitoring/``.
"""
from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import signal as sp_signal

# Resolve repository root regardless of whether notebook CWD is repo root or docs_monitoring
THIS_DIR = Path(__file__).resolve().parent
REPO_ROOT = THIS_DIR.parent.parent

DATA_DIR = REPO_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
CLEANED_DATA_DIR = DATA_DIR / "cleaned_data"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
LOGS_DIR = REPO_ROOT / "logs"
EXPORT_CSV_PATH = DATA_DIR / "MONTREAL_VT_export.csv"
FALLBACK_DB_PATH = DATA_DIR / "MONTREAL_VT_fallback.db"


# ---------------------------------------------------------------------------
# 1. Data Retrieval
# ---------------------------------------------------------------------------

def load_csv_dataset(
    relative_path: str | Path,
    nrows: Optional[int] = None,
) -> pd.DataFrame:
    """Load a CSV dataset relative to the repository root or as an absolute path."""
    path = Path(relative_path)
    if not path.is_absolute():
        path = REPO_ROOT / path
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}")
    return pd.read_csv(path, nrows=nrows)


def list_monitoring_datasets() -> pd.DataFrame:
    """Inventory available raw, cleaned, and processed CSV datasets in the repository."""
    rows: List[Dict[str, Any]] = []
    for stage, base_dir in [
        ("raw", RAW_DATA_DIR),
        ("cleaned", CLEANED_DATA_DIR),
        ("processed", PROCESSED_DATA_DIR),
    ]:
        if not base_dir.exists():
            continue
        for csv_path in sorted(base_dir.rglob("*.csv")):
            try:
                sample_df = pd.read_csv(csv_path, nrows=5)
                with open(csv_path, "rb") as f:
                    n_rows = max(0, sum(1 for _ in f) - 1)
                rows.append(
                    {
                        "stage": stage,
                        "condition": csv_path.parent.name if stage != "raw" else "raw",
                        "file_name": csv_path.name,
                        "rel_path": str(csv_path.relative_to(REPO_ROOT)).replace("\\", "/"),
                        "rows": n_rows,
                        "columns": list(sample_df.columns),
                        "size_kb": round(csv_path.stat().st_size / 1024.0, 1),
                    }
                )
            except Exception as exc:
                rows.append(
                    {
                        "stage": stage,
                        "condition": csv_path.parent.name,
                        "file_name": csv_path.name,
                        "rel_path": str(csv_path.relative_to(REPO_ROOT)).replace("\\", "/"),
                        "rows": -1,
                        "columns": [],
                        "size_kb": round(csv_path.stat().st_size / 1024.0, 1),
                        "error": str(exc),
                    }
                )
    return pd.DataFrame(rows)


def load_export_csv(nrows: Optional[int] = None) -> Optional[pd.DataFrame]:
    """Load ``data/MONTREAL_VT_export.csv`` if present."""
    if not EXPORT_CSV_PATH.exists():
        return None
    return pd.read_csv(EXPORT_CSV_PATH, nrows=nrows)


def inspect_sqlite_fallback(limit: int = 2000) -> Dict[str, Any]:
    """Read-only inspection of ``data/MONTREAL_VT_fallback.db``."""
    if not FALLBACK_DB_PATH.exists():
        return {"exists": False, "path": str(FALLBACK_DB_PATH)}

    conn = sqlite3.connect(f"file:{FALLBACK_DB_PATH}?mode=ro", uri=True)
    try:
        cur = conn.cursor()
        tables = [
            r[0]
            for r in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        max_ids: Dict[str, Optional[int]] = {}
        for tbl in tables:
            try:
                max_ids[tbl] = cur.execute(f"SELECT MAX(id) FROM {tbl}").fetchone()[0]
            except Exception:
                max_ids[tbl] = None

        accel_df = pd.read_sql_query(
            f"SELECT id, machine_id, source_file, timestamp, x, y, z, fault_label, created_at "
            f"FROM accelerometer_readings ORDER BY id DESC LIMIT {int(limit)}",
            conn,
        )
        mon_df = pd.read_sql_query(
            f"SELECT id, machine_id, source_file, timestamp, current, temperature, fault_label, created_at "
            f"FROM monitoring_readings ORDER BY id DESC LIMIT {int(limit)}",
            conn,
        )
        return {
            "exists": True,
            "path": str(FALLBACK_DB_PATH),
            "size_mb": round(FALLBACK_DB_PATH.stat().st_size / (1024.0 * 1024.0), 2),
            "tables": tables,
            "max_ids": max_ids,
            "accel_sample": accel_df,
            "monitoring_sample": mon_df,
        }
    finally:
        conn.close()


def parse_log_events(log_filename: str, max_lines: Optional[int] = None) -> pd.DataFrame:
    """Parse structured log lines from ``logs/<log_filename>``."""
    log_path = LOGS_DIR / log_filename
    if not log_path.exists():
        return pd.DataFrame(columns=["timestamp", "level", "logger", "message"])

    pattern = re.compile(
        r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \[(\w+)\] ([^:]+): (.*)$"
    )
    records: List[Dict[str, str]] = []
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        for idx, line in enumerate(f):
            if max_lines is not None and idx >= max_lines:
                break
            m = pattern.match(line.strip())
            if m:
                records.append(
                    {
                        "timestamp": m.group(1),
                        "level": m.group(2),
                        "logger": m.group(3),
                        "message": m.group(4),
                    }
                )
    df = pd.DataFrame(records)
    if not df.empty:
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    return df


# ---------------------------------------------------------------------------
# 2. Data Validation & Sensor Statistics
# ---------------------------------------------------------------------------

def validate_sensor_dataframe(
    df: pd.DataFrame,
    numeric_cols: Optional[List[str]] = None,
    bounds: Optional[Dict[str, Tuple[float, float]]] = None,
) -> pd.DataFrame:
    """Compute missingness, non-finite counts, and physical-range validity per channel."""
    if numeric_cols is None:
        numeric_cols = [c for c in ["x", "y", "z", "current", "temperature", "rpm"] if c in df.columns]
    if bounds is None:
        # Conservative physical/hardware bounds from ADXL345 (+/-16g ~ 156.96 m/s^2),
        # SCT-013-005 (0..16.5 A peak/RMS), DS18B20 (-55..125 C), Tachometer (0..10000 RPM)
        bounds = {
            "x": (-157.0, 157.0),
            "y": (-157.0, 157.0),
            "z": (-157.0, 157.0),
            "current": (0.0, 20.0),
            "temperature": (-55.0, 125.0),
            "rpm": (0.0, 10000.0),
        }

    total = len(df)
    summary: List[Dict[str, Any]] = []
    for col in numeric_cols:
        series = pd.to_numeric(df[col], errors="coerce")
        missing_count = int(df[col].isna().sum())
        non_finite_count = int((~np.isfinite(series.fillna(0.0))).sum())
        coerced_nan = int(series.isna().sum()) - missing_count

        lo, hi = bounds.get(col, (-np.inf, np.inf))
        valid_vals = series.dropna()
        out_of_range = int(((valid_vals < lo) | (valid_vals > hi)).sum())
        invalid_total = coerced_nan + non_finite_count + out_of_range

        summary.append(
            {
                "channel": col,
                "total_samples": total,
                "missing_count": missing_count,
                "missing_pct": round((missing_count / total) * 100.0, 4) if total else 0.0,
                "invalid_count": invalid_total,
                "invalid_pct": round((invalid_total / total) * 100.0, 4) if total else 0.0,
                "min": float(valid_vals.min()) if len(valid_vals) else np.nan,
                "max": float(valid_vals.max()) if len(valid_vals) else np.nan,
                "mean": float(valid_vals.mean()) if len(valid_vals) else np.nan,
                "std": float(valid_vals.std(ddof=1)) if len(valid_vals) > 1 else np.nan,
            }
        )
    return pd.DataFrame(summary)


# ---------------------------------------------------------------------------
# 3. Acquisition & Sampling Performance Metrics
# ---------------------------------------------------------------------------

def compute_sampling_metrics(
    df: pd.DataFrame,
    timestamp_col: str = "timestamp",
    seconds_col: Optional[str] = None,
    nominal_fs_hz: Optional[float] = None,
) -> Tuple[Dict[str, Any], np.ndarray]:
    """Compute actual sampling interval, frequency, jitter, and gap counts from timestamps."""
    if seconds_col and seconds_col in df.columns:
        t_sec = pd.to_numeric(df[seconds_col], errors="coerce").dropna().to_numpy(dtype=np.float64)
    elif timestamp_col in df.columns:
        ts = pd.to_datetime(df[timestamp_col], errors="coerce").dropna()
        t_sec = (ts - ts.iloc[0]).dt.total_seconds().to_numpy(dtype=np.float64)
    else:
        raise ValueError("Neither seconds_col nor timestamp_col found in DataFrame.")

    if len(t_sec) < 2:
        return {"error": "Insufficient timestamps (< 2)"}, np.array([])

    dt = np.diff(t_sec)
    positive_dt = dt[dt > 0]
    zero_or_neg_dt = int((dt <= 0).sum())

    median_dt = float(np.median(positive_dt)) if len(positive_dt) else np.nan
    mean_dt = float(np.mean(positive_dt)) if len(positive_dt) else np.nan
    std_dt = float(np.std(positive_dt, ddof=1)) if len(positive_dt) > 1 else 0.0

    actual_fs_mean = (1.0 / mean_dt) if mean_dt and mean_dt > 0 else np.nan
    actual_fs_median = (1.0 / median_dt) if median_dt and median_dt > 0 else np.nan

    ref_dt = (1.0 / nominal_fs_hz) if nominal_fs_hz and nominal_fs_hz > 0 else median_dt
    gap_threshold = 1.5 * ref_dt if ref_dt and np.isfinite(ref_dt) else np.inf
    gap_events = int((dt > gap_threshold).sum())

    total_duration = float(t_sec[-1] - t_sec[0])
    expected_samples = int(round(total_duration / ref_dt)) + 1 if ref_dt and ref_dt > 0 else len(t_sec)
    completeness_pct = min(100.0, (len(t_sec) / max(1, expected_samples)) * 100.0)

    metrics = {
        "sample_count": int(len(t_sec)),
        "duration_sec": round(total_duration, 6),
        "nominal_fs_hz": nominal_fs_hz,
        "actual_fs_mean_hz": round(actual_fs_mean, 3) if np.isfinite(actual_fs_mean) else np.nan,
        "actual_fs_median_hz": round(actual_fs_median, 3) if np.isfinite(actual_fs_median) else np.nan,
        "mean_dt_ms": round(mean_dt * 1000.0, 4) if np.isfinite(mean_dt) else np.nan,
        "median_dt_ms": round(median_dt * 1000.0, 4) if np.isfinite(median_dt) else np.nan,
        "jitter_std_ms": round(std_dt * 1000.0, 4),
        "max_dt_ms": round(float(np.max(dt)) * 1000.0, 4),
        "min_dt_ms": round(float(np.min(dt)) * 1000.0, 4),
        "zero_or_negative_dt_count": zero_or_neg_dt,
        "gap_events_gt_1_5x": gap_events,
        "expected_samples": expected_samples,
        "completeness_pct": round(completeness_pct, 3),
    }
    return metrics, dt


def compute_vibration_window_metrics(
    sampling_rate_hz: float,
    window_sizes: Optional[List[int]] = None,
    overlap_ratio: float = 0.0,
) -> pd.DataFrame:
    """Compute theoretical window duration, delta_f, Nyquist, and hop duration."""
    if window_sizes is None:
        window_sizes = [256, 512, 1024, 2048]
    rows = []
    nyquist = sampling_rate_hz / 2.0
    for n in window_sizes:
        dur = n / sampling_rate_hz
        df_hz = sampling_rate_hz / n
        hop_samples = int(round(n * (1.0 - overlap_ratio)))
        hop_sec = hop_samples / sampling_rate_hz
        rows.append(
            {
                "window_samples_N": n,
                "sampling_rate_hz": sampling_rate_hz,
                "nyquist_hz": round(nyquist, 2),
                "freq_resolution_hz": round(df_hz, 4),
                "window_duration_s": round(dur, 4),
                "overlap_pct": round(overlap_ratio * 100.0, 1),
                "hop_duration_s": round(hop_sec, 4),
            }
        )
    return pd.DataFrame(rows)


def benchmark_dsp_pipeline(n_iterations: int = 20, window_size: int = 1024) -> Dict[str, Any]:
    """Measure live MonitoringService.process_latest() execution latency on a real CSV window."""
    import sys
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    from src.services.monitoring_service import MonitoringService

    sample_csv = PROCESSED_DATA_DIR / "outer_bearing_fault" / "outer_01_processed.csv"
    if not sample_csv.exists():
        sample_csv = CLEANED_DATA_DIR / "healthy" / "healthy_01.csv"
    df = pd.read_csv(sample_csv, nrows=max(window_size, 1024))

    ms = MonitoringService()
    ms.reset_buffers()
    ms.set_window_size(window_size)
    samples = df.to_dict(orient="records")
    ms.ingest_batch(samples, fs=1000.0)

    latencies_ms: List[float] = []
    last_packet: Dict[str, Any] = {}
    for _ in range(n_iterations):
        t0 = time.perf_counter()
        last_packet = ms.process_latest()
        t1 = time.perf_counter()
        latencies_ms.append((t1 - t0) * 1000.0)

    ms.shutdown()
    arr = np.asarray(latencies_ms, dtype=np.float64)
    return {
        "source_file": sample_csv.name,
        "window_size": window_size,
        "iterations": n_iterations,
        "mean_ms": round(float(np.mean(arr)), 3),
        "median_ms": round(float(np.median(arr)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "max_ms": round(float(np.max(arr)), 3),
        "min_ms": round(float(np.min(arr)), 3),
        "latencies_ms": latencies_ms,
        "packet_status": last_packet.get("status"),
    }


# ---------------------------------------------------------------------------
# 4. Visualization Helpers
# ---------------------------------------------------------------------------

def plot_time_series_channels(
    df: pd.DataFrame,
    channels: List[Tuple[str, str, str]],
    title: str,
    max_points: int = 2000,
) -> plt.Figure:
    """Plot multi-channel time-series with explicit axis labels and units.

    Args:
        channels: List of (column_name, label, unit) tuples.
    """
    plot_df = df.iloc[:max_points].copy()
    x_vals = np.arange(len(plot_df))
    x_label = "Sample Index"
    if "seconds" in plot_df.columns:
        x_vals = pd.to_numeric(plot_df["seconds"], errors="coerce").to_numpy()
        x_label = "Time (s)"
    elif "timestamp" in plot_df.columns:
        ts = pd.to_datetime(plot_df["timestamp"], errors="coerce")
        if ts.notna().all():
            x_vals = (ts - ts.iloc[0]).dt.total_seconds().to_numpy()
            x_label = "Elapsed Time (s)"

    fig, axes = plt.subplots(len(channels), 1, figsize=(11, 2.6 * len(channels)), sharex=True)
    if len(channels) == 1:
        axes = [axes]

    for ax, (col, label, unit) in zip(axes, channels):
        if col in plot_df.columns:
            ax.plot(x_vals, plot_df[col], linewidth=0.9)
        ax.set_ylabel(f"{label} ({unit})")
        ax.grid(True, alpha=0.3)
    axes[-1].set_xlabel(x_label)
    fig.suptitle(title, fontsize=12, fontweight="bold")
    fig.tight_layout()
    return fig


def plot_channel_distributions(
    df: pd.DataFrame,
    channels: List[Tuple[str, str, str]],
    title: str,
) -> plt.Figure:
    """Plot histograms with mean/std annotations for selected sensor channels."""
    n = len(channels)
    fig, axes = plt.subplots(1, n, figsize=(4.2 * n, 3.6))
    if n == 1:
        axes = [axes]

    for ax, (col, label, unit) in zip(axes, channels):
        vals = pd.to_numeric(df[col], errors="coerce").dropna()
        ax.hist(vals, bins=40, alpha=0.75, edgecolor="black", linewidth=0.4)
        mu = vals.mean()
        sd = vals.std(ddof=1)
        ax.axvline(mu, color="red", linestyle="--", linewidth=1.2, label=f"Mean={mu:.3f}")
        ax.set_title(f"{label}\n(std={sd:.4f} {unit})", fontsize=10)
        ax.set_xlabel(f"{label} ({unit})")
        ax.set_ylabel("Count")
        ax.legend(fontsize=8)
        ax.grid(True, alpha=0.25)

    fig.suptitle(title, fontsize=12, fontweight="bold")
    fig.tight_layout()
    return fig
