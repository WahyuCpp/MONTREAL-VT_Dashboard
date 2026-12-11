"""Live hardware serial acquisition source for ESP32-S3 telemetry streams."""
from datetime import datetime
import json
import math
import threading
import time
from typing import Any, Callable, Dict, List, Optional

import serial
from serial import SerialException
from serial.tools import list_ports

from config.main_config import (
    DEFAULT_SAMPLING_RATE,
    MACHINE_CONFIG,
    SERIAL_BAUD_RATE,
    SERIAL_PORT,
)
from src.acquisition.base_source import DataSource
from src.utils.logger import get_logger

logger = get_logger("future_live_source", "acquisition.log")


def list_available_serial_ports() -> List[Dict[str, str]]:
    """Enumerate available serial ports on the host machine."""
    ports: List[Dict[str, str]] = []
    try:
        for port_info in sorted(list_ports.comports(), key=lambda p: p.device or ""):
            ports.append(
                {
                    "device": str(port_info.device),
                    "description": str(port_info.description or port_info.device),
                    "hwid": str(port_info.hwid or ""),
                }
            )
    except Exception as exc:
        logger.warning("Failed to enumerate serial ports: %s", exc)
    return ports


def _parse_finite_float(value: Any) -> Optional[float]:
    """Convert value to a finite float, rejecting booleans, NaN, Inf, and None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


class ESP32LiveSource(DataSource):
    """Real-time ESP32-S3 serial acquisition source reading NDJSON telemetry lines.

    Expected serial line format (one UTF-8 JSON object per line):
        {"x": 0.12, "y": -0.04, "z": 9.81, "current": 0.45, "temperature": 43.2, "rpm": 1450.0}
    """

    def __init__(
        self,
        port: Optional[str] = None,
        baud_rate: int = SERIAL_BAUD_RATE,
        sampling_rate: float = DEFAULT_SAMPLING_RATE,
        machine_id: Optional[str] = None,
        serial_timeout: float = 0.1,
        reconnect_interval_sec: float = 2.0,
        auto_reconnect: bool = True,
        serial_factory: Optional[Callable[..., Any]] = None,
    ):
        self.port = (port if port is not None else SERIAL_PORT).strip()
        self.baud_rate = int(baud_rate)
        if self.baud_rate <= 0:
            raise ValueError(f"Baud rate must be positive, got {self.baud_rate}")

        self.sampling_rate = float(sampling_rate)
        if self.sampling_rate <= 0:
            raise ValueError(f"Sampling rate must be positive, got {self.sampling_rate}")

        self.machine_id = machine_id or MACHINE_CONFIG["machine_id"]
        self.serial_timeout = float(serial_timeout)
        self.reconnect_interval_sec = float(reconnect_interval_sec)
        self.auto_reconnect = bool(auto_reconnect)
        self._serial_factory = serial_factory or serial.Serial

        self._serial: Optional[Any] = None
        self._lock = threading.RLock()

        self.is_running = False
        self.is_paused = False
        self.is_connected = False
        self.connection_state = "disconnected"
        self.last_error: Optional[str] = None

        self.samples_emitted = 0
        self.malformed_packets = 0
        self.dropped_samples = 0
        self.reconnect_attempts = 0
        self.last_sample_timestamp: Optional[str] = None
        self._last_reconnect_attempt_at = 0.0

    def _open_serial(self) -> None:
        """Open the underlying serial port handle."""
        if not self.port:
            raise ValueError("Serial port is required before starting ESP32 live acquisition.")

        self._close_serial()
        self._serial = self._serial_factory(
            port=self.port,
            baudrate=self.baud_rate,
            timeout=self.serial_timeout,
        )
        self.is_connected = True
        self.connection_state = "connected"
        self.last_error = None

    def _close_serial(self) -> None:
        """Close the serial handle safely if open."""
        ser = self._serial
        self._serial = None
        self.is_connected = False
        if ser is not None:
            try:
                if getattr(ser, "is_open", True):
                    ser.close()
            except Exception as exc:
                logger.debug("Ignoring error while closing serial port %s: %s", self.port, exc)

    def start(self) -> None:
        """Open the configured serial port and begin acquisition."""
        with self._lock:
            self.connection_state = "connecting"
            self.last_error = None
            try:
                self._open_serial()
            except Exception as exc:
                self.is_running = False
                self.is_connected = False
                self.connection_state = "error"
                self.last_error = f"Failed to open serial port '{self.port}' at {self.baud_rate} baud: {exc}"
                logger.error(self.last_error)
                raise

            self.is_running = True
            self.is_paused = False
            logger.info(
                "Started ESP32LiveSource on %s (%d baud, nominal fs=%.1f Hz)",
                self.port,
                self.baud_rate,
                self.sampling_rate,
            )

    def stop(self) -> None:
        """Stop acquisition and close the serial port."""
        with self._lock:
            self.is_running = False
            self.is_paused = False
            self._close_serial()
            self.connection_state = "disconnected"
            logger.info("Stopped ESP32LiveSource on %s", self.port or "<unconfigured>")

    def pause(self) -> None:
        with self._lock:
            self.is_paused = True

    def resume(self) -> None:
        with self._lock:
            self.is_paused = False

    def reset_counters(self) -> None:
        with self._lock:
            self.samples_emitted = 0
            self.malformed_packets = 0
            self.dropped_samples = 0
            self.reconnect_attempts = 0
            self.last_sample_timestamp = None

    def _attempt_reconnect(self) -> bool:
        """Try reconnecting after a serial disconnect when auto_reconnect is enabled."""
        if not self.auto_reconnect:
            self.connection_state = "error"
            return False

        now = time.monotonic()
        if (now - self._last_reconnect_attempt_at) < self.reconnect_interval_sec:
            return False

        self._last_reconnect_attempt_at = now
        self.reconnect_attempts += 1
        self.connection_state = "reconnecting"
        try:
            self._open_serial()
            logger.info("Reconnected ESP32LiveSource on %s (attempt %d)", self.port, self.reconnect_attempts)
            return True
        except Exception as exc:
            self.is_connected = False
            self.connection_state = "reconnecting"
            self.last_error = f"Reconnect failed on '{self.port}': {exc}"
            logger.warning(self.last_error)
            return False

    def _parse_serial_line(self, raw_line: bytes | str) -> Optional[Dict[str, Any]]:
        """Decode and validate one NDJSON telemetry line into the project sample schema."""
        if isinstance(raw_line, (bytes, bytearray)):
            text = raw_line.decode("utf-8", errors="replace").strip()
        else:
            text = str(raw_line).strip()

        if not text:
            return None

        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            self.malformed_packets += 1
            self.last_error = f"Malformed JSON packet: {exc.msg}"
            logger.warning("Malformed JSON from %s: %r", self.port, text[:120])
            return None

        if not isinstance(payload, dict):
            self.malformed_packets += 1
            self.last_error = "Malformed serial packet: JSON root must be an object."
            logger.warning("Non-object JSON from %s: %r", self.port, text[:120])
            return None

        # Non-telemetry device events (e.g. {"event": "ready"}) are handled cleanly
        if "event" in payload and not all(axis in payload for axis in ("x", "y", "z")):
            event_name = str(payload.get("event", "")).lower()
            if event_name == "error":
                self.last_error = f"ESP32 firmware error: {payload.get('message', 'unknown error')}"
                logger.error(self.last_error)
            else:
                logger.info("ESP32 event [%s]: %s", self.port, payload)
            return None

        x_val = _parse_finite_float(payload.get("x"))
        y_val = _parse_finite_float(payload.get("y"))
        z_val = _parse_finite_float(payload.get("z"))
        if x_val is None or y_val is None or z_val is None:
            self.malformed_packets += 1
            self.last_error = "Malformed telemetry packet: valid finite numeric x, y, z fields required."
            logger.warning("Invalid x/y/z fields from %s: %r", self.port, text[:120])
            return None

        # Validate optional sensor channels
        if "current" in payload and payload["current"] is not None:
            current_val = _parse_finite_float(payload["current"])
            if current_val is None:
                self.malformed_packets += 1
                self.last_error = "Malformed telemetry packet: invalid 'current' value."
                return None
        else:
            current_val = 0.0

        if "temperature" in payload and payload["temperature"] is not None:
            temp_val = _parse_finite_float(payload["temperature"])
            if temp_val is None:
                self.malformed_packets += 1
                self.last_error = "Malformed telemetry packet: invalid 'temperature' value."
                return None
        else:
            temp_val = 0.0

        if "rpm" in payload and payload["rpm"] is not None:
            rpm_val = _parse_finite_float(payload["rpm"])
            if rpm_val is None or rpm_val < 0.0:
                self.malformed_packets += 1
                self.last_error = "Malformed telemetry packet: invalid 'rpm' value."
                return None
        else:
            rpm_val = None

        raw_ts = payload.get("timestamp")
        if isinstance(raw_ts, str) and raw_ts.strip():
            ts_str = raw_ts.strip()
        else:
            ts_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]

        self.samples_emitted += 1
        self.last_sample_timestamp = ts_str

        return {
            "source_file": f"ESP32_SERIAL_{self.port}",
            "machine_id": self.machine_id,
            "timestamp": ts_str,
            "x": x_val,
            "y": y_val,
            "z": z_val,
            "current": current_val,
            "temperature": temp_val,
            "rpm": rpm_val,
            "fault_label": "LIVE",
        }

    def read_sample(self) -> Optional[Dict[str, Any]]:
        """Read and validate one telemetry sample line from the serial port."""
        with self._lock:
            if not self.is_running:
                return None

            if self._serial is None:
                if not self._attempt_reconnect():
                    return None

            ser = self._serial

        try:
            raw_line = ser.readline()
        except (SerialException, OSError, ValueError) as exc:
            with self._lock:
                self._close_serial()
                self.connection_state = "reconnecting" if self.auto_reconnect else "error"
                self.last_error = f"Serial read error on '{self.port}': {exc}"
                logger.warning(self.last_error)
            return None

        if not raw_line:
            return None

        # Reject incomplete line fragments that do not end with a newline when timeout expired
        if isinstance(raw_line, (bytes, bytearray)) and not raw_line.endswith((b"\n", b"\r")):
            with self._lock:
                self.malformed_packets += 1
                self.last_error = "Incomplete serial line received before read timeout."
            return None
        if isinstance(raw_line, str) and not raw_line.endswith(("\n", "\r")):
            with self._lock:
                self.malformed_packets += 1
                self.last_error = "Incomplete serial line received before read timeout."
            return None

        with self._lock:
            if self.is_paused:
                return None
            return self._parse_serial_line(raw_line)

    def read_batch(self, max_samples: int = 100) -> List[Dict[str, Any]]:
        """Read available serial telemetry samples up to max_samples without stalling."""
        batch: List[Dict[str, Any]] = []
        for idx in range(max_samples):
            if idx > 0:
                with self._lock:
                    ser = self._serial
                    if ser is None:
                        break
                    in_waiting = getattr(ser, "in_waiting", None)
                    if isinstance(in_waiting, int) and in_waiting <= 0:
                        break

            sample = self.read_sample()
            if sample is None:
                break
            batch.append(sample)
        return batch

    def get_sampling_rate(self) -> float:
        return self.sampling_rate

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "source_type": "ESP32LiveSource (serial)",
                "port": self.port,
                "baud_rate": self.baud_rate,
                "is_configured": bool(self.port),
                "is_connected": self.is_connected,
                "is_running": self.is_running,
                "is_paused": self.is_paused,
                "connection_state": self.connection_state,
                "sampling_rate_hz": self.sampling_rate,
                "samples_emitted": self.samples_emitted,
                "malformed_packets": self.malformed_packets,
                "dropped_samples": self.dropped_samples,
                "reconnect_attempts": self.reconnect_attempts,
                "last_error": self.last_error,
                "last_sample_timestamp": self.last_sample_timestamp,
            }
