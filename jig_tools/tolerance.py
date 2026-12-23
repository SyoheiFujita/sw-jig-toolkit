"""Jig & fixture tolerance stack-up and assembly breakdown checker.

Pure Python (standard library only) so it can run on any workstation without
third-party numeric packages.
"""

from __future__ import annotations

import math
import random
from typing import Any

from .jis_fits import get_fit_limits_mm


def check_two_pin_fit(
    name: str,
    pitch_tol_base_mm: float,
    pitch_tol_part_mm: float,
    *,
    nominal_mm: float | None = None,
    hole_fit: str | None = None,
    pin_fit: str | None = None,
    hole_min_mm: float | None = None,
    hole_max_mm: float | None = None,
    pin_min_mm: float | None = None,
    pin_max_mm: float | None = None,
    use_diamond_pin: bool = True,
    diamond_relief_mm: float | None = None,
    max_allowed_play_mm: float | None = None,
) -> dict[str, Any]:
    """Evaluate two-pin jig locating fit for assembly binding (かじり) and play (ガタ).

    Either specify (nominal_mm, hole_fit, pin_fit) or explicit (hole_min_mm,
    hole_max_mm, pin_min_mm, pin_max_mm).

    For two round pins, worst-case assembly requires:
        min_clearance >= (pitch_tol_base_mm + pitch_tol_part_mm) * 2 / 2
        i.e. each pin-hole radial clearance (min_clearance / 2) * 2 = min_clearance
        must absorb the total worst-case center-distance mismatch:
        |delta_P_max| = pitch_tol_base_mm + pitch_tol_part_mm.
    For round + diamond pin, the diamond pin's relieved axis absorbs pitch
    mismatch along the line connecting the two pins (effective clearance is
    increased by diamond_relief_mm if provided, otherwise assumed sufficient
    when relief covers worst_pitch_err).
    """
    if nominal_mm is not None and hole_fit and pin_fit:
        hole_min_mm, hole_max_mm = get_fit_limits_mm(nominal_mm, hole_fit)
        pin_min_mm, pin_max_mm = get_fit_limits_mm(nominal_mm, pin_fit)

    if None in (hole_min_mm, hole_max_mm, pin_min_mm, pin_max_mm):
        raise ValueError(
            "Provide either (nominal_mm, hole_fit, pin_fit) or explicit min/max diameters."
        )

    assert hole_min_mm is not None and hole_max_mm is not None
    assert pin_min_mm is not None and pin_max_mm is not None

    min_clearance = hole_min_mm - pin_max_mm
    max_clearance = hole_max_mm - pin_min_mm
    worst_pitch_err = abs(pitch_tol_base_mm) + abs(pitch_tol_part_mm)

    reasons: list[str] = []

    # 1. Single-pin press/interference check
    if min_clearance < 0:
        reasons.append(
            f"Single pin interference risk: min_clearance={min_clearance:.4f} mm < 0"
        )

    # 2. Two-pin pitch mismatch binding check
    if use_diamond_pin:
        if diamond_relief_mm is not None:
            effective_pitch_clearance = min_clearance + diamond_relief_mm
            if effective_pitch_clearance < worst_pitch_err:
                reasons.append(
                    f"Diamond pin relief insufficient: effective={effective_pitch_clearance:.4f} mm "
                    f"< pitch_mismatch={worst_pitch_err:.4f} mm"
                )
        # Without explicit relief value, standard diamond pin relieves pitch axis
        pitch_margin = (
            (min_clearance + diamond_relief_mm - worst_pitch_err)
            if diamond_relief_mm is not None
            else min_clearance
        )
    else:
        pitch_margin = min_clearance - worst_pitch_err
        if pitch_margin < 0:
            reasons.append(
                f"Two round pins will bind: min_clearance={min_clearance:.4f} mm "
                f"< worst_pitch_mismatch={worst_pitch_err:.4f} mm"
            )

    # 3. Maximum play (positioning accuracy) check
    if max_allowed_play_mm is not None and max_clearance > max_allowed_play_mm:
        reasons.append(
            f"Excessive play: max_clearance={max_clearance:.4f} mm "
            f"> max_allowed_play={max_allowed_play_mm:.4f} mm"
        )

    return {
        "check_type": "two_pin_fit",
        "name": name,
        "use_diamond_pin": use_diamond_pin,
        "hole_range_mm": [round(hole_min_mm, 4), round(hole_max_mm, 4)],
        "pin_range_mm": [round(pin_min_mm, 4), round(pin_max_mm, 4)],
        "min_clearance_mm": round(min_clearance, 4),
        "max_clearance_mm": round(max_clearance, 4),
        "worst_pitch_mismatch_mm": round(worst_pitch_err, 4),
        "pitch_margin_mm": round(pitch_margin, 4),
        "passed": len(reasons) == 0,
        "status": "PASS" if len(reasons) == 0 else "FAIL",
        "reasons": reasons,
    }


def check_bolt_clearance(
    name: str,
    bolt_dia_mm: float,
    through_hole_min_mm: float,
    pitch_tol_base_mm: float,
    pitch_tol_part_mm: float,
    *,
    fastener_type: str = "fixed",
) -> dict[str, Any]:
    """Check whether a bolt passes through a clearance hole in worst-case pitch error.

    fastener_type:
      - "fixed": tapped hole in base + clearance hole in mating part
                 Required D_min >= d_bolt + 2 * (tol_base + tol_part)
      - "floating": clearance holes in both parts (bolt + nut)
                 Required D_min >= d_bolt + (tol_base + tol_part)
    """
    if fastener_type not in ("fixed", "floating"):
        raise ValueError("fastener_type must be 'fixed' or 'floating'.")

    factor = 2.0 if fastener_type == "fixed" else 1.0
    worst_pitch_err = abs(pitch_tol_base_mm) + abs(pitch_tol_part_mm)
    required_min_hole = bolt_dia_mm + factor * worst_pitch_err
    margin = through_hole_min_mm - required_min_hole

    reasons: list[str] = []
    if margin < 0:
        reasons.append(
            f"Bolt interference ({fastener_type}): hole_min={through_hole_min_mm:.4f} mm "
            f"< required={required_min_hole:.4f} mm (short by {abs(margin):.4f} mm)"
        )

    return {
        "check_type": "bolt_clearance",
        "name": name,
        "fastener_type": fastener_type,
        "bolt_dia_mm": round(bolt_dia_mm, 4),
        "actual_min_hole_mm": round(through_hole_min_mm, 4),
        "required_min_hole_mm": round(required_min_hole, 4),
        "margin_mm": round(margin, 4),
        "passed": len(reasons) == 0,
        "status": "PASS" if len(reasons) == 0 else "FAIL",
        "reasons": reasons,
    }


def check_stackup(
    name: str,
    items: list[dict[str, Any]],
    target_min_mm: float,
    target_max_mm: float,
    *,
    require_wc: bool = True,
    monte_carlo_samples: int = 0,
    seed: int = 42,
) -> dict[str, Any]:
    """1D tolerance stack-up check using Worst-Case (WC), RSS (3-sigma), and optional Monte Carlo.

    Each entry in `items`:
      {
        "name": "base_plate",
        "sign": 1 or -1,
        "nom": 20.0,
        "tol_plus": 0.05,    # >= 0 (upper deviation from nominal)
        "tol_minus": -0.05   # <= 0 (lower deviation from nominal)
      }
    """
    if not items:
        raise ValueError("Stack-up items list must not be empty.")

    nom_sum = 0.0
    wc_max = 0.0
    wc_min = 0.0
    mean_sum = 0.0
    rss_var = 0.0

    for item in items:
        sign = 1 if int(item["sign"]) >= 0 else -1
        nom = float(item["nom"])
        t_plus = float(item["tol_plus"])
        t_minus = float(item["tol_minus"])
        if t_plus < t_minus:
            raise ValueError(f"Item '{item.get('name')}': tol_plus < tol_minus")

        v_high = nom + t_plus
        v_low = nom + t_minus
        mid = (v_high + v_low) / 2.0
        half = (v_high - v_low) / 2.0

        nom_sum += sign * nom
        mean_sum += sign * mid
        rss_var += half * half

        if sign > 0:
            wc_max += v_high
            wc_min += v_low
        else:
            wc_max -= v_low
            wc_min -= v_high

    rss_half = math.sqrt(rss_var)
    rss_min = mean_sum - rss_half
    rss_max = mean_sum + rss_half

    wc_ok = (wc_min >= target_min_mm - 1e-9) and (wc_max <= target_max_mm + 1e-9)
    rss_ok = (rss_min >= target_min_mm - 1e-9) and (rss_max <= target_max_mm + 1e-9)

    mc_info: dict[str, Any] | None = None
    if monte_carlo_samples > 0:
        rng = random.Random(seed)
        in_spec = 0
        mc_min = float("inf")
        mc_max = float("-inf")
        for _ in range(monte_carlo_samples):
            total = 0.0
            for item in items:
                sign = 1 if int(item["sign"]) >= 0 else -1
                nom = float(item["nom"])
                v_high = nom + float(item["tol_plus"])
                v_low = nom + float(item["tol_minus"])
                mid = (v_high + v_low) / 2.0
                sigma = ((v_high - v_low) / 2.0) / 3.0  # 3-sigma = tolerance band
                val = rng.gauss(mid, sigma) if sigma > 0 else mid
                total += sign * val
            if target_min_mm <= total <= target_max_mm:
                in_spec += 1
            if total < mc_min:
                mc_min = total
            if total > mc_max:
                mc_max = total
        mc_info = {
            "samples": monte_carlo_samples,
            "yield_pct": round(100.0 * in_spec / monte_carlo_samples, 3),
            "observed_range_mm": [round(mc_min, 4), round(mc_max, 4)],
        }

    reasons: list[str] = []
    if require_wc and not wc_ok:
        reasons.append(
            f"Worst-case [{wc_min:.4f}, {wc_max:.4f}] exceeds target "
            f"[{target_min_mm:.4f}, {target_max_mm:.4f}]"
        )
    if not rss_ok:
        reasons.append(
            f"RSS [{rss_min:.4f}, {rss_max:.4f}] exceeds target "
            f"[{target_min_mm:.4f}, {target_max_mm:.4f}]"
        )

    passed = wc_ok if require_wc else rss_ok

    out: dict[str, Any] = {
        "check_type": "stackup",
        "name": name,
        "nominal_mm": round(nom_sum, 4),
        "target_range_mm": [round(target_min_mm, 4), round(target_max_mm, 4)],
        "wc_range_mm": [round(wc_min, 4), round(wc_max, 4)],
        "rss_range_mm": [round(rss_min, 4), round(rss_max, 4)],
        "wc_ok": wc_ok,
        "rss_ok": rss_ok,
        "passed": passed,
        "status": "PASS" if passed else "FAIL",
        "reasons": reasons,
    }
    if mc_info is not None:
        out["monte_carlo"] = mc_info
    return out


def run_tolerance_suite(spec: dict[str, Any]) -> dict[str, Any]:
    """Execute all jig tolerance checks defined in a JSON spec dictionary."""
    results: list[dict[str, Any]] = []

    for pin_cfg in spec.get("two_pin_checks", []):
        results.append(check_two_pin_fit(**pin_cfg))

    for bolt_cfg in spec.get("bolt_checks", []):
        results.append(check_bolt_clearance(**bolt_cfg))

    for stack_cfg in spec.get("stackup_checks", []):
        results.append(check_stackup(**stack_cfg))

    failed = [r for r in results if not r["passed"]]
    ng_lines = [
        f"{r['name']}: {'; '.join(r['reasons'])}" for r in failed
    ]

    return {
        "jig_name": spec.get("jig_name", "unnamed_jig"),
        "total_checks": len(results),
        "failed_count": len(failed),
        "tolerance_status": "PASS" if len(failed) == 0 else "FAIL",
        "ng_summary": " / ".join(ng_lines) if ng_lines else "All tolerance checks passed.",
        "results": results,
    }
