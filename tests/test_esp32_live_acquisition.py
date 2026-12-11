"""Focused unit and API tests for ESP32 serial live acquisition using mocked serial I/O."""
import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from serial import SerialException

import app as app_module
from src.acquisition import future_live_source as live_mod
from src.acquisition.future_live_source import ESP32LiveSource
from src.services.live_acquisition_service import LiveAcquisitionService
from src.services.monitoring_service import MonitoringService


class FakeSerial:
    """In-memory mock replacement for serial.Serial."""

    def __init__(self, lines=None, fail_open=False, fail_after_reads=None):
        self._lines = list(lines or [])
        self._fail_open = fail_open
        self._fail_after_reads = fail_after_reads
        self.read_calls = 0
        self.is_open = True
        self.closed = False
        self.open_kwargs = None

    @property
    def in_waiting(self) -> int:
        return len(self._lines)

    def readline(self) -> bytes:
        self.read_calls += 1
        if self._fail_after_reads is not None and self.read_calls > self._fail_after_reads:
            raise SerialException("Simulated USB serial disconnect")
        if self._lines:
            item = self._lines.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return b""

    def close(self) -> None:
        self.is_open = False
        self.closed = True


def _make_factory(instances):
    def _factory(**kwargs):
        if not instances:
            raise SerialException("No fake serial instance left")
        inst = instances.pop(0)
        inst.open_kwargs = kwargs
        if inst._fail_open:
            raise SerialException(f"Cannot open {kwargs.get('port')}")
        return inst

    return _factory


def test_valid_ndjson_samples_and_event_lines():
    """Verify valid NDJSON lines map to the project sample contract and ignore device events."""
    fake = FakeSerial(
        lines=[
            b'{"event":"ready","baud":115200,"ts_ms":10}\n',
            b'{"x":0.125,"y":-0.25,"z":9.81,"current":0.48,"temperature":44.5,"rpm":1440.0,"ts_ms":20}\n',
            b'{"x":0.05,"y":0.02,"z":9.80,"rpm":null}\n',
        ]
    )
    src = ESP32LiveSource(
        port="COM_TEST",
        baud_rate=115200,
        sampling_rate=1500.0,
        serial_factory=_make_factory([fake]),
    )
    src.start()

    assert fake.open_kwargs == {"port": "COM_TEST", "baudrate": 115200, "timeout": 0.1}
    assert src.is_connected is True
    assert src.connection_state == "connected"

    # Event line is ignored without counting as malformed
    assert src.read_sample() is None
    assert src.malformed_packets == 0

    s1 = src.read_sample()
    assert s1 is not None
    assert s1["source_file"] == "ESP32_SERIAL_COM_TEST"
    assert s1["x"] == 0.125
    assert s1["y"] == -0.25
    assert s1["z"] == 9.81
    assert s1["current"] == 0.48
    assert s1["temperature"] == 44.5
    assert s1["rpm"] == 1440.0
    assert s1["fault_label"] == "LIVE"
    assert isinstance(s1["timestamp"], str) and len(s1["timestamp"]) >= 19

    s2 = src.read_sample()
    assert s2 is not None
    assert s2["current"] == 0.0
    assert s2["temperature"] == 0.0
    assert s2["rpm"] is None
    assert src.samples_emitted == 2
    assert src.malformed_packets == 0

    src.stop()
    assert fake.closed is True
    assert src.connection_state == "disconnected"


def test_malformed_and_incomplete_serial_input():
    """Verify corrupt JSON, missing axes, non-finite values, and partial lines are rejected safely."""
    fake = FakeSerial(
        lines=[
            b"{broken json\n",
            b'{"x":0.1,"y":0.2}\n',
            b'{"x":NaN,"y":0.0,"z":9.81}\n',
            b'{"x":true,"y":0.0,"z":9.81}\n',
            b'{"x":0.1,"y":0.2,"z":9.81,"rpm":-5}\n',
            b'{"x":0.1,"y":0.2,"z":9.81',  # incomplete line without newline
            b'{"x":0.3,"y":0.4,"z":9.82}\n',
        ]
    )
    src = ESP32LiveSource(port="COM_TEST", serial_factory=_make_factory([fake]))
    src.start()

    for _ in range(6):
        assert src.read_sample() is None

    assert src.malformed_packets == 6
    assert src.samples_emitted == 0
    assert src.last_error is not None

    valid = src.read_sample()
    assert valid is not None
    assert valid["x"] == 0.3
    assert src.samples_emitted == 1
    src.stop()


def test_requires_port_and_surfaces_open_errors_without_fallback():
    """Verify missing port or failed open raises explicit error and never falls back to mock data."""
    src_no_port = ESP32LiveSource(port="", serial_factory=_make_factory([]))
    with pytest.raises(ValueError, match="Serial port is required"):
        src_no_port.start()
    assert src_no_port.connection_state == "error"
    assert src_no_port.read_sample() is None

    failing_fake = FakeSerial(fail_open=True)
    src_bad_port = ESP32LiveSource(port="COM_MISSING", serial_factory=_make_factory([failing_fake]))
    with pytest.raises(SerialException):
        src_bad_port.start()
    assert src_bad_port.is_connected is False
    assert src_bad_port.connection_state == "error"
    assert "COM_MISSING" in (src_bad_port.last_error or "")
    assert src_bad_port.read_sample() is None


def test_disconnect_and_reconnect_recovery():
    """Verify serial disconnect marks reconnecting state and recovers when port returns."""
    first = FakeSerial(
        lines=[b'{"x":0.1,"y":0.2,"z":9.81}\n'],
        fail_after_reads=1,
    )
    second = FakeSerial(
        lines=[b'{"x":0.9,"y":0.1,"z":9.80}\n'],
    )
    src = ESP32LiveSource(
        port="COM_USB",
        reconnect_interval_sec=0.0,
        auto_reconnect=True,
        serial_factory=_make_factory([first, second]),
    )
    src.start()

    s1 = src.read_sample()
    assert s1 is not None and s1["x"] == 0.1

    # Second read triggers SerialException disconnect
    assert src.read_sample() is None
    assert first.closed is True
    assert src.is_connected is False
    assert src.connection_state == "reconnecting"

    # Next read reconnects using second FakeSerial instance
    s2 = src.read_sample()
    assert s2 is not None and s2["x"] == 0.9
    assert src.is_connected is True
    assert src.connection_state == "connected"
    assert src.reconnect_attempts == 1
    src.stop()


def test_pause_resume_and_live_service_feeds_monitoring_pipeline():
    """Verify pause drops live lines cleanly and LiveAcquisitionService feeds MonitoringService."""
    lines = [
        f'{{"x":{0.1 * (i % 5):.3f},"y":0.02,"z":9.81,"current":0.45,"temperature":42.0,"rpm":1450.0}}\n'.encode("utf-8")
        for i in range(25)
    ]
    fake = FakeSerial(lines=lines)
    ms = MonitoringService()
    ms.reset_buffers()
    live = LiveAcquisitionService(monitoring_service=ms)

    ok, err = live.start(
        port="COM_LIVE",
        baud_rate=230400,
        sampling_rate=1000.0,
        serial_factory=_make_factory([fake]),
    )
    assert ok is True and err is None

    deadline = time.monotonic() + 2.0
    while ms.total_samples_ingested < 25 and time.monotonic() < deadline:
        time.sleep(0.02)

    assert ms.total_samples_ingested == 25
    packet = ms.process_latest()
    assert packet["status"] == "Ready"
    assert packet["analysis_ready"] is True
    assert packet["sampling_rate"] == 1000.0
    assert packet["latest_readings"]["true_label"] == "LIVE"

    # Pause should discard incoming samples without closing connection
    live.pause()
    assert live.get_status()["is_paused"] is True
    fake._lines.append(b'{"x":5.5,"y":5.5,"z":9.81}\n')
    time.sleep(0.05)
    assert ms.total_samples_ingested == 25

    live.resume()
    fake._lines.append(b'{"x":0.33,"y":0.01,"z":9.81}\n')
    deadline = time.monotonic() + 1.0
    while ms.total_samples_ingested < 26 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert ms.total_samples_ingested == 26

    live.stop()
    assert fake.closed is True
    ms.shutdown()


@pytest.mark.anyio
async def test_live_api_endpoints_and_no_fallback(monkeypatch):
    """Verify live API endpoints list ports, reject failed connections, and never fall back to CSV."""
    monkeypatch.setattr(
        live_mod.list_ports,
        "comports",
        lambda: [SimpleNamespace(device="COM7", description="USB-Enhanced-SERIAL CH343", hwid="USB\\VID_1A86")],
    )

    ports_resp = await app_module.get_live_serial_ports()
    assert ports_resp["ports"][0]["device"] == "COM7"
    assert 115200 in ports_resp["baud_rates"]

    # Switching to live mode stops replay and clears buffers
    switch_resp = await app_module.control_source(app_module.SourceControlRequest(source="live"))
    assert switch_resp["active_source"] == "live"
    assert switch_resp["replay"]["is_running"] is False

    # Missing port returns HTTP 400 and does NOT start CSV or mock data
    with pytest.raises(HTTPException) as exc_info:
        await app_module.control_live_acquisition(
            app_module.LiveControlRequest(action="start", port="", baud_rate=115200)
        )
    assert exc_info.value.status_code == 400
    assert app_module.replay_service.get_status()["is_running"] is False
    assert app_module.monitoring_service.total_samples_ingested == 0

    # Mocked serial connection through /api/control/live
    fake = FakeSerial(
        lines=[b'{"x":0.21,"y":-0.11,"z":9.81,"current":0.43,"temperature":41.0,"rpm":1450.0}\n']
    )
    monkeypatch.setattr(live_mod.serial, "Serial", _make_factory([fake]))

    start_resp = await app_module.control_live_acquisition(
        app_module.LiveControlRequest(action="start", port="COM7", baud_rate=115200, sampling_rate=1500.0)
    )
    assert start_resp["success"] is True
    assert start_resp["status"]["port"] == "COM7"

    deadline = time.monotonic() + 1.5
    while app_module.monitoring_service.total_samples_ingested < 1 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert app_module.monitoring_service.total_samples_ingested >= 1

    status_resp = await app_module.get_live_status()
    assert status_resp["active_source"] == "live"
    assert status_resp["is_connected"] is True

    await app_module.control_live_acquisition(app_module.LiveControlRequest(action="stop"))
    await app_module.control_source(app_module.SourceControlRequest(source="csv"))
    assert app_module.active_source_mode == "csv"
