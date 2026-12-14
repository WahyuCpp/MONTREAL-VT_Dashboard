"""Unit and integration tests for monitoring service data flow, trend buffering, and replay lifecycle."""
import pytest
import numpy as np

from src.services.monitoring_service import MonitoringService
from src.services.replay_service import ReplayService
from src.condition_monitoring.machine_config_manager import MachineConfigManager


def test_measurements_arrive_during_startup_buffering():
    """Verify valid measurements (RMS, current, temp) are available during startup buffering (1 <= N < 16)."""
    ms = MonitoringService()
    ms.reset_buffers()
    ms.config_manager.config["actual_speed_rpm"] = None

    # Ingest 5 samples (< 16 samples)
    for i in range(5):
        ms.ingest_sample({
            "timestamp": f"2026-01-01 12:00:0{i}",
            "x": 0.12,
            "y": -0.08,
            "z": 9.81,
            "current": 0.44,
            "temperature": 43.5,
            "rpm": 1450.0,
            "fault_label": "A",
        })

    packet = ms.process_latest()

    # Status must reflect buffering for spectral/FFT analysis, BUT measurements MUST be present
    assert packet["status"] == "Buffering"
    assert packet["analysis_ready"] is False
    assert packet["has_measurements"] is True
    assert packet["sample_count"] == 5

    # Check that latest readings are NOT discarded
    lr = packet["latest_readings"]
    assert lr["current"] == 0.44
    assert lr["temperature"] == 43.5
    assert lr["rpm"] == 1450.0
    assert lr["x"] == 0.12
    assert lr["z"] == 9.81

    # Check that vibration RMS is computed over the available samples
    rms = packet["rms"]
    assert rms["a_rms_total"] > 0.0
    assert rms["a_rms_z"] > 0.0

    # Ensure envelope and fault analysis reflect explicit buffering status rather than crash
    assert packet["fault_analysis"]["status"] == "Buffering"
    assert packet["bearing_envelope_analysis"]["status"] == "insufficient_data"
    ms.shutdown()


def test_measurement_collection_separate_from_analysis_readiness():
    """Verify that when buffer reaches 16+ samples, analysis_ready becomes True while measurements continue."""
    ms = MonitoringService()
    ms.reset_buffers()

    for i in range(30):
        ms.ingest_sample({
            "timestamp": f"2026-01-01 12:00:{i:02d}",
            "x": float(np.sin(i * 0.2)),
            "y": float(np.cos(i * 0.2)),
            "z": 9.81,
            "current": 0.42,
            "temperature": 44.1,
            "rpm": 1450.0,
        })

    packet = ms.process_latest()
    assert packet["status"] == "Ready"
    assert packet["analysis_ready"] is True
    assert packet["has_measurements"] is True
    assert packet["sample_count"] == 30

    assert packet["latest_readings"]["current"] == 0.42
    assert packet["latest_readings"]["temperature"] == 44.1
    assert "bearing_envelope_analysis" in packet
    assert "fault_analysis" in packet
    assert packet["condition"]["vibration_eval"]["rms_value"] == packet["rms"]["v_rms_total"]
    ms.shutdown()


def test_active_machine_config_drives_characteristics_and_analysis(tmp_path):
    """Configured speed and bearing geometry drive the live spectral and envelope targets."""
    ms = MonitoringService()
    try:
        manager = MachineConfigManager(storage_path=tmp_path / "machine.json")
        cfg = manager.get_default_config()
        cfg["rated_speed_rpm"] = 1800.0
        cfg["actual_speed_rpm"] = 1800.0
        cfg["bearing"]["model"] = "TEST-6206"
        cfg["bearing"]["number_of_rolling_elements"] = 8
        cfg["bearing"]["ball_diameter"] = 6.0
        cfg["bearing"]["pitch_diameter"] = 35.0
        cfg["bearing"]["envelope_filter_low_hz"] = 120.0
        cfg["bearing"]["envelope_filter_high_hz"] = 420.0
        assert manager.update_config(cfg)[0] is True
        ms.config_manager = manager

        fs = 1500.0
        sample_count = 1024
        times = np.arange(sample_count) / fs
        for index, timestamp in enumerate(times):
            ms.ingest_sample({
                "timestamp": str(index),
                "x": float(np.sin(2.0 * np.pi * 30.0 * timestamp)),
                "y": 0.0,
                "z": 0.0,
                "rpm": 1450.0,
            }, fs=fs)

        packet = ms.process_latest()
        expected = manager.calculate_frequencies()

        assert packet["latest_readings"]["rpm"] == 1800.0
        assert packet["bearing_frequencies"]["fr"] == expected["shaft_frequency_hz"]
        assert packet["bearing_frequencies"]["bpfo"] == expected["bpfo"]
        assert packet["bearing_frequencies"]["model"] == "TEST-6206"
        envelope_analysis = packet["bearing_envelope_analysis"]
        assert envelope_analysis["filter_band"] == [120.0, 420.0]
        assert len(envelope_analysis["time_seconds"]) == sample_count
        assert len(envelope_analysis["filtered_signal"]) == sample_count
        assert len(envelope_analysis["envelope"]) == sample_count
        assert len(envelope_analysis["envelope_spectrum"]["frequency"]) == sample_count // 2 + 1
        assert len(envelope_analysis["envelope_spectrum"]["frequency"]) == len(
            envelope_analysis["envelope_spectrum"]["magnitude"]
        )
        assert any(
            indication["component"] == "1x Shaft Frequency"
            for indication in packet["fault_analysis"]["indications"]
        )
        assert (
            packet["bearing_envelope_analysis"]["bearings"]["bpfo"]["expected_frequency_hz"]
            == expected["bpfo"]
        )
    finally:
        ms.shutdown()


def test_missing_or_invalid_measurement_handling():
    """Verify safe fallback when sample contains missing fields or non-finite values."""
    ms = MonitoringService()
    ms.reset_buffers()

    # Ingest a sample with missing or None fields
    ms.ingest_sample({
        "timestamp": "2026-01-01 00:00:00",
        "x": 0.0,
        "y": 0.0,
        "z": 9.81,
        # current and temperature omitted
        "rpm": None,
    })

    packet = ms.process_latest()
    assert packet["has_measurements"] is True
    # Defaults must be safely provided
    assert packet["latest_readings"]["current"] is not None
    assert packet["latest_readings"]["temperature"] is not None
    assert packet["latest_readings"]["rpm"] is not None
    ms.shutdown()


def test_replay_lifecycle_and_reset():
    """Verify replay pause, resume, and reset lifecycle behavior."""
    ms = MonitoringService()
    replay = ReplayService(monitoring_service=ms)

    assert replay.source is not None
    # Test pause and resume without crashing
    replay.pause()
    assert replay.source.is_paused is True
    replay.resume()
    assert replay.source.is_paused is False

    # Test reset clears monitoring buffer
    ms.ingest_sample({"x": 1.0, "y": 1.0, "z": 1.0})
    assert len(ms.buf_x) == 1
    replay.reset()
    assert len(ms.buf_x) == 0

    replay.stop()
    ms.shutdown()

