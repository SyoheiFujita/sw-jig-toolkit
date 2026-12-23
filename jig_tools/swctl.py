"""CLI controller for SOLIDWORKS 2024 zero-install queue worker + jig tolerance suite.

Usage examples:
  python -m jig_tools.swctl ping --queue-dir ./queue
  python -m jig_tools.swctl check-tol --spec examples/tolerance_spec_sample.json
  python -m jig_tools.swctl rebuild --queue-dir ./queue --req examples/req_rebuild_sample.json \
      --tol-spec examples/tolerance_spec_sample.json --power-automate-out ./check_result.json
  python -m jig_tools.swctl rebuild --mock-res examples/mock_res_sample.json \
      --tol-spec examples/tolerance_spec_sample.json --power-automate-out ./check_result.json
  python -m jig_tools.swctl draw --queue-dir ./queue --req examples/req_drawing_sample.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from .tolerance import run_tolerance_suite


def send_queue_request(
    queue_dir: Path,
    payload: dict[str, Any],
    timeout_sec: float = 120.0,
    poll_sec: float = 0.25,
) -> dict[str, Any]:
    """Drop req.json into queue_dir atomically and wait for res.json."""
    queue_dir.mkdir(parents=True, exist_ok=True)
    req_file = queue_dir / "req.json"
    res_file = queue_dir / "res.json"
    tmp_file = queue_dir / "req.json.tmp"

    if res_file.exists():
        res_file.unlink()

    tmp_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_file, req_file)

    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if res_file.exists():
            time.sleep(0.05)
            raw = res_file.read_text(encoding="utf-8-sig")
            res_file.unlink(missing_ok=True)
            return json.loads(raw)
        time.sleep(poll_sec)

    raise TimeoutError(
        f"Timed out after {timeout_sec}s waiting for {res_file}. "
        "Is cad_worker/sw_worker.ps1 running on the CAD PC?"
    )


def build_power_automate_payload(
    jig_name: str,
    cad_res: dict[str, Any],
    tol_res: dict[str, Any] | None,
    pdf_url: str = "",
) -> dict[str, Any]:
    """Build compact JSON matching Power Automate Flow 1 schema (check_result.json)."""
    feat_err_cnt = int(cad_res.get("feature_error_count", len(cad_res.get("feature_errors", []))))
    int_cnt = int(cad_res.get("interference_count", len(cad_res.get("interferences", []))))

    ng_parts: list[str] = []
    if feat_err_cnt > 0:
        feat_names = [e.get("feature", "?") for e in cad_res.get("feature_errors", [])[:5]]
        ng_parts.append(f"Feature errors ({feat_err_cnt}): {', '.join(feat_names)}")

    if int_cnt > 0:
        for it in cad_res.get("interferences", [])[:5]:
            pair = " x ".join(it.get("components", []))
            ng_parts.append(f"Interference {pair} ({it.get('volume_mm3', 0)} mm3)")

    tol_status = "SKIPPED"
    if tol_res is not None:
        tol_status = tol_res["tolerance_status"]
        if tol_res["failed_count"] > 0:
            ng_parts.append(tol_res["ng_summary"])

    return {
        "jig_name": jig_name,
        "assy_path": cad_res.get("doc_path", ""),
        "config_name": cad_res.get("config_name", ""),
        "feature_errors": feat_err_cnt,
        "interference_count": int_cnt,
        "tolerance_status": tol_status,
        "overall_status": (
            "PASS"
            if (feat_err_cnt == 0 and int_cnt == 0 and tol_status in ("PASS", "SKIPPED"))
            else "FAIL"
        ),
        "ng_summary": " / ".join(ng_parts) if ng_parts else "All CAD & tolerance checks passed.",
        "pdf_url": pdf_url,
    }


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="swctl",
        description="SOLIDWORKS 2024 Jig Automation CLI (Zero-Install Queue + Tolerance Checker)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # ping
    p_ping = sub.add_parser("ping", help="Check connection to sw_worker.ps1")
    p_ping.add_argument("--queue-dir", type=Path, required=True)
    p_ping.add_argument("--timeout", type=float, default=15.0)

    # check-tol (offline tolerance check only)
    p_tol = sub.add_parser("check-tol", help="Run jig tolerance checks offline (no CAD PC needed)")
    p_tol.add_argument("--spec", type=Path, required=True)
    p_tol.add_argument("--out", type=Path, default=None)

    # rebuild (CAD rebuild_and_check + optional tolerance suite + optional Power Automate JSON)
    p_reb = sub.add_parser("rebuild", help="Rebuild CAD, check interferences, and run tolerance suite")
    p_reb.add_argument("--queue-dir", type=Path, default=None)
    p_reb.add_argument("--req", type=Path, default=None, help="Path to rebuild request JSON")
    p_reb.add_argument("--mock-res", type=Path, default=None, help="Use mock CAD result JSON (offline testing)")
    p_reb.add_argument("--tol-spec", type=Path, default=None, help="Optional tolerance spec JSON")
    p_reb.add_argument("--jig-name", type=str, default=None)
    p_reb.add_argument("--pdf-url", type=str, default="")
    p_reb.add_argument("--power-automate-out", type=Path, default=None)
    p_reb.add_argument("--timeout", type=float, default=180.0)

    # draw (export drawing PDF / BOM / Hole Table)
    p_drw = sub.add_parser("draw", help="Export 2D drawing PDF via sw_worker.ps1")
    p_drw.add_argument("--queue-dir", type=Path, required=True)
    p_drw.add_argument("--req", type=Path, required=True)
    p_drw.add_argument("--timeout", type=float, default=180.0)

    args = parser.parse_args(argv)

    if args.cmd == "ping":
        res = send_queue_request(args.queue_dir, {"action": "ping"}, timeout_sec=args.timeout)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1

    if args.cmd == "check-tol":
        spec = _load_json(args.spec)
        tol_res = run_tolerance_suite(spec)
        text = json.dumps(tol_res, ensure_ascii=False, indent=2)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
        print(text)
        return 0 if tol_res["tolerance_status"] == "PASS" else 2

    if args.cmd == "rebuild":
        if args.mock_res:
            cad_res = _load_json(args.mock_res)
        else:
            if not args.queue_dir or not args.req:
                parser.error("Provide either --mock-res or both --queue-dir and --req.")
            req_payload = _load_json(args.req)
            req_payload.setdefault("action", "rebuild_and_check")
            cad_res = send_queue_request(args.queue_dir, req_payload, timeout_sec=args.timeout)

        tol_res = run_tolerance_suite(_load_json(args.tol_spec)) if args.tol_spec else None
        jig_name = (
            args.jig_name
            or (tol_res["jig_name"] if tol_res else None)
            or Path(cad_res.get("doc_path", "sample_jig")).stem
        )
        pa_payload = build_power_automate_payload(
            jig_name=jig_name,
            cad_res=cad_res,
            tol_res=tol_res,
            pdf_url=args.pdf_url,
        )

        if args.power_automate_out:
            args.power_automate_out.parent.mkdir(parents=True, exist_ok=True)
            args.power_automate_out.write_text(
                json.dumps(pa_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        combined = {
            "cad": cad_res,
            "tolerance": tol_res,
            "power_automate_summary": pa_payload,
        }
        print(json.dumps(combined, ensure_ascii=False, indent=2))
        return 0 if (cad_res.get("ok") and pa_payload["overall_status"] == "PASS") else 2

    if args.cmd == "draw":
        req_payload = _load_json(args.req)
        req_payload["action"] = "export_drawing"
        res = send_queue_request(args.queue_dir, req_payload, timeout_sec=args.timeout)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
