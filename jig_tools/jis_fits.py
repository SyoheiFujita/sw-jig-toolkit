"""JIS B 0401 / ISO 286-2 tolerance lookup table for jig & fixture design.

Covers nominal sizes from >1 mm up to 250 mm for the most common jig hole and
shaft fits. All internal table entries are stored in micrometers (um) and
returned in millimeters (mm).
"""

from __future__ import annotations

from typing import Tuple

# Upper bounds (inclusive) for ISO 286-2 nominal diameter steps (mm):
# (1, 3], (3, 6], (6, 10], (10, 18], (18, 30], (30, 50],
# (50, 80], (80, 120], (120, 180], (180, 250]
_SIZE_STEPS_MM = (3.0, 6.0, 10.0, 18.0, 30.0, 50.0, 80.0, 120.0, 180.0, 250.0)

# Each entry maps fit symbol -> tuple of (lower_dev_um, upper_dev_um) per size step.
_FIT_TABLE_UM: dict[str, tuple[tuple[float, float], ...]] = {
    # --- Holes (uppercase) ---
    "H6": (
        (0, 6), (0, 8), (0, 9), (0, 11), (0, 13),
        (0, 16), (0, 19), (0, 22), (0, 25), (0, 29),
    ),
    "H7": (
        (0, 10), (0, 12), (0, 15), (0, 18), (0, 21),
        (0, 25), (0, 30), (0, 35), (0, 40), (0, 46),
    ),
    "H8": (
        (0, 14), (0, 18), (0, 22), (0, 27), (0, 33),
        (0, 39), (0, 46), (0, 54), (0, 63), (0, 72),
    ),
    "G7": (
        (2, 12), (4, 16), (5, 20), (6, 24), (7, 28),
        (9, 34), (10, 40), (12, 47), (14, 54), (15, 61),
    ),
    "F7": (
        (6, 16), (10, 22), (13, 28), (16, 34), (20, 41),
        (25, 50), (30, 60), (36, 71), (43, 83), (50, 96),
    ),
    "JS7": (
        (-5.0, 5.0), (-6.0, 6.0), (-7.5, 7.5), (-9.0, 9.0), (-10.5, 10.5),
        (-12.5, 12.5), (-15.0, 15.0), (-17.5, 17.5), (-20.0, 20.0), (-23.0, 23.0),
    ),
    # --- Shafts / Pins (lowercase) ---
    "h6": (
        (-6, 0), (-8, 0), (-9, 0), (-11, 0), (-13, 0),
        (-16, 0), (-19, 0), (-22, 0), (-25, 0), (-29, 0),
    ),
    "h7": (
        (-10, 0), (-12, 0), (-15, 0), (-18, 0), (-21, 0),
        (-25, 0), (-30, 0), (-35, 0), (-40, 0), (-46, 0),
    ),
    "g6": (
        (-8, -2), (-12, -4), (-14, -5), (-17, -6), (-20, -7),
        (-25, -9), (-29, -10), (-34, -12), (-39, -14), (-44, -15),
    ),
    "f7": (
        (-16, -6), (-22, -10), (-28, -13), (-34, -16), (-41, -20),
        (-50, -25), (-60, -30), (-71, -36), (-83, -43), (-96, -50),
    ),
    "js6": (
        (-3.0, 3.0), (-4.0, 4.0), (-4.5, 4.5), (-5.5, 5.5), (-6.5, 6.5),
        (-8.0, 8.0), (-9.5, 9.5), (-11.0, 11.0), (-12.5, 12.5), (-14.5, 14.5),
    ),
    "m6": (
        (2, 8), (4, 12), (6, 15), (7, 18), (8, 21),
        (9, 25), (11, 30), (13, 35), (15, 40), (17, 46),
    ),
    "p6": (
        (6, 12), (12, 20), (15, 24), (18, 29), (22, 35),
        (26, 42), (32, 51), (37, 59), (43, 68), (50, 79),
    ),
}


def list_supported_fits() -> list[str]:
    """Return sorted list of supported JIS/ISO fit classes."""
    return sorted(_FIT_TABLE_UM.keys())


def _step_index(nominal_mm: float) -> int:
    if nominal_mm <= 1.0 or nominal_mm > 250.0:
        raise ValueError(
            f"Nominal diameter {nominal_mm} mm is outside supported range (1, 250] mm."
        )
    for idx, upper in enumerate(_SIZE_STEPS_MM):
        if nominal_mm <= upper:
            return idx
    raise ValueError(f"Nominal diameter {nominal_mm} mm out of range.")


def get_fit_deviations_mm(nominal_mm: float, fit_code: str) -> Tuple[float, float]:
    """Return (lower_deviation_mm, upper_deviation_mm) for a JIS fit code."""
    if fit_code not in _FIT_TABLE_UM:
        raise KeyError(
            f"Unsupported fit code '{fit_code}'. Supported: {', '.join(list_supported_fits())}"
        )
    idx = _step_index(nominal_mm)
    low_um, high_um = _FIT_TABLE_UM[fit_code][idx]
    return (round(low_um / 1000.0, 6), round(high_um / 1000.0, 6))


def get_fit_limits_mm(nominal_mm: float, fit_code: str) -> Tuple[float, float]:
    """Return (min_diameter_mm, max_diameter_mm) for a nominal size and JIS fit."""
    low_dev, high_dev = get_fit_deviations_mm(nominal_mm, fit_code)
    return (round(nominal_mm + low_dev, 6), round(nominal_mm + high_dev, 6))
