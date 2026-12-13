<div align="center">

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · **العربية** · [हिन्दी](README.hi.md)

</div>

![Game Release Guard  -  Protect your game. From day one.](../../docs/assets/hero.svg)

<h1 align="center">Game Release Guard</h1>
<p align="center"><strong>Protect your game. From day one.</strong><br/>احمِ لعبتك منذ اليوم الأول.</p>
<p align="center">حماية ثلاثية لإصدارات Unity وUnreal وGodot وCocos Creator وGameMaker: <strong>أدوات CLI/GUI محلية + حزمة AI Skill لخمسة محركات + خادم MCP محلي بلا تبعيات</strong>.</p>

[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![Early Development](https://img.shields.io/badge/status-Early%20Development-466985)](#status)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3675a8)](#quick-start)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b)](../../LICENSE)

**v0.8.8 · ملف تنفيذي أصيل واحد بلا Python لجميع المحركات الخمسة (`grg`) + لوحة تحكم محلية داكنة بلا إنترنت ثنائية اللغة + AI Skill ثنائي اللغة لخمسة محركات (17 ملفاً) + خادم MCP محلي ثنائي اللغة بـ 15 أداة (تقسيم صفحات آمن للسياق بحد 32 KiB، وتطابق كامل بين Go وPython).** نزّل ملفاً تنفيذياً أصيلاً واحداً (Windows / macOS Apple Silicon وIntel / Linux، بحجم ~7–8 ميغابايت، دون حاجة إلى Python أو مكتبات DLL خارجية) لتشغيل واجهة الويب المحلية بلا إنترنت (`127.0.0.1` فقط، حماية برمز CSRF، تبديل فوري بين ZH/EN، و5 مساحات عمل تغطي المحركات الخمسة)، أو تنفيذ مسارات CLI الكاملة (Unity 6، وUnreal 5، وGodot 4.x عبر `scan/plan/build/verify/launch/pck-inspect`، و**Cocos Creator 3.x/4.x `cocos scan`** مع دعم `<project>/build/<target>`، و**GameMaker `gamemaker scan`**، وفحوص الأسرار بإنتروبيا شانون ونظافة البناء مع ملخصات `recon_exposure`، و`build-script`، و`audit --report-dir`، واستعادة النسخ الاحتياطية بنمط schema-2)، أو ربط خادم MCP المحلي ثنائي اللغة ذي 15 أداة (`grg mcp [--lang bilingual|zh|en]` والنسخة المتوافقة `python -m steam_release_guard mcp`، كلاهما بـ 15 أداة وإصدار `0.8.8` مع ميزانية 32 KiB وتقسيم صفحات `grg_read_chunk`)؛ بينما يبقى بناء قوالب تصدير Godot AES المخصصة من المصدر متوفراً عبر مسار Python المتوافق. احصل على الملفات الجاهزة من [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases)، أو الشيفرة المصدرية من [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) / Git.

[معمارية مقاومة الهندسة العكسية](#anti-re) · [بدء سريع](#quick-start) · [تثبيت الـ Skill](#ai-skill) · [خادم MCP المحلي](#local-mcp) · [القدرات والحالة](#advanced) · [الحدود الأمنية](#boundaries) · [أدلة التحقق](#validation)

## القدرات الأساسية (ثلاثة مسارات تسليم)

| مسار التسليم / الميزة | ما الذي يوفّره |
|---|---|
| **1. أدوات إصدار المحركات (`grg` بلا Python + CLI/GUI بلغة Python)** | النسخ الاحتياطي، الاستعادة، تهيئة الإعدادات، فصل الرموز، التدقيق والتراجع لـ Unity 6 وUnreal 5؛ **وحماية أصلية لـ Godot 4.6.3 / 4.7.2** (`grg godot scan/plan/build/verify/launch/pck-inspect`: تعمية رموز GDMaim 0.4.0، وPCK v3/v4، وتوقيع/تحقق خارجي مقفل الإصدار بـ Ed25519، وتشغيل بعد التحقق مع قفل مقابض الملفات؛ وتحتفظ نسخة Python بتجميع قوالب 3D AES-256 ومُشغّل C بحجم 57 كيلوبايت). |
| **2. حزمة AI Skill مستقلة ثنائية اللغة لخمسة محركات** | مجلد واحد [Skill ZIP](../../downloads/game-release-guard-skill.zip) (17 ملفاً، بلا Python، يشمل `SKILL.md` / `SKILL.en.md` الكاملين + أدلة ثنائية اللغة لجميع المحركات الخمسة) للتطوير الآمن متعدد اللغات والمراجعة للقراءة فقط والتعزيز المصرّح به. |
| **3. خادم MCP محلي ثنائي اللغة بلا تبعيات (15 أداة)** | الأمر الأصيل `grg mcp [--lang bilingual\|zh\|en]` (بلا Python) والأمر المتوافق `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` كلاهما بـ 15 أداة وإصدار `0.8.8` مع أوصاف ثنائية اللغة EN/ZH افتراضياً (11 أداة قراءة فقط بميزانية 32 KiB وتقسيم صفحات جلسة LRU عبر `grg_read_chunk` + أداتا كتابة ببوابتَي موافقة `dry_run=false` + `confirm=true`). |
| **تدقيق أصيل للقراءة فقط + Skill لـ Cocos Creator وGameMaker** | `grg cocos scan` / `grg gamemaker scan` وMCP `grg_cocos_scan` / `grg_gamemaker_scan` (فحص إصدار Creator، و`cc/env`، وتسريبات `script-backup`، وحدود Native JSC/Web، و`.yyp`، و`Included Files`، ومؤشرات IFF VM/YYC في `data.win`) + إرشادات AI Skill؛ دون مشفّر محلي آلي. |

**يمكن استخدام كل مسار بمفرده أو معاً.** لا يحتاج كل من AI Skill والملف الواحد `grg` (CLI / واجهة الويب المحلية / MCP) إلى Python؛ أما أدوات Python المتوافقة فتتطلب Python 3.10+.

<a id="setup-ai"></a>
## جديد في v0.8.8: إعداد مساعد الذكاء الاصطناعي بنقرة واحدة (`grg setup-ai`) + تفعيل تلقائي لـ Skill بـ 9 لغات

ملف تنفيذي واحد فقط من `grg` يكفي للربط مع **Claude Code و Cursor و OpenAI Codex و Antigravity / OpenClaw (`~/.agents`)** (جميع ملفات Skill الـ 17 مدمجة داخل الملف التنفيذي دون الحاجة لتنزيل ZIP إضافي):
- **تفعيل طبيعي تلقائي بـ 9 لغات (`SKILL.md`)**: يلتقط تلقائيا طلبات تحصين الألعاب والتعتيم وإزالة `.pdb`/`.map` قبل الإطلاق على Steam أو itch باللغات الإنجليزية والصينية واليابانية والكورية والإسبانية والفرنسية والألمانية والبرتغالية والروسية.
- **معاينة للقراءة فقط بنسبة 100% افتراضيا (`--apply` بشكل صريح)**: لا يعدل `grg setup-ai` أي ملف افتراضيا؛ وعند تمرير `--apply` ينشئ نسخة احتياطية `.bak` مؤرخة ويدمج إدخال `"game-release-guard"` فقط في خادم stdio MCP المحلي دون اتصال (متاح أيضا في تبويب **AI Setup** داخل `grg ui`).

```shell
./grg setup-ai          # معاينة للقراءة فقط (0 ملفات معدلة)
./grg setup-ai --apply  # تثبيت Skill المدمج ودمج stdio MCP المحلي مع نسخة احتياطية .bak
```

<a id="deployment-profiles"></a>
## جديد في v0.8.8: اكتشاف التحديثات والتصحيحات + الكشف التلقائي (`--profile auto` افتراضياً)

يضيف الإصدار `v0.8.8` ثلاث طبقات لاكتشاف التحديثات والتصحيحات مع الحفاظ على العمل دون اتصال بنسبة 100% افتراضياً ودون أي تتبع:
- **فحص تحديثات اختياري (`grg update-check` + زر "Check Updates" في واجهة الويب)**: لا يتصل بالشبكة عند التشغيل أبداً. فقط عند الطلب الصريح يفحص واجهة GitHub Releases API (مهلة 5 ثوانٍ مع دعم `HTTP_PROXY`/`HTTPS_PROXY`) ويعيد `UP_TO_DATE` أو `UPDATE_AVAILABLE` أو `OFFLINE`.
- **مقارنة تصحيحات البناء دون اتصال 100% (`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + واجهة الويب و`grg_patch_check` عبر stdio MCP المحلي غير المتصل)**: يقارن عبر SHA-256 البناء الجديد بمجلد سابق أو ملف بيان JSON، ويعرض الملفات المضافة/المعدلة/المحذوفة وفرق الحجم و`re_seal_required`، ويمنع تسريبات `.pdb`/`.map`/`.env`/المفاتيح الخاصة/السلاسل عالية الإنتروبيا الجديدة.
- **التعرف على قنوات التحديث الساخن والتصحيحات (داخل `--profile auto`)**: يتعرف على `project.manifest` و`version.manifest` و`hot-update` وفهارس `Addressables` البعيدة وروابط `AssetBundle` و`PatchDownloader` و`SteamAutoUpdate`، ويضع علامة `update_channel_detected: true` مع توصية التحقق عبر HTTPS + Ed25519.
- **تحسينات v0.8.8 لسلامة القراءة وقوائم البيان**: إرجاع خطأ صريح Inspection incomplete عند قفل أو تعذر قراءة أي ملف محدد، ورفض المسارات المكررة في بيان الأساس داخل patch-check، وتقليص فحوص المسارات على Windows مع تحديث مشغّل CI macOS إلى macos-14.
- **حارس نطاق النسخة التجريبية ومنع تسرب المحتوى غير المنشور في v0.8.8 (`grg demo-check` + واجهة الويب + أداة MCP المحلية الخامسة عشرة `grg_demo_check`)**: ينشئ قائمة سماح حتمية عبر `--init-allowlist` ويحظر المشاهد أو السكربتات أو الأصول المسربة من النسخة الكاملة (`DEMO_SCOPE_UNEXPECTED_FILE` برمز خروج `2`) ويرفض المسارات المكررة ويعرض `unchecked_mutable_paths` بوضوح مع `--strict-hash` ويفشل بشكل صريح (`Inspection incomplete`) عند قفل الملفات، مع إصلاح CI `macos-latest` واختبار القفل الحصري على Windows.

يعتمد Game Release Guard افتراضياً وضع **`--profile auto`** عبر Go CLI وPython CLI وواجهة الويب غير المتصلة (`grg ui`) وخادم stdio MCP المحلي غير المتصل (15 أداة)، مع إمكانية التجاوز اليدوي في أي وقت:

| وضع النشر | الخيار (البديل `--mode`) | آلية التحديد والبنية | تركيز الفحص والإرشادات |
|---|---|---|---|
| **الكشف التلقائي** *(افتراضي)* | `--profile auto` | فحص سريع للقراءة فقط لاكتشاف مكتبات الشبكة ونقاط النهاية غير المحلية وقنوات التصحيح والتحديث الساخن (مع استبعاد روابط التوثيق). | **0 إشارات -> `offline`** (لعب فردي محلي بدون خادم)؛ **>= 1 إشارة -> `online`** (متعدد اللاعبين مع خادم) مع إدراج `profile_detected_signals` و`update_channel_detected`. |
| **لعب فردي / دون اتصال** *(يدوي)* | `--profile offline` | لعبة فردية محلية 100% (لا حاجة لأي خادم) | تحصين كامل للبناء المحلي: إزالة `.pdb`/`.map`/خرائط المصدر المضمّنة، حفظ مفاتيح التوقيع خارج الحزمة، أقفال ملفات نظام التشغيل بدون برامج تشغيل، وتنبيه لعناوين `localhost`/staging المتبقية (`OFFLINE_LEFTOVER_DEV_ENDPOINT`). لا يطلب أبداً نقل المنطق إلى خادم. |
| **متعدد اللاعبين / مع خادم** *(يدوي)* | `--profile online` | ألعاب عبر الإنترنت أو تعاونية أو متصلة بخادم خلفي | يشغّل جميع الفحوص المحلية بالإضافة إلى حظر نقاط `http://`/`ws://` غير المشفرة (`ONLINE_CLEARTEXT_ENDPOINT`) وتجاوز التحقق من TLS (`ONLINE_INSECURE_TLS`) وكشف مفاتيح الإدارة أو `.env` داخل العميل (`ONLINE_CLIENT_AUTHORITY_RISK`) مع **قائمة حدود العميل مقابل الخادم**. |

```shell
# مقارنة التصحيحات دون اتصال 100% وفحص التحديثات الاختياري:
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg update-check

# الكشف التلقائي (--profile auto) والتجاوز اليدوي:
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
```

<a id="anti-re"></a>
## كيف ندافع ضد الهندسة العكسية (RE)

انطلاقاً من أشهر أربعة مسارات للهندسة العكسية وتسريب البيانات، يطبّق Game Release Guard محلياً دون اتصال **أربع طبقات دفاع متعمّق** عبر خمسة محركات ألعاب لرفع كلفة تفكيك الشيفرة والاستخراج وتسريب الرموز/المفاتيح والتلاعب بالملفات  -  مع إبقاء الحدود الأمنية واضحة وصريحة:

![Game Release Guard  -  Anti-Reverse-Engineering Defense Overview](../../docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>خريطة ذهنية تفصيلية لدفاعات المحركات الخمسة وحدود الأمان (SVG متجهي واضح، انقر للطي)</strong></summary>

![Game Release Guard Anti-Reverse-Engineering Defense Map](../../docs/assets/anti-re-mindmap-en.svg)

</details>

<a id="quick-start"></a>
## بدء سريع في 30 ثانية

**تريد إرشادات الذكاء الاصطناعي فقط؟ نزّل [ملف Skill ZIP الكامل](../../downloads/game-release-guard-skill.zip) وأعطِ مساعدك [المطالبة الموحّدة](#use-with-ai) أدناه. لا حاجة لـ Python.**

**تريد التشغيل المحلي على أي جهاز دون Python (ملف واحد بحجم 7–8 ميغابايت)؟** نزّل الملف الأصيل لنظامك من [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) (`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`):

```shell
# انقر مرتين على grg-windows-amd64.exe لفتح واجهة الويب المحلية، أو شغّل من الطرفية:
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard Local Offline Console (English Live Screenshot)](../../docs/assets/webui-console-en.png)

ولاستخدام أدوات Python المتوافقة بدلاً من ذلك، يلزم وجود **Python 3.10+** (مع `tkinter` لواجهة Tk)؛ مكتبة قياسية فقط دون `pip install`. تستهدف المحولات Windows / Steam، بينما تتحقق ملفات Go متعددة المنصات وCI من منطق الأداة دون تثبيت محركات الألعاب.

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

كان المشروع يُعرف سابقاً باسم Steam Release Guard. حفاظاً على التوافق، يبقى اسم حزمة Python وCLI هو `steam_release_guard`، مع الإبقاء على قائمة Unity وأسماء مجلدات النسخ الاحتياطي الخاصة.

على Windows، انقر مرتين على `Launch.cmd` لفتح الواجهة الرسومية. إذا لم يُعثر على Python، ضع مسار المفسّر في `.local/python-path.txt` أو اضبط المتغير `SRG_PYTHON`. استبدل مسار المثال بـ **نسختك التجريبية** وعاين أولاً:

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

للمشاريع الحقيقية: أغلق المحرك وأدوات المزامنة ← أنشئ نسخة احتياطية كاملة ← تحقق منها ← استعدها في مجلد جديد ← اعمل على تلك النسخة. أي عملية `apply` تعدّل ملفات تتطلب نسخة احتياطية كاملة جديدة ومُتحقّقاً منها خارج المشروع، وأي فشل يوقف العملية. راجع المعاينة ووافق صراحةً قبل الكتابة؛ خيار `--yes` وحده ليس تفويضاً تلقائياً. [مسار النسخ الاحتياطي](../../workflows/backup.md) · [دليل الاستخدام التفصيلي، بالصينية](../../docs/USAGE.zh-CN.md)

<details>
<summary>أوامر النسخ الاحتياطي والفحص والاستعادة</summary>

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

استبدل `BACKUP_ID` باسم المجلد الفعلي الذي أرجعته عملية النسخ الاحتياطي. يجب ألا يكون مجلد الاستعادة موجوداً مسبقاً. لا يجوز تداخل مجلدات `stage` الثلاثة، ويجب أن تكون مجلدات الإصدار والرموز الخاصة جديدة أو فارغة. أمر `audit` **يكتب تقارير HTML/JSON** حتى مع `--json`، لذا لا ينبغي تشغيله تلقائياً أثناء مراجعة AI للقراءة فقط. نصوص البناء تُولّد ولا تُنفّذ. تظل نقاط دخول CLI وGUI والتقارير والتراجع السابقة متاحة.

[Unity](../../workflows/unity-release.md) · [Unreal](../../workflows/unreal-release.md) · [فحص الحزمة](../../workflows/security-audit.md) · [التراجع والتنظيف](../../workflows/rollback.md)  -  المسارات التفصيلية متوفرة حالياً بالصينية.
</details>

<a id="ai-skill"></a>
## AI Skill: استخدمه مع مساعدك المفضّل

**Skill واحد ومطالبة واحدة.** كل زر ذكاء اصطناعي أدناه ينقلك إلى التعليمات الموحّدة نفسها، ويمكن تطبيق الأسلوب نفسه مع أي مساعد يقرأ Markdown.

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
### انسخ هذا لمساعدك الذكي

```text
Read README.md and skills/game-release-guard/SKILL.en.md (or skills/game-release-guard/SKILL.md) at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

**أو نزّله مباشرة:** [حزمة Skill ZIP المستقلة](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.en.md](../../skills/game-release-guard/SKILL.en.md) · [SKILL.md](../../skills/game-release-guard/SKILL.md) · [LICENSE](../../skills/game-release-guard/LICENSE)

يحتوي ملف ZIP على الـ Skill الأساسي ثنائي اللغة (`SKILL.md` / `SKILL.en.md`)، وأدلة ثنائية اللغة لجميع المحركات الخمسة، ورخصة MIT + Commons Clause، ووثائق التثبيت والأمثلة: 17 ملفاً دون الحاجة إلى Python. احتفظ بالمجلد كاملاً. يتعرف الذكاء الاصطناعي على المشروع ويقرأ دليل محركه فقط. عند غياب الإنترنت استخدم المجلد المحلي واطلب الرد باللغة العربية.

[中文使用说明](../../skills/game-release-guard/INSTALL.md) · [English guide](../../skills/game-release-guard/INSTALL.en.md) · [Example prompts](../../skills/game-release-guard/EXAMPLES.en.md)

<a id="local-mcp"></a>
## بروتوكول MCP محلي دون اتصال عبر stdio (مكتبة قياسية بلا تبعيات، ليس خادماً بعيداً)

إذا أردت لعملاء MCP مثل Claude Desktop أو Cursor أو Antigravity أو Codex **استدعاء أدوات الفحص والنسخ الاحتياطي المحلية مباشرة** دون أي حزم خارجية، شغّل:

```shell
python -m steam_release_guard mcp
```

- **البروتوكول**: JSON-RPC 2.0 قياسي عبر stdio (يدعم تأطير `jsonl` و`Content-Length`، وإصداري MCP `2024-11-05` و`2025-03-26`، والطلبات المجمّعة JSON-RPC في `2025-03-26`، وخطأ البروتوكول `-32602` للأدوات غير المعروفة).
- **15 أداة محلية**: 11 أداة للقراءة فقط (`grg_plan`، `grg_audit`، `grg_security_inspect`، `grg_unity_inspect`، `grg_integrity_verify`، `grg_unreal_plan`، `grg_godot_scan`، `grg_cocos_scan`، `grg_gamemaker_scan`، `grg_backup_verify`، `grg_read_chunk`) + أداتا كتابة مقيدتان بالموافقة (`grg_backup` و`grg_stage`، القيمة الافتراضية `dry_run=true` وتتطلبان معاً `dry_run=false` و`confirm=true` قبل الكتابة).
- **ميزانية 32 KiB ونطاق القفل التعاوني**: لا تعدّل أي من أدوات القراءة الإحدى عشرة ملفات المشروع/البناء ولا تنشئ تقارير HTML/JSON. الردود التي تتجاوز 32 KiB (32,768 بايت UTF-8) تُحفظ في ذاكرة تخزين مؤقت LRU للجلسة (بحد أقصى 16 عنصراً) وتُعيد غلافاً مختصراً يحوي `chunk_id` لقراءة الدليل كاملاً على دفعات عبر `grg_read_chunk` دون إغراق نافذة السياق (الردود ≤ 32 KiB تُعاد كما هي). ولمنع القراءات غير المتسقة أثناء الكتابة المتزامنة، يستحوذ `grg_audit` عند أول استدعاء على ملف قفل تعاوني بحجم 0 بايت باسم `writer.lock` داخل `SRG_LOCK_DIRECTORY` (الافتراضي `<temp>/steam-release-guard-locks`).
- **حدود الأمان**: يعمل محلياً بلا إنترنت فقط، لا يطلق عمليات بناء للمحرك، لا يطبع المفاتيح، ولا يعدّل إعدادات العملاء العامة تلقائياً.

مثال لإعداد عميل MCP (الموصى به: الإشارة مباشرة إلى **الملف التنفيذي الواحد بلا Python `grg`**؛ مع استمرار دعم `python -B -m steam_release_guard mcp`):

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

## قدرات Unity

- يُثبّت مدخل Editor-only لمحرك Unity 6 داخل `Assets/SteamReleaseGuard/Editor/`. لا يغيّر التثبيت إعدادات `PlayerSettings`. تبني القائمة المخصصة إصدار Windows x64 IL2CPP دون خيارات التطوير أو تصحيح السكربتات أو Profiler.
- يُتحقّق فقط من مسار البناء الخاص بهذه الأداة. أما البناء العادي وخطوط البناء المخصصة وAddressables وAssetBundles فتتطلب تكاملاً منفصلاً. وتُرفض حالياً ملفات Build Profile المخصصة لتفادي تجاهل المشاهد أو تجاوزات الإعدادات بصمت.
- تُستعاد الإعدادات عند الإغلاق الطبيعي؛ راجعها يدوياً بعد التعطل أو الإغلاق القسري. ولا تُنفّذ عمليات بناء Obfuz إلا على نسخة مستعادة من نسخة احتياطية كاملة مُتحقّق منها.
- يستخدم Obfuz 4.0.0 قوائم صريحة للأنواع والاستثناءات، ويحافظ افتراضياً على الحقول ويخزّن خرائط التعمية الخاصة وأدلة التجميع. حماية السلاسل النصية وتدفق التحكم مرفوضة حالياً؛ وتشفير metadata غير منفّذ.
- يبقى في IL2CPP شيفرة أصلية وسلاسل وmetadata قابلة للتحليل؛ لا تحذف `global-metadata.dat` أو الإضافات اللازمة للتشغيل.

## قدرات Unreal

- توفر التهيئة الأساسية إعداد Shipping، واستبعاد ملفات التصحيح الموزّعة وفحص الإعدادات. ولا تُعد روابط GUID أو المحرك المصدري إصداراً مؤكداً. كما تتطلب تجاوزات المنصات وقواعد Target وسجلات UAT مراجعة مستقلة.
- يحدد المخطط المتقدم schema 2 صراحةً `pak-only` أو `pak+iostore` مع مفاتيح CryptoKeys مستقلة، وحفظ المفاتيح وإمكانية التراجع. أما `iostore-only` فغير مُتحقّق منه لملف Windows/UAT الحالي ويتوقف قبل الكتابة. ولا يُرحّل schema 1 تلقائياً.
- يخضع Pak وIoStore لفحوص مستقلة للإصدار وخيارات المساعدة والأدلة. يستخدم UE 5.6 IoStoreUtilities نقطة الدخول الرسمية `UnrealPak.exe IoStore`. أي نقص في الأدوات أو تعارض إصدارات أو خيارات غير مدعومة يُنتج NOT_VERIFIED.
- الخيار الأساسي القديم `--encrypt-pak-index` يضبط `UsePakFile=True` مع الإبقاء على `bUseIoStore`؛ راجع هذا التغيير في الحاوية قبل استخدامه. تشفير الفهرس لا يثبت تشفير محتوى الأصول أو IoStore.
- يتحقق فحص AES فقط من وجود مفتاح غير صفري بطول 32 بايت. وفحص ترميز حقول التوقيع لا يثبت صحة زوج مفاتيح RSA أو التوقيع. لا يتم توليد أو تدوير مفاتيح الإنتاج ولا تفعيل تشفير جميع الأصول تلقائياً.

## Godot وCocos Creator وGameMaker

- [Godot 4.x](../../skills/game-release-guard/engines/godot.en.md): يوفّر الملف الواحد بلا Python `grg` أصلياً الأوامر `godot scan` و`godot plan` و`godot build` (يتطلب مفتاح توقيع خارجي مقفل الإصدار Ed25519، ويدعم تصدير PCK v3/v4، والمجسات، وتعمية الرموز GDMaim 0.4.0 عبر `--gdmaim-archive`)، و`godot pck-inspect`، و`godot verify` (جرد حساس لحالة الأحرف للملفات والمجلدات الفرعية اعتماداً على مفتاح عام خارجي موثوق فقط)، و`godot launch` بلا DLL خارجية (يعيد فحص الملفات والمجلدات الفرعية مباشرة قبل التشغيل وبعد الإغلاق)، إضافةً إلى أداة MCP للقراءة فقط `grg_godot_scan`. **الخطر المتبقي**: أقفال مقابض نظام التشغيل (`FILE_SHARE_READ` على Windows / `O_NOFOLLOW` على Unix) تمنع تعديل أو حذف أو إعادة تسمية ملفات البيان الموقّعة أثناء التشغيل، لكنها لا تمنع عملية أخرى من إنشاء ملفات أو مجلدات فرعية جديدة داخل مجلد قابل للكتابة من المستخدم؛ يجب تثبيت إصدارات الإنتاج في مسار غير قابل للكتابة للمستخدم القياسي (مثل `Program Files` / SteamApps بصلاحيات النظام القياسية). وتبقى تجميع قوالب 3D AES-256 المخصصة ومُشغّل C Win64 بحجم 57 كيلوبايت في وحدة Python المتوافقة `python -m steam_release_guard.protection.godot`. رموز/ضغط GDScript ليست تشفيراً؛ وأداء التشغيل الأول على ذاكرة باردة يبقى `NOT_VERIFIED`.
- [Cocos Creator 3.x / 4.x](../../skills/game-release-guard/engines/cocos-creator.en.md): الأمر بلا Python `grg cocos scan <project> [--build <dir>]` (يدعم `<project>/build/<target>` الافتراضي والمجلدات المنفصلة) + MCP `grg_cocos_scan` + إرشادات AI Skill؛ يقرأ `package.json#creator.version` (وليس `version` للتطبيق)، ويفحص حواجز `cc/env` والقيم عالية الإنتروبيا وروابط التحديث الساخن `http://` غير المشفرة وتسريبات `script-backup`/`.map`/`sourceMappingURL=data:` المضمّنة/`settings.json` `debug=true`/`.env`/`.pdb`/`.git`، ويفصل حدود Native `.jsc` عن Web. تم التحقق عملياً عبر بناء إيجابي وسلبي في بيئة Cocos Creator `3.8.8` IDE.
- [GameMaker](../../skills/game-release-guard/engines/gamemaker.en.md): الأمر بلا Python `grg gamemaker scan <project-or-yyp> [--build <dir>]` + MCP `grg_gamemaker_scan` + إرشادات AI Skill؛ يقرأ ملفات `.yyp` ذات الفواصل الختامية، ويميز بين `IDEVersion` وRuntime، ويكشف `debug_mode`/`code_is_compiled()` والقيم عالية الإنتروبيا والأسرار والملفات الخطرة داخل `datafiles/` (`Included Files`)، ويفحص مقاطع IFF `FORM` في `data.win`/`game.unx` للتمييز بين مؤشرات VM وYYC (التجميع الأصيل ليس تشفيراً). تم التحقق عملياً على مشروع `.yyp` حقيقي في GameMaker `2024.14.4.222` (تجميع `data.win` يتطلب تسجيل الدخول لحساب IDE).

تم التحقق من بناء Cocos Creator `3.8.8` الإيجابي/السلبي الفعلي ومسح مشروع `.yyp` الحقيقي في GameMaker `2024.14.4.222`؛ ولا يوفّر أي منهما مشفّراً محلياً آلياً، ويبقى تجميع `data.win` في GameMaker IDE معتمداً على تسجيل دخول موثّق في الـ IDE.

<a id="advanced"></a>
## الحماية المتقدمة: القدرات والحالة

<a id="status"></a>
**Implemented** = الشيفرة موجودة؛ **Tested** = تم الاختبار ضمن النطاق المحدد؛ **Not Verified** = الأدلة الفعلية غير متوفرة؛ **Not Implemented** = الميزة غير موجودة. التنفيذ والاختبار وفعالية الحماية ادعاءات منفصلة.

| القدرة | منفّذ / مختبَر | غير مُتحقّق منه / غير منفّذ |
|---|---|---|
| النسخ الاحتياطي، المعاملات، التراجع، CLI / GUI | **Implemented · Tested**: مشاريع اصطناعية، استعادة الأعطال، استدعاءات Tk الفعلية؛ التحقق من النسخ/الاستعادة/التراجع الحقيقي على Unity 6 | لا ضمان ضد انقطاع الكهرباء أو التبعيات الخارجية أو الاستعادة عبر أجهزة مختلفة |
| خادم MCP محلي ثنائي اللغة (Go وPython، 15 أداة) | **Implemented · Tested**: JSON-RPC 2.0 عبر `jsonl` و`Content-Length`، جميع الأدوات الـ 13 (بما في ذلك `grg_cocos_scan` و`grg_gamemaker_scan` و`grg_read_chunk`)، ميزانية 32 KiB + تقسيم صفحات LRU لـ 16 عنصراً، أوصاف `--lang bilingual/zh/en`، رفض بوابة الموافقة واكتشاف التلاعب | لا يعدّل إعدادات العملاء العامة أبداً؛ بلا بناء تلقائي للمحركات أو رفع شبكي |
| حماية البرامج فقط لـ Godot 4.6.3 / 4.7.2 (`grg` الأصيل + M1–M3 القديم) | **Implemented · Tested**: التحقق من `grg` بلا Python على لعبة 3D حقيقية في Godot 4.7.2 مع تعمية GDMaim 0.4.0 (إعادة تسمية 177 رمزاً)، وتوقيع/تحقق خارجي مقفل الإصدار بـ Ed25519، وتشغيل `grg godot launch` بلا DLL مع قفل المقابض ورفض التلاعب؛ وتحتفظ Python M1–M3 بـ 5398/5398 قاعدة وتجميع قالب 3D AES-256 واستبعاد الأصول الخام/`.ctex`/`.import` ومُشغّل C بحجم 57 كيلوبايت | **Not Verified**: أداء التشغيل الأول على ذاكرة باردة، تصدير PCK مشفّر فعلي (مسار بلا Python)، التشغيل خارج Windows؛ **الخطر المتبقي**: تمنع أقفال المقابض تعديل/حذف/إعادة تسمية الملفات الموقّعة لكنها لا تمنع إنشاء ملفات جديدة في مجلد قابل للكتابة من المستخدم (ثبّت الإنتاج في مجلد غير قابل للكتابة) |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` متكامل | **Implemented · Tested (التمييز بين بناءين)**: (1) اجتاز البناء الأقدم `staged-obfuz-il2cpp-v2` اختبار دخان اللعب الفعلي من 3 جولات بدقة `1600x900` (**`148/148` فحصاً، `20,613` إطاراً، 18 لقطة شاشة**)؛ (2) تحقق إيصال البناء المثبّت `unity-build` من `exit 0` (`66.7s`) وإعادة تسمية `4/4` فئات أعمال مختارة (`+0.17%` metadata / `+0.21%` DLL) وتطابق `23/26` ملف تشغيل بايتاً ببايت مع `staged-obfuz-il2cpp-v2` (بما في ذلك `.exe` الرئيسي و`GameAssembly.dll` و`global-metadata.dat`)، إضافة إلى `stage` ورفض 3 حالات تلاعب (`audit` / `unity-inspect` / `security-inspect` / `integrity`) و`rollback` | **Not Verified**: اختبار الدخان الآلي المنفصل لبناء `unity-build` المثبّت نفسه لا يزال `NOT_VERIFIED`؛ **الحد الصريح**: القائمة البيضاء المحافظة تستخدم افتراضياً `applyToNestedTypes="0"`، مما يُبقي الأنواع المتداخلة لإغلاقات Lambda في C# (`<>c`/`<>c__DisplayClass*`) وأسماء دوالها داخل `global-metadata.dat`؛ **Not Implemented**: تشفير metadata وتعمية السلاسل النصية/تدفق التحكم |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**: التحقق من القواعد الساكنة وقواعد الإعدادات (سياسة schema-2 في UE 5.6، حفظ المفاتيح، fail-closed دون محرك، التراجع، ومواصفات MCP وSkill) | **Not Verified**: التغليف الفعلي بمحرك UE5، التشفير/التوقيع، تحميل الموارد، DLC والتحديثات (مفتوح لمساهمات التحقق الفعلي من مطوري UE في المجتمع) |
| تصنيف الأصول A/B/C | **Implemented · Tested**: التصنيف وتوصيات الكلفة | **Not Implemented**: التجزئة التلقائية، التشفير المتدرّج، إعادة كتابة المُحمّل |
| مخرجات السلامة / DRM | **Implemented · Tested**: SHA256، دبوس ثقة خارجي، build-id، رفض 3 حالات تلاعب وفحوص PE | **Not Implemented**: الدمج التلقائي داخل اللعبة؛ **Not Verified**: Steam Wrapper / فرع الاختبار |
| تدقيق أمن العميل ونظافة الإصدار (Anti-REA P0) | **Implemented · Tested**: فحص الأسرار بإنتروبيا شانون (`H >= 4.0` بت/حرف مع إخفاء القيم)، فحص شامل لتسريبات مجلد الإصدار (`.map`، و`sourceMappingURL=data:` المضمّن، و`.env`، و`.pdb`، و`.dSYM`، و`.git`) وملخص `recon_exposure` للقراءة فقط | مؤشرات استدلالية وإحصاءات تعرّض ساكن فقط؛ لا نتيجة مصطنعة من 0–100 ولا يثبت أمان الخادم أو قابلية الوصول |
| مسح أصيل للقراءة فقط + Skill لـ Cocos Creator (`3.8.8`) | **Implemented · Tested**: مقارنة فعلية إيجابية/سلبية في بيئة Cocos Creator `3.8.8` IDE (`13` ملف `.map` / `26.10 MiB` (`27,368,268 B`) / `895` ملفاً مصدرياً قابلاً للاستعادة ← `0`)، مسح مباشر لـ `<project>/build/<target>`، حجب `script-backup`/SourceMap المضمّن/`settings.json`، وMCP `grg_cocos_scan` | **Not Implemented**: محول تشفير محلي آلي؛ **Not Verified**: تشغيل `.jsc` الأصيل على أجهزة Android/iOS |
| مسح أصيل للقراءة فقط + Skill لـ GameMaker (`2024.14.4.222`) | **Implemented · Tested**: التحقق من مسح مشروع `.yyp` فعلي في GameMaker `2024.14.4.222` (JSON متسامح، خطافات GML، حجب `datafiles/`)، بالإضافة إلى اختبارات IFF VM/YYC اصطناعية لـ `data.win` وMCP `grg_gamemaker_scan` | **Not Implemented**: محول تشفير محلي آلي؛ **Not Verified**: تجميع `data.win` / YYC الفعلي داخل IDE (يتطلب تسجيل دخول موثّقاً لحساب GameMaker IDE) |

تتطلب العمليات المتقدمة أوامر `advanced` صريحة؛ ولا تشغّلها التهيئة الأساسية للواجهة الرسومية افتراضياً. [مسار P3](../../workflows/advanced-protection.md) · [مصادر وتراخيص الطرف الثالث](../../docs/P3-REVIEW.md) · [حدود metadata](../../docs/P3-METADATA.md)

<a id="boundaries"></a>
## الحدود الأمنية

**الإعدادات ≠ مخرجات البناء ≠ سلوك وقت التشغيل.** رمز الخروج 0، أو امتداد الملف، أو Shipping، أو IL2CPP، أو الضغط، أو تشفير الفهرس ليست دليلاً ضد الكسر. ولا تتحول حالات `REVIEW` / `NOT_VERIFIED` أبداً إلى PASS. كما يربط `RECORDED_PASS` الإقرار بملفات الأدلة فقط وليس قبولاً مستقلاً لوقت التشغيل.

- **الوضع الفردي الافتراضي دون اتصال مقابل حدود اللعب الجماعي**: يستهدف `grg` افتراضياً **بناءات اللعب الفردي المحلية 100% (دون الحاجة إلى خادم لعبة)** مع التركيز على نظافة البناء ومفاتيح التوقيع الخارجية والتشويش/التشفير الانتقائي وأقفال ملفات نظام التشغيل. ولا تُفعَّل فحوص TLS وحدود العميل والخادم إلا عند تحديد `--profile online` صراحةً (حيث يجب التحقق من المعاملات والمكافآت والصلاحيات الحرجة على خادم موثوق). ليست الأداة نظام مكافحة غش أو غلاف تشفير أصول أو ضماناً ضد القرصنة.
- العمليات المحلية لا ترفع المشاريع. راجع سياسة بيانات الذكاء الاصطناعي السحابي وسلوك المحركات/الإضافات الخارجية بشكل منفصل. الـ Skill ليس عزلاً عن الشبكة ولا صندوق رمل للصلاحيات.
- **Steam DRM استثناء صريح**: يرفع السكربت `scripts/Invoke-SteamDrm.ps1` الملف التنفيذي EXE إلى Valve ويتطلب تفويضاً صريحاً بالإضافة إلى `-AcknowledgeExecutableUpload`. وهو يحفظ ملف EXE الأصلي ولا يرفع depot ولا ينشر اللعبة، مع بقاء الحاجة لاختبار الوضع المتصل/غير المتصل وتثبيت فرع الاختبار.
- احتفظ بالنسخ الاحتياطية والسجلات والتقارير والخرائط والرموز وCrypto.json بشكل خاص وخارج depot. النسخ الاحتياطية غير مشفّرة أثناء التخزين. التقارير لا تنسخ قيم المفاتيح، لكن المسارات قد تكون سرية أيضاً.
- تشمل النسخ الاحتياطية الكاملة الملفات المخفية و`.git` والذاكرات المؤقتة والبناء داخل المشروع، دون التبعيات الخارجية أو ملفات الحفظ أو المحركات. وتُرفض الروابط الرمزية ونقاط الوصل، ولا تُضمن بيانات ACL أو التدفقات البديلة. وتنشئ الاستعادة مجلداً جديداً فقط.
- لا تُحذف الملفات غير المعروفة ولا تُغيّر المفاتيح. يجب إيقاف العملية عند التعارض أو التلف أو حالة INCOMPLETE؛ ولا يفرض التراجع الكتابة فوق تعديلات لاحقة. يتطلب `stage` دعم الروابط الصلبة، ولا يعالج التنظيف إلا النسخ الفاشلة المتحقّق منها دون استئناف. الأقفال المحلية لا توقف المحررات الخارجية ولا تنسّق الأقراص الشبكية أو الأجهزة المتعددة.
- «بنقرة واحدة» لا تشمل تثبيت المحرك أو إثبات التوافق أو الرفع إلى Steam أو الموافقة على الإطلاق. فالحفظ والانعكاس والشبكات وDLC والتحديثات والأداء تتطلب اختبار بناء حقيقي.

[سياسة الأمان](../../SECURITY.md) · [القيود التشغيلية الكاملة، بالصينية](../../docs/USAGE.zh-CN.md) · [قائمة التحقق اليدوية للإصدار](../../docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## الاختبارات والتحقق

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

تغطي اختبارات CI أنظمة **Windows / Linux × Python 3.10 / 3.12**: السلوك، واستعادة النسخ الاحتياطية، والمعاملات، والأوامر الموثّقة وتجميع الوحدات، كما تفحص بيئة Windows صياغة PowerShell. يتخطى Linux دون واجهة رسومية اختبارات GUI ومشاركة ملفات Windows بينما ينفذها Windows CI. وتتخطى بيئة Windows 10 المحلية اختبار symlink القديم عند نقص الصلاحيات.

نجحت مصفوفات PR #2 وPR #1 المحدّث. راجع الشارة الحية و[Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions) للاطلاع على أحدث التزام. النماذج الاصطناعية ليست ألعاباً حقيقية، وتجميع واجهات API ليس بناء محرك أو اختبار تشغيل فعلي. لم يُنشر إصدار Stable بعد.

[تحقق Skill للمحركات الخمسة](../../docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [أدلة P0](../../docs/P0-ACCEPTANCE-20261125.md) · [أدلة النسخ الاحتياطي](../../docs/FULL-BACKUP-VALIDATION-20261125.md) · [أدلة P3](../../docs/P3-VALIDATION.md) · [أدلة Skill](../../docs/SKILL-VALIDATION-20261125.md)

## بنية المستودع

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

## الرخصة

[MIT + Commons Clause](../../LICENSE). مجاني للاستخدام والنسخ والتعديل، بما في ذلك في تطوير الألعاب التجارية وخطوط النشر؛ الألعاب التي تبنيها وتنشرها بهذه الأداة ملكك لبيعها بحرية. الممنوع هو بيع البرنامج نفسه، بما في ذلك تقديمه كخدمة مستضافة مدفوعة أو خدمة دعم مدفوعة. الإصدارات حتى v0.8.5 ضمناً نُشرت بموجب رخصة MIT وحدها؛ ويُطبّق شرط Commons Clause بدءاً من الإصدار القادم. تحتفظ المحركات وحزم SDK وأدوات الحماية التابعة لأطراف ثالثة بشروط تراخيصها الخاصة. ولا يوزّع هذا المستودع أدوات حماية تجارية أو ملفات تنفيذية للمحركات. [سجل المصادر](../../docs/SOURCES.md)

Unity وUnreal وSteam علامات تجارية لمالكيها المعنيين، ولا يرتبط هذا المشروع بهم ولا يحظى بتأييدهم.

## المساهمة والملاحظات

نرحّب بأمثلة إعادة الإنتاج الاصطناعية المصغّرة، وتحسينات التوثيق، ونتائج التوافق الموثّقة بالإصدار والأدلة. اقرأ [CONTRIBUTING.md](../../CONTRIBUTING.md)، وحافظ على الاختبارات القائمة والنسخ الاحتياطي/التراجع وحدود الأدلة. للأسئلة والأفكار والنقاش المجتمعي تفضّل بزيارة [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) أو الانضمام إلى [BoBopig Dev Lab على Discord](https://discord.gg/u9CmGFhzvc). أزل الشيفرة المصدرية والأصول والأسرار والبيانات الشخصية قبل [فتح Issue](https://github.com/huangzhuzhu75-bit/game-release-guard/issues)، واتبع [SECURITY.md](../../SECURITY.md) للبلاغات الأمنية.

---

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · **العربية** · [हिन्दी](README.hi.md)
