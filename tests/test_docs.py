"""Check shipped Markdown against the actual CLI, without installing AI tools."""
import contextlib
import io
import re
import shlex
import unittest
from pathlib import Path

from steam_release_guard.cli import parser

ROOT = Path(__file__).resolve().parents[1]

I18N_READMES = (
    ("README.md", "English", "en"),
    ("README.zh-CN.md", "简体中文", "zh"),
    ("docs/i18n/README.zh-TW.md", "繁體中文", "zh"),
    ("docs/i18n/README.ja.md", "日本語", "en"),
    ("docs/i18n/README.ko.md", "한국어", "en"),
    ("docs/i18n/README.es.md", "Español", "en"),
    ("docs/i18n/README.fr.md", "Français", "en"),
    ("docs/i18n/README.de.md", "Deutsch", "en"),
    ("docs/i18n/README.pt-BR.md", "Português (BR)", "en"),
    ("docs/i18n/README.ru.md", "Русский", "en"),
    ("docs/i18n/README.ar.md", "العربية", "en"),
    ("docs/i18n/README.hi.md", "हिन्दी", "en"),
)
ALL_READMES = tuple(rel for rel, _, _ in I18N_READMES) + ("README.en.md",)

DOCUMENTS = [ROOT / name for name in (
    *ALL_READMES,
    "CONTRIBUTING.md", "docs/USAGE.zh-CN.md", "AI-START.md", "AGENTS.md", "CLAUDE.md", "GEMINI.md",
    "skills/game-release-guard/SKILL.md", "skills/game-release-guard/SKILL.en.md",
)]
DOCUMENTS += sorted((ROOT / "workflows").glob("*.md"))
DOCUMENTS += [ROOT / "skills/game-release-guard" / name for name in ("INSTALL.md", "INSTALL.en.md", "EXAMPLES.md", "EXAMPLES.en.md")]
DOCUMENTS += sorted((ROOT / "skills/game-release-guard/engines").glob("*.md"))


class MarkdownTests(unittest.TestCase):
    def test_bilingual_readmes_keep_identical_cli_examples(self):
        def commands(name):
            return [shlex.split(line) for line in (ROOT / name).read_text(encoding="utf-8").splitlines()
                    if line.startswith("python -m steam_release_guard ")]
        baseline = commands("README.md")
        self.assertTrue(baseline)
        for rel in ALL_READMES[1:]:
            with self.subTest(readme=rel):
                self.assertEqual(baseline, commands(rel))
        # README.md is the English default; README.en.md stays synced; README.zh-CN.md is Chinese.
        root_en = (ROOT / "README.md").read_text(encoding="utf-8")
        alias_en = (ROOT / "README.en.md").read_text(encoding="utf-8")
        root_zh = (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")
        self.assertEqual(root_en, alias_en)
        self.assertIn("## Core capabilities", root_en)
        self.assertIn("## 核心功能", root_zh)

    def test_all_12_i18n_readmes_switcher_version_and_links(self):
        all_labels = [label for _, label, _ in I18N_READMES]
        entries = [(rel, label, visual) for rel, label, visual in I18N_READMES] + [("README.en.md", "English", "en")]
        for rel, active_label, visual in entries:
            path = ROOT / rel
            with self.subTest(readme=rel):
                self.assertTrue(path.is_file(), f"Missing README: {rel}")
                text = path.read_text(encoding="utf-8")
                self.assertIn("v0.8.8", text)
                self.assertIn("grg setup-ai", text)
                self.assertIn("--profile auto", text)
                self.assertIn("--profile offline", text)
                self.assertIn("--profile online", text)
                self.assertIn("grg update-check", text)
                self.assertIn("grg patch-check", text)
                self.assertIn("grg_patch_check", text)
                self.assertIn("grg demo-check", text)
                self.assertIn("grg_demo_check", text)
                self.assertIn("https://discord.gg/u9CmGFhzvc", text)
                self.assertEqual(set(re.findall(r"discord\.gg/[A-Za-z0-9]+", text)), {"discord.gg/u9CmGFhzvc"})
                self.assertEqual(text.count("\u2014"), 0, f"Em-dash found in {rel}")
                self.assertIn(f"**{active_label}**", text)
                for other_rel, other_label, _ in I18N_READMES:
                    if other_label == active_label:
                        continue
                    expected_target = (
                        other_rel
                        if path.parent == ROOT
                        else (
                            f"../../{other_rel}"
                            if not other_rel.startswith("docs/i18n/")
                            else Path(other_rel).name
                        )
                    )
                    self.assertIn(f"[{other_label}]({expected_target})", text)
                for label in all_labels:
                    self.assertIn(label, text)
                if visual == "zh":
                    self.assertIn("webui-console-zh.png", text)
                    self.assertIn("anti-re-mindmap-zh.svg", text)
                else:
                    self.assertIn("webui-console-en.png", text)
                    self.assertIn("anti-re-mindmap-en.svg", text)
                # Verify every relative Markdown link/image and HTML src/href resolves to a real file.
                refs = re.findall(r"\]\(([^)]+)\)", text)
                refs += re.findall(r'(?:src|href)="([^"]+)"', text)
                self.assertGreater(len(refs), 40)
                for ref in refs:
                    if "://" in ref or ref.startswith("#") or ref.startswith("mailto:"):
                        continue
                    target = (path.parent / ref.split("#")[0]).resolve()
                    self.assertTrue(target.is_relative_to(ROOT), f"{rel} -> {ref} escapes repo root")
                    self.assertTrue(target.is_file(), f"Broken relative link in {rel}: {ref} -> {target}")
                # Verify Markdown tables have consistent column counts (no unescaped pipes).
                in_table = False
                cols = None
                for lineno, line in enumerate(text.splitlines(), 1):
                    if line.startswith("|") and line.endswith("|"):
                        col_count = len(re.findall(r"(?<!\\)\|", line)) - 1
                        if not in_table:
                            in_table = True
                            cols = col_count
                        else:
                            self.assertEqual(col_count, cols, f"Broken table row in {rel}:{lineno}")
                    else:
                        in_table = False
                        cols = None

    def test_documented_commands_parse_with_real_cli(self):
        commands = 0
        for path in DOCUMENTS:
            text = path.read_text(encoding="utf-8").replace("`\n", " ")
            for line in text.splitlines():
                if not line.startswith("python -m steam_release_guard "):
                    continue
                args = shlex.split(line)[3:]
                with self.subTest(file=path.name, command=line), contextlib.redirect_stdout(io.StringIO()):
                    if args in (["--version"], ["--help"], ["advanced", "--help"]):
                        with self.assertRaises(SystemExit) as caught:
                            parser().parse_args(args)
                        self.assertEqual(caught.exception.code, 0)
                    else:
                        parser().parse_args(args)
                commands += 1
        self.assertGreater(commands, 40, "Workflow command examples were not discovered")

    def test_local_markdown_links_and_client_imports_resolve(self):
        for path in DOCUMENTS:
            text = path.read_text(encoding="utf-8")
            links = re.findall(r"\]\(([^)]+)\)", text)
            links += re.findall(r"(?m)^@([^\s]+)$", text)
            for link in links:
                if "://" in link or link.startswith("#"):
                    continue
                with self.subTest(file=path.name, link=link):
                    target = (path.parent / link.split("#")[0]).resolve()
                    self.assertTrue(target.is_relative_to(ROOT))
                    self.assertTrue(target.is_file(), str(target))

    def test_skill_frontmatter_and_all_project_entries_reference_canonical_source(self):
        text = (ROOT / "skills/game-release-guard/SKILL.md").read_text(encoding="utf-8")
        header = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        self.assertIsNotNone(header)
        metadata = dict(line.split(": ", 1) for line in header.group(1).splitlines())
        self.assertEqual(metadata["name"], "game-release-guard")
        self.assertTrue(0 < len(metadata["description"]) < 1024)
        for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "AI-START.md", "README.md"):
            self.assertIn("skills/game-release-guard/SKILL.md", (ROOT / name).read_text(encoding="utf-8"))

    def test_skill_zip_matches_source_and_docs_cover_mcp_godot_unity(self):
        import subprocess
        import sys
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/package_skill.py"), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for readme in ALL_READMES:
            content = (ROOT / readme).read_text(encoding="utf-8")
            with self.subTest(readme=readme):
                self.assertIn("python -m steam_release_guard mcp", content)
                self.assertIn("steam_release_guard.protection.godot", content)
                self.assertIn("grg_godot_scan", content)
                self.assertIn("writer.lock", content)
                self.assertIn("SRG_LOCK_DIRECTORY", content)
                self.assertIn("6000.6.6f1", content)
        godot_doc = (ROOT / "skills/game-release-guard/engines/godot.md").read_text(encoding="utf-8")
        self.assertIn("4.7.2", godot_doc)
        self.assertIn("steam_release_guard.protection.godot", godot_doc)
        self.assertIn("grg_godot_scan", godot_doc)
        unity_doc = (ROOT / "skills/game-release-guard/engines/unity.md").read_text(encoding="utf-8")
        self.assertIn("6000.6.6f1", unity_doc)
        self.assertIn("grg_unity_inspect", unity_doc)
        for entry in ("AGENTS.md", "AI-START.md"):
            entry_text = (ROOT / entry).read_text(encoding="utf-8")
            self.assertNotIn("Godot、Cocos Creator、GameMaker 只有 Skill", entry_text)
            self.assertNotIn("Godot、Cocos Creator、GameMaker 不存在本地自动加密适配器", entry_text)
            self.assertIn("steam_release_guard.protection.godot", entry_text)
            self.assertIn("grg_godot_scan", entry_text)
            self.assertIn("python -m steam_release_guard mcp", entry_text)
            self.assertIn("Cocos Creator", entry_text)
            self.assertIn("GameMaker", entry_text)
