"""Generic SOLIDWORKS 2024 Jig Automation Toolkit (non-confidential)."""

from .jis_fits import get_fit_limits_mm, list_supported_fits
from .tolerance import (
    check_bolt_clearance,
    check_stackup,
    check_two_pin_fit,
    run_tolerance_suite,
)

__all__ = [
    "get_fit_limits_mm",
    "list_supported_fits",
    "check_two_pin_fit",
    "check_bolt_clearance",
    "check_stackup",
    "run_tolerance_suite",
]
