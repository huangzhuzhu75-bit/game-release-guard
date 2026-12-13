<div align="center">

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · **Français** · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)

</div>

![Game Release Guard  -  Protect your game. From day one.](../../docs/assets/hero.svg)

<h1 align="center">Game Release Guard</h1>
<p align="center"><strong>Protect your game. From day one.</strong><br/>Protégez votre jeu. Dès le premier jour.</p>
<p align="center">Protection de publication en trois volets pour Unity, Unreal, Godot, Cocos Creator et GameMaker : <strong>Boîte à outils CLI/GUI locale + AI Skill cinq moteurs + Serveur MCP local sans dépendance</strong>.</p>

[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![Early Development](https://img.shields.io/badge/status-Early%20Development-466985)](#status)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3675a8)](#quick-start)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b)](../../LICENSE)

**v0.8.8 · Binaire natif unique sans Python pour les cinq moteurs (`grg`) + Console locale hors ligne bilingue + AI Skill bilingue cinq moteurs (17 fichiers) + Serveur MCP local bilingue à 15 outils (pagination anti-débordement de contexte 32 KiB, parité Go et Python).** Téléchargez un seul binaire natif (Windows / macOS Apple Silicon & Intel / Linux, ~7–8 Mo, sans Python ni DLL externe) pour ouvrir l'interface Web hors ligne sombre (écoute uniquement sur `127.0.0.1`, protection CSRF, bascule ZH/EN instantanée, 5 espaces couvrant les cinq moteurs), exécuter tous les workflows CLI (Unity 6, Unreal 5, Godot 4.x `scan/plan/build/verify/launch/pck-inspect`, **Cocos Creator 3.x/4.x `cocos scan`** gérant `<project>/build/<target>` par défaut, **GameMaker `gamemaker scan`**, audits de secrets par entropie de Shannon et hygiène de build avec résumés `recon_exposure`, `build-script`, `audit --report-dir` et restauration de sauvegardes schema-2), ou brancher le serveur MCP local bilingue à 15 outils (`grg mcp [--lang bilingual|zh|en]` et le mode compatible `python -m steam_release_guard mcp`, tous deux alignés sur 15 outils et `0.8.8` avec budget en ligne de 32 KiB et pagination `grg_read_chunk`) ; la compilation source de modèles d'export AES Godot personnalisés reste assurée via le pipeline Python historique compatible. Récupérez les binaires précompilés sur [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases), ou les sources via [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) / Git.

[Architecture Anti-RE](#anti-re) · [Démarrage rapide](#quick-start) · [Installer le Skill](#ai-skill) · [Serveur MCP local](#local-mcp) · [Capacités et statut](#advanced) · [Limites de sécurité](#boundaries) · [Preuves](#validation)

## Capacités principales (Trois lignes de livraison)

| Ligne de livraison / Fonctionnalité | Ce qu'elle fournit |
|---|---|
| **1. Boîte à outils de publication (`grg` sans Python + CLI/GUI Python historique)** | Sauvegardes, restauration, adaptation de configuration, séparation des symboles, audits et retour arrière pour Unity 6 et Unreal 5 ; **protection native Godot 4.6.3 / 4.7.2** (`grg godot scan/plan/build/verify/launch/pck-inspect` : obfuscation de symboles GDMaim 0.4.0, PCK v3/v4, signature/vérification externe Ed25519 versionnée et lancement vérifié avec verrouillage de descripteurs ; la branche Python historique conserve la compilation de modèles 3D AES-256 et le lanceur C de 57 Ko). |
| **2. AI Skill autonome bilingue cinq moteurs** | Dossier unique [Skill ZIP](../../downloads/game-release-guard-skill.zip) (17 fichiers, sans Python, `SKILL.md` / `SKILL.en.md` complets + guides bilingues pour les 5 moteurs) couvrant développement sécurisé multilingue, revue en lecture seule et durcissement autorisé. |
| **3. Serveur MCP local bilingue sans dépendance (15 outils)** | `grg mcp [--lang bilingual\|zh\|en]` natif (sans Python) et `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` compatible, tous deux à 15 outils et `0.8.8`, descriptions bilingues EN/ZH par défaut (11 outils en lecture seule avec budget en ligne de 32 KiB et pagination de session LRU `grg_read_chunk` + 2 outils d'écriture à double verrou `dry_run=false` + `confirm=true`). |
| **Audit natif lecture seule + Skill pour Cocos Creator et GameMaker** | `grg cocos scan` / `grg gamemaker scan` natifs et MCP `grg_cocos_scan` / `grg_gamemaker_scan` (version Creator, `cc/env`, fuites `script-backup`, frontière Native JSC/Web, `.yyp`, `Included Files` et contrôles IFF VM/YYC de `data.win`) + guide AI Skill ; aucun chiffreur local automatisé. |

**Utilisez chaque ligne séparément ou ensemble.** L'AI Skill et le binaire unique `grg` (CLI / Web UI hors ligne / MCP) ne nécessitent pas Python ; la boîte à outils Python historique compatible requiert Python 3.10+.

<a id="setup-ai"></a>
## Nouveauté v0.8.8 : Configuration IA en un clic (`grg setup-ai`) + Skill auto-déclenché en 9 langues

Un seul binaire `grg` suffit pour configurer **Claude Code, Cursor, OpenAI Codex et Antigravity / OpenClaw (`~/.agents`)** (les 17 fichiers Skill sont intégrés directement dans le binaire, sans ZIP supplémentaire) :
- **Déclenchement automatique en 9 langues (`SKILL.md`)** : S'active en français, anglais, chinois, japonais, coréen, espagnol, allemand, portugais et russe lors d'une demande de durcissement, d'obfuscation ou de nettoyage `.pdb`/`.map` avant Steam ou itch.
- **Aperçu 100 % lecture seule par défaut (`--apply` explicite)** : `grg setup-ai` ne modifie 0 fichier par défaut ; `--apply` crée une sauvegarde `.bak` horodatée avant de fusionner uniquement `"game-release-guard"` dans le MCP local offline stdio (aussi intégré dans l'onglet **AI Setup** de `grg ui`).

```shell
./grg setup-ai          # Aperçu en lecture seule (0 fichier modifié)
./grg setup-ai --apply  # Installe le Skill intégré et fusionne le MCP local offline stdio avec .bak
```

<a id="deployment-profiles"></a>
## Nouveauté v0.8.8 : Détection des Mises à Jour et Patchs + Détection Automatique (`--profile auto`, par défaut)

`v0.8.8` ajoute 3 couches de Détection des Mises à Jour et Patchs tout en restant 100 % hors ligne par défaut et sans télémétrie :
- **Vérification opt-in des mises à jour (`grg update-check` + bouton « Check Updates » dans la Web UI)** : Aucun appel réseau au démarrage. Uniquement sur action explicite, interroge l'API GitHub Releases (timeout 5 s, respecte `HTTP_PROXY`/`HTTPS_PROXY`) et renvoie `UP_TO_DATE`, `UPDATE_AVAILABLE` ou `OFFLINE`.
- **Diff de patch 100 % hors ligne (`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + Web UI et MCP local offline stdio `grg_patch_check`)** : Compare via SHA-256 un build patché avec un dossier précédent ou un manifeste JSON, signale les fichiers ajoutés/modifiés/supprimés, le delta d'octets, `re_seal_required`, et bloque toute fuite nouvellement introduite (`.pdb`/`.map`/`.env`/clés privées/haute entropie).
- **Reconnaissance des canaux de patch et hot-update (dans `--profile auto`)** : Identifie `project.manifest`, `version.manifest`, `hot-update`, catalogues distants `Addressables`, URLs distantes `AssetBundle`, `PatchDownloader` et `SteamAutoUpdate`, en activant `update_channel_detected: true` avec recommandation HTTPS + signature Ed25519.
- **v0.8.8 Intégrité de lecture et garde de manifeste** : renvoie explicitement une erreur Inspection incomplete lorsqu'un fichier sélectionné est verrouillé ou illisible, rejette les chemins dupliqués dans le manifeste de référence patch-check, allège les vérifications de chemins Windows et corrige le runner CI macOS vers macos-14.
- **v0.8.8 Garde de perimetre Demo et contenu non publie (`grg demo-check` + Web UI + 15e outil MCP local hors ligne `grg_demo_check`)**: initialise une liste blanche deterministe via `--init-allowlist`, bloque les scenes, scripts ou ressources du jeu complet oublies dans une Demo (`DEMO_SCOPE_UNEXPECTED_FILE`, code de sortie `2`), rejette les chemins dupliques, liste explicitement `unchecked_mutable_paths` avec `--strict-hash`, echoue de facon explicite (`Inspection incomplete`) sur fichier verrouille, et corrige CI `macos-latest` ainsi que le test de verrou exclusif Windows.

Game Release Guard utilise **`--profile auto`** par défaut dans le CLI Go, le CLI Python, la Web UI hors ligne (`grg ui`) et le serveur local offline stdio MCP à 15 outils, avec forçage manuel à tout moment :

| Profil de déploiement | Option (alias `--mode`) | Résolution et architecture | Focus des vérifications et conseils |
|---|---|---|---|
| **Détection auto** *(Par défaut)* | `--profile auto` | Analyse rapide en lecture seule des SDK réseau, endpoints non locaux et canaux de patch/hot-update (en ignorant les URL de documentation). | **0 signal -> `offline`** (solo local, zéro serveur) ; **>= 1 signal -> `online`** (multijoueur avec serveur) en listant `profile_detected_signals` et `update_channel_detected`. |
| **Solo / Hors ligne** *(Manuel)* | `--profile offline` | Jeu solo 100 % local (aucun serveur requis) | Durcissement local complet : suppression des `.pdb`/`.map`/source maps inline, clés de signature hors paquet, verrous fichiers OS sans pilote et détection d'URL `localhost`/staging résiduelles (`OFFLINE_LEFTOVER_DEV_ENDPOINT`). Ne demande jamais de déplacer la logique vers un serveur. |
| **Multijoueur / Avec serveur** *(Manuel)* | `--profile online` | Jeu en ligne, coopératif ou connecté à un backend | Exécute tous les contrôles locaux et bloque les endpoints en clair `http://`/`ws://` (`ONLINE_CLEARTEXT_ENDPOINT`) et contournements TLS (`ONLINE_INSECURE_TLS`), signale clés admin ou `.env` côté client (`ONLINE_CLIENT_AUTHORITY_RISK`) et fournit une **checklist de frontière Client vs Serveur**. |

```shell
# Diff de patch 100 % hors ligne et vérification opt-in des mises à jour :
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg update-check

# Détection automatique (--profile auto) et forçage manuel :
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
```

<a id="anti-re"></a>
## Comment nous controns la rétro-ingénierie (RE)

À partir des quatre vecteurs les plus courants de rétro-ingénierie et de fuite, Game Release Guard applique **quatre couches hors ligne de défense en profondeur** sur cinq moteurs de jeu pour accroître le coût de décompilation, d'extraction, de fuite de symboles/clés et de falsification  -  tout en conservant des frontières de sécurité transparentes :

![Game Release Guard  -  Anti-Reverse-Engineering Defense Overview](../../docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>Carte mentale détaillée des défenses 5 moteurs et limites de sécurité (SVG vectoriel net, cliquer pour replier)</strong></summary>

![Game Release Guard Anti-Reverse-Engineering Defense Map](../../docs/assets/anti-re-mindmap-en.svg)

</details>

<a id="quick-start"></a>
## Démarrage rapide en 30 secondes

**Vous voulez uniquement le guide IA ? Téléchargez le [Skill ZIP complet](../../downloads/game-release-guard-skill.zip) et donnez le [prompt universel](#use-with-ai) ci-dessous à votre assistant. Sans Python.**

**Vous voulez exécuter localement sur n'importe quelle machine sans Python (binaire unique de 7–8 Mo) ?** Téléchargez le binaire natif de votre OS depuis [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) (`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`) :

```shell
# Double-cliquez sur grg-windows-amd64.exe pour ouvrir la Web UI locale, ou lancez depuis le terminal :
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard Local Offline Console (English Live Screenshot)](../../docs/assets/webui-console-en.png)

Pour utiliser plutôt la boîte à outils Python historique, une installation **Python 3.10+** existante est requise (`tkinter` pour l'interface Tk) ; bibliothèque standard uniquement, aucun `pip install`. Les adaptateurs ciblent Windows / Steam ; les binaires Go multiplateformes et la CI vérifient la logique de l'outil sans installer de moteurs de jeu.

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

Anciennement Steam Release Guard. Le paquet Python et la CLI restent `steam_release_guard` ; le menu Unity et les noms des répertoires de sauvegarde privés sont également préservés par compatibilité.

Sous Windows, double-cliquez sur `Launch.cmd` pour la GUI. Si Python est introuvable, indiquez le chemin de l'interpréteur dans `.local/python-path.txt` ou définissez la variable `SRG_PYTHON`. Remplacez le chemin d'exemple par votre **copie de test** puis prévisualisez :

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

Sur un projet réel : fermez le moteur et les outils de synchronisation → créez une sauvegarde complète → vérifiez-la → restaurez dans un nouveau dossier → travaillez sur cette copie. Chaque `apply` modifiant des fichiers exige toujours une sauvegarde complète vérifiée hors du projet ; tout échec arrête l'opération. Relisez l'aperçu et approuvez explicitement les écritures ; `--yes` ne vaut pas autorisation à lui seul. [Workflow de sauvegarde](../../workflows/backup.md) · [Utilisation détaillée, chinois](../../docs/USAGE.zh-CN.md)

<details>
<summary>Commandes de sauvegarde, d'inspection et de récupération</summary>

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

Remplacez `BACKUP_ID` par le nom du répertoire renvoyé par la sauvegarde. La cible de restauration ne doit pas exister. Les trois dossiers de `stage` ne doivent pas s'imbriquer ; les destinations de publication et de symboles privés doivent être neuves ou vides. `audit` **écrit des rapports HTML/JSON**, même avec `--json` ; une revue IA en lecture seule ne doit pas l'exécuter automatiquement. Les scripts de build sont générés mais non exécutés. Les points d'entrée CLI, GUI, rapports et retour arrière existants restent disponibles.

[Unity](../../workflows/unity-release.md) · [Unreal](../../workflows/unreal-release.md) · [Inspection de paquet](../../workflows/security-audit.md) · [Retour arrière et nettoyage](../../workflows/rollback.md)  -  les workflows détaillés sont actuellement en chinois.
</details>

<a id="ai-skill"></a>
## AI Skill : utilisez votre assistant habituel

**Un Skill. Un prompt.** Chaque bouton IA ci-dessous renvoie aux mêmes instructions universelles. Utilisez la même démarche avec tout autre assistant capable de lire du Markdown.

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
### Copiez ceci vers votre IA

```text
Read README.md and skills/game-release-guard/SKILL.en.md (or skills/game-release-guard/SKILL.md) at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

**Ou téléchargez directement :** [Skill ZIP autonome](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.en.md](../../skills/game-release-guard/SKILL.en.md) · [SKILL.md](../../skills/game-release-guard/SKILL.md) · [LICENSE](../../skills/game-release-guard/LICENSE)

Le ZIP contient le Skill principal bilingue (`SKILL.md` / `SKILL.en.md`), les guides bilingues des cinq moteurs, la licence MIT + Commons Clause et la documentation d'installation et d'exemples : 17 fichiers, sans Python. Conservez tout le dossier. L'IA identifie le projet et ne lit que le guide du moteur correspondant. Sans accès Internet, utilisez le dossier local et demandez des réponses en français.

[中文使用说明](../../skills/game-release-guard/INSTALL.md) · [English guide](../../skills/game-release-guard/INSTALL.en.md) · [Example prompts](../../skills/game-release-guard/EXAMPLES.en.md)

<a id="local-mcp"></a>
## MCP local hors-ligne stdio (bibliothèque standard sans dépendance, jamais de serveur distant)

Pour permettre aux clients MCP tels que Claude Desktop, Cursor, Antigravity ou Codex d'**appeler directement les outils locaux d'inspection et de sauvegarde** sans paquet tiers, lancez :

```shell
python -m steam_release_guard mcp
```

- **Protocole** : JSON-RPC 2.0 standard sur stdio (prend en charge le cadrage `jsonl` séparé par saut de ligne et `Content-Length`, MCP `2024-11-05` & `2025-03-26`, le traitement par lots JSON-RPC `2025-03-26`, et l'erreur de protocole JSON-RPC de premier niveau `-32602` pour les outils inconnus).
- **15 outils locaux** : 11 outils en lecture seule (`grg_plan`, `grg_audit`, `grg_security_inspect`, `grg_unity_inspect`, `grg_integrity_verify`, `grg_unreal_plan`, `grg_godot_scan`, `grg_cocos_scan`, `grg_gamemaker_scan`, `grg_backup_verify`, `grg_read_chunk`) + 2 outils d'écriture soumis à consentement (`grg_backup`, `grg_stage`, `dry_run=true` par défaut et nécessitant à la fois `dry_run=false` et `confirm=true` avant toute écriture).
- **Budget en ligne de 32 KiB et portée du verrou coopératif** : Aucun des 11 outils en lecture seule ne modifie les fichiers inspectés ni ne crée de rapports HTML/JSON. Les réponses dépassant 32 KiB (32 768 octets UTF-8) sont conservées dans un cache LRU de session en mémoire (16 entrées max.) et renvoient une enveloppe compacte avec `chunk_id` permettant de paginer la preuve complète via `grg_read_chunk` sans saturer la fenêtre de contexte (réponses ≤ 32 KiB inchangées). Pour éviter les lectures incohérentes pendant une écriture concurrente, `grg_audit` acquiert dès la première utilisation le fichier verrou coopératif de 0 octet `writer.lock` dans `SRG_LOCK_DIRECTORY` (par défaut `<temp>/steam-release-guard-locks`).
- **Frontière de sécurité** : Entièrement hors ligne, ne déclenche jamais de compilation moteur, n'affiche jamais de clés et ne modifie jamais automatiquement les configurations globales des clients.

Exemple de configuration de client MCP (recommandé : pointer directement vers le **binaire unique sans Python `grg`** ; `python -B -m steam_release_guard mcp` reste pris en charge) :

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

## Capacités Unity

- Le point d'entrée Editor-only Unity 6 s'installe dans `Assets/SteamReleaseGuard/Editor/`. L'installation ne modifie pas `PlayerSettings`. Son menu compile Windows x64 IL2CPP sans mode développement, débogage de script ni Profiler.
- Seule la voie de build de cet outil est vérifiée. Les builds standards, pipelines personnalisés, Addressables et AssetBundles nécessitent une intégration dédiée. Les Build Profiles personnalisés sont actuellement refusés pour éviter d'ignorer silencieusement des scènes ou surcharges de paramètres.
- Les paramètres sont restaurés en sortie normale ; vérifiez-les après un crash ou un arrêt forcé. Les builds Obfuz ne tournent que sur une copie restaurée depuis une sauvegarde complète vérifiée.
- Obfuz 4.0.0 utilise des listes explicites de types et d'exclusions, préserve les champs par défaut et conserve les mappages privés ainsi que les preuves d'assemblage. La protection des chaînes et du flux de contrôle est actuellement refusée ; le chiffrement des métadonnées n'est pas implémenté.
- IL2CPP expose toujours du code natif, des chaînes et des métadonnées analysables. Ne supprimez pas `global-metadata.dat` ni les plugins requis à l'exécution.

## Capacités Unreal

- L'adaptation de base configure Shipping, exclut les fichiers de débogage distribués et contrôle les réglages. Les associations GUID/moteur source ne valent pas version vérifiée. Surcharges de plateforme, règles Target et journaux UAT doivent être vérifiés séparément.
- Le schéma avancé 2 sélectionne explicitement `pak-only` ou `pak+iostore`, avec commutateurs CryptoKeys indépendants, préservation des clés et retour arrière. `iostore-only` n'est pas vérifié pour le profil Windows/UAT actuel et s'arrête avant écriture. Le schéma 1 n'est pas migré automatiquement.
- Pak et IoStore disposent de contrôles indépendants de version, d'arguments d'aide et de preuves. UE 5.6 IoStoreUtilities utilise le point d'entrée officiel `UnrealPak.exe IoStore`. Outils manquants, versions incompatibles ou arguments non pris en charge donnent NOT_VERIFIED.
- L'option de base historique `--encrypt-pak-index` active `UsePakFile=True` tout en conservant `bUseIoStore` ; vérifiez ce changement de conteneur avant usage. Le chiffrement d'index ne prouve ni le chiffrement du contenu des assets ni celui d'IoStore.
- La validation AES ne vérifie que la présence d'une clé existante non nulle de 32 octets. Vérifier l'encodage des champs de signature ne prouve pas une paire de clés RSA ni une signature valide. Aucune clé de production n'est générée/renouvelée et le chiffrement intégral des assets n'est pas activé automatiquement.

## Godot, Cocos Creator et GameMaker

- [Godot 4.x](../../skills/game-release-guard/engines/godot.en.md) : Le binaire unique sans Python `grg` fournit nativement `godot scan`, `godot plan`, `godot build` (exigeant une clé externe Ed25519 versionnée, prenant en charge l'export PCK v3/v4, les sondes et l'obfuscation de symboles GDMaim 0.4.0 via `--gdmaim-archive`), `godot pck-inspect`, `godot verify` (contrôle sensible à la casse des fichiers et sous-répertoires uniquement par rapport à une clé publique externe fiable) et `godot launch` sans DLL externe (revérifiant fichiers et sous-répertoires juste avant le lancement et après la sortie), complété par l'outil MCP lecture seule `grg_godot_scan`. **Risque résiduel** : les verrous de descripteurs OS (`FILE_SHARE_READ` sous Windows / `O_NOFOLLOW` sous Unix) empêchent de modifier, supprimer ou renommer les fichiers signés du manifeste pendant l'exécution, mais n'empêchent pas un autre processus de créer de nouveaux fichiers ou sous-répertoires dans un dossier accessible en écriture à l'utilisateur ; les versions de production doivent être installées dans un répertoire non modifiable par un utilisateur standard (tel que `Program Files` / SteamApps avec permissions OS standard). La compilation personnalisée de modèles 3D AES-256 et le lanceur Win64 en C de 57 Ko restent dans le module Python compatible `python -m steam_release_guard.protection.godot`. Les tokens/la compression GDScript ne constituent pas un chiffrement ; le premier lancement à froid reste `NOT_VERIFIED`.
- [Cocos Creator 3.x / 4.x](../../skills/game-release-guard/engines/cocos-creator.en.md) : `grg cocos scan <project> [--build <dir>]` sans Python (prenant en charge `<project>/build/<target>` par défaut et les répertoires externes) + MCP `grg_cocos_scan` + guide AI Skill ; lit `package.json#creator.version` (et non `version` de l'app), contrôle les gardes `cc/env`, littéraux à haute entropie, URL de hot-update `http://` en clair, fuites `script-backup`/`.map`/`sourceMappingURL=data:` en ligne/`settings.json` `debug=true`/`.env`/`.pdb`/`.git`, et sépare les frontières Native `.jsc` et Web. Vérifié en conditions réelles sur builds positif/négatif de l'IDE Cocos Creator `3.8.8`.
- [GameMaker](../../skills/game-release-guard/engines/gamemaker.en.md) : `grg gamemaker scan <project-or-yyp> [--build <dir>]` sans Python + MCP `grg_gamemaker_scan` + guide AI Skill ; analyse tolérante des virgules finales `.yyp`, distinction entre `IDEVersion` et Runtime, détection de `debug_mode`/`code_is_compiled()`/haute entropie/secrets et fichiers sensibles dans `datafiles/` (`Included Files`), et inspection IFF `FORM` en lecture seule de `data.win`/`game.unx` pour distinguer VM et YYC (la compilation native n'est pas un chiffrement). Vérifié en conditions réelles sur un projet `.yyp` GameMaker `2024.14.4.222` (compiler `data.win` nécessite une connexion au compte IDE).

Les builds positif/négatif réels sous Cocos Creator `3.8.8` IDE et le scan réel d'un projet `.yyp` GameMaker `2024.14.4.222` sont vérifiés ; aucun des deux moteurs n'inclut de chiffreur local automatisé, et la compilation de `data.win` dans GameMaker IDE dépend d'une session IDE authentifiée.

<a id="advanced"></a>
## Protection avancée : capacités et statut

<a id="status"></a>
**Implemented** = le code existe ; **Tested** = périmètre testé précisé ; **Not Verified** = preuves manquantes ; **Not Implemented** = fonctionnalité absente. Implémentation, tests et efficacité de protection sont des affirmations distinctes.

| Capacité | Implémenté / testé | Non vérifié / absent |
|---|---|---|
| Sauvegarde, transactions, retour arrière, CLI / GUI | **Implemented · Tested** : projets synthétiques, reprise sur erreur, callbacks Tk réels ; sauvegarde/restauration/retour arrière réels sur Unity 6 vérifiés | Aucune garantie coupure secteur, dépendance externe ou restauration inter-hôtes |
| Serveur MCP local bilingue (Go et Python, 15 outils) | **Implemented · Tested** : JSON-RPC 2.0 `jsonl` & `Content-Length`, les 15 outils (dont `grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk`), budget en ligne 32 KiB + pagination de session LRU 16 entrées, descriptions `--lang bilingual/zh/en`, refus par porte de consentement et détection de falsification | Ne modifie jamais les configs globales clients ; aucune compilation moteur ni envoi réseau automatique |
| Protection programme seul Godot 4.6.3 / 4.7.2 (`grg` natif + M1–M3 historique) | **Implemented · Tested** : `grg` sans Python vérifié sur un vrai jeu 3D Godot 4.7.2 avec obfuscation GDMaim 0.4.0 (177 symboles renommés), signature/vérification externe Ed25519 versionnée et `grg godot launch` sans DLL à verrous de descripteurs avec refus en cas de falsification ; Python M1–M3 conserve 5398/5398 règles, compilation de modèle 3D AES-256, exclusion d'assets bruts/`.ctex`/`.import` et lanceur C de 57 Ko | **Not Verified** : performance de premier lancement à froid, export réel de PCK chiffré (voie sans Python), exécution hors Windows ; **Risque résiduel** : les verrous de descripteurs bloquent édition/suppression/renommage des fichiers signés mais pas la création de nouveaux fichiers dans un répertoire modifiable par l'utilisateur (installer la production dans un dossier protégé en écriture) |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` de bout en bout | **Implemented · Tested (deux builds distingués)** : (1) le build antérieur `staged-obfuz-il2cpp-v2` a réussi le test smoke en jeu réel sur 3 manches `1600x900` (**`148/148` vérifications, `20 613` images, 18 captures**) ; (2) le reçu figé `unity-build` a vérifié `exit 0` (`66.7s`), `4/4` classes métier renommées (`+0,17 %` métadonnées / `+0,21 %` DLL) et `23/26` fichiers de runtime identiques octet pour octet à `staged-obfuz-il2cpp-v2` (y compris `.exe` principal, `GameAssembly.dll` et `global-metadata.dat`), plus `stage`, refus sur 3 cas de falsification (`audit` / `unity-inspect` / `security-inspect` / `integrity`) et `rollback` | **Not Verified** : le test smoke automatisé propre au build figé `unity-build` reste `NOT_VERIFIED` ; **Limite honnête** : la liste blanche conservatrice utilise `applyToNestedTypes="0"` par défaut, laissant les types imbriqués de fermetures Lambda C# (`<>c`/`<>c__DisplayClass*`) et leurs noms de méthode dans `global-metadata.dat` ; **Not Implemented** : chiffrement des métadonnées, obfuscation des chaînes/flux de contrôle |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested** : règles statiques et de configuration vérifiées (politique schema-2 UE 5.6, conservation des clés, fail-closed sans moteur, retour arrière, specs MCP et Skill) | **Not Verified** : empaquetage réel moteur UE5, chiffrement/signature, chargement de ressources, DLC et correctifs (ouvert aux développeurs UE de la communauté pour vérification sur moteur réel) |
| Classification des assets A/B/C | **Implemented · Tested** : classification et conseils de coût | **Not Implemented** : découpage automatique, chiffrement par niveau, réécriture de chargeur |
| Artefacts d'intégrité / DRM | **Implemented · Tested** : SHA256, pin externe fiable, build-id, refus sur 3 cas de falsification et contrôles PE | **Not Implemented** : intégration automatique dans le jeu ; **Not Verified** : Steam Wrapper / branche de test |
| Audit sécurité client & hygiène de publication (Anti-REA P0) | **Implemented · Tested** : détection de secrets par entropie de Shannon (`H >= 4.0` bits/char, valeurs masquées), contrôles universels de fuites dans le dossier de publication (`.map`, `sourceMappingURL=data:` en ligne, `.env`, `.pdb`, `.dSYM`, `.git`) et résumé lecture seule `recon_exposure` | Heuristiques et comptages d'exposition statique uniquement ; aucun score factice 0–100, ne prouve ni sécurité serveur ni exploitabilité |
| Scan natif lecture seule + Skill Cocos Creator (`3.8.8`) | **Implemented · Tested** : contraste réel positif/négatif IDE Cocos Creator `3.8.8` (`13` `.map` / `26.10 MiB` (`27,368,268 B`) / `895` fichiers sources récupérables → `0`), scan direct `<project>/build/<target>`, blocage `script-backup`/SourceMap en ligne/`settings.json` et MCP `grg_cocos_scan` | **Not Implemented** : adaptateur local de chiffrement automatisé ; **Not Verified** : exécution native `.jsc` sur appareils Android/iOS |
| Scan natif lecture seule + Skill GameMaker (`2024.14.4.222`) | **Implemented · Tested** : scan réel de projet `.yyp` GameMaker `2024.14.4.222` vérifié (JSON tolérant, hooks GML, blocage `datafiles/`), plus tests synthétiques IFF VM/YYC de `data.win` et MCP `grg_gamemaker_scan` | **Not Implemented** : adaptateur local de chiffrement automatisé ; **Not Verified** : compilation réelle `data.win` / YYC dans l'IDE (requiert une connexion authentifiée à GameMaker IDE) |

Les opérations avancées exigent des commandes `advanced` explicites ; l'adaptation de base de la GUI ne les lance pas par défaut. [Workflow P3](../../workflows/advanced-protection.md) · [Sources et licences tierces](../../docs/P3-REVIEW.md) · [Limites des métadonnées](../../docs/P3-METADATA.md)

<a id="boundaries"></a>
## Limites de sécurité

**Configuration ≠ artefacts de build ≠ comportement à l'exécution.** Un code de retour 0, une extension, Shipping, IL2CPP, la compression ou le chiffrement d'index ne prouvent pas une protection contre le piratage. `REVIEW` / `NOT_VERIFIED` ne deviennent jamais PASS. `RECORDED_PASS` associe uniquement une déclaration à des fichiers de preuve ; ce n'est pas une validation indépendante à l'exécution.

- **Mode solo hors-ligne par défaut vs frontière multijoueur** : `grg` cible par défaut des **builds solo 100% hors-ligne (sans serveur de jeu requis)** en privilégiant l'hygiène locale, les clés de signature externes, l'obfuscation/chiffrement ciblé et les verrous OS. Les contrôles TLS et de frontière client-serveur ne s'activent qu'avec `--profile online` (les transactions, récompenses, permissions et règlements critiques relèvent d'un serveur de confiance). Cet outil n'est ni un anti-triche, ni un chiffreur universel d'assets, ni une garantie anti-piratage.
- Les opérations locales ne téléversent pas les projets. Vérifiez séparément la politique de données des IA cloud et le comportement des moteurs/plugins tiers. Le Skill n'est ni un isolement hors ligne ni un bac à sable de permissions.
- **Steam DRM est une exception explicite** : `scripts/Invoke-SteamDrm.ps1` envoie l'EXE à Valve et requiert une autorisation explicite ainsi que `-AcknowledgeExecutableUpload`. Il préserve l'EXE d'origine et ne téléverse pas de depot ni ne publie de jeu. Le comportement en ligne/hors ligne et une installation fraîche sur branche de test restent à tester.
- Gardez sauvegardes, journaux, rapports, mappages, symboles et Crypto.json privés et hors du depot. Les sauvegardes ne sont pas chiffrées au repos. Les rapports omettent les valeurs de clés, mais les chemins peuvent aussi être confidentiels.
- Les sauvegardes complètes incluent fichiers cachés, `.git`, caches et builds dans le projet, mais pas les dépendances externes, sauvegardes joueur ni moteurs. Les liens/jonctions sont refusés ; ACL, flux de données alternatifs et autres métadonnées système ne sont pas garantis. La restauration crée uniquement un nouveau dossier.
- Aucun fichier inconnu n'est supprimé et aucune clé n'est modifiée. Conflits, corruption ou état INCOMPLETE doivent arrêter l'opération ; le retour arrière n'écrase jamais de force des éditions ultérieures. Le staging exige les liens matériels, le nettoyage ne traite que les copies échouées vérifiées et la reprise n'est pas prise en charge. Les verrous locaux n'arrêtent pas les éditeurs externes et ne coordonnent ni lecteurs réseau ni hôtes multiples.
- Le « clic unique » n'inclut ni l'installation du moteur, ni la preuve de compatibilité, ni l'envoi Steam, ni l'approbation de sortie. Sauvegardes, réflexion, réseau, DLC, correctifs et performances exigent des tests sur de vrais builds.

[Politique de sécurité](../../SECURITY.md) · [Limites opérationnelles complètes, chinois](../../docs/USAGE.zh-CN.md) · [Liste de contrôle manuelle de sortie](../../docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## Tests et validation

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

La CI couvre **Windows / Linux × Python 3.10 / 3.12** : comportement, restauration de sauvegarde, transactions, commandes documentées et compilation de modules. Windows vérifie aussi la syntaxe PowerShell. Linux sans affichage ignore les tests GUI et partage de fichiers Windows ; la CI Windows les exécute. L'environnement local Windows 10 ignore le test symlink existant lorsque les privilèges manquent.

PR #2 et le PR #1 mis à jour ont réussi leurs matrices. Consultez le badge en direct et [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions) pour le commit courant. Les jeux de test synthétiques ne sont pas de vrais jeux ; compiler des API ne remplace pas un build moteur ni un test d'exécution. Aucune version Stable n'est publiée.

[Validation Skill cinq moteurs](../../docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [Preuves P0](../../docs/P0-ACCEPTANCE-20261125.md) · [Preuves de sauvegarde](../../docs/FULL-BACKUP-VALIDATION-20261125.md) · [Preuves P3](../../docs/P3-VALIDATION.md) · [Preuves Skill](../../docs/SKILL-VALIDATION-20261125.md)

## Structure du dépôt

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

## Licence

[MIT + Commons Clause](../../LICENSE). Gratuit pour utiliser, copier et modifier, y compris dans le développement et la publication de jeux commerciaux ; les jeux créés et publiés avec cet outil peuvent être vendus librement. Il est interdit de vendre le Logiciel lui-même, y compris sous forme de service hébergé ou de support payant. Les versions jusqu'à v0.8.5 incluse ont été publiées sous licence MIT seule ; la condition Commons Clause s'applique à partir de la prochaine version. Les moteurs, SDK et protecteurs tiers conservent leurs propres licences. Ce dépôt ne distribue ni protecteurs commerciaux ni binaires de moteurs. [Registre des sources](../../docs/SOURCES.md)

Unity, Unreal et Steam sont des marques déposées de leurs propriétaires respectifs. Ce projet n'y est ni affilié ni approuvé par eux.

## Contribution et retours

Les reproductions synthétiques minimales, améliorations documentaires et preuves de compatibilité versionnées sont les bienvenues. Lisez [CONTRIBUTING.md](../../CONTRIBUTING.md) ; préservez les tests existants, les sauvegardes/retours arrière et les limites de preuves. Pour questions, idées et discussions communautaires, rendez-vous sur [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) ou rejoignez [BoBopig Dev Lab sur Discord](https://discord.gg/u9CmGFhzvc). Retirez code source, assets, secrets et données personnelles avant d'[ouvrir une Issue](https://github.com/huangzhuzhu75-bit/game-release-guard/issues), et suivez [SECURITY.md](../../SECURITY.md) pour tout sujet de sécurité.

---

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · **Français** · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)
