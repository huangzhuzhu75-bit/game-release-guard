<div align="center">

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · **हिन्दी**

</div>

![Game Release Guard  -  Protect your game. From day one.](../../docs/assets/hero.svg)

<h1 align="center">Game Release Guard</h1>
<p align="center"><strong>Protect your game. From day one.</strong><br/>पहले दिन से ही अपने गेम को सुरक्षित करें।</p>
<p align="center">Unity, Unreal, Godot, Cocos Creator और GameMaker के लिए त्रि-स्तरीय रिलीज़ सुरक्षा: <strong>लोकल CLI/GUI टूलकिट + पाँच-इंजन AI Skill + ज़ीरो-डिपेंडेंसी लोकल MCP सर्वर</strong>।</p>

[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![Early Development](https://img.shields.io/badge/status-Early%20Development-466985)](#status)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3675a8)](#quick-start)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b)](../../LICENSE)

**v0.8.8 · सभी पाँच इंजनों के लिए ज़ीरो-Python सिंगल बाइनरी (`grg`) + द्विभाषी ऑफ़लाइन लोकल कंसोल + द्विभाषी पाँच-इंजन AI Skill (17 फ़ाइलें) + 14-टूल द्विभाषी लोकल MCP सर्वर (32 KiB कॉन्टेक्स्ट-सुरक्षित पेजिनेशन, Go और Python पूर्ण समानता)।** एक सिंगल नेटिव बाइनरी डाउनलोड करें (Windows / macOS Apple Silicon & Intel / Linux, ~7–8 MB, बिना Python या बाहरी DLL के) ताकि डार्क ऑफ़लाइन Web UI (`127.0.0.1` केवल लूपबैक, CSRF टोकन सुरक्षा, त्वरित ZH/EN स्विच, सभी पाँच इंजनों के लिए 5 वर्कस्पेस) चलाया जा सके, पूर्ण CLI वर्कफ़्लो निष्पादित किए जा सकें (Unity 6, Unreal 5, Godot 4.x `scan/plan/build/verify/launch/pck-inspect`, डिफ़ॉल्ट `<project>/build/<target>` समर्थन के साथ **Cocos Creator 3.x/4.x `cocos scan`**, **GameMaker `gamemaker scan`**, `recon_exposure` सारांश के साथ शैनन-एन्ट्रॉपी सीक्रेट व बिल्ड-हाइजीन ऑडिट, `build-script`, `audit --report-dir`, और लेगेसी schema-2 बैकअप रीस्टोर), या 14-टूल द्विभाषी लोकल MCP सर्वर (`grg mcp [--lang bilingual|zh|en]` और संगत `python -m steam_release_guard mcp`, दोनों 15 टूल व `0.8.8` पर, 32 KiB इनलाइन बजट और `grg_read_chunk` पेजिनेशन सहित) से जुड़ा जा सके; कस्टम Godot AES एक्सपोर्ट-टेम्पलेट सोर्स कंपाइलेशन संगत लेगेसी Python पाइपलाइन के माध्यम से उपलब्ध रहता है। प्रीबिल्ट बाइनरी [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) से और सोर्स कोड [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) / Git से प्राप्त करें।

[Anti-RE आर्किटेक्चर](#anti-re) · [त्वरित शुरुआत](#quick-start) · [Skill इंस्टॉल करें](#ai-skill) · [लोकल MCP सर्वर](#local-mcp) · [क्षमताएँ और स्थिति](#advanced) · [सुरक्षा सीमाएँ](#boundaries) · [सत्यापन साक्ष्य](#validation)

## मुख्य क्षमताएँ (तीन डिलीवरी लाइनें)

| डिलीवरी लाइन / सुविधा | क्या प्रदान करती है |
|---|---|
| **1. इंजन रिलीज़ टूलकिट (ज़ीरो-Python `grg` + लेगेसी Python CLI/GUI)** | Unity 6 और Unreal 5 बैकअप, रीस्टोर, कॉन्फ़िग अनुकूलन, सिंबल स्टेजिंग, ऑडिट और रोलबैक; **Godot 4.6.3 / 4.7.2 नेटिव सुरक्षा** (`grg godot scan/plan/build/verify/launch/pck-inspect`: GDMaim 0.4.0 सिंबल ऑब्फ़स्केशन, PCK v3/v4, बाहरी वर्ज़न-पिन Ed25519 साइनिंग/वेरिफ़िकेशन और हैंडल-लॉक सत्यापन के बाद लॉन्च; लेगेसी Python कस्टम 3D AES-256 टेम्पलेट कंपाइलेशन और 57 KB C लॉन्चर को बनाए रखता है)। |
| **2. द्विभाषी पाँच-इंजन स्टैंडअलोन AI Skill** | सिंगल-फ़ोल्डर [Skill ZIP](../../downloads/game-release-guard-skill.zip) (17 फ़ाइलें, बिना Python, पूर्ण `SKILL.md` / `SKILL.en.md` + सभी 5 इंजनों के द्विभाषी गाइड) जो बहुभाषी सुरक्षित विकास, रीड-ओनली समीक्षा और अधिकृत हार्डनिंग को कवर करता है। |
| **3. ज़ीरो-डिपेंडेंसी द्विभाषी लोकल MCP सर्वर (15 टूल)** | नेटिव `grg mcp [--lang bilingual\|zh\|en]` (ज़ीरो-Python) और संगत `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` दोनों 15 टूल व `0.8.8` पर संरेखित हैं, डिफ़ॉल्ट EN/ZH द्विभाषी विवरण के साथ (32 KiB इनलाइन बजट व `grg_read_chunk` LRU सेशन पेजिनेशन वाले 11 रीड-ओनली टूल + दोहरे गेट `dry_run=false` + `confirm=true` वाले 2 राइट टूल)। |
| **Cocos Creator & GameMaker नेटिव रीड-ओनली ऑडिट + Skill** | नेटिव `grg cocos scan` / `grg gamemaker scan` और MCP `grg_cocos_scan` / `grg_gamemaker_scan` (Creator वर्ज़न, `cc/env`, `script-backup` लीक, Native JSC/Web सीमा, `.yyp`, `Included Files`, और `data.win` IFF VM/YYC जाँच) + AI Skill मार्गदर्शन; कोई लोकल स्वचालित एन्क्रिप्टर शामिल नहीं। |

**किसी भी लाइन को अकेले या एक साथ उपयोग करें।** AI Skill और सिंगल-बाइनरी `grg` (CLI / ऑफ़लाइन Web UI / MCP) के लिए Python की आवश्यकता नहीं है; संगत लेगेसी Python टूलकिट के लिए Python 3.10+ आवश्यक है।

<a id="setup-ai"></a>
## v0.8.8 में नया: वन-क्लिक AI असिस्टेंट सेटअप (`grg setup-ai`) + 9-भाषा ऑटो-ट्रिगर Skill

केवल एक `grg` बाइनरी से **Claude Code, Cursor, OpenAI Codex और Antigravity / OpenClaw (`~/.agents`)** को एक कमांड में जोड़ें (सभी 17 Skill फाइलें सीधे बाइनरी में एम्बेडेड हैं, अतिरिक्त ZIP डाउनलोड की जरूरत नहीं):
- **9 भाषाओं में नेचुरल ऑटो-ट्रिगर (`SKILL.md`)**: Steam या itch लॉन्च से पहले बिल्ड हार्डनिंग, ऑब्फस्केशन या `.pdb`/`.map` हटाने के लिए अंग्रेजी, चीनी, जापानी, कोरियाई, स्पेनिश, फ्रेंच, जर्मन, पुर्तगाली या रूसी में पूछने पर स्वतः सक्रिय होता है।
- **डिफॉल्ट रूप से 100% रीड-ओनली प्रीव्यू (`--apply` स्पष्ट रूप से)**: `grg setup-ai` डिफॉल्ट रूप से 0 फाइलों को बदलता है; `--apply` चलाने पर टाइमस्टैम्प `.bak` बैकअप बनाकर केवल `"game-release-guard"` लोकल ऑफलाइन stdio MCP एंट्री को सुरक्षित रूप से मर्ज करता है (`grg ui` के **AI Setup** टैब में भी उपलब्ध)।

```shell
./grg setup-ai          # 100% रीड-ओनली प्रीव्यू (0 फाइलें बदली गईं)
./grg setup-ai --apply  # एम्बेडेड Skill इंस्टॉल करें और .bak बैकअप के साथ लोकल ऑफलाइन stdio MCP मर्ज करें
```

<a id="deployment-profiles"></a>
## v0.8.8 में नया: अपडेट और पैच डिटेक्शन + वन-क्लिक ऑटो-डिटेक्ट (`--profile auto`, डिफ़ॉल्ट)

`v0.8.8` 100% डिफ़ॉल्ट ऑफ़लाइन और ज़ीरो-टेलीमेट्री सिद्धांत बनाए रखते हुए अपडेट और पैच डिटेक्शन की 3 परतें जोड़ता है:
- **ऑप्ट-इन सेल्फ़-अपडेट जाँच (`grg update-check` + Web UI "Check Updates" बटन)**: स्टार्टअप पर कभी नेटवर्क कॉल नहीं करता। केवल स्पष्ट अनुरोध पर GitHub Releases API (5 सेकंड टाइमआउट, `HTTP_PROXY`/`HTTPS_PROXY` समर्थन) जांचकर `UP_TO_DATE`, `UPDATE_AVAILABLE` या `OFFLINE` लौटाता है।
- **100% ऑफ़लाइन बिल्ड पैच डिफ़ (`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + Web UI और लोकल ऑफ़लाइन stdio MCP `grg_patch_check`)**: SHA-256 से नए पैच बिल्ड की तुलना पिछले डायरेक्टरी या मैनिफ़ेस्ट JSON से करता है, जोड़ी/बदली/हटाई गई फ़ाइलें, बाइट अंतर और `re_seal_required` बताता है तथा पैच में आए नए `.pdb`/`.map`/`.env`/प्राइवेट कुंजी/हाई-एंट्रॉपी लीक रोकता है।
- **गेम पैच / हॉट-अपडेट चैनल पहचान (`--profile auto` के अंदर)**: `project.manifest`, `version.manifest`, `hot-update`, `Addressables` रिमोट कैटलॉग, `AssetBundle` रिमोट URL, `PatchDownloader` और `SteamAutoUpdate` को पहचानकर `update_channel_detected: true` तथा HTTPS + Ed25519 सत्यापन सलाह देता है।
- **v0.8.8 रीड-इंटेग्रिटी और मैनिफ़ेस्ट सुरक्षा**: कोई भी चयनित फ़ाइल लॉक या अपठनीय होने पर स्पष्ट Inspection incomplete त्रुटि देता है, patch-check में डुप्लिकेट बेसलाइन मैनिफ़ेस्ट पथ अस्वीकार करता है, Windows पाथ प्रोब कम करता है और CI macOS रनर को macos-14 पर अपडेट करता है।
- **v0.8.8 डेमो-स्कोप और अप्रकाशित सामग्री सुरक्षा (`grg demo-check` + Web UI + 15वां ऑफ़लाइन MCP टूल `grg_demo_check`)**: `--init-allowlist` से निर्धारक allowlist बनाता है, डेमो बिल्ड में अनपेक्षित फुल-गेम सीन/स्क्रिप्ट/एसेट लीक को रोकता है (`DEMO_SCOPE_UNEXPECTED_FILE`, exit `2`), डुप्लिकेट पथ अस्वीकार करता है, `--strict-hash` के साथ `unchecked_mutable_paths` स्पष्ट दिखाता है, लॉक फाइलों पर `Inspection incomplete` देता है और CI `macos-latest` तथा Windows एक्सक्लूसिव लॉक टेस्ट को ठीक करता है।

Game Release Guard अब Go CLI, Python CLI, ऑफ़लाइन Web UI (`grg ui`) और 14-टूल लोकल ऑफ़लाइन stdio MCP में डिफ़ॉल्ट रूप से **`--profile auto`** का उपयोग करता है, और किसी भी समय मैनुअल ओवरराइड की सुविधा देता है:

| डिप्लॉयमेंट प्रोफ़ाइल | फ़्लैग (उपनाम `--mode`) | पहचान और लक्ष्य आर्किटेक्चर | जाँच और मार्गदर्शन फ़ोकस |
|---|---|---|---|
| **ऑटो डिटेक्ट** *(डिफ़ॉल्ट)* | `--profile auto` | नेटवर्किंग SDK, नॉन-localhost एंडपॉइंट और पैच/हॉट-अपडेट चैनल का तेज़ रीड-ओनली स्कैन (डॉक URL को छोड़कर)। | **0 सिग्नल -> `offline`** (ज़ीरो सर्वर सिंगल-प्लेयर); **>= 1 सिग्नल -> `online`** (मल्टीप्लेयर + सर्वर) और `profile_detected_signals` व `update_channel_detected` दिखाता है। |
| **सिंगल-प्लेयर / ऑफ़लाइन** *(मैनुअल)* | `--profile offline` | 100% लोकल सिंगल-प्लेयर गेम (कोई सर्वर आवश्यक नहीं) | पूर्ण लोकल बिल्ड सुरक्षा: `.pdb`/`.map`/इनलाइन सोर्स मैप हटाना, पैकेज के बाहर साइनिंग कुंजी रखना, ड्राइवर-रहित OS फ़ाइल लॉक, और बचे हुए `localhost`/staging URL की जाँच (`OFFLINE_LEFTOVER_DEV_ENDPOINT`)। सिंगल-प्लेयर डेवलपर्स से सर्वर बनाने को कभी नहीं कहता। |
| **मल्टीप्लेयर / सर्वर सहित** *(मैनुअल)* | `--profile online` | ऑनलाइन, को-ऑप या बैकएंड से जुड़ा गेम | सभी लोकल जाँचों के साथ नॉन-localhost `http://`/`ws://` एंडपॉइंट (`ONLINE_CLEARTEXT_ENDPOINT`) और TLS बायपास (`ONLINE_INSECURE_TLS`) को ब्लॉक करता है, क्लाइंट में एडमिन कुंजी/`.env` (`ONLINE_CLIENT_AUTHORITY_RISK`) पकड़ता है और **क्लाइंट बनाम सर्वर सीमा चेकलिस्ट** देता है। |

```shell
# 100% ऑफ़लाइन पैच डिफ़ और ऑप्ट-इन अपडेट जाँच:
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg update-check

# वन-क्लिक ऑटो-डिटेक्ट (--profile auto) और मैनुअल ओवरराइड:
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
```

<a id="anti-re"></a>
## हम रिवर्स इंजीनियरिंग (RE) से कैसे बचाव करते हैं

सबसे आम चार रिवर्स-इंजीनियरिंग और लीक वेक्टर से शुरू करते हुए, Game Release Guard पाँच गेम इंजनों में लोकल और ऑफ़लाइन **चार स्तरीय डिफ़ेंस-इन-डेप्थ परतें** लागू करता है ताकि डीकंपाइलेशन, एक्सट्रैक्शन, सिंबल/की लीक और छेड़छाड़ की लागत बढ़ाई जा सके  -  और साथ ही सुरक्षा सीमाएँ पूरी तरह पारदर्शी रहें:

![Game Release Guard  -  Anti-Reverse-Engineering Defense Overview](../../docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>5-इंजन सुरक्षा और ईमानदार सीमाओं का विस्तृत माइंडमैप (स्पष्ट वेक्टर SVG, बंद करने के लिए क्लिक करें)</strong></summary>

![Game Release Guard Anti-Reverse-Engineering Defense Map](../../docs/assets/anti-re-mindmap-en.svg)

</details>

<a id="quick-start"></a>
## 30-सेकंड में त्वरित शुरुआत

**सिर्फ़ AI मार्गदर्शन चाहिए? [पूरा Skill ZIP](../../downloads/game-release-guard-skill.zip) डाउनलोड करें और नीचे दिया गया [सार्वभौमिक प्रॉम्प्ट](#use-with-ai) अपने असिस्टेंट को दें। Python की ज़रूरत नहीं।**

**बिना Python के किसी भी मशीन पर लोकल चलाना चाहते हैं (एकल 7–8 MB बाइनरी)?** अपने OS के लिए [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) से नेटिव बाइनरी डाउनलोड करें (`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`):

```shell
# लोकल Web UI खोलने के लिए Windows पर grg-windows-amd64.exe पर डबल-क्लिक करें, या टर्मिनल से चलाएँ:
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard Local Offline Console (English Live Screenshot)](../../docs/assets/webui-console-en.png)

यदि आप लेगेसी Python टूलकिट उपयोग करना चाहते हैं, तो पहले से इंस्टॉल **Python 3.10+** आवश्यक है (Tk GUI के लिए `tkinter`); केवल स्टैंडर्ड लाइब्रेरी, कोई `pip install` नहीं। एडेप्टर Windows / Steam को लक्षित करते हैं; क्रॉस-प्लेटफ़ॉर्म Go बाइनरी और CI बिना गेम इंजन इंस्टॉल किए टूलकिट लॉजिक को सत्यापित करते हैं।

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

पूर्व नाम Steam Release Guard था। संगतता बनाए रखने के लिए Python पैकेज और CLI नाम `steam_release_guard` ही रहते हैं, तथा मौजूदा Unity मेनू और प्राइवेट बैकअप फ़ोल्डर नाम भी सुरक्षित रखे गए हैं।

Windows पर GUI के लिए `Launch.cmd` पर डबल-क्लिक करें। यदि Python न मिले, तो मौजूदा इंटरप्रेटर पथ को `.local/python-path.txt` में लिखें या प्रोसेस वेरिएबल `SRG_PYTHON` सेट करें। नीचे के उदाहरण पथ को अपनी **टेस्ट कॉपी** से बदलें और पहले प्रीव्यू देखें:

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

असली प्रोजेक्ट के लिए: पहले इंजन और सिंक टूल बंद करें → पूरा बैकअप बनाएँ → उसे सत्यापित करें → नए फ़ोल्डर में रीस्टोर करें → उसी कॉपी पर काम करें। फ़ाइलें बदलने वाले हर `apply` के लिए प्रोजेक्ट के बाहर एक नया सत्यापित बैकअप अनिवार्य है; विफलता पर ऑपरेशन रुक जाता है। प्रीव्यू की समीक्षा करें और लिखने की स्पष्ट अनुमति दें; `--yes` अकेले स्वचालित अनुमति नहीं है। [बैकअप वर्कफ़्लो](../../workflows/backup.md) · [विस्तृत उपयोग, चीनी](../../docs/USAGE.zh-CN.md)

<details>
<summary>बैकअप, जाँच और रिकवरी कमांड</summary>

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

`BACKUP_ID` को बैकअप द्वारा लौटाए गए वास्तविक फ़ोल्डर नाम से बदलें। रीस्टोर लक्ष्य पहले से मौजूद नहीं होना चाहिए। `stage` की तीनों डायरेक्टरी आपस में ओवरलैप नहीं होनी चाहिए; रिलीज़ व प्राइवेट सिंबल लक्ष्य नए या खाली होने चाहिए। `audit` **`--json` के साथ भी HTML/JSON रिपोर्ट लिखता है**; डिफ़ॉल्ट रीड-ओनली AI समीक्षा को इसे स्वतः नहीं चलाना चाहिए। बिल्ड स्क्रिप्ट केवल जनरेट होती है, निष्पादित नहीं होती। मौजूदा CLI, GUI, रिपोर्ट और रोलबैक प्रवेश बिंदु उपलब्ध रहते हैं।

[Unity](../../workflows/unity-release.md) · [Unreal](../../workflows/unreal-release.md) · [पैकेज जाँच](../../workflows/security-audit.md) · [रोलबैक और क्लीनअप](../../workflows/rollback.md)  -  विस्तृत वर्कफ़्लो वर्तमान में चीनी भाषा में हैं।
</details>

<a id="ai-skill"></a>
## AI Skill: अपने पसंदीदा असिस्टेंट के साथ उपयोग करें

**एक Skill। एक प्रॉम्प्ट।** नीचे का प्रत्येक AI बटन समान सार्वभौमिक निर्देशों पर ले जाता है। Markdown पढ़ने वाले अन्य असिस्टेंट के साथ भी यही तरीका अपनाएँ।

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
### इसे अपने AI को कॉपी करके दें

```text
Read README.md and skills/game-release-guard/SKILL.en.md (or skills/game-release-guard/SKILL.md) at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

**या सीधे डाउनलोड करें:** [स्टैंडअलोन Skill ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.en.md](../../skills/game-release-guard/SKILL.en.md) · [SKILL.md](../../skills/game-release-guard/SKILL.md) · [LICENSE](../../skills/game-release-guard/LICENSE)

इस ZIP में द्विभाषी कोर Skill (`SKILL.md` / `SKILL.en.md`), सभी पाँच इंजनों के द्विभाषी गाइड, MIT + Commons Clause लाइसेंस और द्विभाषी इंस्टॉलेशन/उदाहरण दस्तावेज़ शामिल हैं: कुल 17 फ़ाइलें, बिना Python के। पूरा फ़ोल्डर एक साथ रखें। AI प्रोजेक्ट की पहचान कर केवल उसके इंजन का गाइड पढ़ता है। इंटरनेट न होने पर लोकल फ़ोल्डर उपयोग करें और हिन्दी में उत्तर देने का अनुरोध करें।

[中文使用说明](../../skills/game-release-guard/INSTALL.md) · [English guide](../../skills/game-release-guard/INSTALL.en.md) · [Example prompts](../../skills/game-release-guard/EXAMPLES.en.md)

<a id="local-mcp"></a>
## लोकल ऑफ़लाइन stdio MCP (ज़ीरो-डिपेंडेंसी स्टैंडर्ड लाइब्रेरी, कभी रिमोट सर्वर नहीं)

यदि आप चाहते हैं कि Claude Desktop, Cursor, Antigravity या Codex जैसे MCP क्लाइंट बिना किसी थर्ड-पार्टी पैकेज के **लोकल जाँच और बैकअप टूल सीधे कॉल करें**, तो चलाएँ:

```shell
python -m steam_release_guard mcp
```

- **प्रोटोकॉल**: stdio पर मानक JSON-RPC 2.0 (न्यूलाइन-सीमांकित `jsonl` और `Content-Length` फ़्रेमिंग, MCP `2024-11-05` व `2025-03-26`, `2025-03-26` JSON-RPC बैचिंग और अज्ञात टूल के लिए शीर्ष-स्तरीय JSON-RPC प्रोटोकॉल त्रुटि `-32602` समर्थित)।
- **13 लोकल टूल**: 11 रीड-ओनली टूल (`grg_plan`, `grg_audit`, `grg_security_inspect`, `grg_unity_inspect`, `grg_integrity_verify`, `grg_unreal_plan`, `grg_godot_scan`, `grg_cocos_scan`, `grg_gamemaker_scan`, `grg_backup_verify`, `grg_read_chunk`) + 2 सहमति-नियंत्रित राइट टूल (`grg_backup`, `grg_stage`, डिफ़ॉल्ट `dry_run=true` और लिखने से पहले `dry_run=false` तथा `confirm=true` दोनों आवश्यक)।
- **32 KiB इनलाइन बजट और रीड-ओनली होस्ट लॉक सीमा**: 11 रीड-ओनली टूल में से कोई भी जाँचे गए प्रोजेक्ट/बिल्ड फ़ाइलों को नहीं बदलता और न ही HTML/JSON रिपोर्ट बनाता है। 32 KiB (32,768 UTF-8 बाइट) से बड़ी रीड-ओनली प्रतिक्रियाएँ इन-मेमोरी सेशन LRU कैश (अधिकतम 16 प्रविष्टियाँ) में रखी जाती हैं और `chunk_id` के साथ एक कॉम्पैक्ट रैपर लौटाती हैं ताकि कॉलर `grg_read_chunk` से कॉन्टेक्स्ट विंडो भरे बिना पूरा साक्ष्य पेजिनेशन में पढ़ सकें (≤ 32 KiB प्रतिक्रियाएँ यथावत रहती हैं)। समवर्ती लेखन के दौरान डर्टी रीड रोकने हेतु `grg_audit` पहले उपयोग पर `SRG_LOCK_DIRECTORY` (डिफ़ॉल्ट `<temp>/steam-release-guard-locks`) में 0-बाइट कोऑपरेटिव लॉक फ़ाइल `writer.lock` प्राप्त करता है।
- **सुरक्षा सीमा**: केवल ऑफ़लाइन, कभी इंजन बिल्ड ट्रिगर नहीं करता, कभी की प्रिंट नहीं करता और कभी ग्लोबल क्लाइंट कॉन्फ़िग स्वतः नहीं बदलता।

MCP क्लाइंट कॉन्फ़िग उदाहरण (अनुशंसित: सीधे **ज़ीरो-Python सिंगल बाइनरी `grg`** को इंगित करें; `python -B -m steam_release_guard mcp` भी समर्थित है):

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

## Unity क्षमताएँ

- Unity 6 का Editor-only एंट्री पॉइंट `Assets/SteamReleaseGuard/Editor/` में इंस्टॉल होता है। इंस्टॉलेशन `PlayerSettings` को नहीं बदलता। इसका मेनू बिना डेवलपमेंट, स्क्रिप्ट डीबगिंग या Profiler के Windows x64 IL2CPP बिल्ड तैयार करता है।
- केवल इस टूलकिट का अपना बिल्ड पथ जाँचा जाता है। सामान्य Build, कस्टम पाइपलाइन, Addressables और AssetBundles के लिए अलग एकीकरण चाहिए। सीन या सेटिंग ओवरराइड को चुपचाप अनदेखा होने से बचाने के लिए कस्टम Build Profile वर्तमान में अस्वीकार किए जाते हैं।
- सामान्य निकास पर सेटिंग्स बहाल हो जाती हैं; क्रैश या ज़बरदस्ती बंद होने के बाद मैन्युअल जाँच करें। Obfuz बिल्ड केवल सत्यापित पूर्ण बैकअप से रीस्टोर की गई कॉपी पर चलाए जाते हैं।
- Obfuz 4.0.0 स्पष्ट टाइप और बहिष्करण सूचियाँ उपयोग करता है, डिफ़ॉल्ट रूप से फ़ील्ड सुरक्षित रखता है और प्राइवेट मैपिंग व असेंबली साक्ष्य सहेजता है। स्ट्रिंग/कंट्रोल-फ़्लो सुरक्षा वर्तमान में अस्वीकृत है; metadata एन्क्रिप्शन लागू नहीं है।
- IL2CPP में भी विश्लेषणीय नेटिव कोड, स्ट्रिंग और metadata मौजूद रहते हैं। `global-metadata.dat` या आवश्यक रनटाइम प्लगइन न हटाएँ।

## Unreal क्षमताएँ

- बेसिक एडेप्टेशन Shipping कॉन्फ़िगरेशन, वितरित डीबग फ़ाइलों का बहिष्करण और सेटिंग जाँच प्रदान करता है। GUID/सोर्स-इंजन एसोसिएशन को सत्यापित वर्ज़न नहीं माना जाता। प्लेटफ़ॉर्म ओवरराइड, Target नियम और UAT लॉग की अलग से समीक्षा आवश्यक है।
- एडवांस्ड schema 2 स्पष्ट रूप से `pak-only` या `pak+iostore` चुनता है, स्वतंत्र CryptoKeys स्विच, की संरक्षण और रोलबैक के साथ। वर्तमान Windows/UAT प्रोफ़ाइल में `iostore-only` असत्यापित है और लिखने से पहले रुक जाता है। schema 1 स्वतः माइग्रेट नहीं होता।
- Pak और IoStore के लिए स्वतंत्र वर्ज़न, हेल्प-आर्ग्युमेंट और साक्ष्य जाँच हैं। UE 5.6 IoStoreUtilities आधिकारिक `UnrealPak.exe IoStore` मॉड्यूल एंट्री उपयोग करता है। टूल अनुपस्थित होने, असंगत वर्ज़न या असमर्थित विकल्प पर NOT_VERIFIED मिलता है।
- लेगेसी बेसिक विकल्प `--encrypt-pak-index`, `bUseIoStore` को बनाए रखते हुए `UsePakFile=True` सेट करता है; उपयोग से पहले इस कंटेनर परिवर्तन की समीक्षा करें। इंडेक्स एन्क्रिप्शन एसेट सामग्री या IoStore एन्क्रिप्शन का प्रमाण नहीं है।
- AES सत्यापन केवल मौजूदा नॉन-ज़ीरो 32-बाइट की सामग्री जाँचता है। साइनिंग-फ़ील्ड एन्कोडिंग जाँच वैध RSA की-पेयर या हस्ताक्षर सिद्ध नहीं करती। प्रोडक्शन की न तो जनरेट/रोटेट की जाती हैं और न ही सभी एसेट का स्वचालित एन्क्रिप्शन चालू किया जाता है।

## Godot, Cocos Creator और GameMaker

- [Godot 4.x](../../skills/game-release-guard/engines/godot.en.md): ज़ीरो-Python सिंगल बाइनरी `grg` मूल रूप से `godot scan`, `godot plan`, `godot build` (बाहरी वर्ज़न-पिन Ed25519 साइनिंग की अनिवार्य, PCK v3/v4 एक्सपोर्ट, प्रोब और `--gdmaim-archive` GDMaim 0.4.0 सिंबल ऑब्फ़स्केशन समर्थित), `godot pck-inspect`, `godot verify` (केवल बाहरी विश्वसनीय पब्लिक की के विरुद्ध केस-सेंसिटिव फ़ाइल व सबडायरेक्टरी सूची जाँच), और ज़ीरो-DLL `godot launch` (लॉन्च से ठीक पहले और बंद होने के बाद फ़ाइलों व सबडायरेक्टरी की पुनर्जाँच) के साथ रीड-ओनली MCP `grg_godot_scan` प्रदान करता है। **अवशिष्ट जोखिम**: OS हैंडल लॉक (Windows पर `FILE_SHARE_READ` / Unix पर `O_NOFOLLOW`) रनटाइम के दौरान हस्ताक्षरित मैनिफ़ेस्ट फ़ाइलों में बदलाव, विलोपन या नाम परिवर्तन को रोकते हैं, लेकिन किसी अन्य प्रोसेस को उपयोगकर्ता-लेखनीय फ़ोल्डर में नई फ़ाइलें या सबडायरेक्टरी बनाने से नहीं रोक सकते; प्रोडक्शन रिलीज़ को ऐसे फ़ोल्डर में इंस्टॉल करें जहाँ सामान्य उपयोगकर्ता लिख न सकें (जैसे मानक OS अनुमतियों वाले `Program Files` / SteamApps)। कस्टम 3D AES-256 एक्सपोर्ट-टेम्पलेट कंपाइलेशन और 57 KB C Win64 लॉन्चर संगत Python मॉड्यूल `python -m steam_release_guard.protection.godot` में बने रहते हैं। GDScript टोकन/कम्प्रेशन एन्क्रिप्शन नहीं है; कोल्ड-कैश फ़र्स्ट लॉन्च अभी भी `NOT_VERIFIED` है।
- [Cocos Creator 3.x / 4.x](../../skills/game-release-guard/engines/cocos-creator.en.md): ज़ीरो-Python `grg cocos scan <project> [--build <dir>]` (डिफ़ॉल्ट `<project>/build/<target>` और अलग डायरेक्टरी दोनों समर्थित) + MCP `grg_cocos_scan` + AI Skill मार्गदर्शन; `package.json#creator.version` (ऐप `version` नहीं) पढ़ता है, `cc/env` गार्ड, उच्च-एन्ट्रॉपी लिटरल, प्लेनटेक्स्ट `http://` हॉट-अपडेट URL, `script-backup`/`.map`/इनलाइन `sourceMappingURL=data:`/`settings.json` `debug=true`/`.env`/`.pdb`/`.git` लीक जाँचता है, और Native `.jsc` व Web बिल्ड की सीमा अलग करता है। वास्तविक Cocos Creator `3.8.8` IDE के सकारात्मक/नकारात्मक बिल्ड पर लाइव सत्यापित।
- [GameMaker](../../skills/game-release-guard/engines/gamemaker.en.md): ज़ीरो-Python `grg gamemaker scan <project-or-yyp> [--build <dir>]` + MCP `grg_gamemaker_scan` + AI Skill मार्गदर्शन; ट्रेलिंग-कॉमा `.yyp` को सहिष्णुता से पार्स करता है, `IDEVersion` और Runtime में अंतर करता है, `debug_mode`/`code_is_compiled()`/उच्च-एन्ट्रॉपी/सीक्रेट और जोखिम भरी `datafiles/` (`Included Files`) को चिह्नित करता है, तथा पैकेज किए गए `data.win`/`game.unx` के IFF `FORM` चंक्स से VM बनाम YYC संकेतक जाँचता है (नेटिव कंपाइलेशन एन्क्रिप्शन नहीं है)। वास्तविक GameMaker `2024.14.4.222` `.yyp` प्रोजेक्ट पर लाइव सत्यापित (`data.win` कंपाइल करने हेतु IDE अकाउंट लॉगिन आवश्यक)।

वास्तविक Cocos Creator `3.8.8` IDE के सकारात्मक/नकारात्मक बिल्ड और वास्तविक GameMaker `2024.14.4.222` `.yyp` स्कैन सत्यापित हैं; दोनों में से कोई भी लोकल स्वचालित एन्क्रिप्टर प्रदान नहीं करता, और GameMaker IDE में `data.win` कंपाइल करना प्रमाणित IDE लॉगिन पर निर्भर है।

<a id="advanced"></a>
## एडवांस्ड सुरक्षा: क्षमताएँ और स्थिति

<a id="status"></a>
**Implemented** = कोड मौजूद है; **Tested** = निर्दिष्ट दायरे का परीक्षण हुआ; **Not Verified** = वास्तविक साक्ष्य अनुपलब्ध; **Not Implemented** = सुविधा उपलब्ध नहीं। कार्यान्वयन, परीक्षण और सुरक्षा प्रभावशीलता अलग-अलग दावे हैं।

| क्षमता | कार्यान्वित / परीक्षित | असत्यापित / अनुपलब्ध |
|---|---|---|
| बैकअप, ट्रांज़ैक्शन, रोलबैक, CLI / GUI | **Implemented · Tested**: सिंथेटिक प्रोजेक्ट, विफलता रिकवरी, वास्तविक Tk कॉलबैक; वास्तविक Unity 6 बैकअप/रीस्टोर/रोलबैक सत्यापित | पावर लॉस, बाहरी डिपेंडेंसी या क्रॉस-होस्ट रिकवरी की गारंटी नहीं |
| लोकल द्विभाषी MCP सर्वर (Go & Python, 15 टूल) | **Implemented · Tested**: JSON-RPC 2.0 `jsonl` और `Content-Length`, सभी 15 टूल (`grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk` सहित), 32 KiB इनलाइन बजट + 16-एंट्री LRU सेशन पेजिनेशन, `--lang bilingual/zh/en` विवरण, सहमति-गेट अस्वीकृति व छेड़छाड़ पहचान | कभी ग्लोबल क्लाइंट कॉन्फ़िग नहीं बदलता; कोई स्वचालित इंजन बिल्ड या नेटवर्क अपलोड नहीं |
| Godot 4.6.3 / 4.7.2 प्रोग्राम-ओनली सुरक्षा (नेटिव `grg` + लेगेसी M1–M3) | **Implemented · Tested**: वास्तविक 3D Godot 4.7.2 गेम पर ज़ीरो-Python `grg` सत्यापित  -  GDMaim 0.4.0 ऑब्फ़स्केशन (177 सिंबल रीनेम), बाहरी वर्ज़न-पिन Ed25519 साइनिंग/वेरिफ़िकेशन, और छेड़छाड़ अस्वीकृति के साथ ज़ीरो-DLL हैंडल-लॉक `grg godot launch`; लेगेसी Python M1–M3 5398/5398 नियम, AES-256 3D टेम्पलेट कंपाइलेशन, रॉ आर्ट/`.ctex`/`.import` बहिष्करण और 57 KB C लॉन्चर बनाए रखता है | **Not Verified**: कोल्ड-कैश फ़र्स्ट लॉन्च प्रदर्शन, वास्तविक एन्क्रिप्टेड PCK एक्सपोर्ट (ज़ीरो-Python पथ), गैर-Windows गेम रनटाइम; **अवशिष्ट जोखिम**: हैंडल लॉक हस्ताक्षरित फ़ाइलों को बदलने/हटाने/नाम बदलने से रोकते हैं, पर उपयोगकर्ता-लेखनीय फ़ोल्डर में नई फ़ाइलें बनने से नहीं (प्रोडक्शन को गैर-लेखनीय डायरेक्टरी में इंस्टॉल करें) |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` एंड-टू-एंड | **Implemented · Tested (दो अलग बिल्ड स्पष्ट)**: (1) पहले वाले `staged-obfuz-il2cpp-v2` बिल्ड ने 3-राउंड `1600x900` लाइव गेमप्ले स्मोक टेस्ट पास किया (**`148/148` जाँच, `20,613` फ़्रेम, 18 स्क्रीनशॉट**); (2) स्थिर `unity-build` रसीद ने `exit 0` (`66.7s`), `4/4` चयनित बिज़नेस क्लास का नाम परिवर्तन (`+0.17%` metadata / `+0.21%` DLL), और मुख्य `.exe`, `GameAssembly.dll` व `global-metadata.dat` सहित `23/26` रनटाइम फ़ाइलों की बाइट-समानता सत्यापित की, साथ ही `stage`, `audit` / `unity-inspect` / `security-inspect` / `integrity` छेड़छाड़ अस्वीकृति व `rollback` | **Not Verified**: स्थिर `unity-build` का अलग स्वचालित रनटाइम स्मोक `NOT_VERIFIED` है; **ईमानदार सीमा**: डिफ़ॉल्ट `applyToNestedTypes="0"` के कारण C# Lambda क्लोज़र नेस्टेड टाइप (`<>c`/`<>c__DisplayClass*`) व उनके मेथड नाम `global-metadata.dat` में रहते हैं; **Not Implemented**: metadata एन्क्रिप्शन, स्ट्रिंग/कंट्रोल-फ़्लो ऑब्फ़स्केशन |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**: स्टैटिक व कॉन्फ़िग नियम सत्यापित (UE 5.6 schema-2 नीति, की संरक्षण, इंजन के बिना fail-closed, रोलबैक, MCP व Skill स्पेसिफ़िकेशन) | **Not Verified**: वास्तविक UE5 इंजन पैकेजिंग, एन्क्रिप्शन/साइनिंग, रिसोर्स लोड, DLC व पैच (समुदाय के UE डेवलपर्स से वास्तविक-इंजन सत्यापन योगदान का स्वागत है) |
| A/B/C एसेट वर्गीकरण | **Implemented · Tested**: वर्गीकरण और लागत सुझाव | **Not Implemented**: स्वचालित चंकिंग, ग्रेड-वार एन्क्रिप्शन, लोडर रीराइट |
| इंटेग्रिटी / DRM आर्टिफ़ैक्ट्स | **Implemented · Tested**: SHA256, बाहरी विश्वसनीय पिन, build-id, 3-केस छेड़छाड़ अस्वीकृति व PE जाँच | **Not Implemented**: स्वचालित इन-गेम एकीकरण; **Not Verified**: Steam Wrapper / टेस्ट ब्रांच |
| क्लाइंट सुरक्षा व रिलीज़ हाइजीन ऑडिट (Anti-REA P0) | **Implemented · Tested**: शैनन-एन्ट्रॉपी सीक्रेट स्क्रीनिंग (`H >= 4.0` बिट/वर्ण, मान छुपाए गए), सार्वभौमिक रिलीज़-फ़ोल्डर लीक जाँच (`.map`, इनलाइन `sourceMappingURL=data:`, `.env`, `.pdb`, `.dSYM`, `.git`), और रीड-ओनली `recon_exposure` सारांश | केवल ह्यूरिस्टिक और स्टैटिक एक्सपोज़र गणना; कोई मनगढ़ंत 0–100 स्कोर नहीं, सर्वर सुरक्षा या रीचेबिलिटी सिद्ध नहीं करता |
| Cocos Creator (`3.8.8`) नेटिव रीड-ओनली स्कैन + Skill | **Implemented · Tested**: वास्तविक Cocos Creator `3.8.8` IDE सकारात्मक व नकारात्मक बिल्ड तुलना (`13` `.map` / `26.10 MiB` (`27,368,268 B`) / `895` पुनर्प्राप्ति योग्य सोर्स फ़ाइलें → `0`), सीधा `<project>/build/<target>` स्कैन, `script-backup`/इनलाइन SourceMap/`settings.json` अवरोधन और MCP `grg_cocos_scan` | **Not Implemented**: लोकल स्वचालित एन्क्रिप्शन एडेप्टर; **Not Verified**: Android/iOS डिवाइस पर नेटिव `.jsc` रनटाइम |
| GameMaker (`2024.14.4.222`) नेटिव रीड-ओनली स्कैन + Skill | **Implemented · Tested**: वास्तविक GameMaker `2024.14.4.222` `.yyp` प्रोजेक्ट स्कैन सत्यापित (सहिष्णु JSON, GML हुक्स, `datafiles/` अवरोधन), साथ ही सिंथेटिक `data.win` IFF VM/YYC टेस्ट और MCP `grg_gamemaker_scan` | **Not Implemented**: लोकल स्वचालित एन्क्रिप्शन एडेप्टर; **Not Verified**: लाइव IDE `data.win` / YYC कंपाइलेशन (प्रमाणित GameMaker IDE लॉगिन आवश्यक) |

एडवांस्ड ऑपरेशंस के लिए स्पष्ट `advanced` कमांड आवश्यक हैं; GUI का बेसिक एडेप्टेशन उन्हें डिफ़ॉल्ट रूप से नहीं चलाता। [P3 वर्कफ़्लो](../../workflows/advanced-protection.md) · [थर्ड-पार्टी स्रोत और लाइसेंस](../../docs/P3-REVIEW.md) · [Metadata सीमाएँ](../../docs/P3-METADATA.md)

<a id="boundaries"></a>
## सुरक्षा सीमाएँ

**कॉन्फ़िगरेशन ≠ बिल्ड आर्टिफ़ैक्ट्स ≠ रनटाइम व्यवहार।** एग्ज़िट कोड 0, फ़ाइल एक्सटेंशन, Shipping, IL2CPP, कम्प्रेशन या इंडेक्स एन्क्रिप्शन क्रैकिंग के विरुद्ध प्रमाण नहीं हैं। `REVIEW` / `NOT_VERIFIED` कभी PASS नहीं बनते। `RECORDED_PASS` केवल घोषणा को साक्ष्य फ़ाइलों से जोड़ता है; यह स्वतंत्र रनटाइम स्वीकृति नहीं है।

- **सिंगल-प्लेयर ऑफ़लाइन डिफ़ॉल्ट बनाम मल्टीप्लेयर बाउंड्री**: `grg` डिफ़ॉल्ट रूप से **100% ऑफ़लाइन सिंगल-प्लेयर बिल्ड्स (कोई गेम सर्वर आवश्यक नहीं)** के लिए काम करता है और लोकल बिल्ड हाइजीन, बाहरी साइनिंग कुंजियों, लक्षित ऑब्फ़स्केशन/एन्क्रिप्शन तथा ड्राइवर-रहित OS फ़ाइल लॉक पर केंद्रित रहता है। केवल `--profile online` स्पष्ट रूप से चुनने पर ही क्लाइंट-सर्वर बाउंड्री और TLS जाँच सक्रिय होती हैं (महत्वपूर्ण लेन-देन, पुरस्कार और अनुमतियाँ विश्वसनीय सर्वर पर सत्यापित होनी चाहिए)। यह एंटी-चीट, एसेट एन्क्रिप्शन शेल या पाइरेसी गारंटी नहीं है।
- लोकल ऑपरेशन प्रोजेक्ट अपलोड नहीं करते। क्लाउड AI के डेटा प्रबंधन और थर्ड-पार्टी इंजन/प्लगइन व्यवहार की अलग से समीक्षा करें। Skill ऑफ़लाइन आइसोलेशन या अनुमति सैंडबॉक्स नहीं है।
- **Steam DRM एक स्पष्ट अपवाद है**: `scripts/Invoke-SteamDrm.ps1` EXE को Valve को अपलोड करता है और स्पष्ट अनुमति तथा `-AcknowledgeExecutableUpload` माँगता है। यह मूल EXE को सुरक्षित रखता है और न तो depot अपलोड करता है न ही गेम प्रकाशित करता है। ऑनलाइन/ऑफ़लाइन व्यवहार और नई टेस्ट-ब्रांच इंस्टॉलेशन का परीक्षण आवश्यक है।
- बैकअप, लॉग, रिपोर्ट, मैपिंग, सिंबल और Crypto.json को निजी और depot से बाहर रखें। बैकअप स्टोरेज पर एन्क्रिप्टेड नहीं होते। रिपोर्ट की-वैल्यू नहीं दिखातीं, लेकिन पथ भी गोपनीय हो सकते हैं।
- पूर्ण बैकअप में प्रोजेक्ट के भीतर छिपी फ़ाइलें, `.git`, कैश और बिल्ड शामिल हैं, न कि बाहरी डिपेंडेंसी/सेव/इंजन। लिंक/जंक्शन अस्वीकार किए जाते हैं; ACL, वैकल्पिक डेटा स्ट्रीम और अन्य फ़ाइलसिस्टम मेटाडेटा की गारंटी नहीं है। रीस्टोर केवल नया फ़ोल्डर बनाता है।
- अज्ञात फ़ाइलें हटाई नहीं जातीं और की बदली नहीं जातीं। टकराव, भ्रष्टाचार या INCOMPLETE स्थिति में ऑपरेशन रुकना चाहिए; रोलबैक बाद के संपादनों पर बलपूर्वक ओवरराइट नहीं करता। स्टेजिंग के लिए हार्ड-लिंक समर्थन चाहिए, क्लीनअप केवल सत्यापित विफल कॉपियों को संभालता है और रीज़्यूम समर्थित नहीं है। लोकल लॉक बाहरी एडिटर नहीं रोकते और न ही नेटवर्क ड्राइव या बहु-होस्ट का समन्वय करते हैं।
- “वन क्लिक” में इंजन इंस्टॉलेशन, संगतता प्रमाण, Steam अपलोड या लॉन्च अनुमोदन शामिल नहीं है। सेव, रिफ़्लेक्शन, नेटवर्किंग, DLC, पैच और प्रदर्शन हेतु वास्तविक बिल्ड परीक्षण अनिवार्य है।

[सुरक्षा नीति](../../SECURITY.md) · [पूर्ण संचालन सीमाएँ, चीनी](../../docs/USAGE.zh-CN.md) · [मैन्युअल रिलीज़ चेकलिस्ट](../../docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## परीक्षण और सत्यापन

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

CI **Windows / Linux × Python 3.10 / 3.12** को कवर करता है: व्यवहार, बैकअप रिकवरी, ट्रांज़ैक्शन, दस्तावेज़ीकृत कमांड और मॉड्यूल कंपाइलेशन। Windows पर PowerShell सिंटैक्स भी जाँचा जाता है। हेडलेस Linux GUI और Windows फ़ाइल-शेयरिंग टेस्ट छोड़ देता है; Windows CI उन्हें चलाता है। अनुमतियाँ न होने पर लोकल Windows 10 मौजूदा symlink टेस्ट छोड़ देता है।

PR #2 और अपडेटेड PR #1 ने अपनी मैट्रिक्स पास की हैं। वर्तमान कमिट के लिए लाइव बैज और [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions) देखें। सिंथेटिक फ़िक्स्चर वास्तविक गेम नहीं हैं; API कंपाइलेशन इंजन बिल्ड या गेम रनटाइम टेस्ट नहीं है। कोई Stable रिलीज़ अभी प्रकाशित नहीं है।

[पाँच-इंजन Skill सत्यापन](../../docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [P0 साक्ष्य](../../docs/P0-ACCEPTANCE-20261125.md) · [बैकअप साक्ष्य](../../docs/FULL-BACKUP-VALIDATION-20261125.md) · [P3 साक्ष्य](../../docs/P3-VALIDATION.md) · [Skill साक्ष्य](../../docs/SKILL-VALIDATION-20261125.md)

## रिपॉज़िटरी संरचना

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

## लाइसेंस

[MIT + Commons Clause](../../LICENSE). उपयोग, कॉपी और संशोधन के लिए निःशुल्क, जिसमें व्यावसायिक गेम विकास और रिलीज़ पाइपलाइन शामिल हैं; इस टूल से बनाए और प्रकाशित किए गए गेम आप स्वतंत्र रूप से बेच सकते हैं। स्वयं सॉफ़्टवेयर को बेचना (जिसमें इसे सशुल्क होस्टेड या सपोर्ट सेवा के रूप में देना शामिल है) निषिद्ध है। v0.8.5 और उससे पहले की रिलीज़ केवल MIT लाइसेंस के तहत प्रकाशित हुई थीं; Commons Clause शर्त अगली रिलीज़ से लागू होती है। थर्ड-पार्टी इंजन, SDK और प्रोटेक्टर अपने-अपने लाइसेंस नियमों के अधीन रहते हैं। यह रिपॉज़िटरी व्यावसायिक प्रोटेक्टर या इंजन बाइनरी वितरित नहीं करती। [स्रोत रिकॉर्ड](../../docs/SOURCES.md)

Unity, Unreal और Steam अपने-अपने स्वामियों के ट्रेडमार्क हैं। यह प्रोजेक्ट उनसे संबद्ध या उनके द्वारा समर्थित नहीं है।

## योगदान और प्रतिक्रिया

न्यूनतम सिंथेटिक पुनरुत्पादन, दस्तावेज़ सुधार और सटीक वर्ज़न व साक्ष्य सहित संगतता परिणामों का स्वागत है। [CONTRIBUTING.md](../../CONTRIBUTING.md) पढ़ें; मौजूदा टेस्ट, बैकअप/रोलबैक और साक्ष्य सीमाएँ बनाए रखें। प्रश्नों, विचारों और समुदाय संवाद के लिए [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) देखें या [BoBopig Dev Lab (Discord)](https://discord.gg/u9CmGFhzvc) से जुड़ें। [Issue खोलने](https://github.com/huangzhuzhu75-bit/game-release-guard/issues) से पहले सोर्स कोड, एसेट, सीक्रेट और व्यक्तिगत डेटा हटा दें, तथा सुरक्षा मामलों के लिए [SECURITY.md](../../SECURITY.md) का पालन करें।

---

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · **हिन्दी**
