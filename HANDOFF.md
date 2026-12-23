# HANDOFF — sw-jig-toolkit 開発引き継ぎメモ

- **最終更新**: 2026-12-23
- **ステータス**: 初期MVP実装・全単体テストPASS済

## 完了項目
- [x] `cad_worker/sw_worker.ps1`（`ping` / `rebuild_and_check` / `export_drawing`）
- [x] `jig_tools/jis_fits.py`（JIS B 0401 / ISO 286-2 主要はめあいテーブル φ1〜250mm）
- [x] `jig_tools/tolerance.py`（2本ピン・ボルト通し穴・WC/RSS/モンテカルロ積み上げ）
- [x] `jig_tools/swctl.py`（キュー実行・モック検証・Power Automate `check_result.json` 出力）
- [x] `tests/test_toolkit.py`

## 次の拡張候補（Next Actions）
1. `sw_worker.ps1` に「アセンブリから製作部品のみ自動抽出して部品図PDFを一括生成する `batch_export_parts` アクション」を追加。
2. `tolerance.py` に「温度差による異種材（例：鉄ベース S50C × アルミ A5052）の熱膨張ピッチズレ補正」を追加。
3. PowerShell が GPO 禁止の環境向けに、同じ `req.json` / `res.json` 仕様で動く SOLIDWORKS VBA マクロ版（`.bas` / `.swp`）を追加。
