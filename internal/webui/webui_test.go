package webui

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

func TestWebUISecurityHeadersCSRFAndGodotScan(t *testing.T) {
	const token = "test-csrf-token-0123456789abcdef"
	srv := httptest.NewServer(NewHandler(token))
	defer srv.Close()

	// 1) Root page renders studio console HTML with security headers, version, and token
	resp, err := http.Get(srv.URL + "/")
	if err != nil {
		t.Fatal(err)
	}
	body, _ := io.ReadAll(resp.Body)
	_ = resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("expected 200 on /, got %d", resp.StatusCode)
	}
	if resp.Header.Get("X-Frame-Options") != "DENY" {
		t.Fatalf("expected X-Frame-Options: DENY")
	}
	if !strings.Contains(resp.Header.Get("Content-Security-Policy"), "default-src 'self'") {
		t.Fatalf("missing strict offline CSP header")
	}
	html := string(body)
	if !strings.Contains(html, guard.Version) || !strings.Contains(html, token) {
		t.Fatalf("rendered HTML missing version or CSRF token")
	}
	if !strings.Contains(html, `id="prof-auto"`) || !strings.Contains(html, `id="prof-offline"`) || !strings.Contains(html, `id="prof-online"`) ||
		!strings.Contains(html, "Auto Detect") || !strings.Contains(html, "Single-Player / Offline") || !strings.Contains(html, "Multiplayer / With Server") {
		t.Fatalf("rendered HTML missing 3-way deployment profile switcher controls")
	}

	// Verify loopback-only enforcement on ServeWithAddr
	if err := ServeWithAddr("0.0.0.0:18080", false); err == nil {
		t.Fatalf("expected ServeWithAddr to reject non-loopback 0.0.0.0")
	}

	// 2) Unknown path returns 404
	r404, err := http.Get(srv.URL + "/does-not-exist")
	if err != nil {
		t.Fatal(err)
	}
	_ = r404.Body.Close()
	if r404.StatusCode != http.StatusNotFound {
		t.Fatalf("expected 404 on unknown path, got %d", r404.StatusCode)
	}

	// 3) POST /api/tool without CSRF token -> 403 Forbidden
	rNoTok, err := http.Post(srv.URL+"/api/tool", "application/json", strings.NewReader(`{"name":"grg_godot_scan","arguments":{}}`))
	if err != nil {
		t.Fatal(err)
	}
	_ = rNoTok.Body.Close()
	if rNoTok.StatusCode != http.StatusForbidden {
		t.Fatalf("expected 403 without CSRF token, got %d", rNoTok.StatusCode)
	}

	// 4) POST /api/tool with valid CSRF token scans a real temp Godot project
	tmp := t.TempDir()
	_ = os.WriteFile(filepath.Join(tmp, "project.godot"), []byte("config_version=5\n"), 0o644)
	_ = os.WriteFile(filepath.Join(tmp, "main.gd"), []byte("extends Node\nvar cfg = {\"gold\": 10}\n"), 0o644)
	reqBody, _ := json.Marshal(map[string]any{
		"name":      "grg_godot_scan",
		"arguments": map[string]any{"project": tmp},
	})
	req, _ := http.NewRequest(http.MethodPost, srv.URL+"/api/tool", bytes.NewReader(reqBody))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-GRG-Token", token)
	rOk, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	okBytes, _ := io.ReadAll(rOk.Body)
	_ = rOk.Body.Close()
	if rOk.StatusCode != http.StatusOK {
		t.Fatalf("expected 200 with valid CSRF token, got %d: %s", rOk.StatusCode, string(okBytes))
	}
	var parsed map[string]any
	if err := json.Unmarshal(okBytes, &parsed); err != nil {
		t.Fatalf("invalid JSON response: %v", err)
	}
	if parsed["script_count"] != float64(1) {
		t.Fatalf("expected script_count=1, got %#v", parsed)
	}

	// 5) POST /api/tool scans Cocos Creator and GameMaker projects cleanly
	cproj := filepath.Join(tmp, "cocos_demo")
	_ = os.MkdirAll(filepath.Join(cproj, "assets"), 0o755)
	_ = os.WriteFile(filepath.Join(cproj, "package.json"), []byte(`{"name":"demo","creator":{"version":"3.8.5"}}`), 0o644)
	_ = os.WriteFile(filepath.Join(cproj, "assets", "a.ts"), []byte("import { DEBUG } from 'cc/env';\n"), 0o644)
	cBody, _ := json.Marshal(map[string]any{"name": "grg_cocos_scan", "arguments": map[string]any{"project": cproj}})
	cReq, _ := http.NewRequest(http.MethodPost, srv.URL+"/api/tool", bytes.NewReader(cBody))
	cReq.Header.Set("Content-Type", "application/json")
	cReq.Header.Set("X-GRG-Token", token)
	cResp, err := http.DefaultClient.Do(cReq)
	if err != nil {
		t.Fatal(err)
	}
	cBytes, _ := io.ReadAll(cResp.Body)
	_ = cResp.Body.Close()
	if cResp.StatusCode != http.StatusOK || !strings.Contains(string(cBytes), `"creator_version":"3.8.5"`) {
		t.Fatalf("expected 200 Cocos scan, got %d: %s", cResp.StatusCode, string(cBytes))
	}

	gproj := filepath.Join(tmp, "gm_demo")
	_ = os.MkdirAll(filepath.Join(gproj, "scripts"), 0o755)
	_ = os.WriteFile(filepath.Join(gproj, "Demo.yyp"), []byte(`{"name":"Demo","MetaData":{"IDEVersion":"2024.11.0",},}`), 0o644)
	gBody, _ := json.Marshal(map[string]any{"name": "grg_gamemaker_scan", "arguments": map[string]any{"project": gproj}})
	gReq, _ := http.NewRequest(http.MethodPost, srv.URL+"/api/tool", bytes.NewReader(gBody))
	gReq.Header.Set("Content-Type", "application/json")
	gReq.Header.Set("X-GRG-Token", token)
	gResp, err := http.DefaultClient.Do(gReq)
	if err != nil {
		t.Fatal(err)
	}
	gBytes, _ := io.ReadAll(gResp.Body)
	_ = gResp.Body.Close()
	if gResp.StatusCode != http.StatusOK || !strings.Contains(string(gBytes), `"ide_version":"2024.11.0"`) {
		t.Fatalf("expected 200 GameMaker scan, got %d: %s", gResp.StatusCode, string(gBytes))
	}
}
