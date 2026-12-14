"""Motor and bearing configuration management, validation, and characteristic frequency calculation."""
import json
import math
from pathlib import Path
from typing import Dict, Any, Optional, Tuple

from config.main_config import BASE_DIR, MACHINE_CONFIG
from config.signal_processing_config import BEARING_CONFIG, ELECTRICAL_CONFIG
from src.signal_processing.bearing_envelope_analysis import DEFAULT_FILTER_BAND
from src.utils.logger import get_logger

logger = get_logger("machine_config", "application.log")

CONFIG_FILE_PATH = BASE_DIR / "config" / "active_machine_config.json"


class MachineConfigManager:
    """Manages active motor and bearing configuration with validation, calculation, and persistence."""

    def __init__(self, storage_path: Optional[Path] = None):
        self.storage_path = storage_path or CONFIG_FILE_PATH
        self.config: Dict[str, Any] = self._load_or_default()

    def get_default_config(self) -> Dict[str, Any]:
        """Generate default configuration matching nameplate and baseline 6205 bearing."""
        return {
            "machine_id": MACHINE_CONFIG.get("machine_id", "MOTOR_001"),
            "machine_name": MACHINE_CONFIG.get("machine_name", "MONTREAL-VT Induction Motor Test Bench"),
            "rated_power_kw": float(MACHINE_CONFIG.get("rated_power_kw", 0.75)),
            "rated_voltage_v": float(MACHINE_CONFIG.get("rated_voltage_v", 230.0)),
            "rated_current_a": float(MACHINE_CONFIG.get("rated_current_a", 3.2)),
            "rated_frequency_hz": float(MACHINE_CONFIG.get("rated_frequency_hz", 50.0)),
            "rated_speed_rpm": float(MACHINE_CONFIG.get("rated_speed_rpm", 1450.0)),
            "actual_speed_rpm": None,
            "number_of_poles": int(MACHINE_CONFIG.get("number_of_poles", 4)),
            "supply_frequency_hz": float(ELECTRICAL_CONFIG.get("supply_frequency", 50.0)),
            "bearing": {
                "model": BEARING_CONFIG.get("model", "6205-2RS"),
                "number_of_rolling_elements": int(BEARING_CONFIG.get("number_of_rolling_elements", 9)),
                "ball_diameter": float(BEARING_CONFIG.get("ball_diameter", 7.94)),
                "pitch_diameter": float(BEARING_CONFIG.get("pitch_diameter", 39.04)),
                "contact_angle_deg": float(BEARING_CONFIG.get("contact_angle_deg", 0.0)),
                "use_manual_frequencies": False,
                "manual_bpfo": None,
                "manual_bpfi": None,
                "manual_bsf": None,
                "manual_ftf": None,
                "envelope_filter_low_hz": DEFAULT_FILTER_BAND[0],
                "envelope_filter_high_hz": DEFAULT_FILTER_BAND[1],
            },
        }

    def _load_or_default(self) -> Dict[str, Any]:
        """Load saved active config from JSON, falling back to defaults."""
        if self.storage_path.exists():
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                valid, errors = self.validate_config(data)
                if valid:
                    logger.info("Loaded persisted machine configuration from %s", self.storage_path.name)
                    return data
                else:
                    logger.warning("Persisted machine configuration invalid (%s). Using defaults.", errors)
            except Exception as e:
                logger.error("Error reading %s: %s. Using defaults.", self.storage_path, e)

        default_cfg = self.get_default_config()
        self.save_config(default_cfg)
        return default_cfg

    @staticmethod
    def validate_config(cfg: Dict[str, Any]) -> Tuple[bool, Dict[str, str]]:
        """Validate all motor and bearing configuration fields.

        Returns (is_valid, errors_dict).
        """
        errors = {}

        # Motor validation
        if not cfg.get("machine_id"):
            errors["machine_id"] = "Machine ID cannot be empty."

        rated_rpm = cfg.get("rated_speed_rpm")
        if rated_rpm is None or not isinstance(rated_rpm, (int, float)) or rated_rpm <= 0:
            errors["rated_speed_rpm"] = "Rated RPM must be a positive number."

        actual_rpm = cfg.get("actual_speed_rpm")
        if actual_rpm is not None:
            if not isinstance(actual_rpm, (int, float)) or actual_rpm <= 0:
                errors["actual_speed_rpm"] = "Actual operating RPM must be a positive number if provided."

        poles = cfg.get("number_of_poles")
        if poles is not None:
            if not isinstance(poles, int) or poles <= 0 or poles % 2 != 0:
                errors["number_of_poles"] = "Number of poles must be a positive even integer (e.g. 2, 4, 6, 8)."

        supply_f = cfg.get("supply_frequency_hz")
        if supply_f is not None:
            if not isinstance(supply_f, (int, float)) or supply_f <= 0:
                errors["supply_frequency_hz"] = "Electrical supply frequency must be a positive number."

        # Bearing validation
        bearing = cfg.get("bearing", {})
        if not isinstance(bearing, dict):
            errors["bearing"] = "Bearing configuration must be an object."
            return (len(errors) == 0, errors)

        filter_low = bearing.get("envelope_filter_low_hz", DEFAULT_FILTER_BAND[0])
        filter_high = bearing.get("envelope_filter_high_hz", DEFAULT_FILTER_BAND[1])
        if (
            not isinstance(filter_low, (int, float))
            or isinstance(filter_low, bool)
            or not math.isfinite(filter_low)
            or filter_low <= 0
        ):
            errors["bearing.envelope_filter_low_hz"] = "Envelope filter low frequency must be a positive finite number (Hz)."
        if (
            not isinstance(filter_high, (int, float))
            or isinstance(filter_high, bool)
            or not math.isfinite(filter_high)
            or filter_high <= 0
        ):
            errors["bearing.envelope_filter_high_hz"] = "Envelope filter high frequency must be a positive finite number (Hz)."
        if (
            isinstance(filter_low, (int, float))
            and not isinstance(filter_low, bool)
            and math.isfinite(filter_low)
            and isinstance(filter_high, (int, float))
            and not isinstance(filter_high, bool)
            and math.isfinite(filter_high)
            and filter_high <= filter_low
        ):
            errors["bearing.envelope_filter_band"] = "Envelope filter high frequency must exceed the low frequency."

        use_manual = bool(bearing.get("use_manual_frequencies", False))

        if not use_manual:
            Nb = bearing.get("number_of_rolling_elements")
            Bd = bearing.get("ball_diameter")
            Pd = bearing.get("pitch_diameter")
            theta = bearing.get("contact_angle_deg", 0.0)

            if Nb is None or not isinstance(Nb, int) or Nb < 1:
                errors["bearing.number_of_rolling_elements"] = "Number of rolling elements must be an integer >= 1."

            if Bd is None or not isinstance(Bd, (int, float)) or Bd <= 0:
                errors["bearing.ball_diameter"] = "Ball diameter must be a positive number (mm)."

            if Pd is None or not isinstance(Pd, (int, float)) or Pd <= 0:
                errors["bearing.pitch_diameter"] = "Pitch diameter must be a positive number (mm)."

            if (
                Bd is not None
                and Pd is not None
                and isinstance(Bd, (int, float))
                and isinstance(Pd, (int, float))
                and Bd > 0
                and Pd > 0
            ):
                if Bd >= Pd:
                    errors["bearing.geometry"] = (
                        f"Pitch diameter ({Pd} mm) must be strictly greater than ball diameter ({Bd} mm)."
                    )

            if theta is not None:
                if not isinstance(theta, (int, float)) or theta < 0.0 or theta >= 90.0:
                    errors["bearing.contact_angle_deg"] = "Contact angle must be between 0 and 90 degrees."
        else:
            # Manual frequency override validation
            for freq_key in ["manual_bpfo", "manual_bpfi", "manual_bsf", "manual_ftf"]:
                val = bearing.get(freq_key)
                if val is not None and (not isinstance(val, (int, float)) or val <= 0):
                    errors[f"bearing.{freq_key}"] = f"{freq_key.upper()} override must be a positive number in Hz."

            manual_values = [
                bearing.get(k)
                for k in ["manual_bpfo", "manual_bpfi", "manual_bsf", "manual_ftf"]
                if bearing.get(k) is not None
            ]
            if not manual_values:
                errors["bearing.manual"] = (
                    "When using manual overrides, at least one characteristic frequency (BPFO, BPFI, BSF, FTF) must be provided."
                )

        return (len(errors) == 0, errors)

    def calculate_frequencies(self, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Calculate shaft rotational harmonics, synchronous speed, and bearing frequencies.

        Formulas:
            f_r = operating_rpm / 60
            Synchronous speed N_s = 120 * f_e / P
            BPFO = (N / 2) * f_r * (1 - (d / D) * cos(theta))
            BPFI = (N / 2) * f_r * (1 + (d / D) * cos(theta))
            BSF  = (D * f_r / (2 * d)) * (1 - ((d / D) * cos(theta))^2)
            FTF  = (f_r / 2) * (1 - (d / D) * cos(theta))
        """
        target_cfg = cfg or self.config

        # Operating RPM determination
        actual_rpm = target_cfg.get("actual_speed_rpm")
        rated_rpm = float(target_cfg.get("rated_speed_rpm", 1450.0))

        if actual_rpm is not None and actual_rpm > 0:
            operating_rpm = float(actual_rpm)
            speed_source = "Actual Operating Speed"
            is_estimated = False
        else:
            operating_rpm = rated_rpm
            speed_source = "Estimated from Rated Speed"
            is_estimated = True

        fr = operating_rpm / 60.0

        # Shaft rotational harmonics
        harmonics = {
            "1x": round(fr, 2),
            "2x": round(2.0 * fr, 2),
            "3x": round(3.0 * fr, 2),
            "4x": round(4.0 * fr, 2),
        }

        # Electrical synchronous speed and slip
        f_supply = float(target_cfg.get("supply_frequency_hz", 50.0))
        poles = int(target_cfg.get("number_of_poles", 4))
        sync_rpm = None
        slip = None
        if poles > 0 and f_supply > 0:
            sync_rpm = round((120.0 * f_supply) / poles, 1)
            slip = round((sync_rpm - operating_rpm) / sync_rpm, 4)

        # Bearing characteristic frequencies
        bearing = target_cfg.get("bearing", {})
        use_manual = bool(bearing.get("use_manual_frequencies", False))

        if use_manual:
            bpfo = bearing.get("manual_bpfo")
            bpfi = bearing.get("manual_bpfi")
            bsf = bearing.get("manual_bsf")
            ftf = bearing.get("manual_ftf")
            bearing_calc_status = "Manual Override"
            geometry_valid = True
        else:
            Nb = bearing.get("number_of_rolling_elements")
            d = bearing.get("ball_diameter")
            D = bearing.get("pitch_diameter")
            theta_deg = float(bearing.get("contact_angle_deg", 0.0))

            if Nb and d and D and D > d and d > 0 and D > 0 and 0.0 <= theta_deg < 90.0:
                theta_rad = math.radians(theta_deg)
                gamma = (d / D) * math.cos(theta_rad)

                bpfo = round((Nb / 2.0) * fr * (1.0 - gamma), 2)
                bpfi = round((Nb / 2.0) * fr * (1.0 + gamma), 2)
                bsf = round((D * fr / (2.0 * d)) * (1.0 - gamma**2), 2)
                ftf = round((fr / 2.0) * (1.0 - gamma), 2)
                bearing_calc_status = "Calculated from Kinematic Geometry"
                geometry_valid = True
            else:
                bpfo = None
                bpfi = None
                bsf = None
                ftf = None
                bearing_calc_status = "Incomplete or Invalid Geometry"
                geometry_valid = False

        return {
            "operating_rpm": round(operating_rpm, 1),
            "speed_source": speed_source,
            "is_estimated_from_rated": is_estimated,
            "shaft_frequency_hz": round(fr, 2),
            "harmonics": harmonics,
            "synchronous_speed_rpm": sync_rpm,
            "slip": slip,
            "bearing_model": bearing.get("model", "Unknown"),
            "bearing_calculation_status": bearing_calc_status,
            "geometry_valid": geometry_valid,
            "is_manual_override": use_manual,
            "bpfo": bpfo,
            "bpfi": bpfi,
            "bsf": bsf,
            "ftf": ftf,
            "units": {
                "frequencies": "Hz",
                "speeds": "RPM",
                "dimensions": "mm",
                "angles": "degrees",
            },
        }

    def update_config(self, new_cfg: Dict[str, Any]) -> Tuple[bool, Dict[str, Any]]:
        """Validate, update, and persist new configuration."""
        valid, errors = self.validate_config(new_cfg)
        if not valid:
            return False, {"errors": errors}

        updated_cfg = dict(self.config)
        updated_cfg.update(new_cfg)
        if isinstance(self.config.get("bearing"), dict):
            updated_bearing = dict(self.config["bearing"])
            updated_bearing.update(new_cfg["bearing"])
            updated_cfg["bearing"] = updated_bearing

        self.config = updated_cfg
        self.save_config(updated_cfg)
        calcs = self.calculate_frequencies(updated_cfg)
        logger.info("Updated active machine configuration: %s", updated_cfg.get("machine_id"))
        return True, {"config": self.config, "calculations": calcs}

    def save_config(self, cfg: Dict[str, Any]) -> bool:
        """Persist configuration to JSON."""
        try:
            self.storage_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=4)
            return True
        except Exception as e:
            logger.error("Failed to save configuration to %s: %s", self.storage_path, e)
            return False

    def get_bearing_config_for_dsp(self) -> Dict[str, Any]:
        """Format bearing parameters dictionary expected by signal processing modules."""
        b = self.config.get("bearing", {})
        calcs = self.calculate_frequencies()
        return {
            "model": b.get("model", "6205-2RS"),
            "number_of_rolling_elements": b.get("number_of_rolling_elements", 9),
            "ball_diameter": b.get("ball_diameter", 7.94),
            "pitch_diameter": b.get("pitch_diameter", 39.04),
            "contact_angle_deg": b.get("contact_angle_deg", 0.0),
            "use_manual_frequencies": b.get("use_manual_frequencies", False),
            "bpfo": calcs.get("bpfo"),
            "bpfi": calcs.get("bpfi"),
            "bsf": calcs.get("bsf"),
            "ftf": calcs.get("ftf"),
            "fr": calcs.get("shaft_frequency_hz"),
            "filter_band": (
                b.get("envelope_filter_low_hz", DEFAULT_FILTER_BAND[0]),
                b.get("envelope_filter_high_hz", DEFAULT_FILTER_BAND[1]),
            ),
        }

