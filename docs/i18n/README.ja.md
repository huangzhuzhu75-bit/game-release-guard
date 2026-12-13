<div align="center">

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · **日本語** · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)

</div>

![Game Release Guard  -  Protect your game. From day one.](../../docs/assets/hero.svg)

<h1 align="center">Game Release Guard</h1>
<p align="center"><strong>Protect your game. From day one.</strong><br/>開発の初日から、あなたのゲームを守る。</p>
<p align="center">Unity・Unreal・Godot・Cocos Creator・GameMaker 向けの三層リリース保護：<strong>ローカル CLI/GUI ツールキット + 5エンジン対応 AI Skill + ゼロ依存ローカル MCP サーバー</strong>。</p>

[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![Early Development](https://img.shields.io/badge/status-Early%20Development-466985)](#status)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3675a8)](#quick-start)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b)](../../LICENSE)

**v0.8.8 · 5エンジン対応ゼロ Python 単一バイナリ (`grg`) + バイリンガル・オフラインローカルコンソール + バイリンガル 5エンジン AI Skill（17 ファイル）+ 15ツール搭載バイリンガル・ローカル MCP（32 KiB コンテキスト保護ページング、Go / Python 完全同期）。** ネイティブ単一バイナリ（Windows / macOS Apple Silicon & Intel / Linux、約 7–8 MB、Python や外部 DLL 不要）を1つダウンロードするだけで、ダークテーマのオフライン Web UI（`127.0.0.1` ループバック限定、CSRF トークン保護、ZH/EN 即時切替、5エンジン全対応ワークスペース）を起動でき、フル CLI ワークフロー（Unity 6、Unreal 5、Godot 4.x `scan/plan/build/verify/launch/pck-inspect`、**Cocos Creator 3.x/4.x `cocos scan`** の既定 `<project>/build/<target>` 対応、**GameMaker `gamemaker scan`**、シャノンエントロピー機密・ビルド衛生監査および `recon_exposure` サマリー、`build-script`、`audit --report-dir`、レガシー schema 2 バックアップ復元）や 15ツール対応ローカル MCP サーバー（`grg mcp [--lang bilingual|zh|en]` および互換の `python -m steam_release_guard mcp` は共に 15ツール・`0.8.8`、32 KiB インライン配信予算と `grg_read_chunk` ページングを搭載）を利用できます。カスタム Godot AES エクスポートテンプレートのソースビルドは、互換維持されたレガシー Python パイプライン経由で提供されます。プリビルドバイナリは [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) から、ソースは [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) または Git から取得してください。

[対リバースエンジニアリング設計](#anti-re) · [クイックスタート](#quick-start) · [Skill の導入](#ai-skill) · [ローカル MCP サーバー](#local-mcp) · [機能とステータス](#advanced) · [セキュリティ境界](#boundaries) · [検証エビデンス](#validation)

## 主要機能（3つの提供ライン）

| 提供ライン / 機能 | 提供内容 |
|---|---|
| **1. エンジンリリース・ツールキット（ゼロ Python `grg` + 互換 Python CLI/GUI）** | Unity 6 & Unreal 5 のバックアップ、復元、設定適用、シンボル分離、監査、ロールバック。**Godot 4.6.3 / 4.7.2 ネイティブ保護**（`grg godot scan/plan/build/verify/launch/pck-inspect`：GDMaim 0.4.0 シンボル難読化、PCK v3/v4、外部バージョン固定 Ed25519 署名・検証、ハンドルロック付き検証後起動。レガシー Python ではカスタム 3D AES-256 テンプレートビルドと 57 KB C ランチャーを継続提供）。 |
| **2. バイリンガル 5エンジン独立 AI Skill** | 単一フォルダの [Skill ZIP](../../downloads/game-release-guard-skill.zip)（17 ファイル、Python 不要、`SKILL.md` / `SKILL.en.md` と全 5 エンジンのバイリンガルガイドを収録）。多言語でのセキュア開発、読み取り専用レビュー、承認済みハードニングに対応。 |
| **3. ゼロ依存バイリンガル・ローカル MCP サーバー（15 ツール）** | ネイティブ `grg mcp [--lang bilingual\|zh\|en]`（Python 不要）と互換 `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` は共に 15 ツール・`0.8.8` で同期。既定で EN/ZH バイリンガル説明を提供し、読み取り専用 11 ツール（32 KiB インライン予算 + `grg_read_chunk` LRU セッションページング）と二重承認ゲート付き書き込み 2 ツール（`dry_run=false` + `confirm=true`）を備えます。 |
| **Cocos Creator & GameMaker ネイティブ読み取り専用監査 + Skill** | ネイティブ `grg cocos scan` / `grg gamemaker scan` および MCP `grg_cocos_scan` / `grg_gamemaker_scan`（Creator バージョン、`cc/env`、`script-backup` 漏洩、Native JSC/Web 境界、`.yyp`、`Included Files`、`data.win` IFF VM/YYC 指標を検出）+ AI Skill ガイド。ローカル自動暗号化ツールは提供しません。 |

**各ラインは単体でも組み合わせても利用可能です。** AI Skill と単一バイナリ `grg`（CLI / オフライン Web UI / MCP）は Python 不要、互換レガシー Python ツールキットは Python 3.10+ が必要です。

<a id="setup-ai"></a>
## v0.8.8 新機能：ワンクリック AI アシスタント連携（`grg setup-ai`）+ 9言語自動トリガー Skill

単一の `grg` バイナリだけで **Claude Code、Cursor、OpenAI Codex、Antigravity / OpenClaw（`~/.agents`）** にワンクリック導入できます（全17ファイルの Skill をバイナリ内蔵、追加 ZIP 不要）：
- **9言語の自然な自動トリガー（`SKILL.md`）**：日本語、英語、中国語、韓国語、スペイン語、フランス語、ドイツ語、ポルトガル語、ロシア語でリリース前保護・難読化・`.pdb`/`.map` 除去を依頼すると自動起動します。
- **既定は 100% 読み取り専用プレビュー、`--apply` で安全適用**：`grg setup-ai` は既定でファイルを一切変更しません。`--apply` 指定時に既存 JSON/TOML のタイムスタンプ付き `.bak` バックアップを作成し、`"game-release-guard"` ローカルオフライン stdio MCP のみを安全にマージします（`grg ui` の **AI Setup** タブにも対応）。

```shell
./grg setup-ai          # 100% 読み取り専用プレビュー（変更ファイル 0）
./grg setup-ai --apply  # 内蔵 9言語 Skill を導入し、.bak 付きでローカルオフライン stdio MCP を統合
```

<a id="deployment-profiles"></a>
## v0.8.8 新機能：アップデート・パッチ検出 + ワンクリック自動判定（`--profile auto`・既定）

`v0.8.8` ではデフォルト完全オフライン・ゼロテレメトリを維持したまま、3層のアップデート・パッチ検出機能を追加しました。
- **オプトイン自己アップデート確認（`grg update-check` + Web UI「Check Updates」ボタン）**：起動時に自動通信しません。明示的に実行した場合のみ GitHub Releases API（5秒タイムアウト、`HTTP_PROXY`/`HTTPS_PROXY` 対応）を確認し、`UP_TO_DATE` / `UPDATE_AVAILABLE` / `OFFLINE` を返します。
- **100% オフライン・ビルドパッチ差分検査（`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + Web UI & ローカルオフライン stdio MCP `grg_patch_check`）**：新ビルドと旧ディレクトリまたはマニフェスト JSON を SHA-256 で比較し、追加/変更/削除ファイル、バイト差分、`re_seal_required` を報告し、新たに混入した `.pdb`/`.map`/`.env`/秘密鍵/高エントロピー漏洩をブロックします。
- **ゲームパッチ・ホットアップデート経路の自動認識（`--profile auto` 内蔵）**：`project.manifest`、`version.manifest`、`hot-update`、`Addressables` リモートカタログ、`AssetBundle` リモート URL、`PatchDownloader`、`SteamAutoUpdate` を識別し、`update_channel_detected: true` と HTTPS + Ed25519 検証ガイドを出力します。
- **v0.8.8 読み取り完全性とマニフェスト検証強化**：選択されたプロジェクトやビルドファイルがロック・読み取り不可の場合は Inspection incomplete エラーで明示停止し、patch-check は重複ベースラインパスを拒否します。Windows パス検証プローブを軽量化し、CI macOS ランナーを macos-14 に更新しました。
- **v0.8.8 デモ範囲・未公開コンテンツ漏洩防止ガード（`grg demo-check` + Web UI + 15番目のオフライン MCP ツール `grg_demo_check`）**：クリーンなデモから `--init-allowlist` で決定論的許可リストを生成し、`grg demo-check --build <dir> --allowlist <file> [--strict-hash]` で未公開の製品版シーン・スクリプト・アセットをブロック（`DEMO_SCOPE_UNEXPECTED_FILE`、終了コード `2`）、重複パス拒否、`unchecked_mutable_paths` の明示、ロック済みファイル時の `Inspection incomplete` 停止、および CI `macos-latest` と Windows 排他ロックテスト修正を実装しました。

Game Release Guard は Go CLI、Python CLI、オフライン Web UI（`grg ui`）、および 15ツール搭載ローカルオフライン stdio MCP 全体で **`--profile auto` ワンクリック自動判定**を既定とし、手動上書きにも対応します。

| デプロイプロファイル | フラグ（別名 `--mode`） | 判定ロジックと対象構成 | 検査とガイダンスの焦点 |
|---|---|---|---|
| **自動判定** *（既定）* | `--profile auto` | 読み取り専用でネットワーク SDK、非 localhost API/ログイン URL、およびパッチ/ホットアップデート経路を検出（ドキュメント URL は除外）。 | **0 件 -> `offline`**（サーバー不要の単体ローカル）；**1 件以上 -> `online`**（マルチプレイヤー）へ自動切替し、`profile_detected_signals` と `update_channel_detected` を報告。 |
| **シングルプレイヤー / オフライン** *（手動）* | `--profile offline` | 100% ローカル単体ゲーム（サーバー不要） | `.pdb`/`.map`/インラインソースマップ除去、高エントロピー機密検査、署名鍵のパッケージ外保管、ドライバー不要 OS ファイルロック、残存 `localhost`/staging URL 検出（`OFFLINE_LEFTOVER_DEV_ENDPOINT`）。単体ゲームにサーバー構築を要求しません。 |
| **マルチプレイヤー / サーバー連携** *（手動）* | `--profile online` | オンライン、協力プレイ、ライブサービスゲーム | 全ローカル検査に加え、非 localhost 平文 `http://`/`ws://`（`ONLINE_CLEARTEXT_ENDPOINT`）と TLS 検証バイパス（`ONLINE_INSECURE_TLS`）をブロックし、クライアント混入の管理鍵や `.env`（`ONLINE_CLIENT_AUTHORITY_RISK`）および**クライアント vs サーバー権限境界チェックリスト**を出力します。 |

```shell
# 100% オフライン・パッチ差分検査 & オプトイン更新確認：
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg update-check

# ワンクリック自動判定（既定 --profile auto）と手動切替：
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
```

<a id="anti-re"></a>
## リバースエンジニアリング（RE）への対抗設計

攻撃者が多用する4つの逆解析・情報漏洩ベクターに対し、Game Release Guard はローカル・オフライン環境で**4層の多層防御**を5エンジン横断で適用し、逆コンパイル・展開抽出・シンボル/機密漏洩・改ざんのコストを引き上げつつ、セキュリティ境界を誠実に明示します。

![Game Release Guard  -  Anti-Reverse-Engineering Defense Overview](../../docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>5エンジン防御レイヤー &amp; セキュリティ境界の詳細マインドマップ（高精細 SVG・クリックで折りたたみ）</strong></summary>

![Game Release Guard Anti-Reverse-Engineering Defense Map](../../docs/assets/anti-re-mindmap-en.svg)

</details>

<a id="quick-start"></a>
## 30秒クイックスタート

**AI ガイドだけ使いたい場合：[完全版 Skill ZIP](../../downloads/game-release-guard-skill.zip) をダウンロードし、下記の[共通プロンプト](#use-with-ai)をアシスタントに渡すだけ。Python 不要です。**

**どのマシンでも Python なしでローカル実行したい場合（単一 7–8 MB バイナリ）：** [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) から OS に合うネイティブバイナリ（`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`）を取得します。

```shell
# Windows は grg-windows-amd64.exe をダブルクリックでローカル Web UI を起動、またはターミナルから実行：
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard Local Offline Console (English Live Screenshot)](../../docs/assets/webui-console-en.png)

レガシー Python ツールキットを使用する場合は、既存の **Python 3.10+** が必要です（Tk GUI には `tkinter` が必要）。標準ライブラリのみで動作し、`pip install` は不要です。アダプターは Windows / Steam 向けであり、クロスプラットフォーム Go バイナリおよび CI はツールロジックを検証するもので、ゲームエンジンの自動インストールは行いません。

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

旧称は Steam Release Guard です。互換性のため Python パッケージと CLI 名は `steam_release_guard` のまま維持されており、既存の Unity メニュー名やプライベートバックアップディレクトリ名も保持されています。

Windows では `Launch.cmd` のダブルクリックで GUI を起動できます。Python が見つからない場合は、既存のインタプリタパスを `.local/python-path.txt` に記載するか、環境変数 `SRG_PYTHON` を設定してください。以下の例をご自身の**テスト用コピー**のパスに置き換えてプレビューします。

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

実プロジェクトでの初回手順：エンジンと同期ツールを終了 → フルバックアップ作成 → 検証 → 新規ディレクトリへ復元 → そのコピー上で作業。ファイル変更を伴う `apply` は毎回プロジェクト外への検証済み新規バックアップを必須とし、失敗時は即停止します。プレビューを確認し明示的に書き込みを承認してください（`--yes` のみで自動承認にはなりません）。[バックアップ手順](../../workflows/backup.md) · [詳細ガイド（中国語）](../../docs/USAGE.zh-CN.md)

<details>
<summary>バックアップ・検査・復旧コマンド</summary>

```powershell
python -m steam_release_guard backup "D:/Games/MyGame" --backup-dir "D:/PrivateBackups/MyGame" --dry-run --json
python -m steam_release_guard backup "D:/Games/MyGame" --backup-dir "D:/PrivateBackups/MyGame" --yes --json
python -m steam_release_guard backup-verify "D:/PrivateBackups/MyGame/BACKUP_ID" --json
python -m steam_release_guard backup-restore "D:/PrivateBackups/MyGame/BACKUP_ID" --output "D:/Games/MyGame-Copy" --dry-run --json
python -m steam_release_guard backup-restore "D:/PrivateBackups/MyGame/BACKUP_ID" --output "D:/Games/MyGame-Copy" --yes --json
python -m steam_release_guard audit "D:/Games/MyGame-Copy" --build "D:/Builds/MyGame-v1"
python -m steam_release_guard stage "D:/Builds/MyGame-v1" --release "D:/Release/MyGame-v1" --symbols "D:/PrivateSymbols/MyGame-v1" --dry-run --json
python -m steam_release_guard stage-cleanup "D:/PrivateSymbols/MyGame-v1/srg-stage-journal.json" --dry-run --json
python -m steam_release_guard rollback "D:/Games/MyGame-Copy" --dry-run --json
python -m steam_release_guard build-script "D:/Games/MyGame-Copy" --tool "D:/Engines/Unity/Editor/Unity.exe" --output "D:/Builds/MyGame-v2" --save "D:/Builds/build-my-game-v2.ps1" --dry-run --json
python -m steam_release_guard advanced --help
```

`BACKUP_ID` はバックアップ実行時に返された実際のディレクトリ名に置き換えてください。復元先ディレクトリは未作成である必要があります。stage の3ディレクトリは入れ子にできず、リリース先／プライベートシンボル先は新規または空である必要があります。`audit` は `--json` 指定時でも **HTML/JSON レポートを書き出す**ため、既定の読み取り専用 AI レビューでは自動実行しないでください。ビルドスクリプトは生成のみで実行しません。既存の CLI・GUI・レポート・ロールバック入口はすべて維持されています。

[Unity](../../workflows/unity-release.md) · [Unreal](../../workflows/unreal-release.md) · [パッケージ検査](../../workflows/security-audit.md) · [ロールバックとクリーンアップ](../../workflows/rollback.md)（詳細ワークフローは現在中国語です）
</details>

<a id="ai-skill"></a>
## AI Skill：普段お使いの AI アシスタントで利用

**1つの Skill、1つのプロンプト。** 下のどの AI ボタンをクリックしても同じ共通手順へ移動します。Markdown を読める他のアシスタントでも同じ手順で利用できます。

<p>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/deepseek.svg" width="144" height="34" alt="DeepSeek" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/claude-code.svg" width="144" height="34" alt="Claude Code" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/codex.svg" width="144" height="34" alt="OpenAI Codex" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/workbuddy.svg" width="144" height="34" alt="WorkBuddy" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/opencode.svg" width="144" height="34" alt="OpenCode" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/hermes.svg" width="144" height="34" alt="Hermes" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/antigravity.svg" width="144" height="34" alt="Antigravity" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/gemini.svg" width="144" height="34" alt="Gemini CLI" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/grok-build.svg" width="144" height="34" alt="Grok Build" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/kimi.svg" width="144" height="34" alt="Kimi CLI" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/cursor.svg" width="144" height="34" alt="Cursor" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/qwen.svg" width="144" height="34" alt="Qwen Code" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/qoder.svg" width="144" height="34" alt="Qoder CLI" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/copilot.svg" width="144" height="34" alt="GitHub Copilot" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/pi.svg" width="144" height="34" alt="Pi" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/kiro.svg" width="144" height="34" alt="Kiro CLI" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/kilo.svg" width="144" height="34" alt="Kilo" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/mistral-vibe.svg" width="144" height="34" alt="Mistral Vibe" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/reasonix.svg" width="144" height="34" alt="Reasonix" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/aider.svg" width="144" height="34" alt="Aider" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/devin.svg" width="144" height="34" alt="Devin" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/trae.svg" width="144" height="34" alt="Trae" /></a>
</p>

<a id="use-with-ai"></a>
### AI にコピーして渡すプロンプト

```text
Read README.md and skills/game-release-guard/SKILL.en.md (or skills/game-release-guard/SKILL.md) at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

**直接ダウンロード：** [独立 Skill ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.en.md](../../skills/game-release-guard/SKILL.en.md) · [SKILL.md](../../skills/game-release-guard/SKILL.md) · [LICENSE](../../skills/game-release-guard/LICENSE)

ZIP にはバイリンガルの中核 Skill（`SKILL.md` / `SKILL.en.md`）、5エンジンすべてのバイリンガルガイド、MIT + Commons Clause ライセンス、導入・プロンプト例（全 17 ファイル、Python 不要）が含まれます。フォルダ構成をそのまま保ってください。AI はプロジェクトを識別した後、該当エンジンのガイドのみを読み込みます。オフライン時はローカルフォルダを渡し、日本語での応答を指示してください。

[中文使用说明](../../skills/game-release-guard/INSTALL.md) · [English guide](../../skills/game-release-guard/INSTALL.en.md) · [Example prompts](../../skills/game-release-guard/EXAMPLES.en.md)

<a id="local-mcp"></a>
## ローカル・オフライン stdio MCP（標準ライブラリのみ・リモートサーバー不使用）

Claude Desktop・Cursor・Antigravity・Codex などの MCP クライアントから、サードパーティパッケージなしで**ローカル検査・バックアップツールを直接呼び出す**には次を実行します。

```shell
python -m steam_release_guard mcp
```

- **プロトコル**：標準 JSON-RPC 2.0 over stdio（改行区切り `jsonl` と `Content-Length` フレーミング両対応、MCP `2024-11-05` & `2025-03-26`、`2025-03-26` JSON-RPC バッチリクエスト、未知ツールに対するトップレベル JSON-RPC プロトコルエラー `-32602`）。
- **13 のローカルツール**：読み取り専用 11 ツール（`grg_plan`、`grg_audit`、`grg_security_inspect`、`grg_unity_inspect`、`grg_integrity_verify`、`grg_unreal_plan`、`grg_godot_scan`、`grg_cocos_scan`、`grg_gamemaker_scan`、`grg_backup_verify`、`grg_read_chunk`）+ 同意ゲート付き書き込み 2 ツール（`grg_backup`、`grg_stage`。既定 `dry_run=true`、書き込みには `dry_run=false` と `confirm=true` の両方が必要）。
- **32 KiB インライン予算 & 読み取り専用ホストロック範囲**：読み取り専用 11 ツールは検査対象プロジェクト／ビルドを一切変更せず、HTML/JSON レポートも作成しません。応答が 32 KiB（32,768 UTF-8 バイト）を超えるとセッション内 LRU メモリキャッシュ（最大 16 件）に保持され、`chunk_id` を含む軽量ラッパーを返します。呼び出し元は `grg_read_chunk` でバイトオフセット単位にページング取得でき、コンテキストウィンドウの溢れを防ぎます（32 KiB 以下はそのまま返却）。同時書き込みによるダーティリードを防ぐため、`grg_audit` は初回実行時に `SRG_LOCK_DIRECTORY`（既定 `<temp>/steam-release-guard-locks`）内に 0 バイトの協調ロックファイル `writer.lock` を取得します。
- **安全境界**：完全オフライン、エンジンビルドを起動せず、鍵を出力せず、クライアントのグローバル設定を自動編集しません。

MCP クライアント設定例（推奨：**ゼロ Python 単一バイナリ `grg`** を直接指定。`python -B -m steam_release_guard mcp` も継続サポート）：

```json
{
  "mcpServers": {
    "game-release-guard": {
      "command": "D:/path/to/grg-windows-amd64.exe",
      "args": ["mcp"]
    }
  }
}
```

## Unity 機能

- Unity 6 の Editor-only エントリを `Assets/SteamReleaseGuard/Editor/` に配置します。インストール自体は `PlayerSettings` を変更しません。専用メニューは非開発・スクリプトデバッグ無効・Profiler 無効で Windows x64 IL2CPP をビルドします。
- 検証対象は本ツール固有のビルド経路のみです。通常の Build、カスタムパイプライン、Addressables、AssetBundles は別途統合が必要です。シーンや設定の上書きを無言で無視しないよう、カスタム Build Profile は現在拒否します。
- 正常終了時は設定を復元しますが、クラッシュや強制終了後は手動確認が必要です。Obfuz ビルドは検証済みフルバックアップから復元したコピー上でのみ実行します。
- Obfuz 4.0.0 は明示的な型リスト・除外リストを使用し、既定でフィールドを保持し、プライベートマッピングとアセンブリ証跡を保存します。文字列／制御フロー保護は現在拒否され、metadata 暗号化は未実装です。
- IL2CPP でも解析可能なネイティブコード・文字列・metadata は残ります。`global-metadata.dat` や実行必須プラグインを削除しないでください。

## Unreal 機能

- 基本アダプターは Shipping 構成、配布用デバッグファイル除外、設定チェックを提供します。GUID やソース版エンジンの関連付けは確認済みバージョンとみなしません。プラットフォーム上書き、Target ルール、UAT ログは別途確認が必要です。
- 高度な schema 2 では `pak-only` または `pak+iostore` を明示選択でき、各 CryptoKeys スイッチを独立制御し、鍵保持とロールバックを備えます。現在の Windows/UAT プロファイルでは `iostore-only` は未検証のため書き込み前に停止します。schema 1 からの自動移行は行いません。
- Pak と IoStore はバージョン・ヘルプ引数・証跡を独立して検証します。UE 5.6 IoStoreUtilities は公式 `UnrealPak.exe IoStore` モジュールエントリを使用します。ツール欠如、非互換バージョン、未対応引数は NOT_VERIFIED となります。
- レガシー基本オプション `--encrypt-pak-index` は `UsePakFile=True` を設定しつつ `bUseIoStore` を維持します。使用前にこのコンテナ変更を確認してください。インデックス暗号化はアセット本体や IoStore の暗号化を証明しません。
- AES 検証は既存の非ゼロ 32 バイト鍵素材のみを確認します。署名フィールドのエンコード検査は有効な RSA 鍵ペアや署名の証明ではありません。本番鍵の生成・ローテーションや全アセット自動暗号化は行いません。

## Godot・Cocos Creator・GameMaker

- [Godot 4.x](../../skills/game-release-guard/engines/godot.en.md)：ゼロ Python 単一バイナリ `grg` が `godot scan`、`godot plan`、`godot build`（外部バージョン固定 Ed25519 署名鍵必須、PCK v3/v4 エクスポート、プローブ、`--gdmaim-archive` GDMaim 0.4.0 シンボル難読化対応）、`godot pck-inspect`、`godot verify`（外部信頼公開鍵のみを用いてファイルとサブディレクトリを大文字小文字区別で全件検証）、ゼロ DLL の `godot launch`（起動直前と終了後に余剰ファイル・サブディレクトリがないか再検査）および読み取り専用 MCP `grg_godot_scan` をネイティブ提供します。**残留リスク**：OS ハンドルロック（Windows `FILE_SHARE_READ` / Unix `O_NOFOLLOW`）は実行中の署名済みマニフェスト対象ファイルの改変・削除・リネームを防ぎますが、一般ユーザー書き込み可能なディレクトリへ別プロセスが新規ファイルやサブディレクトリを追加することまでは防げません。本番リリースは一般ユーザーが書き込めない場所（標準権限の `Program Files` / SteamApps など）に配置してください。カスタム 3D AES-256 エクスポートテンプレートビルドと旧 57 KB C Win64 ランチャーは互換 Python モジュール `python -m steam_release_guard.protection.godot` に残されています。GDScript トークン／圧縮は暗号化ではなく、コールドキャッシュ初回起動は引き続き `NOT_VERIFIED` です。
- [Cocos Creator 3.x / 4.x](../../skills/game-release-guard/engines/cocos-creator.en.md)：ゼロ Python `grg cocos scan <project> [--build <dir>]`（既定の `<project>/build/<target>` とプロジェクト外ディレクトリの両対応）+ MCP `grg_cocos_scan` + AI Skill ガイド。`package.json#creator.version`（アプリ `version` ではない）からバージョンを判定し、`cc/env` ガード、高エントロピーリテラル、平文 `http://` ホットアップデート URL、`script-backup`/`.map`/インライン `sourceMappingURL=data:`/`settings.json` `debug=true`/`.env`/`.pdb`/`.git` 漏洩を検査し、Native `.jsc` と Web ビルドの境界を分離します。実機 Cocos Creator `3.8.8` IDE の正・負対照ビルドで検証済みです。
- [GameMaker](../../skills/game-release-guard/engines/gamemaker.en.md)：ゼロ Python `grg gamemaker scan <project-or-yyp> [--build <dir>]` + MCP `grg_gamemaker_scan` + AI Skill ガイド。末尾カンマ付き `.yyp` の寛容パース、`IDEVersion` と Runtime の区別、`debug_mode`/`code_is_compiled()`/高エントロピー/機密情報および高リスク `datafiles/`（`Included Files`）の検出、さらにパッケージ済み `data.win`/`game.unx` の IFF `FORM` チャンク読み取り専用検査による VM vs YYC 指標判定（ネイティブコンパイルは暗号化ではない）を行います。実機 GameMaker `2024.14.4.222` `.yyp` プロジェクトで検証済みです（`data.win` のコンパイルには IDE アカウントのログインが必要）。

実機 Cocos Creator `3.8.8` の正・負 IDE ビルドおよび実機 GameMaker `2024.14.4.222` `.yyp` スキャンは検証済みです。両エンジンともローカル自動暗号化ツールは提供せず、GameMaker IDE での `data.win` コンパイルは認証済み IDE ログインに依存します。

<a id="advanced"></a>
## 高度な保護：機能とステータス

<a id="status"></a>
**Implemented** = コード実装済み、**Tested** = 指定範囲をテスト済み、**Not Verified** = 実証エビデンス不足、**Not Implemented** = 未実装。実装・テスト・防御効果は別個の主張です。

| 機能 | 実装済み / テスト済み | 未検証 / 未実装 |
|---|---|---|
| バックアップ・トランザクション・ロールバック・CLI / GUI | **Implemented · Tested**：合成プロジェクト、障害復旧、実 Tk コールバック、実機 Unity 6 バックアップ／復元／ロールバック検証済み | 電源断、プロジェクト外依存、異ホスト間復元は非保証 |
| ローカルバイリンガル MCP サーバー（Go & Python 15 ツール） | **Implemented · Tested**：JSON-RPC 2.0 `jsonl` & `Content-Length`、全 15 ツール（`grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk` 含む）、32 KiB インライン予算 + 16 件 LRU セッションページング、`--lang bilingual/zh/en` 説明、同意ゲート拒否・改ざん検出 | グローバル設定は自動変更しない。自動ビルド・外部アップロードなし |
| Godot 4.6.3 / 4.7.2 プログラム保護（ネイティブ `grg` + 互換 M1–M3） | **Implemented · Tested**：実機 3D Godot 4.7.2 ゲームでゼロ Python `grg` を検証（GDMaim 0.4.0 難読化で 177 シンボル改名、外部バージョン固定 Ed25519 署名・検証、ゼロ DLL ハンドルロック `grg godot launch` と改ざん拒否）。レガシー Python M1–M3 は 5398/5398 ルール、AES-256 3D テンプレートビルド、原画/`.ctex`/`.import` 除外、57 KB C ランチャーを保持 | **Not Verified**：コールドキャッシュ初回起動性能、実機暗号化 PCK エクスポート（ゼロ Python 経路）、非 Windows 実行環境。**残留リスク**：ハンドルロックは署名済みファイルの編集・削除・改名を防ぐが、ユーザー書き込み可能フォルダへの新規ファイル追加は防げない（本番は非書き込み可能ディレクトリへ配置） |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` エンドツーエンド | **Implemented · Tested（2 ビルドを明確に区別）**: (1) 先行ビルド `staged-obfuz-il2cpp-v2` が 3 ラウンド `1600x900` 実機スモークテストに合格（**`148/148` 項目、`20,613` フレーム、18 枚スクリーンショット**）；(2) 固定 `unity-build` レシートは `exit 0`（`66.7s`）、選択業務クラス `4/4` の改名（metadata `+0.17%` / DLL `+0.21%`）、および 23/26 実行ファイル（主 `.exe`、`GameAssembly.dll`、`global-metadata.dat` を含む）が `staged-obfuz-il2cpp-v2` とバイト一致であることを検証し、`stage` シンボル分離、`audit` / `unity-inspect` / `security-inspect` / `integrity` の 3 種改ざん拒否と `rollback` を確認 | **Not Verified**: 固定 `unity-build` 単体の自動実行スモークは `NOT_VERIFIED`；**率直な境界**: 保守的許可リストは既定 `applyToNestedTypes="0"` のため C# Lambda クロージャ入れ子型（`<>c`/`<>c__DisplayClass*`）とメソッド名は `global-metadata.dat` に残存；**Not Implemented**: metadata 暗号化、文字列/制御フロー難読化 |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**：静的・設定ルール検証済み（UE 5.6 schema-2 ポリシー、鍵保持、エンジン不在時 fail-closed、ロールバック、MCP & Skill 仕様） | **Not Verified**：実機 UE5 エンジンでのパッケージング、暗号化・署名、アセットロード、DLC・パッチ（コミュニティ UE 開発者による実機検証フィードバックを歓迎） |
| A/B/C アセット分類 | **Implemented · Tested**：分類とコスト助言 | **Not Implemented**：自動チャンク分割、段階別暗号化、ローダー書き換え |
| 整合性 / DRM 成果物 | **Implemented · Tested**：SHA256、外部信頼 pin、build-id、3種改ざん拒否、PE チェック | **Not Implemented**：ゲーム内自動組み込み。**Not Verified**：Steam Wrapper / テストブランチ |
| クライアントセキュリティ & リリース衛生監査（Anti-REA P0） | **Implemented · Tested**：シャノンエントロピー機密検出（`H >= 4.0` bits/char、値は秘匿）、汎用リリースフォルダ漏洩検査（`.map`、インライン `sourceMappingURL=data:`、`.env`、`.pdb`、`.dSYM`、`.git`）、読み取り専用 `recon_exposure` サマリー | ヒューリスティック・静的露出件数のみ。根拠のない 0–100 スコアは出さず、サーバー側安全性や到達可能性は証明しない |
| Cocos Creator (`3.8.8`) ネイティブ読み取り専用スキャン + Skill | **Implemented · Tested**：実機 Cocos Creator `3.8.8` IDE 正・負対照ビルド検証（Debug で `13` `.map` / `26.10 MiB` (`27,368,268 B`) / `895` 復元可能ソースを検出 → Release で `0`）、`<project>/build/<target>` 直接スキャン、`script-backup`/インライン SourceMap/`settings.json` ブロック、MCP `grg_cocos_scan` | **Not Implemented**：ローカル自動暗号化アダプター。**Not Verified**：Android/iOS 実機でのネイティブ `.jsc` 動作 |
| GameMaker (`2024.14.4.222`) ネイティブ読み取り専用スキャン + Skill | **Implemented · Tested**：実機 GameMaker `2024.14.4.222` `.yyp` プロジェクトスキャン検証（寛容 JSON、GML フック、`datafiles/` ブロック）、合成 `data.win` IFF VM/YYC テスト、MCP `grg_gamemaker_scan` | **Not Implemented**：ローカル自動暗号化アダプター。**Not Verified**：実機 IDE による `data.win` / YYC コンパイル（認証済み GameMaker IDE ログインが必要） |

高度な操作には明示的な `advanced` コマンドが必要です。GUI の基本適用では既定で実行されません。[P3 ワークフロー](../../workflows/advanced-protection.md) · [サードパーティ出典とライセンス](../../docs/P3-REVIEW.md) · [Metadata の限界](../../docs/P3-METADATA.md)

<a id="boundaries"></a>
## セキュリティ境界

**設定 ≠ ビルド成果物 ≠ 実行時挙動。** 終了コード 0、拡張子、Shipping、IL2CPP、圧縮、インデックス暗号化はいずれもクラック耐性の証明ではありません。`REVIEW` / `NOT_VERIFIED` が PASS に昇格することはありません。`RECORDED_PASS` は宣言と証跡ファイルの対応のみを示し、独立した実機受入ではありません。

- **既定のオフライン単体モードとオンライン境界**：`grg` は既定で **100% オフラインのシングルプレイヤービルド（ゲームサーバー不要）** を対象とし、ローカル成果物衛生、パッケージ外署名鍵、対象限定難読化／暗号化、ドライバー不要の OS ファイルロックに注力します。マルチプレイヤーやサーバー連携ゲームで `--profile online` を明示指定した場合のみ、クライアント・サーバー権限境界と TLS 検査を有効化します（重要な取引・報酬・権限・決済は信頼できるサーバー側で検証してください）。本ツールはアンチチート、アセット暗号化シェル、海賊版防止保証ではありません。
- ローカル操作はプロジェクトをアップロードしません。クラウド AI のデータ取扱いやサードパーティ製エンジン／プラグインの挙動は別途確認してください。Skill はオフライン隔離や権限サンドボックスではありません。
- **Steam DRM は明示的例外**：`scripts/Invoke-SteamDrm.ps1` は EXE を Valve へアップロードするため、明示的な承認と `-AcknowledgeExecutableUpload` が必要です。元の EXE を保持し、depot アップロードや公開は行いません。オンライン／オフライン挙動およびテストブランチでの新規インストールは実機テストが必要です。
- バックアップ、ログ、レポート、マッピング、シンボル、Crypto.json は非公開とし depot 外に保管してください。バックアップは保存時暗号化されません。レポートに鍵値は含めませんが、パス自体も機密になり得ます。
- フルバックアップはプロジェクト内の隠しファイル・`.git`・キャッシュ・ビルドを含みますが、外部依存・セーブデータ・エンジン本体は含みません。シンボリックリンク／ジャンクションは拒否され、ACL や代替データストリーム等のメタデータ保持は保証しません。復元は常に新規ディレクトリを作成します。
- 未知ファイルの削除や鍵の変更は行いません。競合・破損・INCOMPLETE 状態では操作を停止し、ロールバックは後続編集を強制上書きしません。stage はハードリンク対応ファイルシステムを要し、クリーンアップは検証済みの失敗コピーのみ処理しレジューム非対応です。ローカルロックは外部エディタを止めず、ネットワークドライブや複数ホスト間を調停しません。
- 「ワンクリック」にエンジン導入、互換性証明、Steam アップロード、リリース承認は含まれません。セーブ、リフレクション、ネットワーク、DLC、パッチ、性能は実ビルドでの検証が必要です。

[セキュリティポリシー](../../SECURITY.md) · [完全な運用制限（中国語）](../../docs/USAGE.zh-CN.md) · [手動リリースチェックリスト](../../docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## テストと検証

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

CI は **Windows / Linux × Python 3.10 / 3.12** をカバーし、挙動・バックアップ復元・トランザクション・ドキュメント記載コマンド・モジュールコンパイルを検証します（Windows では PowerShell 構文も検証）。ヘッドレス Linux では GUI と Windows ファイル共有テストをスキップし、Windows CI で実行します。ローカル Windows 10 環境で権限がない場合、既存の symlink テストはスキップされます。

PR #2 および更新後の PR #1 はマトリクスに合格しています。最新コミットは上部ライブバッジと [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions) を確認してください。合成フィクスチャは実ゲームではなく、API コンパイルはエンジンビルドやゲーム実行テストではありません。Stable 版は未リリースです。

[5エンジン Skill 検証](../../docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [P0 エビデンス](../../docs/P0-ACCEPTANCE-20261125.md) · [バックアップ検証](../../docs/FULL-BACKUP-VALIDATION-20261125.md) · [P3 検証](../../docs/P3-VALIDATION.md) · [Skill 検証](../../docs/SKILL-VALIDATION-20261125.md)

## リポジトリ構成

```text
steam_release_guard/        CLI, GUI, MCP server, backup, transactions
  mcp_server.py             Zero-dependency local MCP stdio server (15 tools, 32 KiB pagination)
  advanced/                 Opt-in adapters and evidence checks
  protection/godot/         Godot 4.6.3 / 4.7.2 M1-M3 pipeline & native Win64 launcher
adapters/                   Unity / Obfuz Editor bridges
skills/game-release-guard/   Core Skill + engines/, installation, examples, license
workflows/                  Backup, engines, inspection, rollback
docs/                       Sources, validation, detailed usage
downloads/                  Standalone Skill ZIP (no toolkit required)
scripts/                    Launcher, API checks, Skill packaging, Steam DRM
tests/                      Behavioral, MCP, Godot, recovery and documentation tests
```

## ライセンス

[MIT + Commons Clause](../../LICENSE)。商用ゲーム開発・リリースパイプラインでの利用を含め、無料で使用・複製・改変できます。本ツールで構築・出荷したゲームは自由に販売できます。本ソフトウェア自体の販売（有料ホスティングや有料サポートサービスとしての提供を含む）は禁止されています。v0.8.5 以前のリリースは MIT ライセンス単独で公開されており、Commons Clause 条項は次期リリースから適用されます。サードパーティ製エンジン、SDK、プロテクターにはそれぞれのライセンス条件が適用されます。本リポジトリは商用プロテクターやエンジンバイナリを配布しません。[出典記録](../../docs/SOURCES.md)

Unity、Unreal、Steam は各権利者の商標であり、本プロジェクトとは提携・推奨関係にありません。

## コントリビューションとフィードバック

最小限の合成再現ケース、ドキュメント改善、バージョンと証跡を添えた互換性報告を歓迎します。[CONTRIBUTING.md](../../CONTRIBUTING.md) を読み、既存テスト・バックアップ／ロールバック・エビデンス境界を維持してください。質問・アイデア・交流は [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) または [BoBopig Dev Lab (Discord)](https://discord.gg/u9CmGFhzvc) へ。[Issue を立てる](https://github.com/huangzhuzhu75-bit/game-release-guard/issues)前にソースコード・アセット・機密・個人情報を除去し、セキュリティ報告は [SECURITY.md](../../SECURITY.md) に従ってください。

---

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · **日本語** · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)
