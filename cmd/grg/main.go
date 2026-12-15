// Command grg is the zero-Python, single-binary cross-platform CLI, local MCP
// server, and embedded local Web UI for Game Release Guard.
package main

import (
	"encoding/hex"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/advanced"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/backup"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/cocos"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/gamemaker"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/godot"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/mcp"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/setupai"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/stage"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/webui"
)

func emitJSON(command, status string, result any, errMsg *string, code int) int {
	b, _ := json.MarshalIndent(map[string]any{
		"schema":       1,
		"tool_version": guard.Version,
		"command":      command,
		"status":       status,
		"result":       result,
		"error":        errMsg,
	}, "", "  ")
	fmt.Println(string(b))
	return code
}

func emitErr(command string, err error) int {
	msg := err.Error()
	return emitJSON(command, "ERROR", nil, &msg, 1)
}

func usage() {
	fmt.Printf(`Game Release Guard %s - Zero-Python Native Single Binary (Win / macOS / Linux)

Usage:
  grg <command> [options]

Core commands:
  setup-ai [--client all|claude|cursor|codex|agents] [--home <dir>] [--apply] [--json]
                              One-click local AI assistant setup (dry-run preview by default; --apply installs embedded Skill + local offline stdio MCP with .bak backups)
  mcp [--lang bilingual|zh|en] [--readonly] Run the local MCP stdio server (15 tools, 13 with --readonly)
  ui [--listen 127.0.0.1:0] [--no-open]
                              Launch the local loopback Web UI in your browser
  plan <project> [--encrypt-pak-index] [--profile auto|offline|online]
  audit <project> [--build <dir>] [--report-dir <dir>] [--profile auto|offline|online] [--fail-on-warnings]
  patch-check <new-dir> --baseline <prev-dir-or-manifest>
                              100%% offline SHA-256 build patch diff & leak regression check
  demo-check --build <dir> --allowlist <file> [--strict-hash] [--json]
  demo-check --init-allowlist <file> --build <dir> [--json]
                              100%% offline Demo-scope allowlist guard against unreleased full-game leaks
  update-check [--api-url <url>]
                              Opt-in self-update check against GitHub Releases (never runs on startup)
  apply <project> [--encrypt-pak-index] [--dry-run | --yes]
  rollback <project> [--dry-run | --yes]
  build-script <project> --tool <path> --output <dir> [--save <file.ps1>] [--dry-run | --yes]
  backup <project> [--backup-dir <dir>] [--dry-run | --yes]
  backup-verify <backup-dir>
  backup-restore <backup-dir> --output <new-dir> [--dry-run | --yes]
  stage <build> --release <dir> --symbols <dir> [--project <dir>] [--dry-run | --yes]

Advanced & engine commands:
  advanced security-inspect <project>
  advanced unity-inspect <project> --build <dir>
  advanced integrity-create <build> --build-id <id> --output <file> [--yes]
  advanced integrity-verify <build> --manifest <file> --build-id <id> --expected-manifest-sha256 <hex>
  advanced unreal-plan <project> --config <policy.json>
  advanced asset-plan <project> --config <policy.json>
  godot scan <project> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]
  godot plan <project> --work <dir> --editor <path> --template <path> --project-id <id> --build-id <id> [--signing-key-version <n>] [...]
  godot build <project> --work <dir> --editor <path> --template <path> --project-id <id> --build-id <id> --approve-plan <sha256> [--signing-key-version <n>] [...]
  godot verify <dist-dir> --manifest <file> --signature <file> --trusted-public-key <external-trusted-public.json> [--expected-manifest-sha256 <hex>] [--build-id <id>]
  godot launch <dist-dir> --manifest <file> --signature <file> --trusted-public-key <external-file> [--evidence-dir <dir>] [--timeout <sec>] [-- <game-args...>]
  godot pck-inspect <file.pck> [--key-hex <64-hex>] [--exclude <csv>]
  cocos scan <project> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]
  gamemaker scan <project-or-yyp> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]

  version | --version         Print version

Deployment profiles (--profile / alias --mode):
  auto (default)              One-click auto-detect (0 server signals -> offline; >=1 signal -> online)
  offline                     Pure single-player local build (zero server required)
  online                      Multiplayer / server-backed build (adds TLS & client-server boundary checks)
`, guard.Version)
}

func splitFlagsAndPos(args []string, valueFlags map[string]bool) (map[string]string, map[string]bool, []string) {
	vals := map[string]string{}
	bools := map[string]bool{}
	var pos []string
	for i := 0; i < len(args); i++ {
		a := args[i]
		if strings.HasPrefix(a, "--") {
			if k, v, hasEq := strings.Cut(a[2:], "="); hasEq {
				vals[k] = v
			} else if valueFlags[a[2:]] && i+1 < len(args) {
				vals[a[2:]] = args[i+1]
				i++
			} else {
				bools[a[2:]] = true
			}
		} else {
			pos = append(pos, a)
		}
	}
	return vals, bools, pos
}

func run(args []string) int {
	if len(args) == 0 {
		if err := webui.Serve(true); err != nil {
			fmt.Fprintln(os.Stderr, "ERROR:", err)
			return 1
		}
		return 0
	}
	cmd := args[0]
	rest := args[1:]

	switch cmd {
	case "-h", "--help", "help":
		usage()
		return 0
	case "--version", "version":
		fmt.Println(guard.Version)
		return 0
	case "setup-ai":
		vals, bools, _ := splitFlagsAndPos(rest, map[string]bool{"client": true, "home": true})
		if bools["help"] {
			fmt.Println("Usage: grg setup-ai [--client all|claude|cursor|codex|agents] [--home <override-home-dir>] [--apply] [--json]")
			return 0
		}
		res, err := setupai.Run(setupai.Options{
			Client:  vals["client"],
			HomeDir: vals["home"],
			Apply:   bools["apply"],
		})
		if err != nil {
			return emitErr("setup-ai", err)
		}
		code := 0
		if res.Status == "PARTIAL_ERROR" {
			code = 1
		}
		if bools["json"] {
			return emitJSON("setup-ai", res.Status, res, nil, code)
		}
		fmt.Print(setupai.FormatText(res))
		return code
	case "mcp":
		var server mcp.Server
		fs := flag.NewFlagSet("mcp", flag.ContinueOnError)
		const usage = "Usage: grg mcp [--lang bilingual|zh|en] [--readonly]\n" +
			"  --readonly  Offer only 13 read-only tools. Reject grg_backup and grg_stage even with confirmation."
		fs.Usage = func() {}
		fs.Func("lang", "Tool description language", func(value string) error {
			switch strings.ToLower(strings.TrimSpace(value)) {
			case "bilingual", "zh", "zh-cn", "zh_cn", "cn", "en", "en-us", "en_us":
				server.Lang = value
				return nil
			}
			return fmt.Errorf("expected bilingual, zh or en")
		})
		fs.BoolFunc("readonly", "Allow read-only tools only", func(value string) error {
			if value != "true" {
				return fmt.Errorf("use --readonly without a value")
			}
			server.ReadOnly = true
			return nil
		})
		if err := fs.Parse(rest); err != nil {
			if err == flag.ErrHelp {
				fmt.Println(usage)
				return 0
			}
			fmt.Fprintln(os.Stderr, usage)
			return 1
		}
		if fs.NArg() != 0 {
			fmt.Fprintln(os.Stderr, usage)
			return 1
		}
		if err := server.ServeStdio(os.Stdin, os.Stdout); err != nil {
			fmt.Fprintln(os.Stderr, "ERROR:", err)
			return 1
		}
		return 0
	case "ui", "gui":
		fs := flag.NewFlagSet("ui", flag.ContinueOnError)
		noOpen := fs.Bool("no-open", false, "Do not automatically open the browser")
		listenAddr := fs.String("listen", "127.0.0.1:0", "Loopback listen address (127.0.0.1:<port>)")
		if err := fs.Parse(rest); err != nil {
			if err == flag.ErrHelp {
				return 0
			}
			return 1
		}
		if fs.NArg() != 0 {
			fs.Usage()
			return 1
		}
		if err := webui.ServeWithAddr(*listenAddr, !*noOpen); err != nil {
			fmt.Fprintln(os.Stderr, "ERROR:", err)
			return 1
		}
		return 0
	case "plan":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"profile": true, "mode": true})
		if bools["help"] {
			fmt.Println("Usage: grg plan <project> [--encrypt-pak-index] [--profile auto|offline|online]")
			return 0
		}
		if len(pos) < 1 {
			return emitErr("plan", guard.NewError("Usage: grg plan <project> [--encrypt-pak-index] [--profile auto|offline|online]"))
		}
		prof, err := guard.ResolveProfileFlag(vals["profile"], vals["mode"])
		if err != nil {
			return emitErr("plan", err)
		}
		proj, err := guard.DetectProject(pos[0])
		if err != nil {
			return emitErr("plan", err)
		}
		detectRoots, skipDirs := guard.ProjectScanRoots(proj)
		profRes, err := guard.ResolveEffectiveProfile(prof, proj.Root, detectRoots, "", skipDirs)
		if err != nil {
			return emitErr("plan", err)
		}
		changes, err := guard.Plan(proj, bools["encrypt-pak-index"])
		if err != nil {
			return emitErr("plan", err)
		}
		return emitJSON("plan", "PREVIEW", map[string]any{
			"engine":                   proj.Engine,
			"version":                  proj.Version,
			"requested_profile":        string(profRes.Requested),
			"deployment_profile":       string(profRes.Active),
			"profile_source":           profRes.Source,
			"profile_detected_signals": profRes.DetectedSignals,
			"update_channel_detected":  profRes.UpdateChannelDetected,
			"update_channel_kind":      profRes.UpdateChannelKind,
			"update_channel_signals":   profRes.UpdateChannelSignals,
			"update_channel_guidance":  profRes.UpdateChannelGuidance,
			"profile_guidance":         profRes.Guidance,
			"changes":                  changes,
		}, nil, 0)

	case "update-check":
		vals, bools, _ := splitFlagsAndPos(rest, map[string]bool{"api-url": true})
		if bools["help"] {
			fmt.Println("Usage: grg update-check [--api-url <url>] [--json]")
			return 0
		}
		res := guard.CheckForUpdate(guard.Version, vals["api-url"])
		return emitJSON("update-check", res.Status, res, nil, 0)

	case "patch-check":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"baseline": true})
		if bools["help"] {
			fmt.Println("Usage: grg patch-check <new-dir> --baseline <prev-dir-or-manifest> [--json]")
			return 0
		}
		if len(pos) < 1 || vals["baseline"] == "" {
			return emitErr("patch-check", guard.NewError("Usage: grg patch-check <new-dir> --baseline <prev-dir-or-manifest>"))
		}
		res, err := guard.PatchCheck(pos[0], vals["baseline"])
		if err != nil {
			return emitErr("patch-check", err)
		}
		code := 0
		if res.Status == "BLOCKED" {
			code = 2
		}
		return emitJSON("patch-check", res.Status, res, nil, code)

	case "demo-check":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"build": true, "allowlist": true, "init-allowlist": true})
		if bools["help"] {
			fmt.Println("Usage: grg demo-check --build <dir> --allowlist <file> [--strict-hash] [--json]")
			fmt.Println("       grg demo-check --init-allowlist <file> --build <dir> [--json]")
			return 0
		}
		buildDir := vals["build"]
		if buildDir == "" && len(pos) > 0 {
			buildDir = pos[0]
		}
		initOut := vals["init-allowlist"]
		allowPath := vals["allowlist"]
		if initOut != "" && allowPath != "" {
			return emitErr("demo-check", guard.NewError("Specify either --init-allowlist or --allowlist, not both."))
		}
		if initOut != "" {
			if buildDir == "" {
				return emitErr("demo-check", guard.NewError("Usage: grg demo-check --init-allowlist <file> --build <dir> [--json]"))
			}
			res, err := guard.InitDemoAllowlist(buildDir, initOut)
			if err != nil {
				return emitErr("demo-check", err)
			}
			return emitJSON("demo-check", res.Status, res, nil, 0)
		}
		if buildDir == "" || allowPath == "" {
			return emitErr("demo-check", guard.NewError("Usage: grg demo-check --build <dir> --allowlist <file> [--strict-hash] [--json]"))
		}
		res, err := guard.DemoCheck(buildDir, allowPath, bools["strict-hash"])
		if err != nil {
			return emitErr("demo-check", err)
		}
		code := 0
		if res.Status == "BLOCKED" {
			code = 2
		}
		return emitJSON("demo-check", res.Status, res, nil, code)

	case "audit":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"build": true, "report-dir": true, "profile": true, "mode": true})
		if bools["help"] {
			fmt.Println("Usage: grg audit <project> [--build <dir>] [--report-dir <dir>] [--profile auto|offline|online] [--fail-on-warnings] [--json]")
			return 0
		}
		if len(pos) < 1 {
			return emitErr("audit", guard.NewError("Usage: grg audit <project> [--build <dir>] [--report-dir <dir>] [--profile auto|offline|online]"))
		}
		prof, err := guard.ResolveProfileFlag(vals["profile"], vals["mode"])
		if err != nil {
			return emitErr("audit", err)
		}
		proj, err := guard.DetectProject(pos[0])
		if err != nil {
			return emitErr("audit", err)
		}
		reportDir := vals["report-dir"]
		if reportDir != "" {
			if _, err := guard.ValidateReportDirectory(reportDir); err != nil {
				return emitErr("audit", err)
			}
		}
		rep, err := guard.AuditWithProfile(proj, vals["build"], prof)
		if err != nil {
			return emitErr("audit", err)
		}
		var reportPath any = nil
		if reportDir != "" {
			rp, err := guard.SaveReport(rep, reportDir)
			if err != nil {
				return emitErr("audit", err)
			}
			reportPath = rp
		}
		code := 0
		status := "REQUIRES_MANUAL_REVIEW"
		blocked := rep["automated_gate"] == "failed"
		if bools["fail-on-warnings"] {
			if flist, ok := rep["findings"].([]guard.Finding); ok {
				for _, f := range flist {
					if f.Status == "warn" {
						blocked = true
						break
					}
				}
			}
		}
		if blocked {
			code = 2
			status = "BLOCKED"
		}
		return emitJSON("audit", status, map[string]any{"report_path": reportPath, "report": rep}, nil, code)

	case "build-script":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"tool": true, "output": true, "save": true})
		if bools["help"] {
			fmt.Println("Usage: grg build-script <project> --tool <Unity.exe|RunUAT.bat> --output <new-dir> [--save <file.ps1>] [--dry-run | --yes] [--json]")
			return 0
		}
		if len(pos) < 1 || vals["tool"] == "" || vals["output"] == "" {
			return emitErr("build-script", guard.NewError("Usage: grg build-script <project> --tool <path> --output <dir> [--save <file.ps1>] [--dry-run | --yes]"))
		}
		proj, err := guard.DetectProject(pos[0])
		if err != nil {
			return emitErr("build-script", err)
		}
		script, err := guard.BuildScript(proj, vals["tool"], vals["output"])
		if err != nil {
			return emitErr("build-script", err)
		}
		savePath := vals["save"]
		if savePath == "" {
			return emitJSON("build-script", "PREVIEW", map[string]any{"script": script, "executed": false}, nil, 0)
		}
		absSave, err := guard.SafePath(savePath)
		if err != nil {
			return emitErr("build-script", err)
		}
		if _, err := os.Stat(absSave); !os.IsNotExist(err) {
			return emitErr("build-script", guard.NewError("Build script already exists; choose a new --save path."))
		}
		if bools["dry-run"] || !bools["yes"] {
			st := "CONFIRMATION_REQUIRED"
			code := 3
			if bools["dry-run"] {
				st = "PREVIEW"
				code = 0
			}
			return emitJSON("build-script", st, map[string]any{"save": absSave, "script": script, "executed": false}, nil, code)
		}
		if err := guard.WithWriterLock(proj.Root, func() error {
			return guard.AtomicWrite(absSave, append([]byte{0xEF, 0xBB, 0xBF}, []byte(script)...))
		}); err != nil {
			return emitErr("build-script", err)
		}
		return emitJSON("build-script", "COMPLETE", map[string]any{"saved": absSave, "executed": false}, nil, 0)

	case "apply":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"backup-dir": true, "build": true, "report-dir": true})
		if len(pos) < 1 {
			return emitErr("apply", guard.NewError("Usage: grg apply <project> [--dry-run | --yes]"))
		}
		proj, err := guard.DetectProject(pos[0])
		if err != nil {
			return emitErr("apply", err)
		}
		changes, err := guard.Plan(proj, bools["encrypt-pak-index"])
		if err != nil {
			return emitErr("apply", err)
		}
		if bools["dry-run"] || !bools["yes"] {
			st := "CONFIRMATION_REQUIRED"
			code := 3
			if bools["dry-run"] {
				st = "PREVIEW"
				code = 0
			}
			return emitJSON("apply", st, map[string]any{"engine": proj.Engine, "version": proj.Version, "changes": changes}, nil, code)
		}
		var fullBkp any
		if len(changes) > 0 {
			bkp, err := backup.Create(proj, vals["backup-dir"])
			if err != nil {
				return emitErr("apply", err)
			}
			fullBkp = bkp
		}
		jPath, err := guard.Apply(proj, changes)
		if err != nil {
			return emitErr("apply", err)
		}
		return emitJSON("apply", "COMPLETE", map[string]any{"journal": jPath, "full_backup": fullBkp, "change_count": len(changes)}, nil, 0)

	case "rollback":
		_, bools, pos := splitFlagsAndPos(rest, map[string]bool{})
		if len(pos) < 1 {
			return emitErr("rollback", guard.NewError("Usage: grg rollback <project> [--dry-run | --yes]"))
		}
		proj, err := guard.DetectProject(pos[0])
		if err != nil {
			return emitErr("rollback", err)
		}
		if bools["dry-run"] || !bools["yes"] {
			st := "CONFIRMATION_REQUIRED"
			code := 3
			if bools["dry-run"] {
				st = "PREVIEW"
				code = 0
			}
			return emitJSON("rollback", st, map[string]any{"project": proj.Root}, nil, code)
		}
		jPath, err := guard.Rollback(proj)
		if err != nil {
			return emitErr("rollback", err)
		}
		return emitJSON("rollback", "COMPLETE", map[string]any{"restored": jPath}, nil, 0)

	case "backup":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"backup-dir": true})
		if len(pos) < 1 {
			return emitErr("backup", guard.NewError("Usage: grg backup <project> [--backup-dir <dir>] [--dry-run | --yes]"))
		}
		proj, err := guard.DetectProject(pos[0])
		if err != nil {
			return emitErr("backup", err)
		}
		if bools["dry-run"] || !bools["yes"] {
			prev, err := backup.Preview(proj, vals["backup-dir"])
			if err != nil {
				return emitErr("backup", err)
			}
			st := "CONFIRMATION_REQUIRED"
			code := 3
			if bools["dry-run"] {
				st = "PREVIEW"
				code = 0
			}
			return emitJSON("backup", st, prev, nil, code)
		}
		res, err := backup.Create(proj, vals["backup-dir"])
		if err != nil {
			return emitErr("backup", err)
		}
		return emitJSON("backup", "COMPLETE", res, nil, 0)

	case "backup-verify":
		_, _, pos := splitFlagsAndPos(rest, map[string]bool{})
		if len(pos) < 1 {
			return emitErr("backup-verify", guard.NewError("Usage: grg backup-verify <backup-dir>"))
		}
		res, err := backup.Verify(pos[0])
		if err != nil {
			return emitErr("backup-verify", err)
		}
		return emitJSON("backup-verify", "VERIFIED", res, nil, 0)

	case "backup-restore":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"output": true})
		if len(pos) < 1 || vals["output"] == "" {
			return emitErr("backup-restore", guard.NewError("Usage: grg backup-restore <backup-dir> --output <new-dir> [--dry-run | --yes]"))
		}
		if bools["dry-run"] || !bools["yes"] {
			ver, err := backup.Verify(pos[0])
			if err != nil {
				return emitErr("backup-restore", err)
			}
			st := "CONFIRMATION_REQUIRED"
			code := 3
			if bools["dry-run"] {
				st = "PREVIEW"
				code = 0
			}
			return emitJSON("backup-restore", st, map[string]any{"backup": ver, "output": vals["output"]}, nil, code)
		}
		res, err := backup.Restore(pos[0], vals["output"])
		if err != nil {
			return emitErr("backup-restore", err)
		}
		return emitJSON("backup-restore", "COMPLETE", res, nil, 0)

	case "stage":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"release": true, "symbols": true, "project": true})
		if len(pos) < 1 || vals["release"] == "" || vals["symbols"] == "" {
			return emitErr("stage", guard.NewError("Usage: grg stage <build> --release <dir> --symbols <dir> [--dry-run | --yes]"))
		}
		if bools["dry-run"] || !bools["yes"] {
			prev, err := stage.Preview(pos[0], vals["release"], vals["symbols"])
			if err != nil {
				return emitErr("stage", err)
			}
			st := "CONFIRMATION_REQUIRED"
			code := 3
			if bools["dry-run"] {
				st = "PREVIEW"
				code = 0
			}
			return emitJSON("stage", st, prev, nil, code)
		}
		res, err := stage.Stage(pos[0], vals["release"], vals["symbols"], vals["project"])
		if err != nil {
			return emitErr("stage", err)
		}
		return emitJSON("stage", "COMPLETE", res, nil, 0)

	case "advanced":
		return runAdvanced(rest)

	case "godot":
		return runGodot(rest)

	case "cocos":
		return runCocos(rest)

	case "gamemaker":
		return runGameMaker(rest)

	default:
		return emitErr(cmd, guard.NewError("Unknown command: "+cmd+". Run 'grg --help' for supported commands."))
	}
}

func runAdvanced(args []string) int {
	if len(args) == 0 {
		return emitErr("advanced", guard.NewError("Missing advanced subcommand."))
	}
	sub := args[0]
	rest := args[1:]
	switch sub {
	case "security-inspect":
		_, _, pos := splitFlagsAndPos(rest, map[string]bool{})
		if len(pos) < 1 {
			return emitErr("advanced", guard.NewError("Usage: grg advanced security-inspect <project>"))
		}
		proj, err := guard.DetectProject(pos[0])
		if err != nil {
			return emitErr("advanced", err)
		}
		res, err := advanced.SecurityInspect(proj)
		if err != nil {
			return emitErr("advanced", err)
		}
		return emitJSON("advanced", "INSPECTED", res, nil, 0)

	case "unity-inspect":
		vals, _, pos := splitFlagsAndPos(rest, map[string]bool{"build": true})
		if len(pos) < 1 || vals["build"] == "" {
			return emitErr("advanced", guard.NewError("Usage: grg advanced unity-inspect <project> --build <dir>"))
		}
		proj, err := guard.DetectProject(pos[0])
		if err != nil {
			return emitErr("advanced", err)
		}
		res, err := advanced.UnityInspect(proj, vals["build"])
		if err != nil {
			return emitErr("advanced", err)
		}
		return emitJSON("advanced", "INSPECTED", res, nil, 0)

	case "integrity-create":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"build-id": true, "output": true})
		if len(pos) < 1 || vals["build-id"] == "" || vals["output"] == "" {
			return emitErr("advanced", guard.NewError("Usage: grg advanced integrity-create <build> --build-id <id> --output <file> --yes"))
		}
		if !bools["yes"] {
			return emitJSON("advanced", "CONFIRMATION_REQUIRED", map[string]any{"build": pos[0], "output": vals["output"]}, nil, 3)
		}
		res, err := advanced.IntegrityCreate(pos[0], vals["build-id"], vals["output"], nil)
		if err != nil {
			return emitErr("advanced", err)
		}
		return emitJSON("advanced", "CREATED", res, nil, 0)

	case "integrity-verify":
		vals, _, pos := splitFlagsAndPos(rest, map[string]bool{"manifest": true, "build-id": true, "expected-manifest-sha256": true})
		if len(pos) < 1 || vals["manifest"] == "" || vals["build-id"] == "" || vals["expected-manifest-sha256"] == "" {
			return emitErr("advanced", guard.NewError("Usage: grg advanced integrity-verify <build> --manifest <file> --build-id <id> --expected-manifest-sha256 <hex>"))
		}
		res, err := advanced.IntegrityVerify(pos[0], vals["manifest"], vals["build-id"], vals["expected-manifest-sha256"])
		if err != nil {
			return emitErr("advanced", err)
		}
		code := 0
		if res["status"] != "INTEGRITY_MATCH" {
			code = 2
		}
		return emitJSON("advanced", res["status"].(string), res, nil, code)

	case "unreal-plan":
		vals, _, pos := splitFlagsAndPos(rest, map[string]bool{"config": true})
		if len(pos) < 1 || vals["config"] == "" {
			return emitErr("advanced", guard.NewError("Usage: grg advanced unreal-plan <project> --config <policy.json>"))
		}
		proj, err := guard.DetectProject(pos[0])
		if err != nil {
			return emitErr("advanced", err)
		}
		pol, changes, err := advanced.UnrealPlan(proj, vals["config"])
		if err != nil {
			return emitErr("advanced", err)
		}
		return emitJSON("advanced", "PREVIEW", map[string]any{"container_policy": pol.ContainerPolicy, "changes": changes}, nil, 0)

	case "asset-plan":
		vals, _, pos := splitFlagsAndPos(rest, map[string]bool{"config": true})
		if len(pos) < 1 || vals["config"] == "" {
			return emitErr("advanced", guard.NewError("Usage: grg advanced asset-plan <project> --config <policy.json>"))
		}
		proj, err := guard.DetectProject(pos[0])
		if err != nil {
			return emitErr("advanced", err)
		}
		res, err := advanced.AssetPlan(proj, vals["config"])
		if err != nil {
			return emitErr("advanced", err)
		}
		return emitJSON("advanced", "PREVIEW", res, nil, 0)

	default:
		return emitErr("advanced", guard.NewError("Unknown advanced subcommand: "+sub))
	}
}

func runGodot(args []string) int {
	if len(args) == 0 || args[0] == "--help" || args[0] == "-h" {
		fmt.Println("Usage: grg godot <scan|plan|build|verify|launch|pck-inspect> [options]")
		return 0
	}
	sub := args[0]
	rest := args[1:]
	switch sub {
	case "scan":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"build": true, "profile": true, "mode": true})
		if bools["help"] {
			fmt.Println("Usage: grg godot scan <project> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]")
			return 0
		}
		if len(pos) < 1 {
			return emitErr("godot", guard.NewError("Usage: grg godot scan <project> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]"))
		}
		prof, err := guard.ResolveProfileFlag(vals["profile"], vals["mode"])
		if err != nil {
			return emitErr("godot", err)
		}
		res, err := godot.ScanProjectWithProfileAndBuild(pos[0], vals["build"], prof)
		if err != nil {
			return emitErr("godot", err)
		}
		code := 0
		status := "SCANNED"
		blocked := res.Status == "BLOCKED"
		if bools["fail-on-warnings"] {
			for _, pf := range res.ProfileFindings {
				if strings.EqualFold(pf.Status, "warn") {
					blocked = true
					break
				}
			}
		}
		if blocked {
			code = 2
			status = "BLOCKED"
		}
		return emitJSON("godot", status, res, nil, code)

	case "plan", "build":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{
			"work": true, "editor": true, "template": true, "template-receipt": true,
			"probe-spec": true, "project-id": true, "build-id": true,
			"key-version": true, "signing-key-version": true, "exclude-assets": true, "approve-plan": true,
			"gdmaim-archive": true, "gdmaim-seed": true, "gdmaim-rename": true, "gdmaim-whitelist": true,
		})
		if bools["help"] {
			fmt.Printf("Usage: grg godot %s <project> --work <dir> --editor <godot.exe> --template <template.exe> --project-id <id> --build-id <id> [--signing-key-version <n>] [--gdmaim-archive <gdmaim-0.4.0.zip>] [--gdmaim-seed <int>] [--gdmaim-rename <csv>] [--gdmaim-whitelist <csv>] [--probe-spec <json>] [--key-version <n> --template-receipt <json>] [--pck-directory-open] [--exclude-assets <csv>]", sub)
			if sub == "build" {
				fmt.Print(" --approve-plan <64-hex>  (requires GRG_RELEASE_SIGNING_SEED_HEX and GRG_RELEASE_SIGNING_KEY_VERSION in env)")
			}
			fmt.Println()
			return 0
		}
		if len(pos) < 1 || vals["work"] == "" || vals["editor"] == "" || vals["template"] == "" || vals["project-id"] == "" || vals["build-id"] == "" {
			return emitErr("godot", guard.NewError("Missing required flags: <project> --work --editor --template --project-id --build-id (run 'grg godot "+sub+" --help')."))
		}
		kv := 0
		if vals["key-version"] != "" {
			var n int
			if _, err := fmt.Sscanf(vals["key-version"], "%d", &n); err != nil || n <= 0 {
				return emitErr("godot", guard.NewError("--key-version must be a positive integer."))
			}
			kv = n
		}
		skv := 1
		if vals["signing-key-version"] != "" {
			var n int
			if _, err := fmt.Sscanf(vals["signing-key-version"], "%d", &n); err != nil || n <= 0 {
				return emitErr("godot", guard.NewError("--signing-key-version must be a positive integer."))
			}
			skv = n
		}
		var gdSeed int64
		if vals["gdmaim-seed"] != "" {
			if _, err := fmt.Sscanf(vals["gdmaim-seed"], "%d", &gdSeed); err != nil {
				return emitErr("godot", guard.NewError("--gdmaim-seed must be an integer."))
			}
		}
		splitCSV := func(raw string) []string {
			if strings.TrimSpace(raw) == "" {
				return nil
			}
			var out []string
			for _, part := range strings.Split(raw, ",") {
				if p := strings.TrimSpace(part); p != "" {
					out = append(out, p)
				}
			}
			return out
		}
		opts := godot.ReleaseOptions{
			ProjectDir:           pos[0],
			WorkDir:              vals["work"],
			EditorPath:           vals["editor"],
			TemplatePath:         vals["template"],
			TemplateReceipt:      vals["template-receipt"],
			ProbeSpecPath:        vals["probe-spec"],
			ProjectID:            vals["project-id"],
			BuildID:              vals["build-id"],
			KeyVersion:           kv,
			SigningKeyVersion:    skv,
			PckDirectoryOpen:     bools["pck-directory-open"],
			ExcludeAssets:        vals["exclude-assets"],
			GDMaimArchive:        vals["gdmaim-archive"],
			GDMaimSeed:           gdSeed,
			GDMaimRenameSymbols:  splitCSV(vals["gdmaim-rename"]),
			GDMaimExtraWhitelist: splitCSV(vals["gdmaim-whitelist"]),
		}
		if sub == "plan" {
			plan, sha, err := godot.PlanRelease(opts)
			if err != nil {
				return emitErr("godot", err)
			}
			return emitJSON("godot", "PLANNED", map[string]any{"plan_sha256": sha, "plan": plan}, nil, 0)
		}
		if vals["approve-plan"] == "" {
			return emitErr("godot", guard.NewError("godot build requires --approve-plan with the SHA-256 returned by godot plan."))
		}
		res, err := godot.BuildRelease(opts, vals["approve-plan"])
		if err != nil {
			return emitErr("godot", err)
		}
		return emitJSON("godot", "COMPLETE", res, nil, 0)

	case "verify":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{
			"dist": true, "manifest": true, "signature": true, "trusted-public-key": true,
			"expected-manifest-sha256": true, "build-id": true,
		})
		if bools["help"] {
			fmt.Println("Usage: grg godot verify <dist-dir> --manifest <release-manifest.json> --signature <release.ed25519> --trusted-public-key <external-trusted-public.json> [--expected-manifest-sha256 <64-hex>] [--build-id <id>]")
			return 0
		}
		distDir := vals["dist"]
		if distDir == "" && len(pos) > 0 {
			distDir = pos[0]
		}
		if distDir == "" || vals["manifest"] == "" || vals["signature"] == "" || vals["trusted-public-key"] == "" {
			return emitErr("godot", guard.NewError("Usage: grg godot verify <dist-dir> --manifest <file> --signature <file> --trusted-public-key <external-file>"))
		}
		res, err := godot.VerifyRelease(godot.VerifyReleaseOptions{
			DistDir:                distDir,
			ManifestPath:           vals["manifest"],
			SignaturePath:          vals["signature"],
			TrustedPublicKeyPath:   vals["trusted-public-key"],
			ExpectedManifestSHA256: vals["expected-manifest-sha256"],
			ExpectedBuildID:        vals["build-id"],
		})
		if err != nil {
			msg := err.Error()
			code := 2
			if ge, ok := guard.AsGuardError(err); ok {
				return emitJSON("godot", "REJECTED", map[string]any{"code": ge.Code}, &msg, code)
			}
			return emitJSON("godot", "ERROR", nil, &msg, 1)
		}
		return emitJSON("godot", "VERIFIED", res, nil, 0)

	case "launch":
		flagPart := rest
		var extraArgs []string
		for i, a := range rest {
			if a == "--" {
				flagPart = rest[:i]
				extraArgs = rest[i+1:]
				break
			}
		}
		vals, bools, pos := splitFlagsAndPos(flagPart, map[string]bool{
			"dist": true, "manifest": true, "signature": true, "trusted-public-key": true,
			"expected-manifest-sha256": true, "build-id": true, "exe": true,
			"evidence-dir": true, "profile-dir": true, "resolution": true, "timeout": true,
		})
		if bools["help"] {
			fmt.Println("Usage: grg godot launch <dist-dir> --manifest <release-manifest.json> --signature <release.ed25519> --trusted-public-key <external-trusted-public.json> [--exe <rel-exe>] [--evidence-dir <dir>] [--profile-dir <dir>] [--isolated-profile] [--resolution <WxH>] [--timeout <sec>] [--expected-manifest-sha256 <64-hex>] [--build-id <id>] [-- <extra-game-args...>]")
			return 0
		}
		distDir := vals["dist"]
		if distDir == "" && len(pos) > 0 {
			distDir = pos[0]
		}
		if distDir == "" || vals["manifest"] == "" || vals["signature"] == "" || vals["trusted-public-key"] == "" {
			return emitErr("godot", guard.NewError("Usage: grg godot launch <dist-dir> --manifest <file> --signature <file> --trusted-public-key <external-file>"))
		}
		var timeoutSec float64
		if vals["timeout"] != "" {
			if _, err := fmt.Sscanf(vals["timeout"], "%f", &timeoutSec); err != nil || timeoutSec < 0 {
				return emitErr("godot", guard.NewError("--timeout must be a non-negative number of seconds."))
			}
		}
		res, err := godot.LaunchRelease(godot.LaunchReleaseOptions{
			DistDir:                distDir,
			ManifestPath:           vals["manifest"],
			SignaturePath:          vals["signature"],
			TrustedPublicKeyPath:   vals["trusted-public-key"],
			ExpectedManifestSHA256: vals["expected-manifest-sha256"],
			ExpectedBuildID:        vals["build-id"],
			ExeRelativePath:        vals["exe"],
			EvidenceDir:            vals["evidence-dir"],
			ProfileDir:             vals["profile-dir"],
			IsolatedProfile:        bools["isolated-profile"],
			Resolution:             vals["resolution"],
			TimeoutSec:             timeoutSec,
			ExtraArgs:              extraArgs,
		})
		if err != nil {
			msg := err.Error()
			code := 2
			if ge, ok := guard.AsGuardError(err); ok {
				if ge.Code == "WINDOW_EXIT_FAILED" || ge.Code == "LAUNCH_SPAWN_FAILED" {
					code = 1
				}
				return emitJSON("godot", "REJECTED", map[string]any{"code": ge.Code}, &msg, code)
			}
			return emitJSON("godot", "ERROR", nil, &msg, 1)
		}
		return emitJSON("godot", "VERIFIED_AND_EXITED", res, nil, 0)

	case "pck-inspect":
		vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"key-hex": true, "exclude": true})
		if bools["help"] {
			fmt.Println("Usage: grg godot pck-inspect <file.pck> [--key-hex <64-hex>] [--exclude <csv>]")
			return 0
		}
		if len(pos) < 1 {
			return emitErr("godot", guard.NewError("Usage: grg godot pck-inspect <file.pck> [--key-hex <64-hex>] [--exclude <csv>]"))
		}
		var key []byte
		if kh := vals["key-hex"]; kh != "" {
			var err error
			key, err = hex.DecodeString(kh)
			if err != nil || len(key) != 32 {
				return emitErr("godot", guard.NewError("--key-hex must be 64 hex characters (32-byte AES-256 key)."))
			}
		}
		var excl []string
		if ex := vals["exclude"]; ex != "" {
			excl = strings.Split(ex, ",")
		}
		res, err := godot.InspectPCK(pos[0], key, excl)
		if err != nil {
			return emitErr("godot", err)
		}
		return emitJSON("godot", "INSPECTED", res, nil, 0)

	default:
		return emitErr("godot", guard.NewError("Unknown godot subcommand: "+sub))
	}
}

func runCocos(args []string) int {
	if len(args) == 0 || args[0] == "--help" || args[0] == "-h" {
		fmt.Println("Usage: grg cocos scan <project> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]")
		return 0
	}
	sub := args[0]
	rest := args[1:]
	if sub != "scan" {
		return emitErr("cocos", guard.NewError("Unknown cocos subcommand: "+sub+" (supported: scan)"))
	}
	vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"build": true, "profile": true, "mode": true})
	if bools["help"] {
		fmt.Println("Usage: grg cocos scan <project> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]")
		return 0
	}
	if len(pos) < 1 {
		return emitErr("cocos", guard.NewError("Usage: grg cocos scan <project> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]"))
	}
	prof, err := guard.ResolveProfileFlag(vals["profile"], vals["mode"])
	if err != nil {
		return emitErr("cocos", err)
	}
	res, err := cocos.ScanWithProfile(pos[0], vals["build"], prof)
	if err != nil {
		return emitErr("cocos", err)
	}
	code := 0
	status := "SCANNED"
	blocked := res["status"] == "BLOCKED"
	if bools["fail-on-warnings"] {
		if flist, ok := res["findings"].([]cocos.Finding); ok {
			for _, f := range flist {
				if strings.EqualFold(f.Status, "warn") {
					blocked = true
					break
				}
			}
		}
	}
	if blocked {
		code = 2
		status = "BLOCKED"
	}
	return emitJSON("cocos", status, res, nil, code)
}

func runGameMaker(args []string) int {
	if len(args) == 0 || args[0] == "--help" || args[0] == "-h" {
		fmt.Println("Usage: grg gamemaker scan <project-or-yyp> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]")
		return 0
	}
	sub := args[0]
	rest := args[1:]
	if sub != "scan" {
		return emitErr("gamemaker", guard.NewError("Unknown gamemaker subcommand: "+sub+" (supported: scan)"))
	}
	vals, bools, pos := splitFlagsAndPos(rest, map[string]bool{"build": true, "profile": true, "mode": true})
	if bools["help"] {
		fmt.Println("Usage: grg gamemaker scan <project-or-yyp> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]")
		return 0
	}
	if len(pos) < 1 {
		return emitErr("gamemaker", guard.NewError("Usage: grg gamemaker scan <project-or-yyp> [--build <dir>] [--profile auto|offline|online] [--fail-on-warnings]"))
	}
	prof, err := guard.ResolveProfileFlag(vals["profile"], vals["mode"])
	if err != nil {
		return emitErr("gamemaker", err)
	}
	res, err := gamemaker.ScanWithProfile(pos[0], vals["build"], prof)
	if err != nil {
		return emitErr("gamemaker", err)
	}
	code := 0
	status := "SCANNED"
	blocked := res["status"] == "BLOCKED"
	if bools["fail-on-warnings"] {
		if flist, ok := res["findings"].([]gamemaker.Finding); ok {
			for _, f := range flist {
				if strings.EqualFold(f.Status, "warn") {
					blocked = true
					break
				}
			}
		}
	}
	if blocked {
		code = 2
		status = "BLOCKED"
	}
	return emitJSON("gamemaker", status, res, nil, code)
}

func main() {
	os.Exit(run(os.Args[1:]))
}
