# sw-jig-toolkit (Generic SOLIDWORKS 2024 Jig Automation Toolkit)

SOLIDWORKS 2024 の治具アセンブリ設計・2D図面PDF出力・公差破綻チェックを、**CAD PC へのソフトインストール不要・Windows 管理者権限不要**で最速化するための汎用ツールキットです。

> [!IMPORTANT]
> このリポジトリは **100%非機密・汎用コード専用** です。社名・顧客名・品番・実寸法・社内サーバーパス・CADバイナリは一切コミットしないでください。社内で参照する場合は「社外 → 社内」の読み取り専用（一方通行）とし、`git remote set-url --push origin DISABLED` を設定してください。

## ディレクトリ構成

- `cad_worker/sw_worker.ps1`: CAD PC のログオン済みデスクトップ上で動かす **ゼロインストール PowerShell 5.1 ワーカー**（SW2024標準同梱 Interop DLL をインメモリ参照）
  - `ping`: SOLIDWORKS 2024 接続確認
  - `rebuild_and_check`: グローバル変数一括更新 → 再構築 → フィーチャーエラー収集 → 3D干渉検出 → 寸法/公差抽出
  - `export_drawing`: `.DRWDOT` 展開 → BOM/自動バルーン（組図）または穴テーブル（部品図） → PDF / `.SLDDRW` 出力
- `jig_tools/jis_fits.py`: JIS B 0401 / ISO 286-2 はめあい公差テーブル（φ1〜250mm、標準ライブラリのみ）
- `jig_tools/tolerance.py`: 治具公差破綻チェッカー（2本ピン丸+丸 / 丸+ダイヤ、ボルト通し穴固定/浮動締結、1D積み上げ WC/RSS/モンテカルロ）
- `jig_tools/swctl.py`: ノートPC / Codex 側 CLI（キュー投入・モック検証・Power Automate 用 `check_result.json` 出力）
- `examples/`: ダミー仕様・ダミー応答 JSON
- `tests/test_toolkit.py`: 全機能の自動単体テスト

## クイックスタート

### 1. オフライン動作確認（自宅PC / CI / SOLIDWORKS なし環境）
```bash
python3 -m unittest discover -s tests -v

# 公差チェック単体実行
python3 -m jig_tools.swctl check-tol --spec examples/tolerance_spec_sample.json

# モックCAD応答 + 公差チェック + Power Automate用 check_result.json 生成
python3 -m jig_tools.swctl rebuild \
  --mock-res examples/mock_res_sample.json \
  --tol-spec examples/tolerance_spec_sample.json \
  --power-automate-out /tmp/check_result.json
```

### 2. CAD PC 側での起動（インストール不要・管理者権限不要）
CAD PC で SOLIDWORKS 2024 を起動した状態で、通常の PowerShell から実行します。
```powershell
powershell.exe -ExecutionPolicy Bypass -File .\cad_worker\sw_worker.ps1 -QueueDir "$env:USERPROFILE\sw_queue"
```

### 3. ノートPC（Codex）側からの実行
```bash
python -m jig_tools.swctl ping --queue-dir "C:\Users\<user>\sw_queue"
python -m jig_tools.swctl rebuild --queue-dir "C:\Users\<user>\sw_queue" \
  --req examples/req_rebuild_sample.json \
  --tol-spec examples/tolerance_spec_sample.json \
  --power-automate-out "C:\Users\<user>\OneDrive - Company\JigAuto\02_Results\check_result.json"
```
