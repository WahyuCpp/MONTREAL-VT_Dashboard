"""Threshold and operating state configuration."""

# Machine operating states
MACHINE_STATES = ["STOPPED", "STARTING", "RUNNING", "WARNING"]

# Duration (seconds) for motor inrush current before switching to running checks
STARTING_DURATION_SECONDS = 3.0

# Current thresholds (Amperes)
# Note: normal_running_warning = 0.5A is a prototype/demonstration default
CURRENT_LIMITS = {
    "stopped_current_max": 0.1,         # Below this, motor considered stopped
    "normal_running_warning": 0.5,      # Test/demo threshold
    "starting_inrush_max": 5.0,         # Maximum allowable starting current
    "critical_running_max": 8.0,        # Critical overcurrent trip
}

# Temperature thresholds (Degrees Celsius)
# Note: 70 C is a prototype/demonstration casing temperature limit
TEMPERATURE_LIMITS = {
    "normal_max": 65.0,
    "warning_limit": 70.0,              # Test/demo warning threshold
    "critical_limit": 85.0,             # Critical shutdown threshold
}

# Vibration Severity thresholds (ISO 10816 / 13373 guidance for Class I/II machines)
# Values represent resultant velocity RMS in mm/s.
# These are configurable guidelines, not universal absolutes
VIBRATION_SEVERITY_LIMITS = {
    "zone_a_good": 0.71,                # Up to 0.71: Good / newly commissioned
    "zone_b_satisfactory": 1.80,        # 0.71 - 1.80: Satisfactory for continuous operation
    "zone_c_unsatisfactory": 4.50,      # 1.80 - 4.50: Unsatisfactory / restricted operation
    "zone_d_unacceptable": 4.50,        # > 4.50: Unacceptable / damage risk
}

# Sensor sampling and dashboard trend display configuration
MONITORING_TREND_CONFIG = {
    "current_sampling_rate_hz": 100.0,        # Winding current sensor sampling rate (Hz)
    "current_update_interval_sec": 1.0,       # Dashboard current trend update period (s)
    "current_window_seconds": 10.0,           # Current trend rolling time window (s)
    "temperature_sampling_interval_sec": 3.0, # LM35 temperature sensor sampling period (s)
    "temperature_update_interval_sec": 5.0,   # Dashboard temperature trend update period (s)
    "temperature_window_seconds": 60.0,       # Temperature trend rolling time window (1 minute)
    "severity_update_interval_sec": 1.0,      # Dashboard vibration severity trend update period (s)
    "severity_window_seconds": 60.0,          # Vibration severity trend rolling time window (s)
}

