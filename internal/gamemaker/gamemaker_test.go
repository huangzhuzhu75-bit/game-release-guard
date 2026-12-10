package gamemaker

import (
	"bytes"
	"encoding/binary"
	"os"
	"path/filepath"
	"testing"
)

func buildFakeIFF(chunks []struct {
	tag  string
	body []byte
}) []byte {
	var body bytes.Buffer
	for _, c := range chunks {
		body.WriteString(c.tag)
		_ = binary.Write(&body, binary.LittleEndian, uint32(len(c.body)))
		body.Write(c.body)
	}
	var out bytes.Buffer
	out.WriteString("FORM")
	_ = binary.Write(&out, binary.LittleEndian, uint32(body.Len()))
	out.Write(body.Bytes())
	return out.Bytes()
}

func TestGameMakerScanYYPVMYYCAndLeaks(t *testing.T) {
	tmp := t.TempDir()
	proj := filepath.Join(tmp, "gm_proj")
	_ = os.MkdirAll(filepath.Join(proj, "scripts", "scr_player"), 0o755)
	_ = os.MkdirAll(filepath.Join(proj, "datafiles"), 0o755)

	// .yyp with trailing commas (standard GameMaker format)
	yyp := `{
  "name": "RidgeRunnerGM",
  "MetaData": {
    "IDEVersion": "2024.11.0.179",
  },
  "resources": [
    {"id":{"name":"scr_player","path":"scripts/scr_player/scr_player.yy",}},
  ],
  "IncludedFiles": [
    {"name":"readme.txt",},
  ],
}`
	_ = os.WriteFile(filepath.Join(proj, "RidgeRunnerGM.yyp"), []byte(yyp), 0o644)
	_ = os.WriteFile(filepath.Join(proj, "scripts", "scr_player", "scr_player.gml"), []byte("if (debug_mode) { show_debug_overlay(true); }\nvar ok = code_is_compiled();\n"), 0o644)
	_ = os.WriteFile(filepath.Join(proj, "datafiles", "readme.txt"), []byte("hello"), 0o644)

	// 1. VM build (data.win has non-empty CODE chunk)
	vmBuild := filepath.Join(tmp, "build_vm")
	_ = os.MkdirAll(vmBuild, 0o755)
	_ = os.WriteFile(filepath.Join(vmBuild, "RidgeRunnerGM.exe"), []byte("MZ"), 0o644)
	vmData := buildFakeIFF([]struct {
		tag  string
		body []byte
	}{
		{"GEN8", make([]byte, 32)},
		{"CODE", make([]byte, 256)},
	})
	_ = os.WriteFile(filepath.Join(vmBuild, "data.win"), vmData, 0o644)

	resVM, err := Scan(proj, vmBuild)
	if err != nil {
		t.Fatalf("VM Scan failed: %v", err)
	}
	if resVM["status"] != "SCANNED" || resVM["ide_version"] != "2024.11.0.179" {
		t.Fatalf("unexpected VM scan header: %#v", resVM)
	}
	baVM := resVM["build_audit"].(map[string]any)
	if baVM["runtime_hint"] != "vm_bytecode_present" {
		t.Fatalf("expected vm_bytecode_present, got %#v", baVM["runtime_hint"])
	}

	// 2. YYC build (data.win has GEN8 and no CODE bytecode) + leaked .pdb => BLOCKED
	yycBuild := filepath.Join(tmp, "build_yyc")
	_ = os.MkdirAll(yycBuild, 0o755)
	yycData := buildFakeIFF([]struct {
		tag  string
		body []byte
	}{
		{"GEN8", make([]byte, 32)},
	})
	_ = os.WriteFile(filepath.Join(yycBuild, "data.win"), yycData, 0o644)
	_ = os.WriteFile(filepath.Join(yycBuild, "RidgeRunnerGM.pdb"), []byte("PDB"), 0o644)

	resYYC, err := Scan(filepath.Join(proj, "RidgeRunnerGM.yyp"), yycBuild)
	if err != nil {
		t.Fatalf("YYC Scan failed: %v", err)
	}
	if resYYC["status"] != "BLOCKED" {
		t.Fatalf("expected BLOCKED due to .pdb leak, got %#v", resYYC["status"])
	}
	baYYC := resYYC["build_audit"].(map[string]any)
	if baYYC["runtime_hint"] != "yyc_no_code_chunk" {
		t.Fatalf("expected yyc_no_code_chunk, got %#v", baYYC["runtime_hint"])
	}

	// 3. Risky Included File (.env) in datafiles/ => BLOCKED
	_ = os.WriteFile(filepath.Join(proj, "datafiles", ".env"), []byte("API_KEY=secret123456"), 0o644)
	resEnv, err := Scan(proj, "")
	if err != nil {
		t.Fatalf("env Scan failed: %v", err)
	}
	if resEnv["status"] != "BLOCKED" {
		t.Fatalf("expected BLOCKED for datafiles/.env, got %#v", resEnv["status"])
	}

	// 4. Overlapping build directory MUST fail closed
	if _, err := Scan(proj, filepath.Join(proj, "datafiles")); err == nil {
		t.Fatalf("expected error on overlapping build dir")
	}

	// 5. Truncated data.win with oversized chunk header & .AppImage executable detection
	truncBuild := filepath.Join(tmp, "build_trunc")
	_ = os.MkdirAll(truncBuild, 0o755)
	_ = os.WriteFile(filepath.Join(truncBuild, "RidgeRunnerGM.AppImage"), []byte("ELF"), 0o644)
	var bad bytes.Buffer
	bad.WriteString("FORM")
	_ = binary.Write(&bad, binary.LittleEndian, uint32(999999))
	bad.WriteString("CODE")
	_ = binary.Write(&bad, binary.LittleEndian, uint32(500000))
	_ = os.WriteFile(filepath.Join(truncBuild, "game.unx"), bad.Bytes(), 0o644)

	// Remove .env added in step 3 so clean scan succeeds on build check
	_ = os.Remove(filepath.Join(proj, "datafiles", ".env"))
	resTrunc, err := Scan(proj, truncBuild)
	if err != nil {
		t.Fatalf("truncated Scan failed: %v", err)
	}
	baTrunc := resTrunc["build_audit"].(map[string]any)
	exes := baTrunc["executables"].([]string)
	if len(exes) != 1 || exes[0] != "RidgeRunnerGM.AppImage" {
		t.Fatalf("expected .AppImage detected, got %#v", exes)
	}
	dws := baTrunc["data_containers"].([]dataWinSummary)
	if len(dws) != 1 || !dws[0].Truncated || len(dws[0].ChunkSizes) != 0 {
		t.Fatalf("expected truncated chunk rejected cleanly, got %#v", dws)
	}
}

func TestGameMakerSingleClassControlsAndSixFileMixedHygieneParity(t *testing.T) {
	tmp := t.TempDir()
	proj := filepath.Join(tmp, "gm_proj")
	_ = os.MkdirAll(filepath.Join(proj, "scripts"), 0o755)
	_ = os.WriteFile(filepath.Join(proj, "Parity.yyp"), []byte(`{"name":"Parity","MetaData":{"IDEVersion":"2024.11.0",},}`), 0o644)
	_ = os.WriteFile(filepath.Join(proj, "scripts", "ok.gml"), []byte("var a = 1;\n"), 0o644)

	type tc struct {
		name      string
		rel       string
		content   string
		wantRisk  int
		wantSymMp int
	}
	controls := []tc{
		{"pdb", "game.pdb", "PDB", 1, 1},
		{"dsym", "Game.app.dSYM/Contents/Resources/DWARF/Game", "DSYM", 1, 1},
		{"inline_map", "bundle.js", "console.log(1);\n//# sourceMappingURL=data:application/json;base64,e30=\n", 1, 1},
		{"external_map", "bundle.js.map", "{}", 1, 1},
		{"dotenv", ".env", "KEY=123\n", 1, 0},
		{"private_key", "signing.pem", "PEM", 1, 0},
		{"git", ".git/config", "[core]\n", 1, 0},
	}
	for _, c := range controls {
		bdir := filepath.Join(tmp, "ctrl_"+c.name)
		full := filepath.Join(bdir, filepath.FromSlash(c.rel))
		_ = os.MkdirAll(filepath.Dir(full), 0o755)
		_ = os.WriteFile(full, []byte(c.content), 0o644)
		res, err := Scan(proj, bdir)
		if err != nil {
			t.Fatalf("control %s failed: %v", c.name, err)
		}
		recon := res["recon_exposure"].(map[string]any)
		if recon["hygiene_leaks"].(int) != c.wantRisk || recon["symbol_and_sourcemap_leaks"].(int) != c.wantSymMp {
			t.Fatalf("control %s: got hygiene=%d sym=%d, want %d/%d",
				c.name, recon["hygiene_leaks"].(int), recon["symbol_and_sourcemap_leaks"].(int), c.wantRisk, c.wantSymMp)
		}
	}

	mixed := filepath.Join(tmp, "mixed_6")
	for _, c := range controls[:6] {
		full := filepath.Join(mixed, filepath.FromSlash(c.rel))
		_ = os.MkdirAll(filepath.Dir(full), 0o755)
		_ = os.WriteFile(full, []byte(c.content), 0o644)
	}
	resMix, err := Scan(proj, mixed)
	if err != nil {
		t.Fatalf("mixed scan failed: %v", err)
	}
	reconMix := resMix["recon_exposure"].(map[string]any)
	if reconMix["hygiene_leaks"].(int) != 6 || reconMix["symbol_and_sourcemap_leaks"].(int) != 4 {
		t.Fatalf("GameMaker mixed 6-file: got %d/%d, want 6/4", reconMix["hygiene_leaks"].(int), reconMix["symbol_and_sourcemap_leaks"].(int))
	}
}
