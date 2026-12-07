package cocos

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestCocosScanProjectAndBuildAudits(t *testing.T) {
	tmp := t.TempDir()
	proj := filepath.Join(tmp, "cocos_proj")
	if err := os.MkdirAll(filepath.Join(proj, "assets", "scripts"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(proj, "profiles", "v2", "packages"), 0o755); err != nil {
		t.Fatal(err)
	}
	// package.json has app version 1.0.0 AND creator.version 3.8.5 — must use creator.version!
	pkg := `{"name":"starlight","version":"1.0.0","creator":{"version":"3.8.5"}}`
	_ = os.WriteFile(filepath.Join(proj, "package.json"), []byte(pkg), 0o644)
	_ = os.WriteFile(filepath.Join(proj, "assets", "scripts", "main.ts"), []byte("import { DEBUG } from 'cc/env';\nif (DEBUG) { console.log('ok'); }\n"), 0o644)
	_ = os.WriteFile(filepath.Join(proj, "profiles", "v2", "packages", "windows.json"), []byte(`{"encryptJs":true,"xxteaKey":"super-secret-value-123"}`), 0o644)

	// Clean native build with .jsc and no leaks
	cleanBuild := filepath.Join(tmp, "build_clean")
	_ = os.MkdirAll(filepath.Join(cleanBuild, "src"), 0o755)
	_ = os.WriteFile(filepath.Join(cleanBuild, "game.exe"), []byte("MZ"), 0o644)
	_ = os.WriteFile(filepath.Join(cleanBuild, "src", "main.jsc"), []byte("JSC"), 0o644)
	_ = os.WriteFile(filepath.Join(cleanBuild, "src", "settings.json"), []byte(`{"debug":false}`), 0o644)

	res, err := Scan(proj, cleanBuild)
	if err != nil {
		t.Fatalf("clean Scan failed: %v", err)
	}
	if res["status"] != "SCANNED" {
		t.Fatalf("expected SCANNED, got %#v", res["status"])
	}
	if res["creator_version"] != "3.8.5" || res["version_line"] != "3.x" {
		t.Fatalf("wrong creator version detection: %v / %v", res["creator_version"], res["version_line"])
	}
	// Ensure xxteaKey literal is NEVER echoed into findings
	for _, f := range res["findings"].([]Finding) {
		if strings.Contains(f.Detail, "super-secret-value-123") {
			t.Fatalf("xxteaKey leaked into finding detail: %+v", f)
		}
	}
	ba := res["build_audit"].(map[string]any)
	if ba["platform_kind"] != "native" || ba["jsc_count"].(int) != 1 {
		t.Fatalf("unexpected build_audit: %#v", ba)
	}

	// Dirty build: script-backup leak + sourcemap + debug=true in settings.json => BLOCKED
	dirtyBuild := filepath.Join(tmp, "build_dirty")
	_ = os.MkdirAll(filepath.Join(dirtyBuild, "script-backup"), 0o755)
	_ = os.WriteFile(filepath.Join(dirtyBuild, "script-backup", "game.js"), []byte("console.log('raw');"), 0o644)
	_ = os.WriteFile(filepath.Join(dirtyBuild, "bundle.js.map"), []byte("{}"), 0o644)
	_ = os.WriteFile(filepath.Join(dirtyBuild, "settings.json"), []byte(`{"debug":true}`), 0o644)
	_ = os.WriteFile(filepath.Join(dirtyBuild, "index.html"), []byte("<html></html>"), 0o644)

	resDirty, err := Scan(proj, dirtyBuild)
	if err != nil {
		t.Fatalf("dirty Scan failed: %v", err)
	}
	if resDirty["status"] != "BLOCKED" || resDirty["automated_gate"] != "failed" {
		t.Fatalf("expected BLOCKED on dirty build, got %#v", resDirty)
	}
	seenIDs := map[string]bool{}
	for _, f := range resDirty["findings"].([]Finding) {
		seenIDs[f.ID] = true
	}
	for _, want := range []string{"COCOS_SCRIPT_BACKUP_LEAK", "COCOS_SOURCEMAP_LEAK", "COCOS_SETTINGS_DEBUG_TRUE", "COCOS_WEB_TARGET_BOUNDARY"} {
		if !seenIDs[want] {
			t.Fatalf("missing expected finding %s in %v", want, seenIDs)
		}
	}

	// Official Cocos default <project>/build/<target> and <project>/build MUST be allowed for read-only scan
	inProjBuild := filepath.Join(proj, "build", "web-desktop")
	_ = os.MkdirAll(inProjBuild, 0o755)
	_ = os.WriteFile(filepath.Join(inProjBuild, "index.html"), []byte("<html></html>"), 0o644)
	_ = os.WriteFile(filepath.Join(inProjBuild, "settings.json"), []byte(`{"debug":false}`), 0o644)
	resInProj, err := Scan(proj, inProjBuild)
	if err != nil || resInProj["status"] != "SCANNED" {
		t.Fatalf("expected <project>/build/web-desktop scan to succeed, got err=%v res=%#v", err, resInProj)
	}
	resBuildRoot, err := Scan(proj, filepath.Join(proj, "build"))
	if err != nil || resBuildRoot["status"] != "SCANNED" {
		t.Fatalf("expected <project>/build scan to succeed, got err=%v res=%#v", err, resBuildRoot)
	}

	// Disallowed overlapping paths MUST still fail closed
	_ = os.MkdirAll(filepath.Join(proj, "settings"), 0o755)
	_ = os.MkdirAll(filepath.Join(proj, "build2"), 0o755)
	for _, bad := range []string{proj, tmp, filepath.Join(proj, "assets"), filepath.Join(proj, "settings"), filepath.Join(proj, "profiles"), filepath.Join(proj, "build2")} {
		if _, err := Scan(proj, bad); err == nil {
			t.Fatalf("expected error for disallowed build path %s", bad)
		}
	}

	// Non-Cocos directory MUST fail closed
	other := filepath.Join(tmp, "not_cocos")
	_ = os.MkdirAll(filepath.Join(other, "assets"), 0o755)
	_ = os.WriteFile(filepath.Join(other, "package.json"), []byte(`{"name":"plain-node","version":"1.0.0"}`), 0o644)
	if _, err := DetectProject(other); err == nil {
		t.Fatalf("expected non-Cocos node package to be rejected")
	}
}
