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
}
