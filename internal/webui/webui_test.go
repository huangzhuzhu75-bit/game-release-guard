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
	if !strings.Contains(html, `id="btn-update-check"`) || !strings.Contains(html, `id="update-badge"`) ||
		!strings.Contains(html, "Check Updates") || !strings.Contains(html, "Patch Diff") {
		t.Fatalf("rendered HTML missing opt-in Check Updates button or Patch Diff controls")
	}
	if !strings.Contains(html, `data-tab="setup_ai"`) || !strings.Contains(html, "AI Setup") || !strings.Contains(html, "Preview Detected AI Tools") || !strings.Contains(html, "Install Skill & Local MCP") {
		t.Fatalf("rendered HTML missing v0.8.5 AI Setup workspace controls")
	}
	if !strings.Contains(html, `data-tab="demo_scope"`) || !strings.Contains(html, "Demo Scope Guard") || !strings.Contains(html, "试玩包防漏检") || !strings.Contains(html, "Allowlist Preview") {
		t.Fatalf("rendered HTML missing v0.8.8 Demo Scope Guard workspace controls")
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

func TestWebUIUpdateCheckAndPatchCheckEndpoints(t *testing.T) {
	const token = "test-csrf-v085-token-abcdef"
	mockAPI := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"tag_name": "v0.9.0",
			"html_url": "https://github.com/huangzhuzhu75-bit/game-release-guard/releases/tag/v0.9.0",
			"assets":   []any{},
		})
	}))
	defer mockAPI.Close()

	srv := httptest.NewServer(NewHandlerWithUpdateURL(token, mockAPI.URL))
	defer srv.Close()

	// CSRF enforced on /api/update-check, /api/patch-check, /api/demo-check, and /api/setup-ai
	for _, ep := range []string{"/api/update-check", "/api/patch-check", "/api/demo-check", "/api/setup-ai"} {
		rNoTok, err := http.Post(srv.URL+ep, "application/json", strings.NewReader(`{}`))
		if err != nil {
			t.Fatal(err)
		}
		_ = rNoTok.Body.Close()
		if rNoTok.StatusCode != http.StatusForbidden {
			t.Fatalf("expected 403 without CSRF token on %s, got %d", ep, rNoTok.StatusCode)
		}
	}

	// Opt-in /api/update-check -> UPDATE_AVAILABLE
	uReq, _ := http.NewRequest(http.MethodPost, srv.URL+"/api/update-check", strings.NewReader(`{}`))
	uReq.Header.Set("Content-Type", "application/json")
	uReq.Header.Set("X-GRG-Token", token)
	uResp, err := http.DefaultClient.Do(uReq)
	if err != nil {
		t.Fatal(err)
	}
	uBytes, _ := io.ReadAll(uResp.Body)
	_ = uResp.Body.Close()
	if uResp.StatusCode != http.StatusOK || !strings.Contains(string(uBytes), `"status":"UPDATE_AVAILABLE"`) {
		t.Fatalf("expected UPDATE_AVAILABLE from /api/update-check, got %d: %s", uResp.StatusCode, string(uBytes))
	}

	// Offline /api/patch-check -> BLOCKED with leaked .pdb, then PATCH_DETECTED when clean
	tmp := t.TempDir()
	b1 := filepath.Join(tmp, "v1")
	b2 := filepath.Join(tmp, "v2")
	_ = os.MkdirAll(b1, 0o755)
	_ = os.MkdirAll(b2, 0o755)
	_ = os.WriteFile(filepath.Join(b1, "Game.exe"), []byte("MZ-1"), 0o644)
	_ = os.WriteFile(filepath.Join(b2, "Game.exe"), []byte("MZ-2"), 0o644)
	_ = os.WriteFile(filepath.Join(b2, "Game.pdb"), []byte("SYM"), 0o644)

	pBody, _ := json.Marshal(map[string]string{"target": b2, "baseline": b1})
	pReq, _ := http.NewRequest(http.MethodPost, srv.URL+"/api/patch-check", bytes.NewReader(pBody))
	pReq.Header.Set("Content-Type", "application/json")
	pReq.Header.Set("X-GRG-Token", token)
	pResp, err := http.DefaultClient.Do(pReq)
	if err != nil {
		t.Fatal(err)
	}
	pBytes, _ := io.ReadAll(pResp.Body)
	_ = pResp.Body.Close()
	if pResp.StatusCode != http.StatusOK || !strings.Contains(string(pBytes), `"status":"BLOCKED"`) {
		t.Fatalf("expected BLOCKED from /api/patch-check, got %d: %s", pResp.StatusCode, string(pBytes))
	}

	_ = os.Remove(filepath.Join(b2, "Game.pdb"))
	pReq2, _ := http.NewRequest(http.MethodPost, srv.URL+"/api/patch-check", bytes.NewReader(pBody))
	pReq2.Header.Set("Content-Type", "application/json")
	pReq2.Header.Set("X-GRG-Token", token)
	pResp2, err := http.DefaultClient.Do(pReq2)
	if err != nil {
		t.Fatal(err)
	}
	pBytes2, _ := io.ReadAll(pResp2.Body)
	_ = pResp2.Body.Close()
	if pResp2.StatusCode != http.StatusOK || !strings.Contains(string(pBytes2), `"status":"PATCH_DETECTED"`) || !strings.Contains(string(pBytes2), `"blocking":0`) {
		t.Fatalf("expected clean PATCH_DETECTED from /api/patch-check, got %d: %s", pResp2.StatusCode, string(pBytes2))
	}
}

func TestWebUISetupAIEndpointPreviewConfirmAndApply(t *testing.T) {
	const token = "test-csrf-setupai-token-123456"
	srv := httptest.NewServer(NewHandler(token))
	defer srv.Close()

	home := t.TempDir()
	_ = os.MkdirAll(filepath.Join(home, ".cursor"), 0o755)
	_ = os.WriteFile(filepath.Join(home, ".cursor", "mcp.json"), []byte(`{"mcpServers":{"existing":{"command":"node","args":["x.js"]}}}`), 0o644)

	postJSON := func(body any) (*http.Response, []byte) {
		b, _ := json.Marshal(body)
		req, _ := http.NewRequest(http.MethodPost, srv.URL+"/api/setup-ai", bytes.NewReader(b))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("X-GRG-Token", token)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		out, _ := io.ReadAll(resp.Body)
		_ = resp.Body.Close()
		return resp, out
	}

	// 1) Read-only preview (apply: false) touches 0 files
	r1, b1 := postJSON(map[string]any{"client": "all", "home": home, "apply": false})
	if r1.StatusCode != http.StatusOK || !strings.Contains(string(b1), `"status":"PREVIEW"`) || !strings.Contains(string(b1), `"files_touched":0`) {
		t.Fatalf("expected read-only PREVIEW, got %d: %s", r1.StatusCode, string(b1))
	}

	// 2) Apply without confirm: true is rejected with 400 CONFIRMATION_REQUIRED
	r2, b2 := postJSON(map[string]any{"client": "all", "home": home, "apply": true, "confirm": false})
	if r2.StatusCode != http.StatusBadRequest || !strings.Contains(string(b2), `"CONFIRMATION_REQUIRED"`) {
		t.Fatalf("expected 400 CONFIRMATION_REQUIRED, got %d: %s", r2.StatusCode, string(b2))
	}

	// 3) Apply with confirm: true installs Skill + merges MCP + creates .bak backup
	r3, b3 := postJSON(map[string]any{"client": "all", "home": home, "apply": true, "confirm": true})
	if r3.StatusCode != http.StatusOK || !strings.Contains(string(b3), `"status":"APPLIED"`) || !strings.Contains(string(b3), `.bak`) {
		t.Fatalf("expected APPLIED with .bak backup, got %d: %s", r3.StatusCode, string(b3))
	}
}

func TestWebUIDemoCheckEndpoint(t *testing.T) {
	const token = "test-csrf-democheck-token-123456"
	srv := httptest.NewServer(NewHandler(token))
	defer srv.Close()

	tmp := t.TempDir()
	demoDir := filepath.Join(tmp, "demo_pkg")
	_ = os.MkdirAll(demoDir, 0o755)
	_ = os.WriteFile(filepath.Join(demoDir, "Game.exe"), []byte("MZ-DEMO"), 0o644)

	postDemo := func(body any) (*http.Response, []byte) {
		b, _ := json.Marshal(body)
		req, _ := http.NewRequest(http.MethodPost, srv.URL+"/api/demo-check", bytes.NewReader(b))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("X-GRG-Token", token)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		out, _ := io.ReadAll(resp.Body)
		_ = resp.Body.Close()
		return resp, out
	}

	// 1. Read-only allowlist preview
	r1, b1 := postDemo(map[string]any{"build": demoDir, "preview_allowlist": true})
	if r1.StatusCode != http.StatusOK || !strings.Contains(string(b1), `"status":"PREVIEW"`) || !strings.Contains(string(b1), `"mode":"demo-scope"`) {
		t.Fatalf("expected PREVIEW from /api/demo-check, got %d: %s", r1.StatusCode, string(b1))
	}

	// 2. Check clean vs leaked full-game scene
	allowPath := filepath.Join(tmp, "demo-allowlist.json")
	if _, err := guard.InitDemoAllowlist(demoDir, allowPath); err != nil {
		t.Fatal(err)
	}
	_ = os.WriteFile(filepath.Join(demoDir, "Level05_FinalBoss.unity"), []byte("boss"), 0o644)
	r2, b2 := postDemo(map[string]any{"build": demoDir, "allowlist": allowPath})
	if r2.StatusCode != http.StatusOK || !strings.Contains(string(b2), `"status":"BLOCKED"`) || !strings.Contains(string(b2), `DEMO_SCOPE_UNEXPECTED_FILE`) {
		t.Fatalf("expected BLOCKED from /api/demo-check, got %d: %s", r2.StatusCode, string(b2))
	}

	_ = os.Remove(filepath.Join(demoDir, "Level05_FinalBoss.unity"))
	r3, b3 := postDemo(map[string]any{"build": demoDir, "allowlist": allowPath, "strict_hash": true})
	if r3.StatusCode != http.StatusOK || !strings.Contains(string(b3), `"status":"CLEAN"`) {
		t.Fatalf("expected CLEAN from /api/demo-check, got %d: %s", r3.StatusCode, string(b3))
	}
}

func TestWebUIAuditInvalidPE(t *testing.T) {
	project, build := t.TempDir(), t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", t.TempDir())
	for _, dir := range []string{"Assets", "ProjectSettings"} {
		if err := os.Mkdir(filepath.Join(project, dir), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(project, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(build, "Game.exe"), []byte("NOT AN EXECUTABLE"), 0o600); err != nil {
		t.Fatal(err)
	}
	body, err := json.Marshal(map[string]any{
		"name": "grg_audit", "arguments": map[string]string{"project": project, "build": build},
	})
	if err != nil {
		t.Fatal(err)
	}
	req := httptest.NewRequest(http.MethodPost, "/api/tool", bytes.NewReader(body))
	req.Header.Set("X-GRG-Token", "test-only")
	rec := httptest.NewRecorder()
	NewHandler("test-only").ServeHTTP(rec, req)
	var result struct {
		Authenticode guard.AuthenticodeSummary
		Findings     []guard.Finding
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &result); err != nil {
		t.Fatal(err)
	}
	if rec.Code != http.StatusOK || result.Authenticode.InvalidCount != 1 || result.Authenticode.UnsignedCount != 0 {
		t.Fatalf("unexpected web audit %d: %+v", rec.Code, result.Authenticode)
	}
	for _, f := range result.Findings {
		if f.Category == "signing" && f.ID == guard.RuleWinPESignatureUnknown && f.Status == "warn" && strings.Contains(f.Detail, "file_too_small") {
			return
		}
	}
	t.Fatal("web audit did not flag invalid input for review")
}
