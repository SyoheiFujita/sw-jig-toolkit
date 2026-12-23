"""Unit tests for sw-jig-toolkit (JIS fits, tolerance engine, and swctl CLI)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from jig_tools.jis_fits import get_fit_deviations_mm, get_fit_limits_mm, list_supported_fits
from jig_tools.swctl import build_power_automate_payload, main as swctl_main
from jig_tools.tolerance import (
    check_bolt_clearance,
    check_stackup,
    check_two_pin_fit,
    run_tolerance_suite,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestJisFits(unittest.TestCase):
    def test_phi10_h7_g6(self) -> None:
        self.assertEqual(get_fit_limits_mm(10.0, "H7"), (10.0, 10.015))
        self.assertEqual(get_fit_limits_mm(10.0, "g6"), (9.986, 9.995))

    def test_phi12_m6_press_fit(self) -> None:
        self.assertEqual(get_fit_deviations_mm(12.0, "m6"), (0.007, 0.018))

    def test_invalid_range_or_fit(self) -> None:
        with self.assertRaises(ValueError):
            get_fit_limits_mm(0.5, "H7")
        with self.assertRaises(KeyError):
            get_fit_limits_mm(10.0, "Z99")
        self.assertIn("H7", list_supported_fits())


class TestToleranceChecks(unittest.TestCase):
    def test_two_pin_round_vs_diamond(self) -> None:
        # Two round pins with +/-0.02 pitch tol each -> 0.04 mismatch > 0.005 min clearance -> FAIL
        res_round = check_two_pin_fit(
            name="round_round_pin",
            nominal_mm=10.0,
            hole_fit="H7",
            pin_fit="g6",
            pitch_tol_base_mm=0.02,
            pitch_tol_part_mm=0.02,
            use_diamond_pin=False,
        )
        self.assertFalse(res_round["passed"])
        self.assertEqual(res_round["status"], "FAIL")

        # Round + diamond pin with 0.15 mm relief -> PASS
        res_diamond = check_two_pin_fit(
            name="round_diamond_pin",
            nominal_mm=10.0,
            hole_fit="H7",
            pin_fit="g6",
            pitch_tol_base_mm=0.02,
            pitch_tol_part_mm=0.02,
            use_diamond_pin=True,
            diamond_relief_mm=0.15,
            max_allowed_play_mm=0.04,
        )
        self.assertTrue(res_diamond["passed"])
        self.assertAlmostEqual(res_diamond["min_clearance_mm"], 0.005, places=4)
        self.assertAlmostEqual(res_diamond["max_clearance_mm"], 0.029, places=4)

    def test_bolt_clearance_fixed_and_floating(self) -> None:
        # M6 fixed bolt, pitch tol +/-0.1 each -> required 6 + 2*(0.2) = 6.4 mm
        ok = check_bolt_clearance("m6_ok", 6.0, 6.6, 0.1, 0.1, fastener_type="fixed")
        self.assertTrue(ok["passed"])
        self.assertAlmostEqual(ok["margin_mm"], 0.2, places=4)

        # M6 fixed bolt with +/-0.2 pitch tol each -> required 6.8 mm > 6.6 mm -> FAIL
        ng = check_bolt_clearance("m6_ng", 6.0, 6.6, 0.2, 0.2, fastener_type="fixed")
        self.assertFalse(ng["passed"])
        self.assertAlmostEqual(ng["margin_mm"], -0.2, places=4)

        # Floating fastener needs only 6 + (0.2 + 0.2) = 6.4 mm -> PASS
        flt = check_bolt_clearance("m6_float", 6.0, 6.6, 0.2, 0.2, fastener_type="floating")
        self.assertTrue(flt["passed"])

    def test_stackup_wc_rss_and_monte_carlo(self) -> None:
        items = [
            {"name": "base", "sign": 1, "nom": 20.0, "tol_plus": 0.05, "tol_minus": -0.05},
            {"name": "shim", "sign": 1, "nom": 5.0, "tol_plus": 0.02, "tol_minus": -0.02},
            {"name": "block", "sign": 1, "nom": 20.0, "tol_plus": 0.05, "tol_minus": -0.05},
        ]
        # WC = 45 +/- 0.12 -> [44.88, 45.12]
        pass_res = check_stackup("h_ok", items, 44.85, 45.15, monte_carlo_samples=2000, seed=7)
        self.assertTrue(pass_res["passed"])
        self.assertEqual(pass_res["wc_range_mm"], [44.88, 45.12])
        self.assertGreater(pass_res["monte_carlo"]["yield_pct"], 99.0)

        # Tighter target [44.90, 45.10] -> WC fails (0.12 > 0.10), RSS passes (~0.0735 <= 0.10)
        fail_wc = check_stackup("h_tight", items, 44.90, 45.10, require_wc=True)
        self.assertFalse(fail_wc["passed"])
        self.assertFalse(fail_wc["wc_ok"])
        self.assertTrue(fail_wc["rss_ok"])

    def test_sample_suite_and_swctl_mock_pipeline(self) -> None:
        spec = json.loads((REPO_ROOT / "examples/tolerance_spec_sample.json").read_text(encoding="utf-8"))
        suite = run_tolerance_suite(spec)
        self.assertEqual(suite["tolerance_status"], "PASS")
        self.assertEqual(suite["failed_count"], 0)

        with tempfile.TemporaryDirectory() as td:
            pa_out = Path(td) / "check_result.json"
            exit_code = swctl_main([
                "rebuild",
                "--mock-res", str(REPO_ROOT / "examples/mock_res_sample.json"),
                "--tol-spec", str(REPO_ROOT / "examples/tolerance_spec_sample.json"),
                "--pdf-url", "https://example.invalid/JigAuto/01_PDF/sample.pdf",
                "--power-automate-out", str(pa_out),
            ])
            self.assertEqual(exit_code, 0)
            pa_data = json.loads(pa_out.read_text(encoding="utf-8"))
            self.assertEqual(pa_data["overall_status"], "PASS")
            self.assertEqual(pa_data["interference_count"], 0)
            self.assertEqual(pa_data["tolerance_status"], "PASS")

    def test_power_automate_payload_with_failures(self) -> None:
        cad_res = {
            "ok": True,
            "doc_path": "D:\\DEMO\\jig.SLDASM",
            "feature_error_count": 1,
            "feature_errors": [{"feature": "Fillet3", "error_code": 12}],
            "interference_count": 1,
            "interferences": [{"components": ["BASE-1", "BRACKET-1"], "volume_mm3": 0.45}],
        }
        pa = build_power_automate_payload("DEMO_JIG", cad_res, None)
        self.assertEqual(pa["overall_status"], "FAIL")
        self.assertIn("Fillet3", pa["ng_summary"])
        self.assertIn("BASE-1 x BRACKET-1", pa["ng_summary"])


if __name__ == "__main__":
    unittest.main()
