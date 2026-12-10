package advanced

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

func TestSecurityInspectHighEntropyParityAcrossCSGDGML(t *testing.T) {
	tmp := t.TempDir()
	proj := filepath.Join(tmp, "unity_poly")
	if err := os.MkdirAll(filepath.Join(proj, "Assets", "Scripts"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(proj, "ProjectSettings"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(proj, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	// Neutral synthetic high-entropy sample (zero vendor prefixes!) + low-entropy control
	synthHigh := "grg_sample_9xK2mP7qR4tV8wZ1bN5cF3hJ6yL0dS"
	synthLow := "aaaaaaaaaaaaaaaaaaaaaaaaaaaa"

	_ = os.WriteFile(filepath.Join(proj, "Assets", "Scripts", "Auth.cs"),
		[]byte("public class Auth {\n  string a = \""+synthHigh+"\";\n  string b = \""+synthLow+"\";\n}\n"), 0o644)
	_ = os.WriteFile(filepath.Join(proj, "Assets", "Scripts", "auth.gd"),
		[]byte("extends Node\nvar a = \""+synthHigh+"\"\nvar b = \""+synthLow+"\"\n"), 0o644)
	_ = os.WriteFile(filepath.Join(proj, "Assets", "Scripts", "auth.gml"),
		[]byte("// gml sample\nvar a = \""+synthHigh+"\";\nvar b = \""+synthLow+"\";\n"), 0o644)

	p, err := guard.DetectProject(proj)
	if err != nil {
		t.Fatalf("DetectProject failed: %v", err)
	}
	res, err := SecurityInspect(p)
	if err != nil {
		t.Fatalf("SecurityInspect failed: %v", err)
	}

	raw, _ := json.Marshal(res)
	if strings.Contains(string(raw), synthHigh) {
		t.Fatalf("high-entropy literal value must be redacted from report")
	}

	var locs []string
	for _, f := range res["findings"].([]map[string]any) {
		if f["id"] == "HIGH_ENTROPY_LITERAL" {
			ev := f["evidence"].([]map[string]any)[0]
			locs = append(locs, ev["path"].(string)+":"+string(rune('0'+ev["line"].(int))))
		}
	}
	sort.Strings(locs)
	want := []string{
		"Assets/Scripts/Auth.cs:2",
		"Assets/Scripts/auth.gd:2",
		"Assets/Scripts/auth.gml:2",
	}
	if strings.Join(locs, ",") != strings.Join(want, ",") {
		t.Fatalf("expected 3 high-entropy locations %v, got %v", want, locs)
	}
	recon := res["recon_exposure"].(map[string]any)
	if got := recon["secret_and_entropy_hits"].(int); got != 3 {
		t.Fatalf("expected secret_and_entropy_hits=3, got %d", got)
	}

	// Verify required extension set coverage
	requiredExts := []string{
		".cs", ".gd", ".gml", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
		".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".xml", ".env",
		".py", ".lua", ".cpp", ".h", ".hpp", ".txt", ".gdshader", ".shader",
	}
	for _, ext := range requiredExts {
		if !secTextExts[ext] {
			t.Fatalf("missing required extension %q in secTextExts", ext)
		}
	}
}
