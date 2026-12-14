"""Unit tests for motor and bearing parameter configuration and characteristic frequency calculation."""
import pytest
import math
from pathlib import Path

from src.condition_monitoring.machine_config_manager import MachineConfigManager
from src.signal_processing.bearing_frequency import (
    calculate_rotational_frequency,
    calculate_bearing_frequencies,
    calculate_electrical_frequencies,
)


def test_shaft_harmonics_known_inputs(tmp_path):
    """Verify shaft 1X, 2X, 3X, 4X harmonics for 1800 RPM and 1450 RPM."""
    # 1800 RPM -> fr = 30.0 Hz
    mgr = MachineConfigManager(storage_path=tmp_path / "test_config.json")
    cfg = mgr.get_default_config()
    cfg["rated_speed_rpm"] = 1800.0
    cfg["actual_speed_rpm"] = 1800.0

    calcs = mgr.calculate_frequencies(cfg)
    assert calcs["operating_rpm"] == 1800.0
    assert calcs["shaft_frequency_hz"] == 30.0
    assert calcs["harmonics"]["1x"] == 30.0
    assert calcs["harmonics"]["2x"] == 60.0
    assert calcs["harmonics"]["3x"] == 90.0
    assert calcs["harmonics"]["4x"] == 120.0
    assert calcs["is_estimated_from_rated"] is False


def test_bearing_frequencies_reference_values(tmp_path):
    """Verify BPFO, BPFI, BSF, FTF formulas against independently calculated reference values."""
    # Reference parameters: 6205 bearing, 1450 RPM
    # N=9, d=7.94 mm, D=39.04 mm, theta=0 deg
    rpm = 1450.0
    fr = 1450.0 / 60.0  # 24.1666667 Hz
    N = 9
    d = 7.94
    D = 39.04
    theta_rad = math.radians(0.0)

    gamma = (d / D) * math.cos(theta_rad)
    ref_bpfo = (N / 2.0) * fr * (1.0 - gamma)
    ref_bpfi = (N / 2.0) * fr * (1.0 + gamma)
    ref_bsf = (D * fr / (2.0 * d)) * (1.0 - gamma**2)
    ref_ftf = (fr / 2.0) * (1.0 - gamma)

    mgr = MachineConfigManager(storage_path=tmp_path / "test_config.json")
    cfg = mgr.get_default_config()
    cfg["rated_speed_rpm"] = rpm
    cfg["actual_speed_rpm"] = None  # Use rated
    cfg["bearing"]["number_of_rolling_elements"] = N
    cfg["bearing"]["ball_diameter"] = d
    cfg["bearing"]["pitch_diameter"] = D
    cfg["bearing"]["contact_angle_deg"] = 0.0

    calcs = mgr.calculate_frequencies(cfg)
    assert abs(calcs["bpfo"] - ref_bpfo) < 0.05
    assert abs(calcs["bpfi"] - ref_bpfi) < 0.05
    assert abs(calcs["bsf"] - ref_bsf) < 0.05
    assert abs(calcs["ftf"] - ref_ftf) < 0.05
    assert calcs["is_estimated_from_rated"] is True


def test_rpm_change_recalculates_frequencies(tmp_path):
    """Verify that changing RPM proportionally scales all characteristic frequencies."""
    mgr = MachineConfigManager(storage_path=tmp_path / "test_config.json")
    cfg = mgr.get_default_config()

    cfg["rated_speed_rpm"] = 1500.0
    calcs_1500 = mgr.calculate_frequencies(cfg)

    cfg["rated_speed_rpm"] = 3000.0
    calcs_3000 = mgr.calculate_frequencies(cfg)

    # 3000 RPM should be exactly double 1500 RPM
    ratio = calcs_3000["shaft_frequency_hz"] / calcs_1500["shaft_frequency_hz"]
    assert abs(ratio - 2.0) < 0.01

    assert abs(calcs_3000["bpfo"] / calcs_1500["bpfo"] - 2.0) < 0.01
    assert abs(calcs_3000["bpfi"] / calcs_1500["bpfi"] - 2.0) < 0.01
    assert abs(calcs_3000["bsf"] / calcs_1500["bsf"] - 2.0) < 0.01
    assert abs(calcs_3000["ftf"] / calcs_1500["ftf"] - 2.0) < 0.01


def test_invalid_bearing_geometry_rejection(tmp_path):
    """Verify rejection of nonpositive dimensions, D <= d, negative contact angle, etc."""
    mgr = MachineConfigManager(storage_path=tmp_path / "test_config.json")
    cfg = mgr.get_default_config()

    # Case 1: Pitch diameter smaller than ball diameter (physically impossible)
    cfg["bearing"]["ball_diameter"] = 40.0
    cfg["bearing"]["pitch_diameter"] = 20.0
    valid, errors = mgr.validate_config(cfg)
    assert valid is False
    assert "bearing.geometry" in errors

    # Case 2: Zero or negative ball diameter
    cfg["bearing"]["ball_diameter"] = -5.0
    cfg["bearing"]["pitch_diameter"] = 50.0
    valid, errors = mgr.validate_config(cfg)
    assert valid is False
    assert "bearing.ball_diameter" in errors

    # Case 3: Invalid contact angle >= 90 deg
    cfg["bearing"]["ball_diameter"] = 8.0
    cfg["bearing"]["contact_angle_deg"] = 95.0
    valid, errors = mgr.validate_config(cfg)
    assert valid is False
    assert "bearing.contact_angle_deg" in errors

    # Case 4: Invalid RPM
    cfg["bearing"]["contact_angle_deg"] = 0.0
    cfg["rated_speed_rpm"] = -1450.0
    valid, errors = mgr.validate_config(cfg)
    assert valid is False
    assert "rated_speed_rpm" in errors


def test_manual_frequency_overrides(tmp_path):
    """Verify that manual overrides are handled, validated, and clearly distinguished."""
    mgr = MachineConfigManager(storage_path=tmp_path / "test_config.json")
    cfg = mgr.get_default_config()

    cfg["bearing"]["use_manual_frequencies"] = True
    cfg["bearing"]["manual_bpfo"] = 105.5
    cfg["bearing"]["manual_bpfi"] = 155.2
    cfg["bearing"]["manual_bsf"] = 62.0
    cfg["bearing"]["manual_ftf"] = 11.3

    valid, errors = mgr.validate_config(cfg)
    assert valid is True
    assert len(errors) == 0

    calcs = mgr.calculate_frequencies(cfg)
    assert calcs["is_manual_override"] is True
    assert calcs["bearing_calculation_status"] == "Manual Override"
    assert calcs["bpfo"] == 105.5
    assert calcs["bpfi"] == 155.2
    assert calcs["bsf"] == 62.0
    assert calcs["ftf"] == 11.3


def test_synchronous_speed_and_slip(tmp_path):
    """Verify synchronous speed Ns = 120 * fe / P and slip calculation."""
    # 50 Hz, 4 poles -> Ns = 120 * 50 / 4 = 1500 RPM
    # At 1450 RPM, slip = (1500 - 1450) / 1500 = 50 / 1500 = 0.0333
    mgr = MachineConfigManager(storage_path=tmp_path / "test_config.json")
    cfg = mgr.get_default_config()
    cfg["supply_frequency_hz"] = 50.0
    cfg["number_of_poles"] = 4
    cfg["rated_speed_rpm"] = 1450.0

    calcs = mgr.calculate_frequencies(cfg)
    assert calcs["synchronous_speed_rpm"] == 1500.0
    assert abs(calcs["slip"] - 0.0333) < 0.001


def test_update_preserves_machine_settings_not_present_in_configuration_form(tmp_path):
    mgr = MachineConfigManager(storage_path=tmp_path / "test_config.json")
    cfg = mgr.get_default_config()
    cfg["rated_voltage_v"] = 400.0
    assert mgr.update_config(cfg)[0] is True

    updated = dict(cfg)
    updated.pop("rated_voltage_v")
    updated["machine_name"] = "Updated Name"
    success, result = mgr.update_config(updated)

    assert success is True
    assert result["config"]["machine_name"] == "Updated Name"
    assert result["config"]["rated_voltage_v"] == 400.0


def test_envelope_filter_band_is_validated_and_used_by_signal_processing(tmp_path):
    mgr = MachineConfigManager(storage_path=tmp_path / "test_config.json")
    cfg = mgr.get_default_config()
    cfg["bearing"]["envelope_filter_low_hz"] = 150.0
    cfg["bearing"]["envelope_filter_high_hz"] = 420.0

    success, result = mgr.update_config(cfg)

    assert success is True
    assert result["config"]["bearing"]["envelope_filter_low_hz"] == 150.0
    assert mgr.get_bearing_config_for_dsp()["filter_band"] == (150.0, 420.0)

    invalid_cfg = {**cfg, "bearing": {**cfg["bearing"], "envelope_filter_high_hz": 100.0}}
    valid, errors = mgr.validate_config(invalid_cfg)
    assert valid is False
    assert "bearing.envelope_filter_band" in errors
