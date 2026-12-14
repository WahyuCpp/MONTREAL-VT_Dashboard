"""Integration tests for FastAPI endpoints, machine config APIs, and live packet contents."""
import asyncio
from copy import deepcopy

import pytest

from app import (
    app,
    get_latest_data_packet,
    get_machine_config,
    get_system_status,
    monitoring_service,
    preview_machine_calculations,
    update_machine_config,
)
from fastapi import Request


class DummyRequest:
    """Mock FastAPI request providing .json() method."""
    def __init__(self, data):
        self._data = data

    async def json(self):
        return self._data


@pytest.mark.anyio
async def test_get_machine_config_endpoint():
    """Verify GET /api/config/machine returns configuration and calculated frequencies."""
    resp = await get_machine_config()
    assert "config" in resp
    assert "calculations" in resp
    cfg = resp["config"]
    assert "machine_id" in cfg
    assert "bearing" in cfg
    calcs = resp["calculations"]
    assert "operating_rpm" in calcs
    assert "bpfo" in calcs
    assert "bpfi" in calcs
    assert "shaft_frequency_hz" in calcs


@pytest.mark.anyio
async def test_preview_machine_calculations_endpoint():
    """Verify POST /api/config/machine/calculate computes preview frequencies without saving."""
    payload = {
        "machine_id": "TEST_MOTOR",
        "rated_speed_rpm": 1800.0,
        "actual_speed_rpm": 1780.0,
        "supply_frequency_hz": 60.0,
        "number_of_poles": 4,
        "bearing": {
            "model": "6205",
            "use_manual_frequencies": False,
            "number_of_rolling_elements": 9,
            "ball_diameter": 7.94,
            "pitch_diameter": 39.04,
            "contact_angle_deg": 0.0,
        }
    }
    req = DummyRequest(payload)
    res = await preview_machine_calculations(req)
    assert res["valid"] is True
    calcs = res["calculations"]
    assert calcs["operating_rpm"] == 1780.0
    assert calcs["speed_source"] == "Actual Operating Speed"
    assert calcs["synchronous_speed_rpm"] == 1800.0


@pytest.mark.anyio
async def test_update_machine_config_endpoint(tmp_path, monkeypatch):
    """Verify POST /api/config/machine validates and updates active machine configuration."""
    manager = monitoring_service.config_manager
    original_config = deepcopy(manager.config)
    monkeypatch.setattr(manager, "storage_path", tmp_path / "active_machine_config.json")
    valid_payload = {
        "machine_id": "MOTOR_MODIFIED",
        "machine_name": "Test Bench Benchmarking",
        "rated_speed_rpm": 1450.0,
        "actual_speed_rpm": 1440.0,
        "rated_power_kw": 1.1,
        "supply_frequency_hz": 50.0,
        "number_of_poles": 4,
        "rated_current_a": 4.5,
        "bearing": {
            "model": "6206",
            "use_manual_frequencies": False,
            "number_of_rolling_elements": 9,
            "ball_diameter": 9.53,
            "pitch_diameter": 46.0,
            "contact_angle_deg": 0.0,
            "envelope_filter_low_hz": 180.0,
            "envelope_filter_high_hz": 430.0,
        }
    }
    try:
        req = DummyRequest(valid_payload)
        res = await update_machine_config(req)
        assert res["success"] is True
        assert res["config"]["machine_id"] == "MOTOR_MODIFIED"
        assert res["calculations"]["operating_rpm"] == 1440.0
        assert res["config"]["bearing"]["envelope_filter_low_hz"] == 180.0
        assert monitoring_service.config_manager.get_bearing_config_for_dsp()["filter_band"] == (180.0, 430.0)
    finally:
        manager.config = original_config


@pytest.mark.anyio
async def test_get_latest_data_packet_includes_envelope_analysis():
    """Verify GET /api/data/latest produces complete envelope demodulation fields."""
    packet = await get_latest_data_packet()
    assert "status" in packet
    assert "has_measurements" in packet
    assert "bearing_envelope_analysis" in packet
    assert "bearing_frequencies" in packet
    assert "fault_analysis" in packet
    assert "latest_readings" in packet
    assert "rms" in packet

