<div align="center">

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · **Português (BR)** · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)

</div>

![Game Release Guard  -  Protect your game. From day one.](../../docs/assets/hero.svg)

<h1 align="center">Game Release Guard</h1>
<p align="center"><strong>Protect your game. From day one.</strong><br/>Proteja o seu jogo. Desde o primeiro dia.</p>
<p align="center">Proteção de lançamento em três frentes para Unity, Unreal, Godot, Cocos Creator e GameMaker: <strong>Toolkit CLI/GUI local + AI Skill para cinco motores + Servidor MCP local sem dependências</strong>.</p>

[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![Early Development](https://img.shields.io/badge/status-Early%20Development-466985)](#status)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3675a8)](#quick-start)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b)](../../LICENSE)

**v0.8.8 · Binário único nativo sem Python para todos os cinco motores (`grg`) + Console local offline bilíngue + AI Skill bilíngue para cinco motores (17 arquivos) + Servidor MCP local bilíngue com 15 ferramentas (paginação segura de contexto de 32 KiB, paridade Go e Python).** Baixe um único binário nativo (Windows / macOS Apple Silicon e Intel / Linux, ~7–8 MB, sem Python nem DLLs externas) para abrir a Web UI offline escura (apenas loopback `127.0.0.1`, proteção por token CSRF, alternância instantânea ZH/EN e 5 workspaces cobrindo todos os cinco motores), executar fluxos completos de CLI (Unity 6, Unreal 5, Godot 4.x `scan/plan/build/verify/launch/pck-inspect`, **Cocos Creator 3.x/4.x `cocos scan`** com suporte ao padrão `<project>/build/<target>`, **GameMaker `gamemaker scan`**, auditorias de segredos por entropia de Shannon e higiene de build com resumos `recon_exposure`, `build-script`, `audit --report-dir` e restauração de backups schema-2) ou conectar o servidor MCP local bilíngue de 15 ferramentas (`grg mcp [--lang bilingual|zh|en]` e o compatível `python -m steam_release_guard mcp`, ambos em 15 ferramentas e `0.8.8`, com orçamento inline de 32 KiB e paginação `grg_read_chunk`); a compilação customizada de templates AES de exportação do Godot continua disponível pelo pipeline Python legado compatível. Obtenha binários pré-compilados em [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases), ou o código-fonte em [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) / Git.

[Arquitetura Anti-RE](#anti-re) · [Início rápido](#quick-start) · [Instalar o Skill](#ai-skill) · [Servidor MCP local](#local-mcp) · [Recursos e status](#advanced) · [Limites de segurança](#boundaries) · [Evidências](#validation)

## Recursos principais (Três linhas de entrega)

| Linha de entrega / Recurso | O que oferece |
|---|---|
| **1. Toolkit de lançamento por motor (`grg` sem Python + CLI/GUI Python legado)** | Backups, restauração, adaptação de configuração, separação de símbolos, auditorias e rollback para Unity 6 e Unreal 5; **proteção nativa para Godot 4.6.3 / 4.7.2** (`grg godot scan/plan/build/verify/launch/pck-inspect`: ofuscação de símbolos GDMaim 0.4.0, PCK v3/v4, assinatura/verificação externa Ed25519 versionada e execução verificada com trava de handles; o Python legado mantém a compilação customizada de template 3D AES-256 e o launcher C de 57 KB). |
| **2. AI Skill independente bilíngue para cinco motores** | Pasta única [Skill ZIP](../../downloads/game-release-guard-skill.zip) (17 arquivos, sem Python, `SKILL.md` / `SKILL.en.md` completos + guias bilíngues para os 5 motores) cobrindo desenvolvimento seguro multilíngue, revisão somente leitura e endurecimento autorizado. |
| **3. Servidor MCP local bilíngue sem dependências (15 ferramentas)** | `grg mcp [--lang bilingual\|zh\|en]` nativo (sem Python) e `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` compatível, ambos com 15 ferramentas e `0.8.8`, descrições bilíngues EN/ZH por padrão (11 ferramentas somente leitura com orçamento inline de 32 KiB e paginação LRU de sessão `grg_read_chunk` + 2 ferramentas de escrita com dupla trava `dry_run=false` + `confirm=true`). |
| **Auditoria nativa somente leitura + Skill para Cocos Creator e GameMaker** | `grg cocos scan` / `grg gamemaker scan` nativos e MCP `grg_cocos_scan` / `grg_gamemaker_scan` (versão do Creator, `cc/env`, vazamentos `script-backup`, fronteira Native JSC/Web, `.yyp`, `Included Files` e inspeção IFF VM/YYC de `data.win`) + guia AI Skill; sem criptografador local automatizado. |

**Use qualquer linha isoladamente ou em conjunto.** O AI Skill e o binário único `grg` (CLI / Web UI offline / MCP) dispensam Python; o toolkit Python legado compatível requer Python 3.10+.

<a id="setup-ai"></a>
## Novidade na v0.8.8: Setup de IA em um clique (`grg setup-ai`) + Skill com gatilho automático em 9 idiomas

Com apenas o binário único `grg`, conecte **Claude Code, Cursor, OpenAI Codex e Antigravity / OpenClaw (`~/.agents`)** em um comando (os 17 arquivos do Skill já estão embutidos no binário, sem baixar ZIP extra):
- **Gatilho natural em 9 idiomas (`SKILL.md`)**: Ativa automaticamente em português, inglês, chinês, japonês, coreano, espanhol, francês, alemão e russo ao pedir blindagem, ofuscação ou remoção de `.pdb`/`.map` antes de publicar no Steam ou itch.
- **Prévia 100% somente leitura por padrão (`--apply` explícito)**: `grg setup-ai` toca 0 arquivos por padrão; com `--apply` cria backup `.bak` com timestamp antes de mesclar apenas `"game-release-guard"` no MCP local offline stdio (também na aba **AI Setup** do `grg ui`).

```shell
./grg setup-ai          # Prévia somente leitura (0 arquivos alterados)
./grg setup-ai --apply  # Instala Skill embutido e mescla MCP local offline stdio com backup .bak
```

<a id="deployment-profiles"></a>
## Novidade na v0.8.8: Detecção de Atualizações e Patches + Detecção Automática (`--profile auto`, padrão)

A `v0.8.8` adiciona 3 camadas de Detecção de Atualizações e Patches preservando 100% offline por padrão e zero telemetria:
- **Verificação opt-in de atualização (`grg update-check` + botão "Check Updates" na Web UI)**: Nunca faz conexões ao iniciar. Apenas quando acionado explicitamente consulta a API de GitHub Releases (timeout 5s, respeita `HTTP_PROXY`/`HTTPS_PROXY`) e retorna `UP_TO_DATE`, `UPDATE_AVAILABLE` ou `OFFLINE`.
- **Diff de patch 100% offline (`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + Web UI e MCP local offline stdio `grg_patch_check`)**: Compara via SHA-256 uma build atualizada contra um diretório anterior ou manifesto JSON, relatando arquivos adicionados/modificados/removidos, delta em bytes, `re_seal_required` e bloqueando vazamentos `.pdb`/`.map`/`.env`/chaves privadas/alta entropia recém-introduzidos.
- **Reconhecimento de canais de patch e hot-update (dentro de `--profile auto`)**: Reconhece `project.manifest`, `version.manifest`, `hot-update`, catálogos remotos `Addressables`, URLs remotas `AssetBundle`, `PatchDownloader` e `SteamAutoUpdate`, marcando `update_channel_detected: true` e recomendando verificação HTTPS + Ed25519.
- **v0.8.8 Integridade de leitura e proteção de manifesto**: retorna explicitamente o erro Inspection incomplete quando algum arquivo selecionado estiver bloqueado ou ilegível, rejeita caminhos duplicados no manifesto base do patch-check, reduz verificações de caminho no Windows e atualiza o runner macOS de CI para macos-14.
- **v0.8.8 Protecao de escopo de Demo e conteudo nao lancado (`grg demo-check` + Web UI + 15a ferramenta MCP local offline `grg_demo_check`)**: gera allowlist deterministica com `--init-allowlist`, bloqueia cenas, scripts ou assets da versao completa vazados na Demo (`DEMO_SCOPE_UNEXPECTED_FILE`, codigo de saida `2`), rejeita caminhos duplicados, lista explicitamente `unchecked_mutable_paths` em `--strict-hash`, falha de forma explicita (`Inspection incomplete`) em arquivos bloqueados e corrige CI `macos-latest` e o teste de trava exclusiva no Windows.

O Game Release Guard usa **`--profile auto`** por padrão na CLI Go, CLI Python, Web UI offline (`grg ui`) e no servidor local offline stdio MCP de 15 ferramentas, com substituição manual a qualquer momento:

| Perfil de implantação | Flag (alias `--mode`) | Resolução e arquitetura | Foco das verificações e orientações |
|---|---|---|---|
| **Detecção automática** *(Padrão)* | `--profile auto` | Varredura rápida somente leitura de SDKs de rede, endpoints externos e canais de patch/hot-update (ignorando URLs benignas de docs). | **0 sinais -> `offline`** (single-player local, zero servidor); **>= 1 sinal -> `online`** (multiplayer com servidor) listando `profile_detected_signals` e `update_channel_detected`. |
| **Single-Player / Offline** *(Manual)* | `--profile offline` | Jogo local 100% single-player (sem servidor) | Blindagem local completa: remove `.pdb`/`.map`/source maps inline, mantém chaves fora do pacote, usa travas de arquivo do SO sem driver e sinaliza URLs `localhost`/staging residuais (`OFFLINE_LEFTOVER_DEV_ENDPOINT`). Nunca pede para mover lógica para um servidor. |
| **Multiplayer / Com servidor** *(Manual)* | `--profile online` | Jogo online, cooperativo ou conectado a backend | Executa todas as verificações locais e bloqueia endpoints `http://`/`ws://` sem criptografia (`ONLINE_CLEARTEXT_ENDPOINT`) e bypass de TLS (`ONLINE_INSECURE_TLS`), sinaliza chaves admin ou `.env` no cliente (`ONLINE_CLIENT_AUTHORITY_RISK`) e emite o **Checklist de fronteira Cliente vs Servidor**. |

```shell
# Diff de patch 100% offline e verificação opt-in de atualização:
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg update-check

# Detecção automática (--profile auto) e substituição manual:
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
```

<a id="anti-re"></a>
## Como defendemos contra engenharia reversa (RE)

Partindo dos quatro vetores mais comuns de engenharia reversa e vazamento, o Game Release Guard aplica **quatro camadas offline de defesa em profundidade** em cinco motores de jogos para elevar o custo de descompilação, extração, vazamento de símbolos/chaves e adulteração  -  mantendo limites de segurança transparentes:

![Game Release Guard  -  Anti-Reverse-Engineering Defense Overview](../../docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>Mapa mental detalhado de defesas e limites de segurança para 5 motores (SVG vetorial nítido, clique para recolher)</strong></summary>

![Game Release Guard Anti-Reverse-Engineering Defense Map](../../docs/assets/anti-re-mindmap-en.svg)

</details>

<a id="quick-start"></a>
## Início rápido em 30 segundos

**Quer apenas o guia de IA? Baixe o [Skill ZIP completo](../../downloads/game-release-guard-skill.zip) e envie o [prompt universal](#use-with-ai) abaixo para seu assistente. Sem Python.**

**Quer rodar localmente em qualquer máquina sem Python (binário único de 7–8 MB)?** Baixe o binário nativo para seu sistema em [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) (`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`):

```shell
# Dê duplo clique em grg-windows-amd64.exe para abrir a Web UI local, ou execute no terminal:
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard Local Offline Console (English Live Screenshot)](../../docs/assets/webui-console-en.png)

Para usar o toolkit Python legado, é necessário ter **Python 3.10+** instalado (`tkinter` para a GUI Tk); usa apenas a biblioteca padrão, sem `pip install`. Os adaptadores miram Windows / Steam; binários Go multiplataforma e CI verificam a lógica do toolkit sem instalar motores de jogo.

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

Anteriormente Steam Release Guard. O pacote Python e a CLI permanecem `steam_release_guard`; o menu do Unity e os nomes de diretórios privados de backup também são preservados por compatibilidade.

No Windows, dê duplo clique em `Launch.cmd` para abrir a GUI. Se o Python não for encontrado, grave o caminho do interpretador em `.local/python-path.txt` ou defina a variável de processo `SRG_PYTHON`. Troque o caminho de exemplo pela sua **cópia de teste** e faça uma prévia primeiro:

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

Para um projeto real: feche o motor e ferramentas de sincronização → crie um backup completo → verifique-o → restaure em um novo diretório → trabalhe nessa cópia. Todo `apply` que modifica arquivos ainda exige um backup completo novo e verificado fora do projeto; qualquer falha interrompe a operação. Revise a prévia e aprove explicitamente as gravações; `--yes` sozinho não equivale a autorização automática. [Fluxo de backup](../../workflows/backup.md) · [Uso detalhado, chinês](../../docs/USAGE.zh-CN.md)

<details>
<summary>Comandos de backup, inspeção e recuperação</summary>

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

Substitua `BACKUP_ID` pelo nome do diretório retornado pelo backup. O destino da restauração não pode existir previamente. Os três diretórios de `stage` não podem se sobrepor; destinos de release e símbolos privados precisam ser novos ou vazios. `audit` **grava relatórios HTML/JSON**, mesmo com `--json`; revisões de IA somente leitura não devem executá-lo automaticamente. Scripts de build são apenas gerados, não executados. Todos os pontos de entrada legados de CLI, GUI, relatórios e rollback permanecem disponíveis.

[Unity](../../workflows/unity-release.md) · [Unreal](../../workflows/unreal-release.md) · [Inspeção de pacote](../../workflows/security-audit.md) · [Rollback e limpeza](../../workflows/rollback.md)  -  os fluxos detalhados estão atualmente em chinês.
</details>

<a id="ai-skill"></a>
## AI Skill: use com o seu assistente favorito

**Um Skill. Um prompt.** Cada botão de IA abaixo leva às mesmas instruções universais. Use a mesma abordagem com qualquer outro assistente capaz de ler Markdown.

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
### Copie isto para sua IA

```text
Read README.md and skills/game-release-guard/SKILL.en.md (or skills/game-release-guard/SKILL.md) at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

**Ou baixe diretamente:** [Skill ZIP independente](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.en.md](../../skills/game-release-guard/SKILL.en.md) · [SKILL.md](../../skills/game-release-guard/SKILL.md) · [LICENSE](../../skills/game-release-guard/LICENSE)

O ZIP contém o Skill principal bilíngue (`SKILL.md` / `SKILL.en.md`), guias bilíngues para todos os cinco motores, a licença MIT + Commons Clause e documentos bilíngues de instalação e exemplos: 17 arquivos, sem Python. Mantenha a pasta completa. A IA identifica o projeto e lê somente o guia do motor correspondente. Sem acesso à internet, use a pasta local e peça respostas em português do Brasil.

[中文使用说明](../../skills/game-release-guard/INSTALL.md) · [English guide](../../skills/game-release-guard/INSTALL.en.md) · [Example prompts](../../skills/game-release-guard/EXAMPLES.en.md)

<a id="local-mcp"></a>
## MCP local offline via stdio (biblioteca padrão sem dependências, nunca servidor remoto)

Se você quiser que clientes MCP como Claude Desktop, Cursor, Antigravity ou Codex **invoquem diretamente ferramentas locais de inspeção e backup** sem pacotes de terceiros, execute:

```shell
python -m steam_release_guard mcp
```

- **Protocolo**: JSON-RPC 2.0 padrão sobre stdio (suporta framing `jsonl` delimitado por quebra de linha e `Content-Length`, MCP `2024-11-05` e `2025-03-26`, lotes JSON-RPC `2025-03-26` e erro de protocolo JSON-RPC de topo `-32602` para ferramentas desconhecidas).
- **15 ferramentas locais**: 11 ferramentas somente leitura (`grg_plan`, `grg_audit`, `grg_security_inspect`, `grg_unity_inspect`, `grg_integrity_verify`, `grg_unreal_plan`, `grg_godot_scan`, `grg_cocos_scan`, `grg_gamemaker_scan`, `grg_backup_verify`, `grg_read_chunk`) + 2 ferramentas de escrita condicionadas a consentimento (`grg_backup`, `grg_stage`, com `dry_run=true` por padrão e exigindo `dry_run=false` e `confirm=true` antes de gravar).
- **Orçamento inline de 32 KiB e escopo de trava cooperativa**: Nenhuma das 11 ferramentas somente leitura modifica arquivos inspecionados nem cria relatórios HTML/JSON. Respostas acima de 32 KiB (32.768 bytes UTF-8) ficam em um cache LRU de sessão em memória (máx. 16 entradas) e retornam um envelope compacto com `chunk_id` para paginação da evidência completa via `grg_read_chunk` sem estourar a janela de contexto (respostas ≤ 32 KiB permanecem inalteradas). Para evitar leituras sujas durante escritas concorrentes, `grg_audit` adquire no primeiro uso o arquivo de trava cooperativa de 0 byte `writer.lock` em `SRG_LOCK_DIRECTORY` (padrão `<temp>/steam-release-guard-locks`).
- **Fronteira de segurança**: Totalmente offline, nunca dispara builds de motor, nunca imprime chaves e nunca altera configurações globais de clientes automaticamente.

Exemplo de configuração de cliente MCP (recomendado: apontar diretamente para o **binário único sem Python `grg`**; `python -B -m steam_release_guard mcp` continua suportado):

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

## Recursos no Unity

- O ponto de entrada Editor-only para Unity 6 é instalado em `Assets/SteamReleaseGuard/Editor/`. A instalação não altera `PlayerSettings`. Seu menu compila Windows x64 IL2CPP sem opções de desenvolvimento, depuração de script ou Profiler.
- Apenas o caminho de build próprio deste toolkit é verificado. Build comum, pipelines customizados, Addressables e AssetBundles exigem integração separada. Build Profiles customizados são recusados no momento para evitar ignorar silenciosamente cenas ou sobrescritas de configuração.
- As configurações são restauradas ao encerrar normalmente; inspecione-as após travamento ou encerramento forçado. Builds com Obfuz rodam apenas em uma cópia restaurada de um backup completo verificado.
- O Obfuz 4.0.0 usa listas explícitas de tipos e exclusões, preserva campos por padrão e salva mapeamentos privados e evidências de assemblies. Proteção de strings e fluxo de controle é recusada atualmente; criptografia de metadata não está implementada.
- IL2CPP ainda expõe código nativo, strings e metadata analisáveis. Não apague `global-metadata.dat` nem plugins necessários em tempo de execução.

## Recursos no Unreal

- A adaptação básica fornece configuração Shipping, exclui arquivos de depuração distribuídos e verifica definições. Associações por GUID/motor compilado da fonte não contam como versão verificada. Sobrescritas de plataforma, regras Target e logs UAT exigem revisão à parte.
- O schema avançado 2 seleciona explicitamente `pak-only` ou `pak+iostore`, com chaves CryptoKeys independentes, preservação de chaves e rollback. `iostore-only` não está verificado no perfil Windows/UAT atual e para antes de gravar. O schema 1 não é migrado automaticamente.
- Pak e IoStore possuem verificações independentes de versão, argumentos de ajuda e evidências. O UE 5.6 IoStoreUtilities usa a entrada oficial do módulo `UnrealPak.exe IoStore`. Ferramentas ausentes, versões incompatíveis ou argumentos sem suporte geram NOT_VERIFIED.
- A opção básica legada `--encrypt-pak-index` define `UsePakFile=True` preservando `bUseIoStore`; revise essa mudança de contêiner antes de usar. Criptografia de índice não comprova criptografia do conteúdo dos assets nem de IoStore.
- A validação AES verifica apenas material existente não nulo de 32 bytes. Checar a codificação dos campos de assinatura não prova um par de chaves RSA nem assinatura válida. Chaves de produção não são geradas/rotacionadas e a criptografia de todos os assets não é ativada automaticamente.

## Godot, Cocos Creator e GameMaker

- [Godot 4.x](../../skills/game-release-guard/engines/godot.en.md): O binário único sem Python `grg` oferece nativamente `godot scan`, `godot plan`, `godot build` (exigindo chave externa versionada Ed25519, suportando exportação PCK v3/v4, sondas e ofuscação de símbolos GDMaim 0.4.0 via `--gdmaim-archive`), `godot pck-inspect`, `godot verify` (verificação sensível a maiúsculas/minúsculas de arquivos e subdiretórios somente contra uma chave pública externa confiável) e `godot launch` sem DLLs externas (rechecagem de arquivos e subdiretórios imediatamente antes de iniciar e após sair), junto ao MCP somente leitura `grg_godot_scan`. **Risco residual**: travas de handle do SO (`FILE_SHARE_READ` no Windows / `O_NOFOLLOW` no Unix) impedem editar, apagar ou renomear arquivos assinados do manifesto durante a execução, mas não impedem outro processo de criar novos arquivos ou subdiretórios em uma pasta gravável pelo usuário; lançamentos de produção devem ser instalados em diretório não gravável por usuários padrão (como `Program Files` / SteamApps com permissões padrão do SO). A compilação customizada de templates 3D AES-256 e o launcher C Win64 de 57 KB continuam no módulo Python compatível `python -m steam_release_guard.protection.godot`. Tokens/compressão do GDScript não são criptografia; a primeira execução com cache frio permanece `NOT_VERIFIED`.
- [Cocos Creator 3.x / 4.x](../../skills/game-release-guard/engines/cocos-creator.en.md): `grg cocos scan <project> [--build <dir>]` sem Python (suportando tanto `<project>/build/<target>` padrão quanto diretórios separados) + MCP `grg_cocos_scan` + guia AI Skill; lê `package.json#creator.version` (não a `version` do app), verifica guardas `cc/env`, literais de alta entropia, URLs `http://` em texto claro para hot-update, vazamentos de `script-backup`/`.map`/`sourceMappingURL=data:` inline/`settings.json` `debug=true`/`.env`/`.pdb`/`.git`, e separa os limites de Native `.jsc` e Web. Verificado ao vivo em builds positivo/negativo no IDE Cocos Creator `3.8.8`.
- [GameMaker](../../skills/game-release-guard/engines/gamemaker.en.md): `grg gamemaker scan <project-or-yyp> [--build <dir>]` sem Python + MCP `grg_gamemaker_scan` + guia AI Skill; interpreta `.yyp` com vírgulas finais, diferencia `IDEVersion` de Runtime, sinaliza `debug_mode`/`code_is_compiled()`/alta entropia/segredos e arquivos arriscados em `datafiles/` (`Included Files`), e inspeciona blocos IFF `FORM` de `data.win`/`game.unx` para indicadores VM vs YYC (compilação nativa não é criptografia). Verificado ao vivo em um projeto `.yyp` real do GameMaker `2024.14.4.222` (compilar `data.win` requer login na conta do IDE).

Builds reais positivo/negativo no Cocos Creator `3.8.8` IDE e escaneamento real de projeto `.yyp` no GameMaker `2024.14.4.222` foram verificados; nenhum dos dois motores inclui criptografador local automatizado, e compilar `data.win` no GameMaker IDE continua dependendo de login autenticado no IDE.

<a id="advanced"></a>
## Proteção avançada: capacidades e status

<a id="status"></a>
**Implemented** significa que o código existe; **Tested** indica o escopo testado; **Not Verified** significa falta de evidência; **Not Implemented** indica recurso ausente. Implementação, testes e eficácia protetiva são afirmações distintas.

| Capacidade | Implementado / testado | Não verificado / ausente |
|---|---|---|
| Backup, transações, rollback, CLI / GUI | **Implemented · Tested**: projetos sintéticos, recuperação de falhas, callbacks reais do Tk; backup/restauração/rollback reais no Unity 6 verificados | Sem garantia contra queda de energia, dependências externas ou restauração entre hosts |
| Servidor MCP local bilíngue (Go e Python, 15 ferramentas) | **Implemented · Tested**: JSON-RPC 2.0 `jsonl` e `Content-Length`, todas as 15 ferramentas (incluindo `grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk`), orçamento inline de 32 KiB + paginação LRU de sessão de 16 entradas, descrições `--lang bilingual/zh/en`, recusa por trava de consentimento e detecção de adulteração | Nunca edita configurações globais de clientes; sem builds automáticos de motor nem uploads em rede |
| Proteção somente de programa Godot 4.6.3 / 4.7.2 (`grg` nativo + M1–M3 legado) | **Implemented · Tested**: `grg` sem Python verificado em um jogo 3D real no Godot 4.7.2 com ofuscação GDMaim 0.4.0 (177 símbolos renomeados), assinatura/verificação externa Ed25519 versionada e `grg godot launch` sem DLL com trava de handles e recusa de adulteração; Python M1–M3 mantém 5398/5398 regras, compilação de template 3D AES-256, exclusão de arte bruta/`.ctex`/`.import` e launcher C de 57 KB | **Not Verified**: desempenho de primeira execução com cache frio, exportação real de PCK criptografado (via sem Python), execução fora do Windows; **Risco residual**: travas de handle impedem editar/apagar/renomear arquivos assinados, mas não criar novos arquivos em pasta gravável pelo usuário (instale produção em diretório não gravável por usuários padrão) |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` ponta a ponta | **Implemented · Tested (dois builds distintos)**: (1) o build anterior `staged-obfuz-il2cpp-v2` passou no smoke test de gameplay real de 3 rodadas `1600x900` (**`148/148` checagens, `20.613` quadros, 18 capturas**); (2) o recibo fixado `unity-build` verificou `exit 0` (`66.7s`), `4/4` classes de negócio renomeadas (`+0,17%` metadata / `+0,21%` DLL) e `23/26` arquivos de runtime idênticos byte a byte a `staged-obfuz-il2cpp-v2` (incluindo `.exe` principal, `GameAssembly.dll` e `global-metadata.dat`), além de `stage`, recusa em 3 casos de adulteração (`audit` / `unity-inspect` / `security-inspect` / `integrity`) e `rollback` | **Not Verified**: smoke test automatizado separado no build fixado `unity-build` permanece `NOT_VERIFIED`; **Limite honesto**: allowlist conservadora usa `applyToNestedTypes="0"` por padrão, mantendo tipos aninhados de closures Lambda C# (`<>c`/`<>c__DisplayClass*`) e seus nomes de método em `global-metadata.dat`; **Not Implemented**: criptografia de metadata, ofuscação de strings/fluxo de controle |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**: regras estáticas e de configuração verificadas (política schema-2 do UE 5.6, preservação de chaves, fail-closed sem motor, rollback, especificações MCP e Skill) | **Not Verified**: empacotamento real no motor UE5, criptografia/assinatura, carregamento de recursos, DLC e patches (aberto para contribuições de verificação real da comunidade UE) |
| Classificação de assets A/B/C | **Implemented · Tested**: classificação e orientação de custos | **Not Implemented**: particionamento automático, criptografia por nível, reescrita de carregador |
| Artefatos de integridade / DRM | **Implemented · Tested**: SHA256, pin externo confiável, build-id, recusa em 3 casos de adulteração e checagens PE | **Not Implemented**: integração automática dentro do jogo; **Not Verified**: Steam Wrapper / branch de teste |
| Auditoria de segurança cliente e higiene de lançamento (Anti-REA P0) | **Implemented · Tested**: triagem de segredos por entropia de Shannon (`H >= 4.0` bits/char, valores ocultados), checagens universais de vazamentos no diretório de release (`.map`, `sourceMappingURL=data:` inline, `.env`, `.pdb`, `.dSYM`, `.git`) e resumo somente leitura `recon_exposure` | Apenas heurísticas e contagens estáticas de exposição; sem nota inventada de 0–100, não prova segurança do servidor nem alcançabilidade |
| Scan nativo somente leitura + Skill Cocos Creator (`3.8.8`) | **Implemented · Tested**: contraste real positivo/negativo no IDE Cocos Creator `3.8.8` (`13` `.map` / `26.10 MiB` (`27,368,268 B`) / `895` arquivos fonte recuperáveis → `0`), scan direto em `<project>/build/<target>`, bloqueio de `script-backup`/SourceMap inline/`settings.json` e MCP `grg_cocos_scan` | **Not Implemented**: adaptador local de criptografia automatizada; **Not Verified**: execução nativa `.jsc` em dispositivos Android/iOS |
| Scan nativo somente leitura + Skill GameMaker (`2024.14.4.222`) | **Implemented · Tested**: scan real de projeto `.yyp` no GameMaker `2024.14.4.222` verificado (JSON tolerante, hooks GML, bloqueio de `datafiles/`), além de testes sintéticos IFF VM/YYC de `data.win` e MCP `grg_gamemaker_scan` | **Not Implemented**: adaptador local de criptografia automatizada; **Not Verified**: compilação ao vivo de `data.win` / YYC no IDE (exige login autenticado no GameMaker IDE) |

Operações avançadas exigem comandos `advanced` explícitos; a adaptação básica da GUI não as executa por padrão. [Fluxo P3](../../workflows/advanced-protection.md) · [Fontes e licenças de terceiros](../../docs/P3-REVIEW.md) · [Limites de metadata](../../docs/P3-METADATA.md)

<a id="boundaries"></a>
## Limites de segurança

**Configuração ≠ artefatos de build ≠ comportamento em execução.** Código de saída 0, extensão de arquivo, Shipping, IL2CPP, compressão ou criptografia de índice não provam proteção contra cracking. `REVIEW` / `NOT_VERIFIED` nunca viram PASS. `RECORDED_PASS` apenas associa uma declaração a arquivos de evidência; não é aprovação independente em execução.

- **Padrão single-player offline vs fronteira multiplayer**: o `grg` tem como padrão **builds single-player 100% offline (sem servidor de jogo necessário)**, focado em higiene local, chaves de assinatura externas, ofuscação/criptografia direcionada e bloqueios de arquivo do SO. Somente com `--profile online` explícito são ativadas as verificações de TLS e fronteira cliente-servidor (transações, recompensas, permissões e liquidações críticas devem ocorrer no servidor confiável). Não é anti-cheat, invólucro universal de criptografia de assets nem garantia antipirataria.
- Operações locais não fazem upload de projetos. Revise separadamente o uso de dados de IAs na nuvem e o comportamento de motores/plugins de terceiros. O Skill não é isolamento offline nem sandbox de permissões.
- **Steam DRM é uma exceção explícita**: `scripts/Invoke-SteamDrm.ps1` envia o EXE para a Valve e exige autorização explícita mais `-AcknowledgeExecutableUpload`. Preserva o EXE original e não envia depot nem publica jogos. Comportamento online/offline e instalação limpa em branch de teste ainda precisam ser testados.
- Mantenha backups, logs, relatórios, mapeamentos, símbolos e Crypto.json privados e fora do depot. Backups não são criptografados em repouso. Relatórios omitem valores de chaves, mas caminhos também podem ser confidenciais.
- Backups completos incluem arquivos ocultos, `.git`, caches e builds dentro do projeto, mas não dependências externas, saves ou motores. Links/junctions são rejeitados; ACLs, fluxos alternativos de dados e outros metadados do sistema de arquivos não são garantidos. A restauração cria apenas um novo diretório.
- Arquivos desconhecidos não são apagados e chaves não são alteradas. Conflitos, corrupção ou estado INCOMPLETE devem interromper a operação; rollback nunca sobrescreve edições posteriores à força. O staging exige suporte a hard links, a limpeza trata apenas cópias com falha verificadas e não há retomada. Travas locais não bloqueiam editores externos nem coordenam unidades de rede ou vários hosts.
- “Um clique” não inclui instalação de motor, prova de compatibilidade, upload para o Steam ou aprovação de lançamento. Saves, reflexão, rede, DLC, patches e desempenho requerem testes em builds reais.

[Política de segurança](../../SECURITY.md) · [Limites operacionais completos, chinês](../../docs/USAGE.zh-CN.md) · [Checklist manual de lançamento](../../docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## Testes e validação

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

A CI cobre **Windows / Linux × Python 3.10 / 3.12**: comportamento, recuperação de backups, transações, comandos documentados e compilação de módulos. O Windows também valida a sintaxe de scripts PowerShell. Linux headless ignora testes de GUI e compartilhamento de arquivos do Windows; a CI Windows os executa. O ambiente local Windows 10 ignora o teste legado de symlink quando faltam permissões.

PR #2 e o PR #1 atualizado passaram em suas matrizes. Veja o selo ao vivo e [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions) para o commit atual. Fixtures sintéticos não são jogos reais; compilação de API não é build de motor nem teste de execução. Nenhuma versão Stable foi publicada.

[Validação Skill de cinco motores](../../docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [Evidências P0](../../docs/P0-ACCEPTANCE-20261125.md) · [Evidências de backup](../../docs/FULL-BACKUP-VALIDATION-20261125.md) · [Evidências P3](../../docs/P3-VALIDATION.md) · [Evidências Skill](../../docs/SKILL-VALIDATION-20261125.md)

## Estrutura do repositório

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

## Licença

[MIT + Commons Clause](../../LICENSE). Livre para usar, copiar e modificar, inclusive no desenvolvimento comercial de jogos e pipelines de lançamento; jogos criados e publicados com esta ferramenta podem ser vendidos livremente. Não é permitido vender o próprio Software, incluindo oferecê-lo como serviço hospedado ou de suporte pago. Versões até v0.8.5 inclusive foram publicadas apenas sob a Licença MIT; a condição Commons Clause aplica-se a partir da próxima versão. Motores, SDKs e protetores de terceiros mantêm seus próprios termos de licença. Este repositório não distribui protetores comerciais nem binários de motores. [Registro de fontes](../../docs/SOURCES.md)

Unity, Unreal e Steam são marcas registradas de seus respectivos proprietários. Este projeto não é afiliado nem endossado por eles.

## Contribuição e feedback

Reproduções sintéticas mínimas, melhorias de documentação e evidências de compatibilidade com versão exata são bem-vindas. Leia [CONTRIBUTING.md](../../CONTRIBUTING.md); preserve testes existentes, backup/rollback e limites de evidência. Para dúvidas, ideias e conversa com a comunidade, acesse [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) ou entre no [BoBopig Dev Lab no Discord](https://discord.gg/u9CmGFhzvc). Remova código-fonte, assets, segredos e dados pessoais antes de [abrir uma Issue](https://github.com/huangzhuzhu75-bit/game-release-guard/issues), e siga [SECURITY.md](../../SECURITY.md) para questões de segurança.

---

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · **Português (BR)** · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)
