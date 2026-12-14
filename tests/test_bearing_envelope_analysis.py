"""Unit tests for bearing envelope demodulation analysis."""
import pytest
import numpy as np
from scipy import signal as sp_signal

from src.signal_processing.bearing_envelope_analysis import (
    analyze_bearing_envelope,
    MIN_ENVELOPE_SAMPLES,
)


def _generate_synthetic_bearing_fault_signal(
    fs: float = 1500.0,
    duration: float = 1.0,
    fault_freq: float = 86.5,
    resonance_freq: float = 300.0,
    modulation_depth: float = 0.8,
    noise_level: float = 0.05,
    shaft_freq: float = 24.17,
):
    """Generate synthetic amplitude-modulated vibration signal representing bearing impacts.

    s(t) = [1 + m * cos(2*pi*f_fault*t)] * cos(2*pi*f_resonance*t) + noise
    """
    t = np.arange(0, duration, 1.0 / fs)
    modulator = 1.0 + modulation_depth * np.cos(2.0 * np.pi * fault_freq * t)
    carrier = np.cos(2.0 * np.pi * resonance_freq * t)
    noise = noise_level * np.random.RandomState(42).randn(len(t))
    return t, (modulator * carrier + noise)


def test_synthetic_bearing_fault_detection():
    """Verify spectral peak recovery from synthetic signal with injected BPFO modulation."""
    fs = 1500.0
    bpfo_target = 86.5
    _, signal = _generate_synthetic_bearing_fault_signal(
        fs=fs,
        duration=1.5,
        fault_freq=bpfo_target,
        resonance_freq=300.0,
        modulation_depth=0.9,
        noise_level=0.03,
    )

    bearing_freqs = {
        "fr": 24.17,
        "bpfo": bpfo_target,
        "bpfi": 130.97,
        "bsf": 56.78,
        "ftf": 9.61,
    }

    result = analyze_bearing_envelope(
        acceleration_signal=signal,
        sampling_rate=fs,
        bearing_frequencies=bearing_freqs,
        shaft_frequency=24.17,
        filter_band=(150.0, 450.0),
        tolerance_percent=3.0,
    )

    assert result["status"] == "evaluated"
    assert result["overall_condition"] == "Defect Indication"

    bpfo_res = result["bearings"]["bpfo"]
    assert bpfo_res["status"] == "detected"
    assert bpfo_res["detected_frequency_hz"] is not None
    # Peak must be within 3% tolerance of 86.5 Hz
    assert abs(bpfo_res["detected_frequency_hz"] - bpfo_target) <= bpfo_target * 0.03
    assert bpfo_res["amplitude"] > 0.0

    # Ensure other components without modulation are not detected
    assert result["bearings"]["bpfi"]["status"] == "not_detected"
    assert result["bearings"]["bsf"]["status"] == "not_detected"
    assert result["bearings"]["ftf"]["status"] == "not_detected"


def test_healthy_signal_not_classified_as_faulty():
    """Verify that a healthy/unmodulated signal does NOT produce false positive bearing fault detection."""
    fs = 1500.0
    t = np.arange(0, 1.0, 1.0 / fs)
    # Pure 1X shaft vibration (24.17 Hz) + gentle broadband background noise
    signal = 0.5 * np.sin(2.0 * np.pi * 24.17 * t) + 0.02 * np.random.RandomState(123).randn(len(t))

    bearing_freqs = {
        "fr": 24.17,
        "bpfo": 86.53,
        "bpfi": 130.97,
        "bsf": 56.78,
        "ftf": 9.61,
    }

    result = analyze_bearing_envelope(
        acceleration_signal=signal,
        sampling_rate=fs,
        bearing_frequencies=bearing_freqs,
        shaft_frequency=24.17,
        filter_band=(100.0, 500.0),
    )

    assert result["status"] == "evaluated"
    assert result["overall_condition"] == "Normal"
    for comp in ["bpfo", "bpfi", "bsf", "ftf"]:
        assert result["bearings"][comp]["status"] == "not_detected"


def test_insufficient_samples_handling():
    """Verify explicit 'insufficient_data' status when signal length is below minimum required."""
    short_signal = np.array([0.1, 0.2, -0.1, 0.05])  # 4 samples < 64

    bearing_freqs = {"bpfo": 86.53, "bpfi": 130.97, "bsf": 56.78, "ftf": 9.61}
    result = analyze_bearing_envelope(
        acceleration_signal=short_signal,
        sampling_rate=1500.0,
        bearing_frequencies=bearing_freqs,
    )

    assert result["status"] == "insufficient_data"
    assert "Insufficient samples" in result["message"]
    assert result["overall_condition"] == "Insufficient Data"


def test_invalid_sampling_rate():
    """Verify that zero or negative sampling rates produce explicit insufficient_data status."""
    sig = np.ones(256)
    bearing_freqs = {"bpfo": 86.53}

    result_zero = analyze_bearing_envelope(sig, sampling_rate=0.0, bearing_frequencies=bearing_freqs)
    assert result_zero["status"] == "insufficient_data"

    result_neg = analyze_bearing_envelope(sig, sampling_rate=-500.0, bearing_frequencies=bearing_freqs)
    assert result_neg["status"] == "insufficient_data"


def test_non_finite_data_handling():
    """Verify that signals containing NaN or Inf are rejected without crashing."""
    sig = np.ones(256)
    sig[50] = np.nan
    sig[100] = np.inf

    bearing_freqs = {"bpfo": 86.53}
    result = analyze_bearing_envelope(sig, sampling_rate=1500.0, bearing_frequencies=bearing_freqs)

    assert result["status"] == "insufficient_data"
    assert "NaN or infinite" in result["message"]


def test_filter_band_exceeding_nyquist():
    """Verify explicit rejection when requested filter band exceeds Nyquist frequency."""
    # fs = 1000 Hz -> Nyquist = 500 Hz
    # Filter band [600, 800] Hz exceeds Nyquist
    sig = np.random.randn(512)
    bearing_freqs = {"bpfo": 86.53}

    result = analyze_bearing_envelope(
        acceleration_signal=sig,
        sampling_rate=1000.0,
        bearing_frequencies=bearing_freqs,
        filter_band=(600.0, 800.0),
    )

    assert result["status"] == "invalid_filter_band"
    assert "exceeds Nyquist" in result["message"]
    assert result["overall_condition"] == "Invalid Filter Band"
    assert len(result["limitations"]) > 0


def test_analysis_returns_consistent_filtered_signal_envelope_and_spectrum():
    fs = 1500.0
    sample_count = 1024
    time = np.arange(sample_count) / fs
    signal = (
        np.sin(2.0 * np.pi * 300.0 * time)
        + 0.5 * np.sin(2.0 * np.pi * 30.0 * time)
    )

    result = analyze_bearing_envelope(
        signal,
        sampling_rate=fs,
        bearing_frequencies={},
        filter_band=(250.0, 350.0),
    )

    assert result["status"] == "evaluated"
    assert result["filter_band"] == [250.0, 350.0]
    assert len(result["time_seconds"]) == sample_count
    assert len(result["filtered_signal"]) == sample_count
    assert len(result["envelope"]) == sample_count
    assert np.allclose(result["time_seconds"], np.arange(sample_count) / fs)
    assert np.allclose(result["envelope"], np.abs(sp_signal.hilbert(result["filtered_signal"])))
    assert np.allclose(
        result["envelope_spectrum"]["frequency"],
        np.fft.rfftfreq(sample_count, d=1.0 / fs),
    )
    assert len(result["envelope_spectrum"]["frequency"]) == len(
        result["envelope_spectrum"]["magnitude"]
    )
    assert np.std(result["filtered_signal"]) > 0.5


@pytest.mark.parametrize("filter_band", [(100.0, 100.0), (float("nan"), 300.0), (100.0, float("inf"))])
def test_invalid_filter_limits_return_explicit_unavailable_state(filter_band):
    result = analyze_bearing_envelope(
        np.ones(256),
        sampling_rate=1500.0,
        bearing_frequencies={},
        filter_band=filter_band,
    )

    assert result["status"] == "invalid_filter_band"
    assert result["overall_condition"] == "Invalid Filter Band"
    assert result["envelope_spectrum"] == {"frequency": [], "magnitude": []}

