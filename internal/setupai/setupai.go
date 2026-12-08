// Package setupai implements the zero-dependency one-click `grg setup-ai`
// installer for local AI coding assistants (Claude Code, Cursor, Codex, and
// Antigravity/OpenClaw via ~/.agents). It defaults to a 100% read-only dry-run
// preview and only writes when Apply is explicitly enabled, creating timestamped
// .bak backups before updating any existing JSON or TOML configuration.
package setupai

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
	"github.com/huangzhuzhu75-bit/game-release-guard/skills"
)

const (
	// MCPServerKey is the single server entry name managed by Game Release Guard.
	MCPServerKey = "game-release-guard"
	// SkillFolderName is the installed skill directory name under <client>/skills/.
	SkillFolderName = "game-release-guard"
)

// Options configures a `grg setup-ai` preview or apply run.
type Options struct {
	Client    string // "all" (default), "claude", "cursor", "codex", "agents"
	HomeDir   string // Optional override for user home directory (for testing/isolation)
	Apply     bool   // Default false: 100% read-only dry-run preview touching 0 files
	GRGBinary string // Optional override for resolved grg executable path
}

// ClientPlan describes detection, target paths, and apply outcomes for one AI client.
type ClientPlan struct {
	Client              string `json:"client"`
	DisplayName         string `json:"display_name"`
	Detected            bool   `json:"detected"`
	ClientDir           string `json:"client_dir"`
	SkillDir            string `json:"skill_dir"`
	SkillFilesCount     int    `json:"skill_files_count"`
	MCPConfigPath       string `json:"mcp_config_path"`
	MCPConfigFormat     string `json:"mcp_config_format"`
	MCPConfigExists     bool   `json:"mcp_config_exists"`
	MCPServerKey        string `json:"mcp_server_key"`
	PlannedAction       string `json:"planned_action"`
	Status              string `json:"status"`
	Applied             bool   `json:"applied"`
	SkillInstalledFiles int    `json:"skill_installed_files,omitempty"`
	ConfigAction        string `json:"config_action,omitempty"`
	BackupPath          string `json:"backup_path,omitempty"`
	Error               string `json:"error,omitempty"`
}

// Result is the structured response for both CLI `--json` and WebUI `/api/setup-ai`.
type Result struct {
	Status         string       `json:"status"`
	Mode           string       `json:"mode"`
	ClientFilter   string       `json:"client_filter"`
	HomeDir        string       `json:"home_dir"`
	GRGCommand     string       `json:"grg_command"`
	GRGArgs        []string     `json:"grg_args"`
	EmbeddedFiles  int          `json:"embedded_skill_files"`
	DetectedCount  int          `json:"detected_count"`
	AppliedCount   int          `json:"applied_count"`
	FilesTouched   int          `json:"files_touched"`
	BackupsCreated []string     `json:"backups_created"`
	Clients        []ClientPlan `json:"clients"`
	Summary        string       `json:"summary"`
}

type clientSpec struct {
	id          string
	displayName string
	dirRel      string
	configRel   string
	format      string
	altDetect   string
}

var supportedClients = []clientSpec{
	{
		id:          "claude",
		displayName: "Claude Code",
		dirRel:      ".claude",
		configRel:   ".claude.json",
		format:      "json",
		altDetect:   ".claude.json",
	},
	{
		id:          "cursor",
		displayName: "Cursor",
		dirRel:      ".cursor",
		configRel:   filepath.Join(".cursor", "mcp.json"),
		format:      "json",
	},
	{
		id:          "codex",
		displayName: "OpenAI Codex",
		dirRel:      ".codex",
		configRel:   filepath.Join(".codex", "config.toml"),
		format:      "toml",
	},
	{
		id:          "agents",
		displayName: "Antigravity / OpenClaw (~/.agents)",
		dirRel:      ".agents",
		configRel:   filepath.Join(".agents", "mcp.json"),
		format:      "json",
	},
}

// NormalizeClient validates and normalizes the --client selector.
func NormalizeClient(raw string) (string, error) {
	c := strings.ToLower(strings.TrimSpace(raw))
	if c == "" {
		return "all", nil
	}
	switch c {
	case "all", "claude", "cursor", "codex", "agents":
		return c, nil
	default:
		return "", guard.NewError(fmt.Sprintf("Invalid --client %q (expected all, claude, cursor, codex, or agents).", raw))
	}
}

func resolveHomeDir(override string) (string, error) {
	if strings.TrimSpace(override) != "" {
		return filepath.Abs(strings.TrimSpace(override))
	}
	h, err := os.UserHomeDir()
	if err != nil || strings.TrimSpace(h) == "" {
		return "", guard.NewError("Unable to resolve user home directory; pass --home <dir> explicitly.")
	}
	return filepath.Abs(h)
}

func resolveGRGBinary(override string) (string, error) {
	if strings.TrimSpace(override) != "" {
		return filepath.Abs(strings.TrimSpace(override))
	}
	exe, err := os.Executable()
	if err != nil {
		return "", err
	}
	if resolved, err := filepath.EvalSymlinks(exe); err == nil && resolved != "" {
		exe = resolved
	}
	return filepath.Abs(exe)
}

func pathExists(p string) bool {
	_, err := os.Stat(p)
	return err == nil
}

func dirExists(p string) bool {
	info, err := os.Stat(p)
	return err == nil && info.IsDir()
}

// Run executes either a 100% read-only dry-run preview (Apply == false) or an
// explicit Skill + local offline stdio MCP installation (Apply == true).
func Run(opts Options) (*Result, error) {
	clientFilter, err := NormalizeClient(opts.Client)
	if err != nil {
		return nil, err
	}
	homeDir, err := resolveHomeDir(opts.HomeDir)
	if err != nil {
		return nil, err
	}
	grgCmd, err := resolveGRGBinary(opts.GRGBinary)
	if err != nil {
		return nil, err
	}
	relPaths, err := skills.RelativePaths()
	if err != nil {
		return nil, err
	}

	mode := "dry-run"
	if opts.Apply {
		mode = "apply"
	}

	res := &Result{
		Status:         "PREVIEW",
		Mode:           mode,
		ClientFilter:   clientFilter,
		HomeDir:        homeDir,
		GRGCommand:     grgCmd,
		GRGArgs:        []string{"mcp"},
		EmbeddedFiles:  len(relPaths),
		BackupsCreated: []string{},
		Clients:        make([]ClientPlan, 0, len(supportedClients)),
	}

	var anyErr bool
	for _, spec := range supportedClients {
		if clientFilter != "all" && spec.id != clientFilter {
			continue
		}
		clientDir := filepath.Join(homeDir, spec.dirRel)
		skillDir := filepath.Join(clientDir, "skills", SkillFolderName)
		cfgPath := filepath.Join(homeDir, spec.configRel)
		detected := dirExists(clientDir)
		if !detected && spec.altDetect != "" {
			detected = pathExists(filepath.Join(homeDir, spec.altDetect))
		}
		if detected {
			res.DetectedCount++
		}
		cfgExists := pathExists(cfgPath)

		shouldInstall := detected || clientFilter != "all"
		planned := "skip_not_detected"
		if shouldInstall {
			planned = "install"
		}

		plan := ClientPlan{
			Client:          spec.id,
			DisplayName:     spec.displayName,
			Detected:        detected,
			ClientDir:       clientDir,
			SkillDir:        skillDir,
			SkillFilesCount: len(relPaths),
			MCPConfigPath:   cfgPath,
			MCPConfigFormat: spec.format,
			MCPConfigExists: cfgExists,
			MCPServerKey:    MCPServerKey,
			PlannedAction:   planned,
			Status:          "PREVIEW",
			ConfigAction:    "preview",
		}

		if !opts.Apply {
			if !shouldInstall {
				plan.Status = "SKIPPED"
				plan.ConfigAction = "skipped"
			}
			res.Clients = append(res.Clients, plan)
			continue
		}

		if !shouldInstall {
			plan.Status = "SKIPPED"
			plan.ConfigAction = "skipped"
			res.Clients = append(res.Clients, plan)
			continue
		}

		// Explicit Apply: install embedded Skill files + merge local offline stdio MCP entry.
		writtenSkillFiles, err := installEmbeddedSkill(skillDir, relPaths)
		if err != nil {
			plan.Status = "ERROR"
			plan.Error = err.Error()
			anyErr = true
			res.Clients = append(res.Clients, plan)
			continue
		}
		plan.SkillInstalledFiles = len(relPaths)
		res.FilesTouched += writtenSkillFiles

		cfgAction, backupPath, err := applyMCPConfig(cfgPath, spec.format, grgCmd)
		if err != nil {
			plan.Status = "ERROR"
			plan.Error = err.Error()
			anyErr = true
			res.Clients = append(res.Clients, plan)
			continue
		}
		plan.ConfigAction = cfgAction
		plan.BackupPath = backupPath
		if backupPath != "" {
			res.BackupsCreated = append(res.BackupsCreated, backupPath)
			res.FilesTouched++
		}
		if cfgAction == "created" || cfgAction == "updated" {
			res.FilesTouched++
		}
		plan.Applied = true
		if writtenSkillFiles == 0 && cfgAction == "unchanged" {
			plan.Status = "UNCHANGED"
		} else {
			plan.Status = "INSTALLED"
		}
		res.AppliedCount++
		res.Clients = append(res.Clients, plan)
	}

	if !opts.Apply {
		if clientFilter == "all" && res.DetectedCount == 0 {
			res.Status = "NO_CLIENTS_DETECTED"
			res.Summary = fmt.Sprintf("Dry-run preview (0 files touched): no local AI client directories found under %s. Pass --client claude|cursor|codex|agents --apply to target one explicitly.", homeDir)
		} else {
			res.Status = "PREVIEW"
			res.Summary = fmt.Sprintf("Dry-run preview (0 files touched): detected %d local AI client(s) under %s. Re-run with --apply to install the %d-file embedded Skill and merge local offline stdio MCP.", res.DetectedCount, homeDir, res.EmbeddedFiles)
		}
		return res, nil
	}

	if anyErr {
		res.Status = "PARTIAL_ERROR"
		res.Summary = fmt.Sprintf("Applied to %d client(s) with errors; %d backup(s) created.", res.AppliedCount, len(res.BackupsCreated))
		return res, nil
	}
	if res.AppliedCount == 0 {
		res.Status = "NO_CLIENTS_DETECTED"
		res.Summary = fmt.Sprintf("No local AI client directories detected under %s (0 files touched). Pass --client claude|cursor|codex|agents --apply to install for a specific client.", homeDir)
		return res, nil
	}
	res.Status = "APPLIED"
	res.Summary = fmt.Sprintf("Installed embedded %d-file Skill and local offline stdio MCP for %d client(s) (%d backup(s) created).", res.EmbeddedFiles, res.AppliedCount, len(res.BackupsCreated))
	return res, nil
}

func installEmbeddedSkill(skillDir string, relPaths []string) (int, error) {
	if err := os.MkdirAll(skillDir, 0o755); err != nil {
		return 0, fmt.Errorf("create skill dir %s: %w", skillDir, err)
	}
	written := 0
	for _, rel := range relPaths {
		embedPath := skills.CanonicalRoot + "/" + rel
		data, err := fs.ReadFile(skills.EmbeddedFS, embedPath)
		if err != nil {
			return written, fmt.Errorf("read embedded skill %s: %w", embedPath, err)
		}
		dst := filepath.Join(skillDir, filepath.FromSlash(rel))
		if existing, err := os.ReadFile(dst); err == nil && bytes.Equal(existing, data) {
			continue
		}
		if err := writeFileAtomic(dst, data, 0o644); err != nil {
			return written, fmt.Errorf("write skill file %s: %w", dst, err)
		}
		written++
	}
	return written, nil
}

func applyMCPConfig(cfgPath, format, grgCmd string) (action string, backupPath string, err error) {
	var existing []byte
	existed := false
	perm := os.FileMode(0o644)
	if info, statErr := os.Stat(cfgPath); statErr == nil {
		existed = true
		if info.Mode().Perm() != 0 {
			perm = info.Mode().Perm()
		}
		existing, err = os.ReadFile(cfgPath)
		if err != nil {
			return "", "", fmt.Errorf("read existing config %s: %w", cfgPath, err)
		}
	} else if !os.IsNotExist(statErr) {
		return "", "", statErr
	}

	var updated []byte
	var changed bool
	switch format {
	case "json":
		updated, changed, err = MergeJSONMCPConfig(existing, grgCmd)
	case "toml":
		updated, changed, err = MergeTOMLMCPConfig(existing, grgCmd)
	default:
		return "", "", fmt.Errorf("unsupported config format %q", format)
	}
	if err != nil {
		return "", "", fmt.Errorf("merge %s: %w", cfgPath, err)
	}
	if existed && !changed {
		return "unchanged", "", nil
	}

	if existed {
		backupPath, err = createTimestampedBackup(cfgPath, existing, perm)
		if err != nil {
			return "", "", fmt.Errorf("create backup for %s: %w", cfgPath, err)
		}
	}

	if err := writeFileAtomic(cfgPath, updated, perm); err != nil {
		return "", backupPath, fmt.Errorf("write config %s: %w", cfgPath, err)
	}
	if existed {
		return "updated", backupPath, nil
	}
	return "created", "", nil
}

func createTimestampedBackup(targetPath string, content []byte, perm os.FileMode) (string, error) {
	ts := time.Now().Format("20060102-150405")
	base := fmt.Sprintf("%s.%s.bak", targetPath, ts)
	candidate := base
	for i := 1; pathExists(candidate); i++ {
		candidate = fmt.Sprintf("%s.%s-%d.bak", targetPath, ts, i)
	}
	if err := writeFileAtomic(candidate, content, perm); err != nil {
		return "", err
	}
	return candidate, nil
}

func writeFileAtomic(targetPath string, data []byte, perm os.FileMode) error {
	dir := filepath.Dir(targetPath)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	tmp, err := os.CreateTemp(dir, ".grg-setupai-*.tmp")
	if err != nil {
		return err
	}
	tmpPath := tmp.Name()
	cleanup := func() { _ = os.Remove(tmpPath) }
	if _, err := tmp.Write(data); err != nil {
		_ = tmp.Close()
		cleanup()
		return err
	}
	if err := tmp.Sync(); err != nil {
		_ = tmp.Close()
		cleanup()
		return err
	}
	if err := tmp.Close(); err != nil {
		cleanup()
		return err
	}
	_ = os.Chmod(tmpPath, perm)
	if err := os.Rename(tmpPath, targetPath); err != nil {
		cleanup()
		return err
	}
	return nil
}

// MergeJSONMCPConfig safely merges only mcpServers["game-release-guard"] into
// an existing JSON object while preserving 100% of other top-level settings and
// existing user MCP servers. Leading UTF-8 BOM bytes (common on Windows) are
// tolerated cleanly.
func MergeJSONMCPConfig(existing []byte, grgCmd string) ([]byte, bool, error) {
	root := map[string]any{}
	trimmed := bytes.TrimSpace(bytes.TrimPrefix(existing, []byte{0xEF, 0xBB, 0xBF}))
	if len(trimmed) > 0 {
		if err := json.Unmarshal(trimmed, &root); err != nil {
			return nil, false, fmt.Errorf("existing JSON config is invalid: %w", err)
		}
		if root == nil {
			root = map[string]any{}
		}
	}

	var servers map[string]any
	if rawServers, ok := root["mcpServers"]; ok && rawServers != nil {
		cast, ok := rawServers.(map[string]any)
		if !ok {
			return nil, false, fmt.Errorf("existing JSON config has non-object mcpServers field")
		}
		servers = cast
	} else {
		servers = map[string]any{}
	}

	// Idempotency check: if existing entry already matches exact command + args, skip write.
	if cur, ok := servers[MCPServerKey].(map[string]any); ok && len(cur) == 2 {
		if cmdVal, ok := cur["command"].(string); ok && cmdVal == grgCmd {
			if rawArgs, ok := cur["args"].([]any); ok && len(rawArgs) == 1 {
				if a0, ok := rawArgs[0].(string); ok && a0 == "mcp" {
					return existing, false, nil
				}
			}
		}
	}

	servers[MCPServerKey] = map[string]any{
		"command": grgCmd,
		"args":    []string{"mcp"},
	}
	root["mcpServers"] = servers

	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	enc.SetIndent("", "  ")
	if err := enc.Encode(root); err != nil {
		return nil, false, err
	}
	return buf.Bytes(), true, nil
}

func escapeTOMLBasicString(s string) string {
	var b strings.Builder
	b.Grow(len(s) + 8)
	for _, r := range s {
		switch r {
		case '\\':
			b.WriteString(`\\`)
		case '"':
			b.WriteString(`\"`)
		case '\n':
			b.WriteString(`\n`)
		case '\r':
			b.WriteString(`\r`)
		case '\t':
			b.WriteString(`\t`)
		default:
			b.WriteRune(r)
		}
	}
	return b.String()
}

func stripTOMLComment(line string) string {
	inDouble := false
	inSingle := false
	escaped := false
	for i := 0; i < len(line); i++ {
		c := line[i]
		if escaped {
			escaped = false
			continue
		}
		if inDouble {
			if c == '\\' {
				escaped = true
			} else if c == '"' {
				inDouble = false
			}
			continue
		}
		if inSingle {
			if c == '\'' {
				inSingle = false
			}
			continue
		}
		if c == '"' {
			inDouble = true
		} else if c == '\'' {
			inSingle = true
		} else if c == '#' {
			return line[:i]
		}
	}
	return line
}

func isGRGTOMLHeader(line string) bool {
	s := strings.TrimSpace(stripTOMLComment(line))
	return s == "[mcp_servers.game-release-guard]" ||
		s == `[mcp_servers."game-release-guard"]` ||
		s == `[mcp_servers.'game-release-guard']`
}

func isTOMLTableHeader(line string) bool {
	s := strings.TrimSpace(stripTOMLComment(line))
	return strings.HasPrefix(s, "[") && strings.HasSuffix(s, "]")
}

func tomlKeyName(line string) string {
	s := strings.TrimSpace(stripTOMLComment(line))
	if s == "" || strings.HasPrefix(s, "[") {
		return ""
	}
	eq := strings.IndexByte(s, '=')
	if eq <= 0 {
		return ""
	}
	return strings.TrimSpace(s[:eq])
}

// MergeTOMLMCPConfig safely appends or updates [mcp_servers.game-release-guard]
// in Codex config.toml without clobbering any existing sections, keys, or comments.
func MergeTOMLMCPConfig(existing []byte, grgCmd string) ([]byte, bool, error) {
	cleaned := bytes.TrimPrefix(existing, []byte{0xEF, 0xBB, 0xBF})
	eol := "\n"
	if bytes.Contains(cleaned, []byte("\r\n")) {
		eol = "\r\n"
	}
	cmdLine := fmt.Sprintf(`command = "%s"`, escapeTOMLBasicString(grgCmd))
	argsLine := `args = ["mcp"]`

	normalized := strings.ReplaceAll(string(cleaned), "\r\n", "\n")
	if strings.TrimSpace(normalized) == "" {
		out := strings.Join([]string{
			"[mcp_servers.game-release-guard]",
			cmdLine,
			argsLine,
		}, eol) + eol
		return []byte(out), true, nil
	}

	rawLines := strings.Split(strings.TrimSuffix(normalized, "\n"), "\n")
	headerIdx := -1
	for i, line := range rawLines {
		if isGRGTOMLHeader(line) {
			headerIdx = i
			break
		}
	}

	if headerIdx >= 0 {
		endIdx := len(rawLines)
		for i := headerIdx + 1; i < len(rawLines); i++ {
			if isTOMLTableHeader(rawLines[i]) {
				endIdx = i
				break
			}
		}

		// Preserve any extra keys/comments in the section while updating command & args.
		var extraLines []string
		skippingMultiLineArgs := false
		for i := headerIdx + 1; i < endIdx; i++ {
			line := rawLines[i]
			if skippingMultiLineArgs {
				if strings.Contains(stripTOMLComment(line), "]") {
					skippingMultiLineArgs = false
				}
				continue
			}
			k := tomlKeyName(line)
			if k == "command" {
				continue
			}
			if k == "args" {
				valPart := ""
				if eq := strings.IndexByte(stripTOMLComment(line), '='); eq >= 0 {
					valPart = stripTOMLComment(line)[eq+1:]
				}
				if strings.Contains(valPart, "[") && !strings.Contains(valPart, "]") {
					skippingMultiLineArgs = true
				}
				continue
			}
			extraLines = append(extraLines, line)
		}

		// Separate trailing blank lines that visually precede the next section.
		var trailingBlanks []string
		for len(extraLines) > 0 && strings.TrimSpace(extraLines[len(extraLines)-1]) == "" {
			trailingBlanks = append([]string{extraLines[len(extraLines)-1]}, trailingBlanks...)
			extraLines = extraLines[:len(extraLines)-1]
		}

		var rebuilt []string
		rebuilt = append(rebuilt, rawLines[:headerIdx]...)
		rebuilt = append(rebuilt, rawLines[headerIdx], cmdLine, argsLine)
		rebuilt = append(rebuilt, extraLines...)
		rebuilt = append(rebuilt, trailingBlanks...)
		rebuilt = append(rebuilt, rawLines[endIdx:]...)

		out := []byte(strings.Join(rebuilt, eol) + eol)
		if bytes.Equal(out, existing) {
			return existing, false, nil
		}
		return out, true, nil
	}

	// Not found: append cleanly at the end without touching existing lines.
	for len(rawLines) > 0 && strings.TrimSpace(rawLines[len(rawLines)-1]) == "" {
		rawLines = rawLines[:len(rawLines)-1]
	}
	rawLines = append(rawLines, "", "[mcp_servers.game-release-guard]", cmdLine, argsLine)
	out := []byte(strings.Join(rawLines, eol) + eol)
	return out, true, nil
}

// FormatText renders a concise human-readable CLI report.
func FormatText(res *Result) string {
	var b strings.Builder
	fmt.Fprintf(&b, "Game Release Guard %s - AI Assistant Setup (%s)\n", guard.Version, res.Mode)
	fmt.Fprintf(&b, "Home:        %s\n", res.HomeDir)
	fmt.Fprintf(&b, "GRG command: %s %s\n", res.GRGCommand, strings.Join(res.GRGArgs, " "))
	fmt.Fprintf(&b, "Skill files: %d embedded files\n\n", res.EmbeddedFiles)

	for _, c := range res.Clients {
		det := "not detected"
		if c.Detected {
			det = "detected"
		}
		fmt.Fprintf(&b, "[%s] %s (%s) -> %s\n", c.Client, c.DisplayName, det, c.Status)
		fmt.Fprintf(&b, "  Skill dir:  %s\n", c.SkillDir)
		fmt.Fprintf(&b, "  MCP config: %s (%s, exists=%v, action=%s)\n", c.MCPConfigPath, c.MCPConfigFormat, c.MCPConfigExists, c.ConfigAction)
		if c.BackupPath != "" {
			fmt.Fprintf(&b, "  Backup:     %s\n", c.BackupPath)
		}
		if c.Error != "" {
			fmt.Fprintf(&b, "  Error:      %s\n", c.Error)
		}
	}
	fmt.Fprintf(&b, "\nSummary: %s\n", res.Summary)
	return b.String()
}
