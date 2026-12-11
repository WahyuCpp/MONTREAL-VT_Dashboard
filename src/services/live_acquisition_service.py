"""ESP32 serial live acquisition service coordinating background serial reads and MonitoringService."""
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

from config.main_config import (
    DEFAULT_SAMPLING_RATE,
    SERIAL_BAUD_RATE,
    SERIAL_PORT,
    SERIAL_SAMPLING_RATE,
)
from src.acquisition.future_live_source import ESP32LiveSource
from src.services.monitoring_service import MonitoringService
from src.utils.logger import get_logger

logger = get_logger("live_acquisition_service", "acquisition.log")


class LiveAcquisitionService:
    """Manages non-blocking background ESP32 serial acquisition feeding MonitoringService."""

    def __init__(self, monitoring_service: MonitoringService):
        self.monitoring_service = monitoring_service
        self.source: Optional[ESP32LiveSource] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.RLock()

        self.port: str = SERIAL_PORT
        self.baud_rate: int = SERIAL_BAUD_RATE
        self.sampling_rate: float = SERIAL_SAMPLING_RATE or DEFAULT_SAMPLING_RATE
        self.last_error: Optional[str] = None

    def configure(
        self,
        port: Optional[str] = None,
        baud_rate: Optional[int] = None,
        sampling_rate: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Update serial port, baud rate, and nominal sampling rate configuration."""
        with self._lock:
            if port is not None:
                self.port = port.strip()
            if baud_rate is not None:
                parsed_baud = int(baud_rate)
                if parsed_baud <= 0:
                    raise ValueError("Baud rate must be positive.")
                self.baud_rate = parsed_baud
            if sampling_rate is not None:
                parsed_fs = float(sampling_rate)
                if parsed_fs <= 0:
                    raise ValueError("Sampling rate must be positive.")
                self.sampling_rate = parsed_fs
            return self.get_status()

    def start(
        self,
        port: Optional[str] = None,
        baud_rate: Optional[int] = None,
        sampling_rate: Optional[float] = None,
        serial_factory: Optional[Callable[..., Any]] = None,
    ) -> Tuple[bool, Optional[str]]:
        """Validate serial configuration, open the port, and start the reader thread."""
        with self._lock:
            self.stop()
            try:
                self.configure(port=port, baud_rate=baud_rate, sampling_rate=sampling_rate)
            except ValueError as exc:
                self.last_error = str(exc)
                return False, self.last_error

            if not self.port:
                self.last_error = "Serial port must be selected before starting live acquisition."
                return False, self.last_error

            self.last_error = None
            self.monitoring_service.sampling_rate = self.sampling_rate
            self.monitoring_service.reset_buffers()

            source = ESP32LiveSource(
                port=self.port,
                baud_rate=self.baud_rate,
                sampling_rate=self.sampling_rate,
                serial_factory=serial_factory,
            )
            try:
                source.start()
            except Exception as exc:
                self.source = source
                self.last_error = source.last_error or str(exc)
                return False, self.last_error

            self.source = source
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_live_loop, daemon=True)
            self._thread.start()
            logger.info("LiveAcquisitionService started on %s @ %d baud.", self.port, self.baud_rate)
            return True, None

    def pause(self) -> None:
        with self._lock:
            if self.source:
                self.source.pause()

    def resume(self) -> None:
        with self._lock:
            if self.source:
                self.source.resume()

    def stop(self) -> None:
        with self._lock:
            self._stop_event.set()
            if self.source:
                self.source.stop()
            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=1.5)
            self._thread = None

    def reset(self) -> None:
        with self._lock:
            if self.source:
                self.source.reset_counters()
            self.monitoring_service.reset_buffers()

    def _run_live_loop(self) -> None:
        """Background thread draining serial batches into MonitoringService."""
        while not self._stop_event.is_set():
            src = self.source
            if src is None or not src.is_running:
                break

            samples = src.read_batch(max_samples=100)
            if samples:
                self.monitoring_service.ingest_batch(samples, fs=src.get_sampling_rate())
            else:
                time.sleep(0.01)

    def get_status(self) -> Dict[str, Any]:
        """Return current live acquisition connection, configuration, and telemetry metrics."""
        with self._lock:
            if self.source is None:
                return {
                    "source_type": "ESP32LiveSource (serial)",
                    "port": self.port,
                    "baud_rate": self.baud_rate,
                    "is_configured": bool(self.port),
                    "is_connected": False,
                    "is_running": False,
                    "is_paused": False,
                    "connection_state": "error" if self.last_error else "disconnected",
                    "sampling_rate_hz": self.sampling_rate,
                    "samples_emitted": 0,
                    "malformed_packets": 0,
                    "dropped_samples": 0,
                    "reconnect_attempts": 0,
                    "last_error": self.last_error,
                    "last_sample_timestamp": None,
                }
            status = self.source.get_status()
            if self.last_error and not status.get("last_error"):
                status["last_error"] = self.last_error
            return status
