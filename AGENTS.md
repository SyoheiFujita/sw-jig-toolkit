# AGENTS.md — Generic SOLIDWORKS 2024 Jig Toolkit Rules

## 1. セッション開始時
1. `git pull` で最新状態を取得する。
2. `HANDOFF.md` を読み込み、未完了タスクを確認する。

## 2. 開発・検証ルール
- GUI操作（Playwright MCP 等）は使用しない。
- CAD操作は `cad_worker/sw_worker.ps1` の JSON キュー方式でバッチ実行する。
- `jig_tools/` は Python 標準ライブラリのみで構成し、外部パッケージ依存を増やさない。
- `cad_worker/sw_worker.ps1` 内のインライン C# は Windows PowerShell 5.1 互換のため **C# 5.0 構文**（文字列補間 `$"..."`・`?.`・インライン `out` 宣言の禁止）を維持する。
- 変更後は必ず `python3 -m unittest discover -s tests -v` を実行して全テスト PASS を確認する。

## 3. セキュリティ（厳守）
- このリポジトリには **ダミー値・汎用ロジックのみ** を置き、社内固有データ（社名・案件名・品番・実寸法・CADファイル・PDF・認証情報）は一切含めない。
- 社内で参照専用として使う場合は `git remote set-url --push origin DISABLED` で誤プッシュを防止する。
