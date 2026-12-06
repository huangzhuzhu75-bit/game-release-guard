// Package mcp implements a zero-dependency local MCP (Model Context Protocol)
// JSON-RPC 2.0 stdio server supporting both newline-delimited JSONL and
// Content-Length framed transport, MCP 2024-11-05 & 2025-03-26, JSON-RPC
// batching, top-level -32602 unknown-tool protocol errors, and 10 local tools.
package mcp

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"strconv"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/advanced"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/backup"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/cocos"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/gamemaker"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/godot"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/stage"
)

const (
	ServerName             = "game-release-guard"
	DefaultProtocolVersion = "2024-11-05"
)

var supportedVersions = map[string]bool{
	"2025-03-26": true,
	"2024-11-05": true,
}

type ToolDef struct {
	Name        string         `json:"name"`
	Description string         `json:"description"`
	InputSchema map[string]any `json:"inputSchema"`
	Annotations map[string]any `json:"annotations"`
}

func Tools() []ToolDef {
	ro := map[string]any{"readOnlyHint": true, "destructiveHint": false, "idempotentHint": true, "openWorldHint": false}
	wr := map[string]any{"readOnlyHint": false, "destructiveHint": false, "idempotentHint": false, "openWorldHint": false}
	return []ToolDef{
		{
			Name:        "grg_plan",
			Description: "Read-only release adaptation preview for a Unity 6 (6000.x) or Unreal Engine 5.x project.",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project":           map[string]any{"type": "string", "description": "Absolute path to Unity project root or UE .uproject/root."},
					"encrypt_pak_index": map[string]any{"type": "boolean", "default": false, "description": "UE only: preview Pak-index encryption (requires existing 256-bit key)."},
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name: "grg_audit",
			Description: "Read-only release readiness audit of a Unity 6 or UE 5.x project and optional packaged build directory. " +
				"Never modifies inspected project/build files and never writes HTML/JSON report files; acquires the 0-byte " +
				"host cooperative lock file writer.lock under SRG_LOCK_DIRECTORY (default <temp>/steam-release-guard-locks) " +
				"on first call to serialize against concurrent write operations.",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": "Absolute path to Unity project root or UE .uproject/root."},
					"build":   map[string]any{"type": "string", "description": "Optional packaged build directory (never the source project root)."},
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_security_inspect",
			Description: "Read-only static triage of C#/C++/INI/GDScript files for secret literals, client economy writes, cheat hooks, and authority clues.",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": "Absolute path to Unity or UE project root."},
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_unity_inspect",
			Description: "Read-only inspection of a Unity Windows build (PE/DLL imports, Managed vs IL2CPP indicators, metadata).",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": "Absolute path to Unity project root."},
					"build":   map[string]any{"type": "string", "description": "Absolute path to packaged Unity Windows build directory."},
				},
				"required":             []string{"project", "build"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_integrity_verify",
			Description: "Read-only SHA-256 verification of a packaged build directory against an independently pinned manifest.",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"build":                    map[string]any{"type": "string", "description": "Absolute path to packaged build directory."},
					"manifest":                 map[string]any{"type": "string", "description": "Absolute path to release manifest JSON."},
					"build_id":                 map[string]any{"type": "string", "description": "Expected build identifier."},
					"expected_manifest_sha256": map[string]any{"type": "string", "description": "Independently trusted 64-hex SHA-256 of the manifest file."},
				},
				"required":             []string{"build", "manifest", "build_id", "expected_manifest_sha256"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_unreal_plan",
			Description: "Read-only preview of Unreal Engine 5.x container policy (pak-only / pak+iostore) and CryptoKeys config changes.",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": "Absolute path to UE .uproject or project root."},
					"config":  map[string]any{"type": "string", "description": "Absolute path to Unreal policy JSON (schema 2)."},
				},
				"required":             []string{"project", "config"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_godot_scan",
			Description: "Read-only Godot 4.6.3 / 4.7.2 project scan reporting GDScript files, auto-preserved dict-key whitelist, and review findings.",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": "Absolute path to Godot project directory containing project.godot."},
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_cocos_scan",
			Description: "Read-only Cocos Creator 3.x / 4.x project scan and optional packaged build audit (Creator version, cc/env guards, Native Encrypt JS/.jsc & script-backup leak checks, Web boundary).",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": "Absolute path to Cocos Creator project root directory."},
					"build":   map[string]any{"type": "string", "description": "Optional packaged Cocos build directory (must be separate from project root)."},
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_gamemaker_scan",
			Description: "Read-only GameMaker project scan and optional packaged build audit (.yyp IDEVersion vs Runtime, GML debug_mode/secrets, Included Files audit, data.win IFF VM vs YYC check).",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": "Absolute path to GameMaker project directory or .yyp file."},
					"build":   map[string]any{"type": "string", "description": "Optional packaged GameMaker build directory (must be separate from project root)."},
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_backup_verify",
			Description: "Read-only SHA-256 verification of a full project backup created by Game Release Guard.",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"backup": map[string]any{"type": "string", "description": "Absolute path to the backup folder containing srg-project-backup.json."},
				},
				"required":             []string{"backup"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_backup",
			Description: "Preview (default dry_run=true) or create (requires dry_run=false and confirm=true) a full verified project backup.",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project":    map[string]any{"type": "string", "description": "Absolute path to source project directory."},
					"backup_dir": map[string]any{"type": "string", "description": "Optional parent folder outside the project for the backup."},
					"dry_run":    map[string]any{"type": "boolean", "default": true, "description": "Preview only when true (default)."},
					"confirm":    map[string]any{"type": "boolean", "default": false, "description": "Explicit owner consent required when dry_run is false."},
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: wr,
		},
		{
			Name:        "grg_stage",
			Description: "Preview (default dry_run=true) or execute (requires dry_run=false and confirm=true) release staging and private symbol separation.",
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"build":   map[string]any{"type": "string", "description": "Absolute path to raw packaged engine build directory."},
					"release": map[string]any{"type": "string", "description": "Absolute path to a new empty release depot directory."},
					"symbols": map[string]any{"type": "string", "description": "Absolute path to a new empty private symbols directory."},
					"project": map[string]any{"type": "string", "description": "Optional source project root to enforce disjointness."},
					"dry_run": map[string]any{"type": "boolean", "default": true, "description": "Preview only when true (default)."},
					"confirm": map[string]any{"type": "boolean", "default": false, "description": "Explicit owner consent required when dry_run is false."},
				},
				"required":             []string{"build", "release", "symbols"},
				"additionalProperties": false,
			},
			Annotations: wr,
		},
	}
}

var toolIndex = func() map[string]ToolDef {
	m := map[string]ToolDef{}
	for _, t := range Tools() {
		m[t.Name] = t
	}
	return m
}()

func reqStr(args map[string]any, key string) (string, error) {
	v, ok := args[key]
	if !ok {
		return "", guard.NewError("Expected non-empty string for argument '" + key + "'.")
	}
	s, ok := v.(string)
	if !ok || strings.TrimSpace(s) == "" {
		return "", guard.NewError("Expected non-empty string for argument '" + key + "'.")
	}
	return s, nil
}

func optStr(args map[string]any, key string) (string, error) {
	v, ok := args[key]
	if !ok || v == nil {
		return "", nil
	}
	s, ok := v.(string)
	if !ok || strings.TrimSpace(s) == "" {
		return "", guard.NewError("Expected non-empty string for optional argument '" + key + "'.")
	}
	return s, nil
}

func optBool(args map[string]any, key string, def bool) (bool, error) {
	v, ok := args[key]
	if !ok {
		return def, nil
	}
	b, ok := v.(bool)
	if !ok {
		return false, guard.NewError("Expected boolean for argument '" + key + "'.")
	}
	return b, nil
}

func checkAllowedArgs(name string, args map[string]any) error {
	td := toolIndex[name]
	props, _ := td.InputSchema["properties"].(map[string]any)
	for k := range args {
		if _, ok := props[k]; !ok {
			return guard.NewError("Unknown argument for " + name + ": " + k)
		}
	}
	return nil
}

// ExecuteTool executes one registered MCP tool and returns (payload, isError).
func ExecuteTool(name string, args map[string]any) (map[string]any, bool) {
	if args == nil {
		args = map[string]any{}
	}
	if _, ok := toolIndex[name]; !ok {
		return map[string]any{"status": "ERROR", "error": "Unknown tool: " + name}, true
	}
	if err := checkAllowedArgs(name, args); err != nil {
		return errPayload(err), true
	}

	switch name {
	case "grg_plan":
		projPath, err := reqStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		encIdx, err := optBool(args, "encrypt_pak_index", false)
		if err != nil {
			return errPayload(err), true
		}
		proj, err := guard.DetectProject(projPath)
		if err != nil {
			return errPayload(err), true
		}
		changes, err := guard.Plan(proj, encIdx)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{
			"status":       "PLANNED",
			"engine":       proj.Engine,
			"version":      proj.Version,
			"project_root": proj.Root,
			"change_count": len(changes),
			"changes":      changes,
		}, false

	case "grg_audit":
		projPath, err := reqStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		buildPath, err := optStr(args, "build")
		if err != nil {
			return errPayload(err), true
		}
		proj, err := guard.DetectProject(projPath)
		if err != nil {
			return errPayload(err), true
		}
		rep, err := guard.Audit(proj, buildPath)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{
			"status":         rep["release_status"],
			"automated_gate": rep["automated_gate"],
			"engine":         rep["engine"],
			"engine_version": rep["engine_version"],
			"findings":       rep["findings"],
		}, false

	case "grg_security_inspect":
		projPath, err := reqStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		proj, err := guard.DetectProject(projPath)
		if err != nil {
			return errPayload(err), true
		}
		res, err := advanced.SecurityInspect(proj)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{"status": "INSPECTED", "result": res}, false

	case "grg_unity_inspect":
		projPath, err := reqStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		buildPath, err := reqStr(args, "build")
		if err != nil {
			return errPayload(err), true
		}
		proj, err := guard.DetectProject(projPath)
		if err != nil {
			return errPayload(err), true
		}
		res, err := advanced.UnityInspect(proj, buildPath)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{"status": "INSPECTED", "result": res}, false

	case "grg_integrity_verify":
		buildPath, err := reqStr(args, "build")
		if err != nil {
			return errPayload(err), true
		}
		manPath, err := reqStr(args, "manifest")
		if err != nil {
			return errPayload(err), true
		}
		buildID, err := reqStr(args, "build_id")
		if err != nil {
			return errPayload(err), true
		}
		expSha, err := reqStr(args, "expected_manifest_sha256")
		if err != nil {
			return errPayload(err), true
		}
		res, err := advanced.IntegrityVerify(buildPath, manPath, buildID, expSha)
		if err != nil {
			return errPayload(err), true
		}
		matched := res["status"] == "INTEGRITY_MATCH"
		return map[string]any{"status": res["status"], "result": res}, !matched

	case "grg_unreal_plan":
		projPath, err := reqStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		cfgPath, err := reqStr(args, "config")
		if err != nil {
			return errPayload(err), true
		}
		proj, err := guard.DetectProject(projPath)
		if err != nil {
			return errPayload(err), true
		}
		pol, changes, err := advanced.UnrealPlan(proj, cfgPath)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{
			"status":           "PLANNED",
			"engine":           proj.Engine,
			"version":          proj.Version,
			"container_policy": pol.ContainerPolicy,
			"change_count":     len(changes),
			"changes":          changes,
		}, false

	case "grg_godot_scan":
		projPath, err := reqStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		scanned, err := godot.ScanProject(projPath)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{
			"status":          "SCANNED",
			"project_root":    scanned.ProjectRoot,
			"script_count":    scanned.ScriptCount,
			"scripts":         scanned.Scripts,
			"resources":       scanned.Resources,
			"whitelist_count": scanned.WhitelistCount,
			"whitelist":       scanned.Whitelist,
			"pending_review":  scanned.PendingReview,
			"findings":        scanned.Findings,
		}, false

	case "grg_cocos_scan":
		projPath, err := reqStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		buildPath, err := optStr(args, "build")
		if err != nil {
			return errPayload(err), true
		}
		res, err := cocos.Scan(projPath, buildPath)
		if err != nil {
			return errPayload(err), true
		}
		return res, false

	case "grg_gamemaker_scan":
		projPath, err := reqStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		buildPath, err := optStr(args, "build")
		if err != nil {
			return errPayload(err), true
		}
		res, err := gamemaker.Scan(projPath, buildPath)
		if err != nil {
			return errPayload(err), true
		}
		return res, false

	case "grg_backup_verify":
		bkpPath, err := reqStr(args, "backup")
		if err != nil {
			return errPayload(err), true
		}
		res, err := backup.Verify(bkpPath)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{"status": res["status"], "result": res}, false

	case "grg_backup":
		projPath, err := reqStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		bkpDir, err := optStr(args, "backup_dir")
		if err != nil {
			return errPayload(err), true
		}
		dryRun, err := optBool(args, "dry_run", true)
		if err != nil {
			return errPayload(err), true
		}
		confirm, err := optBool(args, "confirm", false)
		if err != nil {
			return errPayload(err), true
		}
		proj, err := guard.DetectProject(projPath)
		if err != nil {
			return errPayload(err), true
		}
		if dryRun {
			res, err := backup.Preview(proj, bkpDir)
			if err != nil {
				return errPayload(err), true
			}
			return map[string]any{"status": "DRY_RUN", "result": res}, false
		}
		if !confirm {
			return errPayload(guard.NewError("Refusing to write backup without confirm=true when dry_run=false.")), true
		}
		res, err := backup.Create(proj, bkpDir)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{"status": res["status"], "result": res}, false

	case "grg_stage":
		buildPath, err := reqStr(args, "build")
		if err != nil {
			return errPayload(err), true
		}
		relPath, err := reqStr(args, "release")
		if err != nil {
			return errPayload(err), true
		}
		symPath, err := reqStr(args, "symbols")
		if err != nil {
			return errPayload(err), true
		}
		projPath, err := optStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		dryRun, err := optBool(args, "dry_run", true)
		if err != nil {
			return errPayload(err), true
		}
		confirm, err := optBool(args, "confirm", false)
		if err != nil {
			return errPayload(err), true
		}
		if dryRun {
			res, err := stage.Preview(buildPath, relPath, symPath)
			if err != nil {
				return errPayload(err), true
			}
			return map[string]any{"status": "DRY_RUN", "result": res}, false
		}
		if !confirm {
			return errPayload(guard.NewError("Refusing to stage release without confirm=true when dry_run=false.")), true
		}
		projRoot := ""
		if projPath != "" {
			proj, err := guard.DetectProject(projPath)
			if err != nil {
				return errPayload(err), true
			}
			projRoot = proj.Root
		}
		res, err := stage.Stage(buildPath, relPath, symPath, projRoot)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{"status": res["status"], "result": res}, false
	}
	return map[string]any{"status": "ERROR", "error": "Unhandled tool: " + name}, true
}

func errPayload(err error) map[string]any {
	code := "ERROR"
	if ge, ok := guard.AsGuardError(err); ok && ge.Code != "" {
		code = ge.Code
	}
	return map[string]any{"status": "ERROR", "code": code, "error": err.Error()}
}

func handleOne(msg any) map[string]any {
	m, ok := msg.(map[string]any)
	if !ok {
		return map[string]any{"jsonrpc": "2.0", "id": nil, "error": map[string]any{"code": -32600, "message": "Invalid JSON-RPC 2.0 Request."}}
	}
	ver, _ := m["jsonrpc"].(string)
	method, hasMethod := m["method"].(string)
	if ver != "2.0" || !hasMethod {
		return map[string]any{"jsonrpc": "2.0", "id": m["id"], "error": map[string]any{"code": -32600, "message": "Invalid JSON-RPC 2.0 Request."}}
	}
	reqID, hasID := m["id"]
	if !hasID {
		return nil // JSON-RPC notification -> no response
	}
	params, _ := m["params"].(map[string]any)

	switch method {
	case "initialize":
		neg := DefaultProtocolVersion
		if pv, ok := params["protocolVersion"].(string); ok && supportedVersions[pv] {
			neg = pv
		}
		return map[string]any{
			"jsonrpc": "2.0",
			"id":      reqID,
			"result": map[string]any{
				"protocolVersion": neg,
				"capabilities":    map[string]any{"tools": map[string]any{"listChanged": false}},
				"serverInfo":      map[string]any{"name": ServerName, "version": guard.Version},
			},
		}
	case "ping":
		return map[string]any{"jsonrpc": "2.0", "id": reqID, "result": map[string]any{}}
	case "tools/list":
		return map[string]any{"jsonrpc": "2.0", "id": reqID, "result": map[string]any{"tools": Tools()}}
	case "tools/call":
		toolName, ok := params["name"].(string)
		if !ok || toolName == "" {
			return map[string]any{"jsonrpc": "2.0", "id": reqID, "error": map[string]any{"code": -32602, "message": "tools/call requires a string 'name' parameter."}}
		}
		if _, exists := toolIndex[toolName]; !exists {
			return map[string]any{"jsonrpc": "2.0", "id": reqID, "error": map[string]any{"code": -32602, "message": "Unknown tool: " + toolName}}
		}
		var args map[string]any
		if rawArgs, exists := params["arguments"]; exists && rawArgs != nil {
			var ok bool
			args, ok = rawArgs.(map[string]any)
			if !ok {
				return map[string]any{"jsonrpc": "2.0", "id": reqID, "error": map[string]any{"code": -32602, "message": "Tool arguments must be a JSON object."}}
			}
		}
		payload, isErr := ExecuteTool(toolName, args)
		pretty, _ := json.MarshalIndent(payload, "", "  ")
		return map[string]any{
			"jsonrpc": "2.0",
			"id":      reqID,
			"result": map[string]any{
				"content":           []map[string]any{{"type": "text", "text": string(pretty)}},
				"structuredContent": payload,
				"isError":           isErr,
			},
		}
	default:
		return map[string]any{"jsonrpc": "2.0", "id": reqID, "error": map[string]any{"code": -32601, "message": "Method not found: " + method}}
	}
}

// HandlePayload processes one decoded JSON value (single object or JSON-RPC batch array).
func HandlePayload(val any) any {
	if arr, isArr := val.([]any); isArr {
		if len(arr) == 0 {
			return map[string]any{"jsonrpc": "2.0", "id": nil, "error": map[string]any{"code": -32600, "message": "Invalid JSON-RPC 2.0 Request: empty batch."}}
		}
		var replies []map[string]any
		for _, item := range arr {
			if r := handleOne(item); r != nil {
				replies = append(replies, r)
			}
		}
		if len(replies) == 0 {
			return nil
		}
		return replies
	}
	if r := handleOne(val); r != nil {
		return r
	}
	return nil
}

func readMessage(br *bufio.Reader) (any, string, bool) {
	for {
		line, err := br.ReadBytes('\n')
		if len(line) == 0 && err != nil {
			return nil, "jsonl", true
		}
		trimmed := bytes.TrimSpace(line)
		if len(trimmed) == 0 {
			if err != nil {
				return nil, "jsonl", true
			}
			continue
		}
		lower := strings.ToLower(string(trimmed))
		if strings.HasPrefix(lower, "content-length:") {
			lenStr := strings.TrimSpace(string(trimmed[len("content-length:"):]))
			n, convErr := strconv.Atoi(lenStr)
			if convErr != nil || n < 0 {
				return nil, "framed", false
			}
			for {
				hdr, hErr := br.ReadBytes('\n')
				if hErr != nil || len(bytes.TrimSpace(hdr)) == 0 {
					break
				}
			}
			body := make([]byte, n)
			if _, rErr := io.ReadFull(br, body); rErr != nil {
				return nil, "framed", true
			}
			var v any
			dec := json.NewDecoder(bytes.NewReader(body))
			dec.UseNumber()
			if err := dec.Decode(&v); err != nil {
				return nil, "framed", false
			}
			return v, "framed", false
		}
		var v any
		dec := json.NewDecoder(bytes.NewReader(trimmed))
		dec.UseNumber()
		if err := dec.Decode(&v); err != nil {
			return nil, "jsonl", false
		}
		return v, "jsonl", false
	}
}

func writeMessage(w io.Writer, payload any, framing string) error {
	raw, err := json.Marshal(payload)
	if err != nil {
		return err
	}
	if framing == "framed" {
		if _, err := fmt.Fprintf(w, "Content-Length: %d\r\n\r\n", len(raw)); err != nil {
			return err
		}
		_, err = w.Write(raw)
		return err
	}
	_, err = w.Write(append(raw, '\n'))
	return err
}

// ServeStdio runs the JSON-RPC 2.0 MCP server loop over r and w until EOF.
func ServeStdio(r io.Reader, w io.Writer) error {
	br := bufio.NewReader(r)
	for {
		val, framing, eof := readMessage(br)
		if eof {
			return nil
		}
		if val == nil {
			_ = writeMessage(w, map[string]any{
				"jsonrpc": "2.0",
				"id":      nil,
				"error":   map[string]any{"code": -32700, "message": "Parse error: invalid JSON."},
			}, framing)
			continue
		}
		if resp := HandlePayload(val); resp != nil {
			if err := writeMessage(w, resp, framing); err != nil {
				return err
			}
		}
	}
}
