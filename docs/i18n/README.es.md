<div align="center">

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · **Español** · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)

</div>

![Game Release Guard  -  Protect your game. From day one.](../../docs/assets/hero.svg)

<h1 align="center">Game Release Guard</h1>
<p align="center"><strong>Protect your game. From day one.</strong><br/>Protege tu juego. Desde el primer día.</p>
<p align="center">Protección de lanzamiento en tres frentes para Unity, Unreal, Godot, Cocos Creator y GameMaker: <strong>Toolkit CLI/GUI local + AI Skill para cinco motores + Servidor MCP local sin dependencias</strong>.</p>

[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![Early Development](https://img.shields.io/badge/status-Early%20Development-466985)](#status)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3675a8)](#quick-start)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b)](../../LICENSE)

**v0.8.8 · Binario único nativo sin Python para los cinco motores (`grg`) + Consola local offline bilingüe + AI Skill bilingüe para cinco motores (17 archivos) + Servidor MCP local bilingüe de 15 herramientas (paginación segura de contexto de 32 KiB, paridad Go y Python).** Descarga un único binario nativo (Windows / macOS Apple Silicon e Intel / Linux, ~7–8 MB, sin Python ni DLL externas) para abrir la interfaz web offline oscura (solo loopback `127.0.0.1`, protección CSRF, cambio instantáneo ZH/EN y 5 espacios de trabajo para los cinco motores), ejecutar flujos CLI completos (Unity 6, Unreal 5, Godot 4.x `scan/plan/build/verify/launch/pck-inspect`, **Cocos Creator 3.x/4.x `cocos scan`** con soporte para `<project>/build/<target>`, **GameMaker `gamemaker scan`**, auditorías de secretos por entropía de Shannon e higiene de compilación con resúmenes `recon_exposure`, `build-script`, `audit --report-dir` y restauración de copias schema-2) o conectar el servidor MCP local bilingüe de 15 herramientas (`grg mcp [--lang bilingual|zh|en]` y el compatible `python -m steam_release_guard mcp`, ambos con 15 herramientas y `0.8.8`, presupuesto inline de 32 KiB y paginación `grg_read_chunk`); la compilación personalizada de plantillas AES de exportación para Godot sigue disponible mediante el flujo Python heredado compatible. Obtén binarios precompilados en [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases), o el código fuente desde [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) / Git.

[Arquitectura Anti-RE](#anti-re) · [Inicio rápido](#quick-start) · [Instalar el Skill](#ai-skill) · [Servidor MCP local](#local-mcp) · [Capacidades y estado](#advanced) · [Límites de seguridad](#boundaries) · [Evidencia](#validation)

## Capacidades principales (Tres líneas de entrega)

| Línea de entrega / Función | Qué ofrece |
|---|---|
| **1. Toolkit de lanzamiento por motor (`grg` sin Python + CLI/GUI Python heredado)** | Copias de seguridad, restauración, adaptación de configuración, separación de símbolos, auditorías y reversión para Unity 6 y Unreal 5; **protección nativa para Godot 4.6.3 / 4.7.2** (`grg godot scan/plan/build/verify/launch/pck-inspect`: ofuscación de símbolos GDMaim 0.4.0, PCK v3/v4, firma/verificación externa Ed25519 versionada y lanzamiento verificado con bloqueo de manejadores; el flujo Python heredado mantiene la compilación de plantillas 3D AES-256 y el lanzador C de 57 KB). |
| **2. AI Skill independiente y bilingüe para cinco motores** | Carpeta única [Skill ZIP](../../downloads/game-release-guard-skill.zip) (17 archivos, sin Python, `SKILL.md` / `SKILL.en.md` completos + guías bilingües para los 5 motores) para desarrollo seguro multilingüe, revisión de solo lectura y endurecimiento autorizado. |
| **3. Servidor MCP local bilingüe sin dependencias (15 herramientas)** | `grg mcp [--lang bilingual\|zh\|en]` nativo (sin Python) y `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` compatible, ambos en 15 herramientas y `0.8.8`, con descripciones bilingües EN/ZH por defecto (11 herramientas de solo lectura con presupuesto inline de 32 KiB y paginación LRU de sesión `grg_read_chunk` + 2 herramientas de escritura con doble puerta `dry_run=false` + `confirm=true`). |
| **Auditoría nativa de solo lectura + Skill para Cocos Creator y GameMaker** | `grg cocos scan` / `grg gamemaker scan` nativos y MCP `grg_cocos_scan` / `grg_gamemaker_scan` (versión de Creator, `cc/env`, fugas `script-backup`, límite Native JSC/Web, `.yyp`, `Included Files` e inspección IFF VM/YYC de `data.win`) + guía AI Skill; sin cifrador local automatizado. |

**Usa cualquier línea por separado o combinada.** El AI Skill y el binario único `grg` (CLI / Web UI offline / MCP) no requieren Python; el toolkit Python heredado compatible requiere Python 3.10+.

<a id="setup-ai"></a>
## Nuevo en v0.8.8: Configuración IA en un clic (`grg setup-ai`) + Skill autoactivable en 9 idiomas

Descarga un único binario `grg` y conéctalo a **Claude Code, Cursor, OpenAI Codex y Antigravity / OpenClaw (`~/.agents`)** en un solo comando (los 17 archivos del Skill vienen embebidos en el binario, sin ZIP adicional):
- **Autoactivación natural en 9 idiomas (`SKILL.md`)**: Se activa automáticamente en español, inglés, chino, japonés, coreano, francés, alemán, portugués y ruso al pedir endurecimiento, ofuscación o limpieza de `.pdb`/`.map` antes de Steam o itch.
- **Vista previa 100% de solo lectura por defecto (`--apply` explícito)**: `grg setup-ai` toca 0 archivos por defecto; con `--apply` crea copias `.bak` con marca de tiempo antes de fusionar únicamente `"game-release-guard"` en el MCP local offline stdio (también disponible en la pestaña **AI Setup** de `grg ui`).

```shell
./grg setup-ai          # Vista previa de solo lectura (0 archivos modificados)
./grg setup-ai --apply  # Instala Skill embebido y fusiona MCP local offline stdio con respaldo .bak
```

<a id="deployment-profiles"></a>
## Nuevo en v0.8.8: Detección de Actualizaciones y Parches + Detección Automática (`--profile auto`, por defecto)

`v0.8.8` añade 3 capas de Detección de Actualizaciones y Parches manteniendo un diseño 100% offline por defecto y sin telemetría:
- **Comprobación voluntaria de actualizaciones (`grg update-check` + botón "Check Updates" en Web UI)**: Nunca se conecta al iniciar. Solo al invocarlo explícitamente consulta la API de GitHub Releases (timeout de 5s, respeta `HTTP_PROXY`/`HTTPS_PROXY`) y devuelve `UP_TO_DATE`, `UPDATE_AVAILABLE` u `OFFLINE`.
- **Diferencia de parches 100% offline (`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + Web UI y MCP local offline stdio `grg_patch_check`)**: Compara mediante SHA-256 una compilación parcheada contra un directorio previo o un manifiesto JSON, reportando archivos añadidos/modificados/eliminados, delta de bytes, `re_seal_required` y bloqueando nuevas fugas `.pdb`/`.map`/`.env`/claves privadas/alta entropía.
- **Reconocimiento de canales de parche y hot-update (dentro de `--profile auto`)**: Detecta `project.manifest`, `version.manifest`, `hot-update`, catálogos remotos de `Addressables`, URLs remotas de `AssetBundle`, `PatchDownloader` y `SteamAutoUpdate`, marcando `update_channel_detected: true` y recomendando verificación HTTPS + Ed25519.
- **v0.8.8 Integridad de lectura y validación de manifiestos**: Devuelve un error explícito Inspection incomplete si algún archivo seleccionado está bloqueado o es ilegible, rechaza rutas duplicadas en el manifiesto base de patch-check, reduce las sondas de rutas en Windows y actualiza el runner macOS de CI a macos-14.
- **v0.8.8 Guard de alcance de Demo y contenido no publicado (`grg demo-check` + Web UI + 15.a herramienta MCP local offline `grg_demo_check`)**: genera una lista blanca determinista con `--init-allowlist`, bloquea escenas, scripts o recursos de la version completa filtrados en una Demo (`DEMO_SCOPE_UNEXPECTED_FILE`, codigo de salida `2`), rechaza rutas duplicadas, lista explicitamente `unchecked_mutable_paths` bajo `--strict-hash`, falla en cerrado (`Inspection incomplete`) en archivos bloqueados y corrige CI `macos-latest` y la prueba de bloqueo exclusivo en Windows.

Game Release Guard activa por defecto **`--profile auto`** en Go CLI, Python CLI, Web UI offline (`grg ui`) y el servidor local offline stdio MCP de 15 herramientas, con anulación manual en cualquier momento:

| Perfil de despliegue | Flag (alias `--mode`) | Resolución y arquitectura | Enfoque de auditoría y guía |
|---|---|---|---|
| **Detección automática** *(Por defecto)* | `--profile auto` | Escaneo rápido de solo lectura de SDKs de red, endpoints no locales y canales de parche/hot-update (ignorando URLs benignas de documentación). | **0 señales -> `offline`** (un jugador sin servidor); **>= 1 señal -> `online`** (multijugador con servidor) listando `profile_detected_signals` y `update_channel_detected`. |
| **Un jugador / Offline** *(Manual)* | `--profile offline` | Juego local 100% para un jugador (sin servidor) | Endurecimiento local completo: elimina `.pdb`/`.map`/source maps inline, mantiene claves fuera del paquete, usa bloqueos de archivo del SO sin drivers y detecta URLs `localhost`/staging residuales (`OFFLINE_LEFTOVER_DEV_ENDPOINT`). Nunca pide mover lógica a un servidor. |
| **Multijugador / Con servidor** *(Manual)* | `--profile online` | Juego online, cooperativo o conectado a backend | Ejecuta todas las pruebas locales y bloquea endpoints en texto claro `http://`/`ws://` (`ONLINE_CLEARTEXT_ENDPOINT`) y omisiones de TLS (`ONLINE_INSECURE_TLS`), señala claves admin o `.env` en el cliente (`ONLINE_CLIENT_AUTHORITY_RISK`) y genera la **lista de límites Cliente vs Servidor**. |

```shell
# Diferencia de parches 100% offline y comprobación opcional de actualizaciones:
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg update-check

# Detección automática (--profile auto) y anulación manual:
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
```

<a id="anti-re"></a>
## Cómo defendemos contra la ingeniería inversa (RE)

Partiendo de los cuatro vectores más comunes de ingeniería inversa y fuga de información, Game Release Guard aplica **cuatro capas offline de defensa en profundidad** en cinco motores de juegos para elevar el coste de descompilación, extracción, fuga de símbolos/claves y manipulación, manteniendo límites de seguridad transparentes:

![Game Release Guard  -  Anti-Reverse-Engineering Defense Overview](../../docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>Mapa mental detallado de defensas y límites de seguridad para 5 motores (SVG vectorial nítido, clic para contraer)</strong></summary>

![Game Release Guard Anti-Reverse-Engineering Defense Map](../../docs/assets/anti-re-mindmap-en.svg)

</details>

<a id="quick-start"></a>
## Inicio rápido en 30 segundos

**¿Solo quieres la guía de IA? Descarga el [Skill ZIP completo](../../downloads/game-release-guard-skill.zip) y entrega a tu asistente el [prompt universal](#use-with-ai) de abajo. No requiere Python.**

**¿Quieres ejecutarlo localmente en cualquier equipo sin Python (binario único de 7–8 MB)?** Descarga el binario nativo para tu sistema desde [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) (`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`):

```shell
# Haz doble clic en grg-windows-amd64.exe para abrir la Web UI local, o ejecuta desde la terminal:
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard Local Offline Console (English Live Screenshot)](../../docs/assets/webui-console-en.png)

Si prefieres el toolkit Python heredado, necesitas **Python 3.10+** instalado (`tkinter` para la GUI Tk); usa únicamente la biblioteca estándar, sin `pip install`. Los adaptadores apuntan a Windows / Steam; los binarios Go multiplataforma y la CI verifican la lógica del toolkit sin instalar motores de juego.

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

Anteriormente Steam Release Guard. El paquete Python y la CLI siguen llamándose `steam_release_guard`; también se conservan el menú de Unity y los nombres de directorios privados de copia de seguridad por compatibilidad.

En Windows, haz doble clic en `Launch.cmd` para abrir la GUI. Si no detecta Python, guarda la ruta del intérprete en `.local/python-path.txt` o define la variable de entorno `SRG_PYTHON`. Sustituye la ruta de ejemplo por tu propia **copia de prueba** y previsualiza primero:

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

Para un proyecto real: cierra el motor y las herramientas de sincronización → crea una copia completa → verifícala → restaura en un directorio nuevo → trabaja sobre esa copia. Cada `apply` que modifique archivos sigue exigiendo una copia completa verificada fuera del proyecto; cualquier fallo detiene la operación. Revisa la vista previa y aprueba explícitamente los cambios; `--yes` no es autorización automática por sí solo. [Flujo de copias de seguridad](../../workflows/backup.md) · [Uso detallado, chino](../../docs/USAGE.zh-CN.md)

<details>
<summary>Comandos de copia de seguridad, inspección y recuperación</summary>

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

Reemplaza `BACKUP_ID` por el nombre de directorio devuelto por la copia. El destino de restauración no debe existir. Los tres directorios de `stage` no pueden superponerse; los destinos de lanzamiento y símbolos privados deben ser nuevos o estar vacíos. `audit` **escribe informes HTML/JSON**, incluso con `--json`; una revisión de IA de solo lectura no debe ejecutarlo automáticamente. Los scripts de compilación solo se generan, no se ejecutan. Se mantienen todos los puntos de entrada previos de CLI, GUI, informes y reversión.

[Unity](../../workflows/unity-release.md) · [Unreal](../../workflows/unreal-release.md) · [Inspección de paquetes](../../workflows/security-audit.md) · [Reversión y limpieza](../../workflows/rollback.md)  -  los flujos detallados están actualmente en chino.
</details>

<a id="ai-skill"></a>
## AI Skill: úsalo con tu asistente preferido

**Un solo Skill. Un solo prompt.** Todos los botones de IA siguientes llevan a las mismas instrucciones universales. Usa el mismo enfoque con cualquier otro asistente que lea Markdown.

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
### Copia esto a tu IA

```text
Read README.md and skills/game-release-guard/SKILL.en.md (or skills/game-release-guard/SKILL.md) at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

**O descárgalo directamente:** [Skill ZIP independiente](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.en.md](../../skills/game-release-guard/SKILL.en.md) · [SKILL.md](../../skills/game-release-guard/SKILL.md) · [LICENSE](../../skills/game-release-guard/LICENSE)

El ZIP contiene el Skill central bilingüe (`SKILL.md` / `SKILL.en.md`), guías bilingües para los cinco motores, la licencia MIT + Commons Clause y documentación de instalación y ejemplos: 17 archivos, sin Python. Conserva toda la carpeta. La IA identifica el proyecto y lee únicamente la guía de su motor. Sin conexión a internet, usa la carpeta local y solicita respuestas en español.

[中文使用说明](../../skills/game-release-guard/INSTALL.md) · [English guide](../../skills/game-release-guard/INSTALL.en.md) · [Example prompts](../../skills/game-release-guard/EXAMPLES.en.md)

<a id="local-mcp"></a>
## MCP local offline por stdio (biblioteca estándar sin dependencias, nunca servidor remoto)

Si deseas que clientes MCP como Claude Desktop, Cursor, Antigravity o Codex **invoquen directamente herramientas locales de inspección y copia de seguridad** sin paquetes de terceros, ejecuta:

```shell
python -m steam_release_guard mcp
```

- **Protocolo**: JSON-RPC 2.0 estándar sobre stdio (admite tramas `jsonl` delimitadas por salto de línea y `Content-Length`, MCP `2024-11-05` y `2025-03-26`, lotes JSON-RPC `2025-03-26` y error de protocolo JSON-RPC de nivel superior `-32602` para herramientas desconocidas).
- **15 herramientas locales**: 11 herramientas de solo lectura (`grg_plan`, `grg_audit`, `grg_security_inspect`, `grg_unity_inspect`, `grg_integrity_verify`, `grg_unreal_plan`, `grg_godot_scan`, `grg_cocos_scan`, `grg_gamemaker_scan`, `grg_backup_verify`, `grg_read_chunk`) + 2 herramientas de escritura con consentimiento explícito (`grg_backup`, `grg_stage`, con `dry_run=true` por defecto y exigiendo tanto `dry_run=false` como `confirm=true` antes de escribir).
- **Presupuesto inline de 32 KiB y alcance del bloqueo cooperativo**: Ninguna de las 11 herramientas de solo lectura modifica archivos del proyecto/compilación ni crea informes HTML/JSON. Las respuestas de solo lectura mayores de 32 KiB (32,768 bytes UTF-8) se almacenan en una caché LRU de sesión en memoria (máx. 16 entradas) y devuelven un contenedor compacto con `chunk_id` para paginar toda la evidencia mediante `grg_read_chunk` sin desbordar la ventana de contexto (las respuestas ≤ 32 KiB se devuelven íntegras). Para evitar lecturas sucias durante escrituras concurrentes, `grg_audit` adquiere en su primer uso el archivo de bloqueo cooperativo de 0 bytes `writer.lock` dentro de `SRG_LOCK_DIRECTORY` (por defecto `<temp>/steam-release-guard-locks`).
- **Límite de seguridad**: Solo offline, nunca dispara compilaciones de motor, nunca imprime claves y nunca edita configuraciones globales de clientes automáticamente.

Ejemplo de configuración de cliente MCP (recomendado: apuntar directamente al **binario único sin Python `grg`**; `python -B -m steam_release_guard mcp` sigue soportado):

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

## Capacidades en Unity

- El punto de entrada Editor-only para Unity 6 se instala en `Assets/SteamReleaseGuard/Editor/`. La instalación no altera `PlayerSettings`. Su menú compila Windows x64 IL2CPP sin opciones de desarrollo, depuración de scripts ni Profiler.
- Solo se valida la ruta de compilación propia de este toolkit. Build normal, pipelines personalizados, Addressables y AssetBundles requieren integración aparte. Los Build Profiles personalizados se rechazan actualmente para evitar ignorar en silencio escenas o sobrescrituras de ajustes.
- Los ajustes se restauran al salir normalmente; revísalos tras un bloqueo o cierre forzado. Las compilaciones con Obfuz solo se ejecutan sobre una copia restaurada desde una copia de seguridad completa verificada.
- Obfuz 4.0.0 usa listas explícitas de tipos y exclusiones, conserva campos por defecto y guarda mapeos privados y evidencia de ensamblados. La protección de cadenas y flujo de control se rechaza actualmente; el cifrado de metadata no está implementado.
- IL2CPP sigue exponiendo código nativo, cadenas y metadata analizables. No elimines `global-metadata.dat` ni plugins requeridos en tiempo de ejecución.

## Capacidades en Unreal

- La adaptación básica proporciona configuración Shipping, excluye archivos de depuración distribuidos y comprueba ajustes. Las asociaciones por GUID/motor fuente no se consideran una versión verificada. Sobrescrituras de plataforma, reglas Target y registros UAT requieren revisión aparte.
- El esquema avanzado 2 selecciona explícitamente `pak-only` o `pak+iostore`, con interruptores CryptoKeys independientes, preservación de claves y reversión. `iostore-only` no está verificado para el perfil Windows/UAT actual y se detiene antes de escribir. El esquema 1 no se migra automáticamente.
- Pak e IoStore cuentan con verificaciones independientes de versión, argumentos de ayuda y evidencia. UE 5.6 IoStoreUtilities usa la entrada oficial del módulo `UnrealPak.exe IoStore`. Herramientas ausentes, versiones incompatibles o argumentos no soportados producen NOT_VERIFIED.
- La opción básica heredada `--encrypt-pak-index` establece `UsePakFile=True` preservando `bUseIoStore`; revisa ese cambio de contenedor antes de usarla. El cifrado de índice no implica cifrado del contenido de los assets ni de IoStore.
- La validación AES solo comprueba material existente no nulo de 32 bytes. Comprobar la codificación de campos de firma no prueba un par de claves RSA ni una firma válida. No se generan/rotan claves de producción ni se activa cifrado total de assets automáticamente.

## Godot, Cocos Creator y GameMaker

- [Godot 4.x](../../skills/game-release-guard/engines/godot.en.md): El binario único sin Python `grg` ofrece de forma nativa `godot scan`, `godot plan`, `godot build` (exige clave externa versionada Ed25519, soporta exportación PCK v3/v4, sondas y ofuscación de símbolos GDMaim 0.4.0 con `--gdmaim-archive`), `godot pck-inspect`, `godot verify` (inventario sensible a mayúsculas de archivos y subdirectorios únicamente contra una clave pública externa confiable) y `godot launch` sin DLL externas (revisando archivos y subdirectorios justo antes de lanzar y tras salir), junto al MCP de solo lectura `grg_godot_scan`. **Riesgo residual**: los bloqueos de manejadores del SO (`FILE_SHARE_READ` en Windows / `O_NOFOLLOW` en Unix) impiden modificar, borrar o renombrar archivos firmados del manifiesto durante la ejecución, pero no bloquean que otro proceso cree nuevos archivos o subdirectorios en una carpeta escribible por el usuario; las versiones de producción deben instalarse en directorios no escribibles por usuarios estándar (como `Program Files` / SteamApps con permisos estándar). La compilación personalizada de plantillas 3D AES-256 y el lanzador Win64 en C de 57 KB siguen en el módulo Python compatible `python -m steam_release_guard.protection.godot`. Los tokens/compresión de GDScript no son cifrado; el primer inicio en caché fría sigue siendo `NOT_VERIFIED`.
- [Cocos Creator 3.x / 4.x](../../skills/game-release-guard/engines/cocos-creator.en.md): `grg cocos scan <project> [--build <dir>]` sin Python (compatible con `<project>/build/<target>` por defecto y con directorios externos) + MCP `grg_cocos_scan` + guía AI Skill; lee `package.json#creator.version` (no `version` de la app), comprueba guardas `cc/env`, literales de alta entropía, URLs de hot-update en `http://` claro, fugas de `script-backup`/`.map`/`sourceMappingURL=data:` en línea/`settings.json` `debug=true`/`.env`/`.pdb`/`.git`, y separa los límites entre Native `.jsc` y Web. Verificado en vivo con compilaciones positivas/negativas en Cocos Creator `3.8.8` IDE.
- [GameMaker](../../skills/game-release-guard/engines/gamemaker.en.md): `grg gamemaker scan <project-or-yyp> [--build <dir>]` sin Python + MCP `grg_gamemaker_scan` + guía AI Skill; analiza `.yyp` con comas finales, distingue `IDEVersion` de Runtime, señala `debug_mode`/`code_is_compiled()`/alta entropía/secretos y archivos riesgosos en `datafiles/` (`Included Files`), e inspecciona bloques IFF `FORM` de `data.win`/`game.unx` para distinguir indicadores VM vs YYC (la compilación nativa no es cifrado). Verificado en vivo con un proyecto `.yyp` real de GameMaker `2024.14.4.222` (compilar `data.win` requiere iniciar sesión en la cuenta del IDE).

Se han verificado compilaciones reales positivas/negativas en Cocos Creator `3.8.8` IDE y el escaneo real de proyectos `.yyp` en GameMaker `2024.14.4.222`; ninguno incluye cifrador local automatizado, y compilar `data.win` en GameMaker IDE depende de una sesión autenticada en el IDE.

<a id="advanced"></a>
## Protección avanzada: capacidades y estado

<a id="status"></a>
**Implemented** significa que el código existe; **Tested** indica un alcance probado; **Not Verified** significa falta de evidencia real; **Not Implemented** significa función ausente. Implementación, pruebas y eficacia protectora son afirmaciones distintas.

| Capacidad | Implementado / probado | No verificado / ausente |
|---|---|---|
| Copias, transacciones, reversión, CLI / GUI | **Implemented · Tested**: proyectos sintéticos, recuperación ante fallos, callbacks reales de Tk; copia/restauración/reversión real en Unity 6 verificada | Sin garantía ante corte eléctrico, dependencias externas ni restauración entre hosts |
| Servidor MCP local bilingüe (Go y Python, 15 herramientas) | **Implemented · Tested**: JSON-RPC 2.0 `jsonl` y `Content-Length`, las 15 herramientas (incluidas `grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk`), presupuesto inline de 32 KiB + paginación LRU de sesión de 16 entradas, descripciones `--lang bilingual/zh/en`, rechazo por puerta de consentimiento y detección de manipulación | Nunca modifica configuraciones globales de clientes; sin compilación automática de motores ni subidas a red |
| Protección solo de programa para Godot 4.6.3 / 4.7.2 (`grg` nativo + M1–M3 heredado) | **Implemented · Tested**: `grg` sin Python verificado en un juego 3D real en Godot 4.7.2 con ofuscación GDMaim 0.4.0 (177 símbolos renombrados), firma/verificación externa Ed25519 versionada y `grg godot launch` sin DLL con bloqueo de manejadores y rechazo ante manipulación; Python M1–M3 mantiene 5398/5398 reglas, compilación de plantilla 3D AES-256, exclusión de arte crudo/`.ctex`/`.import` y lanzador C de 57 KB | **Not Verified**: rendimiento del primer inicio en caché fría, exportación real de PCK cifrado (vía sin Python), ejecución fuera de Windows; **Riesgo residual**: los bloqueos de manejadores impiden editar/borrar/renombrar archivos firmados pero no crear archivos nuevos en una carpeta escribible por el usuario (instalar producción en un directorio no escribible por usuarios estándar) |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` extremo a extremo | **Implemented · Tested (dos compilaciones diferenciadas)**: (1) la compilación previa `staged-obfuz-il2cpp-v2` superó las 3 rondas `1600x900` de pruebas smoke reales (**`148/148` comprobaciones, `20,613` fotogramas, 18 capturas**); (2) el recibo fijo `unity-build` verificó `exit 0` (`66.7s`), `4/4` clases de negocio renombradas (`+0.17%` metadata / `+0.21%` DLL) y `23/26` archivos de ejecución idénticos byte a byte a `staged-obfuz-il2cpp-v2` (incluidos `.exe` principal, `GameAssembly.dll` y `global-metadata.dat`), más `stage`, rechazo ante 3 casos de manipulación (`audit` / `unity-inspect` / `security-inspect` / `integrity`) y `rollback` | **Not Verified**: la prueba smoke automatizada independiente de `unity-build` sigue `NOT_VERIFIED`; **Límite honesto**: la lista blanca conservadora usa `applyToNestedTypes="0"` por defecto, dejando tipos anidados Lambda de C# (`<>c`/`<>c__DisplayClass*`) y sus nombres de método en `global-metadata.dat`; **Not Implemented**: cifrado de metadata, ofuscación de cadenas/flujo de control |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**: reglas estáticas y de configuración verificadas (política schema-2 de UE 5.6, preservación de claves, fail-closed sin motor, reversión, especificación MCP y Skill) | **Not Verified**: empaquetado real en motor UE5, cifrado/firma, carga de recursos, DLC y parches (abierto a contribuciones de verificación real por desarrolladores UE de la comunidad) |
| Clasificación de assets A/B/C | **Implemented · Tested**: clasificación y recomendaciones de coste | **Not Implemented**: particionado automático, cifrado por nivel, reescritura de cargadores |
| Artefactos de integridad / DRM | **Implemented · Tested**: SHA256, pin externo confiable, build-id, rechazo ante 3 casos de manipulación y comprobaciones PE | **Not Implemented**: integración automática dentro del juego; **Not Verified**: Steam Wrapper / rama de pruebas |
| Auditoría de seguridad cliente e higiene de lanzamiento (Anti-REA P0) | **Implemented · Tested**: detección de secretos por entropía de Shannon (`H >= 4.0` bits/char, valores redactados), comprobación universal de fugas en directorios de lanzamiento (`.map`, `sourceMappingURL=data:` en línea, `.env`, `.pdb`, `.dSYM`, `.git`) y resumen de solo lectura `recon_exposure` | Solo heurísticas y conteos de exposición estática; sin puntuación ficticia 0–100, no demuestra seguridad del servidor ni alcanzabilidad |
| Escaneo nativo solo lectura + Skill para Cocos Creator (`3.8.8`) | **Implemented · Tested**: contraste real positivo/negativo en Cocos Creator `3.8.8` IDE (`13` `.map` / `26.10 MiB` (`27,368,268 B`) / `895` archivos fuente recuperables → `0`), escaneo directo de `<project>/build/<target>`, bloqueo de `script-backup`/SourceMap en línea/`settings.json` y MCP `grg_cocos_scan` | **Not Implemented**: adaptador local de cifrado automatizado; **Not Verified**: ejecución nativa `.jsc` en dispositivos Android/iOS |
| Escaneo nativo solo lectura + Skill para GameMaker (`2024.14.4.222`) | **Implemented · Tested**: escaneo real de proyecto `.yyp` en GameMaker `2024.14.4.222` (JSON tolerante, ganchos GML, bloqueo de `datafiles/`), además de pruebas sintéticas IFF VM/YYC de `data.win` y MCP `grg_gamemaker_scan` | **Not Implemented**: adaptador local de cifrado automatizado; **Not Verified**: compilación en vivo de `data.win` / YYC en IDE (requiere inicio de sesión autenticado en GameMaker IDE) |

Las operaciones avanzadas requieren comandos `advanced` explícitos; la adaptación básica de la GUI no las ejecuta por defecto. [Flujo P3](../../workflows/advanced-protection.md) · [Fuentes y licencias de terceros](../../docs/P3-REVIEW.md) · [Límites de metadata](../../docs/P3-METADATA.md)

<a id="boundaries"></a>
## Límites de seguridad

**Configuración ≠ artefactos de compilación ≠ comportamiento en ejecución.** Un código de salida 0, una extensión de archivo, Shipping, IL2CPP, compresión o cifrado de índice no prueban resistencia frente a cracking. `REVIEW` / `NOT_VERIFIED` nunca se convierten en PASS. `RECORDED_PASS` solo asocia una declaración con archivos de evidencia; no es una aceptación independiente en ejecución.

- **Predeterminado offline para un jugador vs límite multijugador**: `grg` apunta por defecto a **compilaciones 100% offline para un solo jugador (sin servidor de juego requerido)**, centrado en higiene local, claves de firma externas, ofuscación/cifrado selectivo y bloqueos de archivos del SO. Solo al elegir explícitamente `--profile online` se activan las reglas de TLS y límites cliente-servidor (transacciones, recompensas, permisos y liquidaciones críticas pertenecen al servidor). No es un anti-cheat, un cifrador universal de assets ni una garantía antipiratería.
- Las operaciones locales no suben proyectos. Revisa por separado el tratamiento de datos de la IA en la nube y el comportamiento de motores/plugins de terceros. El Skill no es un aislamiento offline ni un sandbox de permisos.
- **Steam DRM es una excepción explícita**: `scripts/Invoke-SteamDrm.ps1` sube el EXE a Valve y exige autorización explícita más `-AcknowledgeExecutableUpload`. Conserva el EXE original y no sube depots ni publica el juego. El comportamiento online/offline y una instalación limpia en rama de pruebas siguen requiriendo pruebas.
- Mantén copias de seguridad, registros, informes, mapeos, símbolos y Crypto.json en privado y fuera del depot. Las copias no se cifran en reposo. Los informes omiten valores de claves, pero las rutas también pueden ser confidenciales.
- Las copias completas incluyen archivos ocultos, `.git`, cachés y compilaciones dentro del proyecto, pero no dependencias externas/partidas guardadas/motores. Se rechazan enlaces y junctions; no se garantizan ACL, flujos de datos alternativos ni otros metadatos del sistema de archivos. La restauración solo crea directorios nuevos.
- No se eliminan archivos desconocidos ni se modifican claves. Conflictos, corrupción o estado INCOMPLETE deben detener la operación; la reversión nunca sobrescribe ediciones posteriores por la fuerza. El staging requiere soporte de enlaces duros, la limpieza solo trata copias fallidas verificadas y no hay reanudación. Los bloqueos locales no detienen editores externos ni coordinan unidades de red o varios hosts.
- "Un clic" no incluye instalación del motor, prueba de compatibilidad, subida a Steam ni aprobación de lanzamiento. Guardados, reflexión, red, DLC, parches y rendimiento exigen pruebas en compilaciones reales.

[Política de seguridad](../../SECURITY.md) · [Límites operativos completos, chino](../../docs/USAGE.zh-CN.md) · [Lista manual de lanzamiento](../../docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## Pruebas y validación

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

La CI cubre **Windows / Linux × Python 3.10 / 3.12**: comportamiento, recuperación de copias, transacciones, comandos documentados y compilación de módulos. Windows también valida la sintaxis de scripts PowerShell. Linux sin entorno gráfico omite pruebas de GUI y bloqueo de archivos de Windows; Windows CI las ejecuta. El entorno local Windows 10 omite la prueba heredada de symlink cuando faltan permisos.

PR #2 y el PR #1 actualizado pasaron sus matrices. Consulta la insignia en vivo y [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions) para el commit actual. Los fixtures sintéticos no son juegos reales; compilar APIs no equivale a compilar ni ejecutar el juego. No hay versión Stable publicada.

[Validación Skill de 5 motores](../../docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [Evidencia P0](../../docs/P0-ACCEPTANCE-20261125.md) · [Evidencia de copias](../../docs/FULL-BACKUP-VALIDATION-20261125.md) · [Evidencia P3](../../docs/P3-VALIDATION.md) · [Evidencia Skill](../../docs/SKILL-VALIDATION-20261125.md)

## Estructura del repositorio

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

## Licencia

[MIT + Commons Clause](../../LICENSE). Libre para usar, copiar y modificar, incluso en el desarrollo comercial de juegos y flujos de lanzamiento; los juegos que construyas y publiques con esta herramienta son tuyos para vender. No está permitido vender el Software en sí, incluido ofrecerlo como servicio alojado o de soporte de pago. Las versiones hasta v0.8.5 inclusive se publicaron únicamente bajo la Licencia MIT; la condición Commons Clause se aplica a partir de la próxima versión. Los motores, SDK y protectores de terceros conservan sus propias licencias. Este repositorio no distribuye protectores comerciales ni binarios de motores. [Registro de fuentes](../../docs/SOURCES.md)

Unity, Unreal y Steam son marcas registradas de sus respectivos propietarios. Este proyecto no está afiliado ni respaldado por ellos.

## Contribuciones y comentarios

Se agradecen reproducciones sintéticas mínimas, mejoras de documentación y evidencia de compatibilidad con versiones exactas. Lee [CONTRIBUTING.md](../../CONTRIBUTING.md); conserva las pruebas existentes, copias/reversión y límites de evidencia. Para dudas, ideas y charla comunitaria visita [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) o únete a [BoBopig Dev Lab en Discord](https://discord.gg/u9CmGFhzvc). Elimina código fuente, assets, secretos y datos personales antes de [abrir un Issue](https://github.com/huangzhuzhu75-bit/game-release-guard/issues), y sigue [SECURITY.md](../../SECURITY.md) para problemas de seguridad.

---

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · **Español** · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)
