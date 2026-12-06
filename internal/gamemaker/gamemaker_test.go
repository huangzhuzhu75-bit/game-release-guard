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
}
