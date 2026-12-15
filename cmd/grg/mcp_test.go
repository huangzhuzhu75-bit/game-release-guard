package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// Exercise the CLI's actual flag parsing and stdio loop together.
func TestMCPReadOnly(t *testing.T) {
	if len(os.Args) >= 4 && os.Args[2] == "--" && os.Args[3] == "mcp" {
		os.Exit(run(os.Args[3:]))
	}
	dir := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(dir, "locks"))
	for path, data := range map[string]string{
		"project/ProjectSettings/ProjectVersion.txt": "m_EditorVersion: 6000.6.6f1\n",
		"project/Assets/Game.cs":                     "public class Game {}",
		"build/Game.exe":                             "NOT AN EXECUTABLE",
		"build/Game.pdb":                             "test",
	} {
		full := filepath.Join(dir, path)
		if err := os.MkdirAll(filepath.Dir(full), 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(full, []byte(data), 0644); err != nil {
			t.Fatal(err)
		}
	}
	var input bytes.Buffer
	fmt.Fprintln(&input, `{"jsonrpc":"2.0","id":1,"method":"tools/list"}`)
	call := func(id int, name string, args map[string]any) map[string]any {
		args["dry_run"], args["confirm"] = false, true
		return map[string]any{"jsonrpc": "2.0", "id": id, "method": "tools/call",
			"params": map[string]any{"name": name, "arguments": args, "readOnlyHint": true}}
	}
	backup := call(2, "grg_backup", map[string]any{"project": filepath.Join(dir, "project"), "backup_dir": filepath.Join(dir, "backups")})
	stage := call(3, "grg_stage", map[string]any{"build": filepath.Join(dir, "build"), "release": filepath.Join(dir, "release"), "symbols": filepath.Join(dir, "symbols")})
	enc := json.NewEncoder(&input)
	if err := enc.Encode(backup); err != nil {
		t.Fatal(err)
	}
	if err := enc.Encode([]any{stage, map[string]any{"jsonrpc": "2.0", "id": 4, "method": "ping"}}); err != nil {
		t.Fatal(err)
	}
	cli := func(args ...string) *exec.Cmd {
		cmd := exec.Command(os.Args[0], append([]string{"-test.run=^TestMCPReadOnly$", "--", "mcp"}, args...)...)
		cmd.Stdin = bytes.NewReader(input.Bytes())
		return cmd
	}
	out, err := cli("--readonly", "--lang", "en").Output()
	if err != nil {
		t.Fatal(err)
	}
	type reply struct {
		ID     int
		Result struct {
			Tools             []struct{ Name string }
			IsError           bool
			StructuredContent struct{ Error string }
		}
	}
	var list, direct reply
	var batch []reply
	dec := json.NewDecoder(bytes.NewReader(out))
	for _, dest := range []any{&list, &direct, &batch} {
		if err := dec.Decode(dest); err != nil {
			t.Fatal(err)
		}
	}
	if len(list.Result.Tools) != 13 {
		t.Errorf("got %d tools, want 13", len(list.Result.Tools))
	}
	for _, tool := range list.Result.Tools {
		if tool.Name == "grg_backup" || tool.Name == "grg_stage" {
			t.Errorf("advertised %s", tool.Name)
		}
	}
	if len(batch) != 2 || batch[1].ID != 4 || batch[1].Result.IsError {
		t.Fatalf("bad batch %v", batch)
	}
	for _, r := range []reply{direct, batch[0]} {
		if !r.Result.IsError || !strings.Contains(r.Result.StructuredContent.Error, "--readonly") {
			t.Errorf("call %d was not refused in read-only mode", r.ID)
		}
	}
	for _, flags := range [][]string{{"--read-only"}, {"--readonly=false"}, {"--lang", "--readonly"}, {"--readonly", "false"}} {
		if out, err := cli(flags...).Output(); err == nil || len(out) > 0 {
			t.Errorf("accepted malformed flags %v", flags)
		}
	}
	for _, name := range []string{"backups", "release", "symbols"} {
		if _, err := os.Stat(filepath.Join(dir, name)); !os.IsNotExist(err) {
			t.Errorf("unexpected output %s", name)
		}
	}
}
