import numpy as np

from src.signal_processing.fault_frequency import analyze_fault_frequencies


def test_low_amplitude_peak_matches_within_fft_bin_resolution():
    freqs = np.arange(0.0, 100.0, 2.5).tolist()
    magnitudes = np.zeros(len(freqs))
    magnitudes[10] = 0.0001

    analysis = analyze_fault_frequencies(
        freqs=freqs,
        magnitudes=magnitudes.tolist(),
        bearing_info={"fr": 24.0},
    )

    shaft_indication = next(
        indication
        for indication in analysis["indications"]
        if indication["component"] == "1x Shaft Frequency"
    )
    assert shaft_indication["detected_frequency_hz"] == 25.0


def test_monitoring_matches_fault_peak_on_non_x_axis():
    from src.services.monitoring_service import MonitoringService

    monitoring = MonitoringService()
    try:
        sampling_rate = 1500.0
        sample_count = 1024
        times = np.arange(sample_count) / sampling_rate
        samples = [
            {
                "timestamp": str(index),
                "x": 0.0,
                "y": float(0.1 * np.sin(2.0 * np.pi * 25.0 * timestamp)),
                "z": 0.0,
                "rpm": 1500.0,
            }
            for index, timestamp in enumerate(times)
        ]
        monitoring.ingest_batch(samples, fs=sampling_rate)

        packet = monitoring.process_latest()

        assert any(
            indication["component"] == "1x Shaft Frequency"
            for indication in packet["fault_analysis"]["indications"]
        )
    finally:
        monitoring.shutdown()
