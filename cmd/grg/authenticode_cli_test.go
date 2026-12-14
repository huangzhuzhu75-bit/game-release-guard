package main

import (
	"encoding/binary"
	"os"
	"path/filepath"
	"testing"
)

func makeCLISyntheticPE(signed bool) []byte {
	const peOff = 0x80
	const optSize = 240
	const numDirOff = 108
	const secDirOff = 144
	certOff := (peOff + 24 + optSize + 7) &^ 7
	buf := make([]byte, certOff)
	buf[0], buf[1] = 'M', 'Z'
	binary.LittleEndian.PutUint32(buf[0x3C:0x40], uint32(peOff))
	copy(buf[peOff:peOff+4], []byte{'P', 'E', 0, 0})
	binary.LittleEndian.PutUint16(buf[peOff+20:peOff+22], uint16(optSize))
	opt := buf[peOff+24 : peOff+24+optSize]
	binary.LittleEndian.PutUint16(opt[0:2], 0x020B)
	binary.LittleEndian.PutUint32(opt[numDirOff:numDirOff+4], 16)
	if signed {
		cert := make([]byte, 32)
		binary.LittleEndian.PutUint32(cert[0:4], uint32(len(cert)))
		binary.LittleEndian.PutUint16(cert[4:6], 0x0200)
		binary.LittleEndian.PutUint16(cert[6:8], 0x0002)
		copy(cert[8:], []byte("SYNTHETIC-PLACEHOLDER-00"))
		binary.LittleEndian.PutUint32(opt[secDirOff:secDirOff+4], uint32(certOff))
		binary.LittleEndian.PutUint32(opt[secDirOff+4:secDirOff+8], uint32(len(cert)))
		buf = append(buf, cert...)
	}
	return buf
}

func TestCLIAuditAndEngineScansFailOnWarningsAuthenticode(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	// Unity project + unsigned vs signed builds
	uproj := filepath.Join(tmp, "u6")
	_ = os.MkdirAll(filepath.Join(uproj, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(uproj, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(uproj, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)

	unsignedDir := filepath.Join(tmp, "build_unsigned")
	_ = os.MkdirAll(filepath.Join(unsignedDir, "Game_Data", "il2cpp_data", "Metadata"), 0o755)
	_ = os.WriteFile(filepath.Join(unsignedDir, "Game.exe"), makeCLISyntheticPE(false), 0o644)
	_ = os.WriteFile(filepath.Join(unsignedDir, "GameAssembly.dll"), makeCLISyntheticPE(false), 0o644)
	_ = os.WriteFile(filepath.Join(unsignedDir, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), []byte("meta"), 0o644)

	signedDir := filepath.Join(tmp, "build_signed")
	_ = os.MkdirAll(filepath.Join(signedDir, "Game_Data", "il2cpp_data", "Metadata"), 0o755)
	_ = os.WriteFile(filepath.Join(signedDir, "Game.exe"), makeCLISyntheticPE(true), 0o644)
	_ = os.WriteFile(filepath.Join(signedDir, "GameAssembly.dll"), makeCLISyntheticPE(true), 0o644)
	_ = os.WriteFile(filepath.Join(signedDir, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), []byte("meta"), 0o644)

	// Default audit on unsigned PE -> exit 0 (warn only)
	if code := run([]string{"audit", uproj, "--build", unsignedDir, "--json"}); code != 0 {
		t.Fatalf("expected default exit 0 on unsigned PE build, got %d", code)
	}
	// --fail-on-warnings on unsigned PE -> exit 2 (BLOCKED)
	if code := run([]string{"audit", uproj, "--build", unsignedDir, "--fail-on-warnings", "--json"}); code != 2 {
		t.Fatalf("expected exit 2 with --fail-on-warnings on unsigned PE build, got %d", code)
	}
	// --fail-on-warnings on signed PE -> exit 0 (0 warnings)
	if code := run([]string{"audit", uproj, "--build", signedDir, "--fail-on-warnings", "--json"}); code != 0 {
		t.Fatalf("expected exit 0 with --fail-on-warnings on signed PE build, got %d", code)
	}

	// Cocos scan --fail-on-warnings on unsigned vs signed
	cproj := filepath.Join(tmp, "cocos")
	_ = os.MkdirAll(filepath.Join(cproj, "assets"), 0o755)
	_ = os.WriteFile(filepath.Join(cproj, "package.json"), []byte(`{"name":"demo","creator":{"version":"3.8.5"}}`), 0o644)
	if code := run([]string{"cocos", "scan", cproj, "--build", unsignedDir}); code != 0 {
		t.Fatalf("expected default exit 0 on cocos unsigned build, got %d", code)
	}
	if code := run([]string{"cocos", "scan", cproj, "--build", unsignedDir, "--fail-on-warnings"}); code != 2 {
		t.Fatalf("expected exit 2 on cocos unsigned build with --fail-on-warnings, got %d", code)
	}
	if code := run([]string{"cocos", "scan", cproj, "--build", signedDir, "--fail-on-warnings"}); code != 0 {
		t.Fatalf("expected exit 0 on cocos signed build with --fail-on-warnings, got %d", code)
	}

	// GameMaker scan --fail-on-warnings on unsigned vs signed
	gmproj := filepath.Join(tmp, "gm")
	_ = os.MkdirAll(filepath.Join(gmproj, "scripts"), 0o755)
	_ = os.WriteFile(filepath.Join(gmproj, "Demo.yyp"), []byte(`{"name":"Demo","MetaData":{"IDEVersion":"2024.11.0",},}`), 0o644)
	if code := run([]string{"gamemaker", "scan", gmproj, "--build", unsignedDir}); code != 0 {
		t.Fatalf("expected default exit 0 on gamemaker unsigned build, got %d", code)
	}
	if code := run([]string{"gamemaker", "scan", gmproj, "--build", unsignedDir, "--fail-on-warnings"}); code != 2 {
		t.Fatalf("expected exit 2 on gamemaker unsigned build with --fail-on-warnings, got %d", code)
	}
	if code := run([]string{"gamemaker", "scan", gmproj, "--build", signedDir, "--fail-on-warnings"}); code != 0 {
		t.Fatalf("expected exit 0 on gamemaker signed build with --fail-on-warnings, got %d", code)
	}

	// Godot scan --build --fail-on-warnings on unsigned vs signed
	gproj := filepath.Join(tmp, "godot")
	_ = os.MkdirAll(gproj, 0o755)
	_ = os.WriteFile(filepath.Join(gproj, "project.godot"), []byte("config_version=5\n"), 0o644)
	_ = os.WriteFile(filepath.Join(gproj, "main.gd"), []byte("extends Node\n"), 0o644)
	if code := run([]string{"godot", "scan", gproj, "--build", unsignedDir}); code != 0 {
		t.Fatalf("expected default exit 0 on godot unsigned build, got %d", code)
	}
	if code := run([]string{"godot", "scan", gproj, "--build", unsignedDir, "--fail-on-warnings"}); code != 2 {
		t.Fatalf("expected exit 2 on godot unsigned build with --fail-on-warnings, got %d", code)
	}
	if code := run([]string{"godot", "scan", gproj, "--build", signedDir, "--fail-on-warnings"}); code != 0 {
		t.Fatalf("expected exit 0 on godot signed build with --fail-on-warnings, got %d", code)
	}
}
