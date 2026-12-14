"""Bearing fault detection module using Hilbert transform envelope analysis.

Extracts amplitude envelopes of vibration resonance bands, computes the envelope
spectrum, and detects rolling element defect frequencies (BPFO, BPFI, BSF, FTF).
"""
from typing import Dict, Any, List, Optional, Tuple, Union
import numpy as np
from scipy import signal as sp_signal

from src.utils.logger import get_logger

logger = get_logger("envelope_analysis", "application.log")

DEFAULT_FILTER_BAND = (100.0, 450.0)
MIN_ENVELOPE_SAMPLES = 64
DEFAULT_TOLERANCE_PERCENT = 3.0
DEFAULT_MIN_PROMINENCE = 0.002


def analyze_bearing_envelope(
    acceleration_signal: Union[np.ndarray, List[float]],
    sampling_rate: float,
    bearing_frequencies: Dict[str, Any],
    shaft_frequency: Optional[float] = None,
    filter_band: Optional[Tuple[float, float]] = None,
    tolerance_percent: float = DEFAULT_TOLERANCE_PERCENT,
    min_prominence: float = DEFAULT_MIN_PROMINENCE,
) -> Dict[str, Any]:
    """Perform envelope demodulation analysis to detect bearing defect signatures.

    Pipeline:
        1. Validate signal length, finiteness, sampling frequency, and filter band against Nyquist.
        2. Remove DC component and linear trend.
        3. Band-pass filter around the selected high-frequency resonance band.
        4. Compute analytic signal using Hilbert transform and obtain envelope magnitude.
        5. Center envelope and compute envelope spectrum via FFT.
        6. Locate spectral peaks around expected bearing defect frequencies and harmonics.
        7. Classify detection status (detected, not_detected, insufficient_data).

    Returns:
        Structured dictionary of envelope spectrum and component detections.
    """
    hardware_notes = [
        "Montreal-VT prototype vibration sensor uses ADXL345 (fs planned = 3200 Hz).",
        "Nyquist cutoff (fs/2) restricts high-frequency bearing resonance monitoring.",
        "Envelope analysis band is constrained to valid sub-Nyquist frequencies.",
    ]

    # Step 1: Input Validation
    if acceleration_signal is None:
        return {
            "status": "insufficient_data",
            "message": "Acceleration signal is None",
            "bearings": {},
            "envelope_spectrum": {"frequency": [], "magnitude": []},
            "overall_condition": "Insufficient Data",
            "limitations": hardware_notes,
        }

    sig = np.asarray(acceleration_signal, dtype=np.float64).flatten()

    if len(sig) < MIN_ENVELOPE_SAMPLES:
        return {
            "status": "insufficient_data",
            "message": f"Insufficient samples ({len(sig)} < {MIN_ENVELOPE_SAMPLES} required) for envelope analysis",
            "sample_count": len(sig),
            "required_samples": MIN_ENVELOPE_SAMPLES,
            "bearings": {},
            "envelope_spectrum": {"frequency": [], "magnitude": []},
            "overall_condition": "Insufficient Data",
            "limitations": hardware_notes,
        }

    if not np.all(np.isfinite(sig)):
        return {
            "status": "insufficient_data",
            "message": "Signal contains NaN or infinite values",
            "bearings": {},
            "envelope_spectrum": {"frequency": [], "magnitude": []},
            "overall_condition": "Insufficient Data",
            "limitations": hardware_notes,
        }

    fs = float(sampling_rate)
    if not np.isfinite(fs) or fs <= 0.0:
        return {
            "status": "insufficient_data",
            "message": f"Invalid sampling frequency: {fs} Hz",
            "bearings": {},
            "envelope_spectrum": {"frequency": [], "magnitude": []},
            "overall_condition": "Insufficient Data",
            "limitations": hardware_notes,
        }

    f_nyquist = fs / 2.0

    # Determine and validate filter band
    if filter_band is None:
        # Adapt default band to available Nyquist bandwidth
        low_f = max(10.0, 0.08 * fs)
        high_f = min(0.40 * fs, f_nyquist * 0.90)
        band = (low_f, high_f)
    else:
        try:
            if len(filter_band) != 2:
                raise ValueError
            band = (float(filter_band[0]), float(filter_band[1]))
        except (TypeError, ValueError, IndexError):
            return {
                "status": "invalid_filter_band",
                "message": "Filter band must contain finite low and high frequency limits.",
                "nyquist_frequency": f_nyquist,
                "bearings": {},
                "envelope_spectrum": {"frequency": [], "magnitude": []},
                "overall_condition": "Invalid Filter Band",
                "limitations": hardware_notes,
            }

    f_low, f_high = band

    if (
        not np.isfinite(f_low)
        or not np.isfinite(f_high)
        or f_low <= 0
        or f_high <= f_low
        or f_high >= f_nyquist
    ):
        return {
            "status": "invalid_filter_band",
            "message": (
                f"Filter band [{f_low:.1f}, {f_high:.1f}] Hz exceeds Nyquist frequency {f_nyquist:.1f} Hz. "
                "Hardware sampling rate cannot support this analysis band."
            ),
            "filter_band": [
                f_low if np.isfinite(f_low) else None,
                f_high if np.isfinite(f_high) else None,
            ],
            "nyquist_frequency": f_nyquist,
            "bearings": {},
            "envelope_spectrum": {"frequency": [], "magnitude": []},
            "overall_condition": "Invalid Filter Band",
            "limitations": hardware_notes,
        }

    # Step 2: DC Removal and Linear Detrending
    sig_no_dc = sig - np.mean(sig)
    if len(sig_no_dc) > 6:
        sig_centered = sp_signal.detrend(sig_no_dc, type="linear")
    else:
        sig_centered = sig_no_dc

    # Step 3: Band-pass Filtering (Butterworth)
    order = 3
    # Ensure signal length exceeds padlen for filtfilt
    # padlen for filtfilt with butter order 3 is 3 * (order + 1) = 12
    norm_low = f_low / f_nyquist
    norm_high = f_high / f_nyquist

    try:
        b, a = sp_signal.butter(order, [norm_low, norm_high], btype="bandpass")
        filtered_signal = sp_signal.filtfilt(b, a, sig_centered)
    except (ValueError, FloatingPointError) as e:
        logger.warning("Band-pass filter failed: %s", e)
        return {
            "status": "filter_error",
            "message": f"Band-pass filtering failed: {e}",
            "filter_band": [f_low, f_high],
            "nyquist_frequency": f_nyquist,
            "bearings": {},
            "envelope_spectrum": {"frequency": [], "magnitude": []},
            "overall_condition": "Analysis Unavailable",
            "limitations": hardware_notes,
        }

    # Step 4: Analytic Signal & Envelope via Hilbert Transform
    try:
        analytic_signal = sp_signal.hilbert(filtered_signal)
        envelope = np.abs(analytic_signal)
    except (ValueError, FloatingPointError) as e:
        logger.error("Hilbert transform failed: %s", e)
        return {
            "status": "insufficient_data",
            "message": f"Hilbert transform failure: {e}",
            "bearings": {},
            "envelope_spectrum": {"frequency": [], "magnitude": []},
            "overall_condition": "Insufficient Data",
            "limitations": hardware_notes,
        }

    # Step 5: Envelope Mean Removal & Spectrum via FFT
    env_centered = envelope - np.mean(envelope)
    n_pts = len(env_centered)
    win = np.hanning(n_pts)
    c_gain = np.mean(win)
    if c_gain > 0:
        win_normalized = win / c_gain
    else:
        win_normalized = win

    fft_result = np.fft.rfft(env_centered * win_normalized)
    env_freqs = np.fft.rfftfreq(n_pts, d=1.0 / fs)
    env_mags = (2.0 / n_pts) * np.abs(fft_result)
    if len(env_mags) > 0:
        env_mags[0] = env_mags[0] / 2.0  # DC bin
        if n_pts % 2 == 0 and len(env_mags) > 1:
            env_mags[-1] = env_mags[-1] / 2.0  # Nyquist bin

    # Step 6: Peak Detection in Envelope Spectrum
    mean_noise = float(np.mean(env_mags)) if len(env_mags) > 0 else 0.0
    std_noise = float(np.std(env_mags)) if len(env_mags) > 0 else 0.0
    prominence_threshold = max(min_prominence, mean_noise + 1.2 * std_noise)

    if len(env_mags) > 8 and np.max(env_mags) > 0:
        peak_indices, props = sp_signal.find_peaks(
            env_mags,
            height=mean_noise,
            prominence=prominence_threshold,
            distance=2,
        )
        detected_peaks = [
            (
                float(env_freqs[idx]),
                float(env_mags[idx]),
                float(props["prominences"][i]) if "prominences" in props else 0.0,
            )
            for i, idx in enumerate(peak_indices)
        ]
    else:
        detected_peaks = []

    # Step 7: Evaluate Bearing Characteristic Frequencies
    fr = shaft_frequency or bearing_frequencies.get("fr")
    targets = {
        "bpfo": ("Outer Race (BPFO)", bearing_frequencies.get("bpfo")),
        "bpfi": ("Inner Race (BPFI)", bearing_frequencies.get("bpfi")),
        "bsf": ("Ball Spin (BSF)", bearing_frequencies.get("bsf")),
        "ftf": ("Cage / Train (FTF)", bearing_frequencies.get("ftf")),
    }

    bearing_results = {}
    any_defect_detected = False

    for key, (label, expected_f) in targets.items():
        if expected_f is None or expected_f <= 0:
            bearing_results[key] = {
                "name": label,
                "expected_frequency_hz": None,
                "detected_frequency_hz": None,
                "amplitude": 0.0,
                "prominence": 0.0,
                "status": "not_configured",
                "confidence": "none",
                "harmonics": [],
                "evidence": "Frequency not configured or unavailable",
            }
            continue

        exp_f = float(expected_f)
        tol_hz = max(exp_f * (tolerance_percent / 100.0), fs / n_pts)

        # Match fundamental peak
        best_peak = None
        min_err = float("inf")
        for p_freq, p_amp, p_prom in detected_peaks:
            err = abs(p_freq - exp_f)
            if err <= tol_hz and err < min_err:
                min_err = err
                best_peak = (p_freq, p_amp, p_prom, err)

        # Match 2X harmonic
        exp_2x = 2.0 * exp_f
        tol_2x = max(exp_2x * (tolerance_percent / 100.0), fs / n_pts)
        best_2x = None
        for p_freq, p_amp, p_prom in detected_peaks:
            if abs(p_freq - exp_2x) <= tol_2x:
                best_2x = (p_freq, p_amp, p_prom)
                break

        # Check rotational sidebands if shaft frequency available
        sidebands = []
        if fr and fr > 0:
            for sb_expected, sb_type in [(exp_f - fr, "-1X sideband"), (exp_f + fr, "+1X sideband")]:
                if sb_expected > 0:
                    for p_freq, p_amp, p_prom in detected_peaks:
                        if abs(p_freq - sb_expected) <= max(sb_expected * (tolerance_percent / 100.0), fs / n_pts):
                            sidebands.append({"type": sb_type, "frequency": round(p_freq, 2), "amplitude": round(p_amp, 4)})
                            break

        if best_peak is not None:
            det_f, det_amp, det_prom, err = best_peak
            # Evidence ratio relative to noise floor
            ratio = det_amp / max(1e-6, mean_noise)

            if ratio >= 4.0 or (best_2x is not None and ratio >= 2.5):
                status = "detected"
                confidence = "high" if best_2x is not None or len(sidebands) > 0 else "moderate"
                any_defect_detected = True
                evidence = (
                    f"Prominent envelope peak at {det_f:.2f} Hz (amp: {det_amp:.4f}, {ratio:.1f}× noise floor) "
                    f"matching {label} ({exp_f:.2f} Hz)."
                )
                if best_2x:
                    evidence += f" 2× harmonic confirmed at {best_2x[0]:.2f} Hz."
            elif ratio >= 2.0:
                status = "detected"
                confidence = "low"
                any_defect_detected = True
                evidence = f"Borderline envelope peak at {det_f:.2f} Hz (amp: {det_amp:.4f}, {ratio:.1f}× noise floor)."
            else:
                status = "not_detected"
                confidence = "none"
                evidence = f"Peak at {det_f:.2f} Hz below fault detection threshold ({ratio:.1f}× noise floor)."

            harmonics_list = []
            if best_2x:
                harmonics_list.append({
                    "order": 2,
                    "expected_hz": round(exp_2x, 2),
                    "detected_hz": round(best_2x[0], 2),
                    "amplitude": round(best_2x[1], 4),
                })

            bearing_results[key] = {
                "name": label,
                "expected_frequency_hz": round(exp_f, 2),
                "detected_frequency_hz": round(det_f, 2),
                "amplitude": round(det_amp, 4),
                "prominence": round(det_prom, 4),
                "status": status,
                "confidence": confidence,
                "harmonics": harmonics_list,
                "sidebands": sidebands,
                "evidence": evidence,
            }
        else:
            bearing_results[key] = {
                "name": label,
                "expected_frequency_hz": round(exp_f, 2),
                "detected_frequency_hz": None,
                "amplitude": 0.0,
                "prominence": 0.0,
                "status": "not_detected",
                "confidence": "none",
                "harmonics": [],
                "sidebands": [],
                "evidence": f"No spectral peaks detected within ±{tol_hz:.2f} Hz of {exp_f:.2f} Hz.",
            }

    return {
        "status": "evaluated",
        "sampling_rate": fs,
        "nyquist_frequency": round(f_nyquist, 2),
        "filter_band": [round(f_low, 3), round(f_high, 3)],
        "shaft_frequency": round(fr, 2) if fr else None,
        "tolerance_percent": tolerance_percent,
        "bearings": bearing_results,
        "overall_condition": "Defect Indication" if any_defect_detected else "Normal",
        "time_seconds": (np.arange(n_pts, dtype=np.float64) / fs).tolist(),
        "filtered_signal": filtered_signal.tolist(),
        "envelope": envelope.tolist(),
        "envelope_spectrum": {
            "frequency": env_freqs.tolist(),
            "magnitude": env_mags.tolist(),
        },
        "limitations": hardware_notes,
    }
