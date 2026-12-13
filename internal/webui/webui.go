// Package webui serves an embedded, zero-dependency local web dashboard on
// 127.0.0.1 with a per-session random CSRF token so any Windows/macOS/Linux
// user can run Game Release Guard visually without Python or tkinter.
package webui

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"os/exec"
	"runtime"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/mcp"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/setupai"
)

//go:embed index.html
var pageHTML string

func openBrowser(url string) {
	var cmd *exec.Cmd
	switch runtime.GOOS {
	case "windows":
		cmd = exec.Command("cmd", "/c", "start", "", url)
	case "darwin":
		cmd = exec.Command("open", url)
	default:
		cmd = exec.Command("xdg-open", url)
	}
	_ = cmd.Start()
}

// NewHandler builds the loopback-only HTTP handler with CSRF token protection
// and strict offline Content-Security-Policy headers.
func NewHandler(token string) http.Handler {
	return NewHandlerWithUpdateURL(token, "")
}

// NewHandlerWithUpdateURL builds the loopback-only HTTP handler with an optional
// update API URL override (used for deterministic local testing; empty uses official GitHub Releases API).
func NewHandlerWithUpdateURL(token, updateAPIURL string) http.Handler {
	rendered := strings.ReplaceAll(pageHTML, "{{VERSION}}", guard.Version)
	rendered = strings.ReplaceAll(rendered, "{{TOKEN}}", token)

	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("X-Frame-Options", "DENY")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Content-Security-Policy", "default-src 'self' 'unsafe-inline'")
		_, _ = w.Write([]byte(rendered))
	})
	mux.HandleFunc("/api/tool", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.Header.Get("X-GRG-Token") != token {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		var req struct {
			Name      string         `json:"name"`
			Arguments map[string]any `json:"arguments"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, "bad json", http.StatusBadRequest)
			return
		}
		payload, isErr := mcp.ExecuteTool(req.Name, req.Arguments)
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		if isErr {
			w.WriteHeader(http.StatusBadRequest)
		}
		_ = json.NewEncoder(w).Encode(payload)
	})
	mux.HandleFunc("/api/update-check", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.Header.Get("X-GRG-Token") != token {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		res := guard.CheckForUpdate(guard.Version, updateAPIURL)
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		_ = json.NewEncoder(w).Encode(res)
	})
	mux.HandleFunc("/api/patch-check", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.Header.Get("X-GRG-Token") != token {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		var req struct {
			Target   string `json:"target"`
			Baseline string `json:"baseline"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, "bad json", http.StatusBadRequest)
			return
		}
		res, err := guard.PatchCheck(strings.TrimSpace(req.Target), strings.TrimSpace(req.Baseline))
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		if err != nil {
			w.WriteHeader(http.StatusBadRequest)
			_ = json.NewEncoder(w).Encode(map[string]any{"status": "ERROR", "error": err.Error()})
			return
		}
		_ = json.NewEncoder(w).Encode(res)
	})
	mux.HandleFunc("/api/demo-check", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.Header.Get("X-GRG-Token") != token {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		var req struct {
			Build            string `json:"build"`
			Allowlist        string `json:"allowlist"`
			StrictHash       bool   `json:"strict_hash"`
			PreviewAllowlist bool   `json:"preview_allowlist"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, "bad json", http.StatusBadRequest)
			return
		}
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		buildDir := strings.TrimSpace(req.Build)
		allowPath := strings.TrimSpace(req.Allowlist)
		if req.PreviewAllowlist {
			if allowPath != "" {
				w.WriteHeader(http.StatusBadRequest)
				_ = json.NewEncoder(w).Encode(map[string]any{"status": "ERROR", "error": "Specify either allowlist or preview_allowlist, not both."})
				return
			}
			res, err := guard.PreviewDemoAllowlist(buildDir)
			if err != nil {
				w.WriteHeader(http.StatusBadRequest)
				_ = json.NewEncoder(w).Encode(map[string]any{"status": "ERROR", "error": err.Error()})
				return
			}
			_ = json.NewEncoder(w).Encode(res)
			return
		}
		res, err := guard.DemoCheck(buildDir, allowPath, req.StrictHash)
		if err != nil {
			w.WriteHeader(http.StatusBadRequest)
			_ = json.NewEncoder(w).Encode(map[string]any{"status": "ERROR", "error": err.Error()})
			return
		}
		_ = json.NewEncoder(w).Encode(res)
	})
	mux.HandleFunc("/api/setup-ai", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.Header.Get("X-GRG-Token") != token {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		var req struct {
			Client  string `json:"client"`
			Home    string `json:"home"`
			Apply   bool   `json:"apply"`
			Confirm bool   `json:"confirm"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, "bad json", http.StatusBadRequest)
			return
		}
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		if req.Apply && !req.Confirm {
			w.WriteHeader(http.StatusBadRequest)
			_ = json.NewEncoder(w).Encode(map[string]any{
				"status": "CONFIRMATION_REQUIRED",
				"error":  "Explicit confirmation (confirm: true) is required before installing Skill files or modifying local MCP configs.",
			})
			return
		}
		res, err := setupai.Run(setupai.Options{
			Client:  strings.TrimSpace(req.Client),
			HomeDir: strings.TrimSpace(req.Home),
			Apply:   req.Apply,
		})
		if err != nil {
			w.WriteHeader(http.StatusBadRequest)
			_ = json.NewEncoder(w).Encode(map[string]any{"status": "ERROR", "error": err.Error()})
			return
		}
		if res.Status == "PARTIAL_ERROR" {
			w.WriteHeader(http.StatusBadRequest)
		}
		_ = json.NewEncoder(w).Encode(res)
	})
	return mux
}

// Serve launches the loopback-only local Web UI on an ephemeral port and optionally opens the browser.
func Serve(open bool) error {
	return ServeWithAddr("127.0.0.1:0", open)
}

// ServeWithAddr launches the loopback-only local Web UI on the requested loopback address.
func ServeWithAddr(addr string, open bool) error {
	target := strings.TrimSpace(addr)
	if target == "" {
		target = "127.0.0.1:0"
	}
	host, _, err := net.SplitHostPort(target)
	if err != nil {
		return guard.NewError("Invalid --listen address (expected 127.0.0.1:<port> or [::1]:<port>).")
	}
	ip := net.ParseIP(host)
	if host != "localhost" && (ip == nil || !ip.IsLoopback()) {
		return guard.NewError("Refusing non-loopback --listen address; local Web UI only binds to 127.0.0.1 / localhost / [::1].")
	}
	ln, err := net.Listen("tcp", target)
	if err != nil {
		return err
	}
	token := guard.RandomHex(24)
	url := "http://" + ln.Addr().String()
	fmt.Printf("Game Release Guard UI listening on %s (press Ctrl+C to stop)\n", url)
	if open {
		openBrowser(url)
	}
	return http.Serve(ln, NewHandler(token))
}
