package setupai_test

import (
	"bytes"
	"encoding/json"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/setupai"
	"github.com/huangzhuzhu75-bit/game-release-guard/skills"
)

func snapshotDir(t *testing.T, root string) map[string][]byte {
	t.Helper()
	snap := map[string][]byte{}
	err := filepath.WalkDir(root, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if d.IsDir() {
			return nil
		}
		rel, err := filepath.Rel(root, p)
		if err != nil {
			return err
		}
		b, err := os.ReadFile(p)
		if err != nil {
			return err
		}
		snap[filepath.ToSlash(rel)] = b
		return nil
	})
	if err != nil {
		t.Fatalf("snapshotDir(%s): %v", root, err)
	}
	return snap
}

func TestEmbeddedSkillMatchesDiskAndHasNineLanguages(t *testing.T) {
	relPaths, err := skills.RelativePaths()
	if err != nil {
		t.Fatalf("skills.RelativePaths: %v", err)
	}
	if len(relPaths) != 17 {
		t.Fatalf("expected 17 embedded skill files, got %d: %v", len(relPaths), relPaths)
	}

	diskRoot := filepath.Join("..", "..", "skills", "game-release-guard")
	var diskPaths []string
	err = filepath.WalkDir(diskRoot, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if d.IsDir() {
			return nil
		}
		rel, err := filepath.Rel(diskRoot, p)
		if err != nil {
			return err
		}
		diskPaths = append(diskPaths, filepath.ToSlash(rel))
		return nil
	})
	if err != nil {
		t.Fatalf("walk disk skill dir: %v", err)
	}
	if len(diskPaths) != len(relPaths) {
		t.Fatalf("embedded file count (%d) != disk file count (%d)", len(relPaths), len(diskPaths))
	}

	for _, rel := range relPaths {
		embBytes, err := fs.ReadFile(skills.EmbeddedFS, skills.CanonicalRoot+"/"+rel)
		if err != nil {
			t.Fatalf("read embedded %s: %v", rel, err)
		}
		diskBytes, err := os.ReadFile(filepath.Join(diskRoot, filepath.FromSlash(rel)))
		if err != nil {
			t.Fatalf("read disk %s: %v", rel, err)
		}
		if !bytes.Equal(embBytes, diskBytes) {
			t.Fatalf("embedded skill file %s drifted from disk copy", rel)
		}
	}

	// Verify 9-language auto-trigger markers exist in SKILL.md and description < 1024 runes
	skillMD, err := fs.ReadFile(skills.EmbeddedFS, skills.CanonicalRoot+"/SKILL.md")
	if err != nil {
		t.Fatal(err)
	}
	text := string(skillMD)
	var descLine string
	for _, line := range strings.Split(text, "\n") {
		if strings.HasPrefix(line, "description: ") {
			descLine = strings.TrimPrefix(line, "description: ")
			break
		}
	}
	if descLine == "" {
		t.Fatalf("SKILL.md missing description frontmatter line")
	}
	if n := len([]rune(descLine)); n <= 0 || n >= 1024 {
		t.Fatalf("SKILL.md description length %d must be in (0, 1024)", n)
	}
	for _, marker := range []string{"(EN)", "(中文)", "(日本語)", "(한국어)", "(ES)", "(FR)", "(DE)", "(PT)", "(RU)", ".pdb", ".map", "Steam"} {
		if !strings.Contains(descLine, marker) {
			t.Fatalf("SKILL.md description missing expected trigger marker %q", marker)
		}
	}
}

func TestSetupAIDryRunApplyBackupPreservationAndIdempotency(t *testing.T) {
	home := t.TempDir()
	fakeGRG := filepath.Join(home, "bin", "grg.exe")

	// Seed realistic existing AI client dirs + user configs with pre-existing MCP servers
	for _, d := range []string{".claude", ".cursor", ".codex", ".agents"} {
		if err := os.MkdirAll(filepath.Join(home, d), 0o755); err != nil {
			t.Fatal(err)
		}
	}

	claudeOrig := "{\n  \"theme\": \"dark\",\n  \"mcpServers\": {\n    \"user-custom\": {\n      \"command\": \"npx\",\n      \"args\": [\"-y\", \"demo-mcp\"]\n    }\n  }\n}\n"
	cursorOrig := "{\n  \"mcpServers\": {\n    \"context7\": {\n      \"command\": \"node\",\n      \"args\": [\"c7.js\"]\n    }\n  }\n}\n"
	agentsOrig := "{\n  \"mcpServers\": {\n    \"existing-agent-mcp\": {\n      \"command\": \"python\",\n      \"args\": [\"-m\", \"srv\"]\n    }\n  }\n}\n"
	codexOrig := "# User Codex config\nmodel = \"gpt-5\"\n\n[mcp_servers.context7]\ncommand = \"npx\"\nargs = [\"-y\", \"@upstash/context7-mcp\"]\n"

	claudeCfg := filepath.Join(home, ".claude.json")
	cursorCfg := filepath.Join(home, ".cursor", "mcp.json")
	agentsCfg := filepath.Join(home, ".agents", "mcp.json")
	codexCfg := filepath.Join(home, ".codex", "config.toml")

	if err := os.WriteFile(claudeCfg, []byte(claudeOrig), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(cursorCfg, []byte(cursorOrig), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(agentsCfg, []byte(agentsOrig), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(codexCfg, []byte(codexOrig), 0o644); err != nil {
		t.Fatal(err)
	}

	beforeDry := snapshotDir(t, home)

	// 1) Default dry-run touches 0 files and detects all 4 clients
	dryRes, err := setupai.Run(setupai.Options{
		Client:    "all",
		HomeDir:   home,
		Apply:     false,
		GRGBinary: fakeGRG,
	})
	if err != nil {
		t.Fatalf("dry-run failed: %v", err)
	}
	if dryRes.Status != "PREVIEW" || dryRes.Mode != "dry-run" || dryRes.FilesTouched != 0 || dryRes.DetectedCount != 4 {
		t.Fatalf("unexpected dry-run result: %+v", dryRes)
	}
	afterDry := snapshotDir(t, home)
	if len(beforeDry) != len(afterDry) {
		t.Fatalf("dry-run modified file count: before=%d after=%d", len(beforeDry), len(afterDry))
	}
	for k, v := range beforeDry {
		if !bytes.Equal(v, afterDry[k]) {
			t.Fatalf("dry-run modified file %s", k)
		}
	}

	// 2) Explicit --apply installs multilingual SKILL.md + merges JSON/TOML + creates .bak backups
	applyRes, err := setupai.Run(setupai.Options{
		Client:    "all",
		HomeDir:   home,
		Apply:     true,
		GRGBinary: fakeGRG,
	})
	if err != nil {
		t.Fatalf("apply failed: %v", err)
	}
	if applyRes.Status != "APPLIED" || applyRes.AppliedCount != 4 || len(applyRes.BackupsCreated) != 4 {
		t.Fatalf("unexpected apply result: %+v", applyRes)
	}

	// Verify all 4 .bak backups exist and match original pre-edit bytes identically
	expectedOriginals := map[string]string{
		claudeCfg: claudeOrig,
		cursorCfg: cursorOrig,
		agentsCfg: agentsOrig,
		codexCfg:  codexOrig,
	}
	for _, c := range applyRes.Clients {
		if c.Status != "INSTALLED" || c.BackupPath == "" || !strings.HasSuffix(c.BackupPath, ".bak") {
			t.Fatalf("expected INSTALLED with .bak backup for %s, got %+v", c.Client, c)
		}
		bakBytes, err := os.ReadFile(c.BackupPath)
		if err != nil {
			t.Fatalf("read backup %s: %v", c.BackupPath, err)
		}
		if string(bakBytes) != expectedOriginals[c.MCPConfigPath] {
			t.Fatalf("backup %s does not match original content", c.BackupPath)
		}
		// Verify multilingual SKILL.md installed in each client's skills/game-release-guard/
		installedSkill, err := os.ReadFile(filepath.Join(c.SkillDir, "SKILL.md"))
		if err != nil {
			t.Fatalf("missing installed SKILL.md for %s: %v", c.Client, err)
		}
		if !strings.Contains(string(installedSkill), "(日本語)") || !strings.Contains(string(installedSkill), "(RU)") {
			t.Fatalf("installed SKILL.md for %s missing multilingual triggers", c.Client)
		}
	}

	// Verify JSON configs preserve existing settings & user MCP servers AND add game-release-guard
	verifyJSON := func(path, existingServerKey string, checkTheme bool) {
		t.Helper()
		b, err := os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
		var obj map[string]any
		if err := json.Unmarshal(b, &obj); err != nil {
			t.Fatalf("invalid merged JSON %s: %v", path, err)
		}
		if checkTheme && obj["theme"] != "dark" {
			t.Fatalf("lost top-level theme setting in %s", path)
		}
		srvs, ok := obj["mcpServers"].(map[string]any)
		if !ok {
			t.Fatalf("missing mcpServers object in %s", path)
		}
		if _, ok := srvs[existingServerKey]; !ok {
			t.Fatalf("lost existing MCP server %q in %s", existingServerKey, path)
		}
		grgEntry, ok := srvs["game-release-guard"].(map[string]any)
		if !ok || grgEntry["command"] != applyRes.GRGCommand {
			t.Fatalf("invalid game-release-guard entry in %s: %#v", path, grgEntry)
		}
	}
	verifyJSON(claudeCfg, "user-custom", true)
	verifyJSON(cursorCfg, "context7", false)
	verifyJSON(agentsCfg, "existing-agent-mcp", false)

	// Verify Codex TOML preserves comments, model, existing [mcp_servers.context7], and adds game-release-guard
	codexAfter, err := os.ReadFile(codexCfg)
	if err != nil {
		t.Fatal(err)
	}
	codexStr := string(codexAfter)
	for _, want := range []string{
		"# User Codex config",
		`model = "gpt-5"`,
		"[mcp_servers.context7]",
		"[mcp_servers.game-release-guard]",
		`args = ["mcp"]`,
	} {
		if !strings.Contains(codexStr, want) {
			t.Fatalf("merged Codex config.toml missing %q:\n%s", want, codexStr)
		}
	}

	// 3) Re-running --apply is 100% idempotent (0 files touched, 0 new backups, byte-identical configs)
	snapAfterFirst := snapshotDir(t, home)
	applyRes2, err := setupai.Run(setupai.Options{
		Client:    "all",
		HomeDir:   home,
		Apply:     true,
		GRGBinary: fakeGRG,
	})
	if err != nil {
		t.Fatalf("second apply failed: %v", err)
	}
	if applyRes2.Status != "APPLIED" || applyRes2.FilesTouched != 0 || len(applyRes2.BackupsCreated) != 0 {
		t.Fatalf("expected idempotent 0-write second apply, got: %+v", applyRes2)
	}
	for _, c := range applyRes2.Clients {
		if c.Status != "UNCHANGED" || c.ConfigAction != "unchanged" {
			t.Fatalf("expected UNCHANGED on second apply for %s, got %+v", c.Client, c)
		}
	}
	snapAfterSecond := snapshotDir(t, home)
	if len(snapAfterFirst) != len(snapAfterSecond) {
		t.Fatalf("second apply changed file count: first=%d second=%d", len(snapAfterFirst), len(snapAfterSecond))
	}
	for k, v := range snapAfterFirst {
		if !bytes.Equal(v, snapAfterSecond[k]) {
			t.Fatalf("second apply changed file %s", k)
		}
	}
}

func TestSetupAIEdgeCases(t *testing.T) {
	// Empty home with --client all touches 0 files even with Apply: true
	emptyHome := t.TempDir()
	res, err := setupai.Run(setupai.Options{
		Client:    "all",
		HomeDir:   emptyHome,
		Apply:     true,
		GRGBinary: filepath.Join(emptyHome, "grg"),
	})
	if err != nil {
		t.Fatal(err)
	}
	if res.Status != "NO_CLIENTS_DETECTED" || res.FilesTouched != 0 || res.AppliedCount != 0 {
		t.Fatalf("expected NO_CLIENTS_DETECTED with 0 writes, got %+v", res)
	}

	// Explicit --client codex updates existing [mcp_servers.game-release-guard] without duplicating table
	codexHome := t.TempDir()
	codexDir := filepath.Join(codexHome, ".codex")
	_ = os.MkdirAll(codexDir, 0o755)
	oldToml := "[mcp_servers.game-release-guard]\ncommand = \"/old/grg\"\nargs = [\"mcp\"]\nstartup_timeout_sec = 30\n\n[mcp_servers.other]\ncommand = \"other\"\n"
	codexPath := filepath.Join(codexDir, "config.toml")
	_ = os.WriteFile(codexPath, []byte(oldToml), 0o644)

	newBin := filepath.Join(codexHome, "new", "grg.exe")
	res2, err := setupai.Run(setupai.Options{
		Client:    "codex",
		HomeDir:   codexHome,
		Apply:     true,
		GRGBinary: newBin,
	})
	if err != nil {
		t.Fatal(err)
	}
	if res2.Status != "APPLIED" || len(res2.BackupsCreated) != 1 {
		t.Fatalf("unexpected codex update result: %+v", res2)
	}
	updatedToml, _ := os.ReadFile(codexPath)
	s := string(updatedToml)
	if strings.Count(s, "[mcp_servers.game-release-guard]") != 1 {
		t.Fatalf("duplicated codex section:\n%s", s)
	}
	if !strings.Contains(s, "startup_timeout_sec = 30") || !strings.Contains(s, "[mcp_servers.other]") {
		t.Fatalf("lost preserved codex keys/sections:\n%s", s)
	}
	if strings.Contains(s, "/old/grg") {
		t.Fatalf("old command still present in codex config:\n%s", s)
	}

	// Corrupt JSON fails closed and preserves original corrupt file untouched
	badHome := t.TempDir()
	_ = os.MkdirAll(filepath.Join(badHome, ".cursor"), 0o755)
	badCfg := filepath.Join(badHome, ".cursor", "mcp.json")
	_ = os.WriteFile(badCfg, []byte("{not valid json"), 0o644)
	resBad, err := setupai.Run(setupai.Options{
		Client:    "cursor",
		HomeDir:   badHome,
		Apply:     true,
		GRGBinary: newBin,
	})
	if err != nil {
		t.Fatal(err)
	}
	if resBad.Status != "PARTIAL_ERROR" || resBad.Clients[0].Status != "ERROR" {
		t.Fatalf("expected fail-closed PARTIAL_ERROR on corrupt JSON, got %+v", resBad)
	}
	stillBad, _ := os.ReadFile(badCfg)
	if string(stillBad) != "{not valid json" {
		t.Fatalf("corrupt JSON was overwritten!")
	}

	// Windows UTF-8 BOM in existing JSON config is handled cleanly
	bomHome := t.TempDir()
	_ = os.MkdirAll(filepath.Join(bomHome, ".cursor"), 0o755)
	bomCfg := filepath.Join(bomHome, ".cursor", "mcp.json")
	bomBytes := append([]byte{0xEF, 0xBB, 0xBF}, []byte(`{"mcpServers":{"keep":{"command":"node","args":["k.js"]}}}`)...)
	_ = os.WriteFile(bomCfg, bomBytes, 0o644)
	resBom, err := setupai.Run(setupai.Options{
		Client:    "cursor",
		HomeDir:   bomHome,
		Apply:     true,
		GRGBinary: newBin,
	})
	if err != nil {
		t.Fatal(err)
	}
	if resBom.Status != "APPLIED" || len(resBom.BackupsCreated) != 1 {
		t.Fatalf("expected UTF-8 BOM JSON to merge cleanly, got %+v", resBom)
	}
}
