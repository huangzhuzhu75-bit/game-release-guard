package mcp

import (
	"bufio"
	"bytes"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"unicode/utf8"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/advanced"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

func sendJSONL(t *testing.T, msgs []any) []any {
	t.Helper()
	var in bytes.Buffer
	for _, m := range msgs {
		if s, ok := m.(string); ok {
			in.WriteString(s + "\n")
		} else {
			b, err := json.Marshal(m)
			if err != nil {
				t.Fatal(err)
			}
			in.Write(b)
			in.WriteByte('\n')
		}
	}
	var out bytes.Buffer
	if err := ServeStdio(&in, &out); err != nil {
		t.Fatalf("ServeStdio failed: %v", err)
	}
	var resps []any
	for _, line := range strings.Split(strings.TrimSpace(out.String()), "\n") {
		if strings.TrimSpace(line) == "" {
			continue
		}
		var v any
		if err := json.Unmarshal([]byte(line), &v); err != nil {
			t.Fatalf("invalid json reply %q: %v", line, err)
		}
		resps = append(resps, v)
	}
	return resps
}

func TestMCPProtocolBatchingUnknownToolAndFraming(t *testing.T) {
	// 1) Protocol contract for both 2024-11-05 and 2025-03-26 (mirrors Astra's check_mcp_contract.py)
	for _, ver := range []string{"2024-11-05", "2025-03-26"} {
		msgs := []any{
			map[string]any{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": map[string]any{"protocolVersion": ver}},
			map[string]any{"jsonrpc": "2.0", "method": "notifications/initialized"},
		}
		if ver == "2025-03-26" {
			msgs = append(msgs,
				[]any{
					map[string]any{"jsonrpc": "2.0", "id": 401, "method": "ping"},
					map[string]any{"jsonrpc": "2.0", "method": "notifications/initialized"},
					map[string]any{"jsonrpc": "2.0", "id": 402, "method": "ping"},
				},
				[]any{map[string]any{"jsonrpc": "2.0", "method": "notifications/initialized"}},
				[]any{},
			)
		}
		msgs = append(msgs,
			map[string]any{"jsonrpc": "2.0", "id": 600, "method": "tools/call", "params": map[string]any{"name": "unlisted_local_tool", "arguments": map[string]any{}}},
			map[string]any{"jsonrpc": "2.0", "id": 601, "method": "ping"},
			map[string]any{"jsonrpc": "2.0", "id": 602, "method": "tools/list"},
			"{not valid json",
		)
		resps := sendJSONL(t, msgs)
		byID := map[int]map[string]any{}
		for _, r := range resps {
			switch v := r.(type) {
			case map[string]any:
				if id, ok := v["id"].(float64); ok {
					byID[int(id)] = v
				}
			case []any:
				for _, item := range v {
					m := item.(map[string]any)
					if id, ok := m["id"].(float64); ok {
						byID[int(id)] = m
					}
				}
			}
		}
		if got := byID[1]["result"].(map[string]any)["protocolVersion"]; got != ver {
			t.Fatalf("version %s: got handshake %v", ver, got)
		}
		if ver == "2025-03-26" {
			batch, ok := resps[1].([]any)
			if !ok || len(batch) != 2 {
				t.Fatalf("expected 2-item batch reply, got %#v", resps[1])
			}
			if _, ok := byID[401]["result"].(map[string]any); !ok {
				t.Fatalf("missing 401 result: %#v", byID[401])
			}
			if _, ok := byID[402]["result"].(map[string]any); !ok {
				t.Fatalf("missing 402 result: %#v", byID[402])
			}
			emptyErr := resps[2].(map[string]any)["error"].(map[string]any)["code"].(float64)
			if int(emptyErr) != -32600 {
				t.Fatalf("expected -32600 for empty batch, got %v", emptyErr)
			}
		}
		// Unknown tool MUST be top-level JSON-RPC error -32602
		if _, hasRes := byID[600]["result"]; hasRes {
			t.Fatalf("version %s: unknown tool must not return result: %#v", ver, byID[600])
		}
		errObj, ok := byID[600]["error"].(map[string]any)
		if !ok || int(errObj["code"].(float64)) != -32602 {
			t.Fatalf("version %s: expected -32602 for unknown tool, got %#v", ver, byID[600])
		}
		if _, ok := byID[601]["result"].(map[string]any); !ok {
			t.Fatalf("ping 601 failed: %#v", byID[601])
		}
		tools := byID[602]["result"].(map[string]any)["tools"].([]any)
		if len(tools) != 15 {
			t.Fatalf("expected 15 tools, got %d", len(tools))
		}
		firstDesc, _ := tools[0].(map[string]any)["description"].(string)
		if !strings.Contains(firstDesc, " / ") || !strings.Contains(firstDesc, "只读") {
			t.Fatalf("expected bilingual default MCP description, got %q", firstDesc)
		}
	}

	// Verify explicit --lang zh and --lang en tool descriptions
	zhTools := ToolsForLang("zh")
	enTools := ToolsForLang("en")
	if len(zhTools) != 15 || len(enTools) != 15 {
		t.Fatalf("expected 15 tools for zh/en")
	}
	if strings.Contains(zhTools[0].Description, " / ") || !strings.Contains(zhTools[0].Description, "只读") {
		t.Fatalf("expected pure zh description, got %q", zhTools[0].Description)
	}
	if strings.Contains(enTools[0].Description, "只读") {
		t.Fatalf("expected pure en description, got %q", enTools[0].Description)
	}

	// 2) Content-Length framed transport
	req := `{"jsonrpc":"2.0","id":9,"method":"ping"}`
	framed := fmt.Sprintf("Content-Length: %d\r\n\r\n%s", len(req), req)
	var out bytes.Buffer
	if err := ServeStdio(strings.NewReader(framed), &out); err != nil {
		t.Fatal(err)
	}
	if !strings.HasPrefix(out.String(), "Content-Length: ") {
		t.Fatalf("expected Content-Length response, got %q", out.String())
	}
}

func TestMCPAll10ToolsConsentGatesAndAuditLock(t *testing.T) {
	tmp := t.TempDir()
	lockDir := filepath.Join(tmp, "locks")
	if err := os.MkdirAll(lockDir, 0o755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("SRG_LOCK_DIRECTORY", lockDir)

	// 1) Godot project
	gproj := filepath.Join(tmp, "godot_proj")
	_ = os.MkdirAll(gproj, 0o755)
	_ = os.WriteFile(filepath.Join(gproj, "project.godot"), []byte("config_version=5\n[application]\nrun/main_scene=\"res://main.tscn\"\n"), 0o644)
	_ = os.WriteFile(filepath.Join(gproj, "main.gd"), []byte("extends Node3D\nfunc f(): return {\"kind\": 1, \"rank\": 2}\n"), 0o644)

	gdPayload, gdErr := ExecuteTool("grg_godot_scan", map[string]any{"project": gproj})
	if gdErr {
		t.Fatalf("grg_godot_scan failed: %#v", gdPayload)
	}
	wl := gdPayload["whitelist"].([]string)
	if !strings.Contains(strings.Join(wl, ","), "kind") || !strings.Contains(strings.Join(wl, ","), "rank") {
		t.Fatalf("expected dict keys in whitelist, got %v", wl)
	}

	// 1b) Cocos Creator project
	cproj := filepath.Join(tmp, "cocos_proj")
	_ = os.MkdirAll(filepath.Join(cproj, "assets"), 0o755)
	_ = os.WriteFile(filepath.Join(cproj, "package.json"), []byte(`{"name":"demo","version":"0.1.0","creator":{"version":"3.8.5"}}`), 0o644)
	_ = os.WriteFile(filepath.Join(cproj, "assets", "boot.ts"), []byte("import { DEBUG } from 'cc/env';\nexport const x = DEBUG;\n"), 0o644)
	ccPayload, ccErr := ExecuteTool("grg_cocos_scan", map[string]any{"project": cproj})
	if ccErr || ccPayload["creator_version"] != "3.8.5" {
		t.Fatalf("grg_cocos_scan failed: err=%v payload=%#v", ccErr, ccPayload)
	}

	// 1c) GameMaker project
	gmproj := filepath.Join(tmp, "gm_proj")
	_ = os.MkdirAll(filepath.Join(gmproj, "scripts"), 0o755)
	_ = os.WriteFile(filepath.Join(gmproj, "Demo.yyp"), []byte(`{"name":"Demo","MetaData":{"IDEVersion":"2024.11.0",},}`), 0o644)
	_ = os.WriteFile(filepath.Join(gmproj, "scripts", "scr_init.gml"), []byte("var a = debug_mode;\n"), 0o644)
	gmPayload, gmErr := ExecuteTool("grg_gamemaker_scan", map[string]any{"project": gmproj})
	if gmErr || gmPayload["ide_version"] != "2024.11.0" {
		t.Fatalf("grg_gamemaker_scan failed: err=%v payload=%#v", gmErr, gmPayload)
	}

	// 2) Unity 6 project + packaged build
	uproj := filepath.Join(tmp, "unity6")
	_ = os.MkdirAll(filepath.Join(uproj, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(uproj, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(uproj, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	_ = os.WriteFile(filepath.Join(uproj, "Assets", "Game.cs"), []byte("public class Game { public int coins = 10; void Add(){ coins += 5; } }\n"), 0o644)

	// grg_plan, grg_security_inspect, grg_audit
	if p, isErr := ExecuteTool("grg_plan", map[string]any{"project": uproj}); isErr || p["engine"] != "unity" {
		t.Fatalf("grg_plan failed: %#v", p)
	}
	if p, isErr := ExecuteTool("grg_security_inspect", map[string]any{"project": uproj}); isErr {
		t.Fatalf("grg_security_inspect failed: %#v", p)
	}
	if p, isErr := ExecuteTool("grg_audit", map[string]any{"project": uproj}); isErr || p["engine"] != "unity" {
		t.Fatalf("grg_audit failed: %#v", p)
	}
	// Verify writer.lock is 0 bytes in lockDir and no reports written in uproj
	st, err := os.Stat(filepath.Join(lockDir, "writer.lock"))
	if err != nil || st.Size() != 0 {
		t.Fatalf("expected 0-byte writer.lock, got err=%v size=%v", err, st)
	}
	if _, err := os.Stat(filepath.Join(uproj, guard.StateDir)); !os.IsNotExist(err) {
		t.Fatalf("grg_audit must not create report state dir inside project")
	}

	// 3) grg_backup consent gate + dry_run + confirmed create + grg_backup_verify
	bkpDir := filepath.Join(tmp, "backups")
	if p, isErr := ExecuteTool("grg_backup", map[string]any{"project": uproj, "backup_dir": bkpDir, "dry_run": false}); !isErr || !strings.Contains(p["error"].(string), "confirm=true") {
		t.Fatalf("expected consent refusal, got %#v", p)
	}
	if p, isErr := ExecuteTool("grg_backup", map[string]any{"project": uproj, "backup_dir": bkpDir, "dry_run": true}); isErr || p["status"] != "DRY_RUN" {
		t.Fatalf("expected DRY_RUN, got %#v", p)
	}
	bkpRes, bkpErr := ExecuteTool("grg_backup", map[string]any{"project": uproj, "backup_dir": bkpDir, "dry_run": false, "confirm": true})
	if bkpErr {
		t.Fatalf("confirmed backup failed: %#v", bkpRes)
	}
	bkpPath := bkpRes["result"].(map[string]any)["backup_path"].(string)
	if v, vErr := ExecuteTool("grg_backup_verify", map[string]any{"backup": bkpPath}); vErr || v["status"] != "VERIFIED" {
		t.Fatalf("backup verify failed: %#v", v)
	}

	// 4) Unity build + grg_unity_inspect + grg_stage + grg_integrity_verify (pass + tamper)
	ubuild := filepath.Join(tmp, "u6_build")
	_ = os.MkdirAll(filepath.Join(ubuild, "Demo_Data", "Managed"), 0o755)
	_ = os.MkdirAll(filepath.Join(ubuild, "Demo_BackUpThisFolder_ButDontShipItWithYourGame"), 0o755)
	_ = os.WriteFile(filepath.Join(ubuild, "Demo.exe"), append([]byte("MZ"), make([]byte, 64)...), 0o644)
	_ = os.WriteFile(filepath.Join(ubuild, "Demo_Data", "Managed", "Assembly-CSharp.dll"), append([]byte("MZ"), make([]byte, 64)...), 0o644)
	_ = os.WriteFile(filepath.Join(ubuild, "Demo_BackUpThisFolder_ButDontShipItWithYourGame", "sym.pdb"), []byte("PDB"), 0o644)

	if p, isErr := ExecuteTool("grg_unity_inspect", map[string]any{"project": uproj, "build": ubuild}); isErr {
		t.Fatalf("grg_unity_inspect failed: %#v", p)
	}
	relDir := filepath.Join(tmp, "staged_release")
	symDir := filepath.Join(tmp, "private_symbols")
	if p, isErr := ExecuteTool("grg_stage", map[string]any{"build": ubuild, "release": relDir, "symbols": symDir, "dry_run": false}); !isErr {
		t.Fatalf("expected grg_stage consent refusal, got %#v", p)
	}
	if p, isErr := ExecuteTool("grg_stage", map[string]any{"build": ubuild, "release": relDir, "symbols": symDir, "project": uproj, "dry_run": false, "confirm": true}); isErr || p["status"] != "COMPLETE" {
		t.Fatalf("confirmed grg_stage failed: %#v", p)
	}
	if _, err := os.Stat(filepath.Join(symDir, "Demo_BackUpThisFolder_ButDontShipItWithYourGame", "sym.pdb")); err != nil {
		t.Fatalf("expected symbol file separated into private_symbols: %v", err)
	}

	// Integrity create + verify pass + 1-byte tamper fail
	manPath := filepath.Join(tmp, "rel.json")
	created, err := advanced.IntegrityCreate(relDir, "rel-001", manPath, nil)
	if err != nil {
		t.Fatal(err)
	}
	manSha := created["manifest_sha256"].(string)
	if p, isErr := ExecuteTool("grg_integrity_verify", map[string]any{"build": relDir, "manifest": manPath, "build_id": "rel-001", "expected_manifest_sha256": manSha}); isErr || p["status"] != "INTEGRITY_MATCH" {
		t.Fatalf("expected INTEGRITY_MATCH, got %#v", p)
	}
	_ = os.WriteFile(filepath.Join(relDir, "Demo.exe"), []byte("TAMPERED"), 0o644)
	if p, isErr := ExecuteTool("grg_integrity_verify", map[string]any{"build": relDir, "manifest": manPath, "build_id": "rel-001", "expected_manifest_sha256": manSha}); !isErr || p["status"] != "INTEGRITY_MISMATCH" {
		t.Fatalf("expected INTEGRITY_MISMATCH on tamper, got %#v", p)
	}

	// 5) UE 5.6 policy + grg_unreal_plan
	ue := filepath.Join(tmp, "ue56")
	_ = os.MkdirAll(filepath.Join(ue, "Config"), 0o755)
	_ = os.WriteFile(filepath.Join(ue, "Demo.uproject"), []byte(`{"FileVersion":3,"EngineAssociation":"5.6"}`), 0o644)
	_ = os.WriteFile(filepath.Join(ue, "Config", "DefaultCrypto.ini"), []byte("[/Script/CryptoKeys.CryptoKeysSettings]\nEncryptionKey=AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE=\n"), 0o644)
	cfgP := filepath.Join(tmp, "ue_pol.json")
	_ = os.WriteFile(cfgP, []byte(`{"schema":2,"engine_version":"5.6","container_policy":"pak+iostore","pak":{"index":true,"ini":true,"uasset":false,"all_assets":false,"signing":false},"assets":[{"path":"Content/*","grade":"B","loading":"startup"}]}`), 0o644)
	if p, isErr := ExecuteTool("grg_unreal_plan", map[string]any{"project": ue, "config": cfgP}); isErr || p["container_policy"] != "pak+iostore" {
		t.Fatalf("grg_unreal_plan failed: %#v", p)
	}
}

func TestMCPDeliveryBudget32KiBAndChunkPagination(t *testing.T) {
	ResetChunkCache()
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	// Build a synthetic Unity project whose grg_security_inspect JSON easily exceeds 32 KiB
	uproj := filepath.Join(tmp, "big_unity")
	_ = os.MkdirAll(filepath.Join(uproj, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(uproj, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(uproj, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	var sb strings.Builder
	for i := 0; i < 120; i++ {
		fmt.Fprintf(&sb, "void F%d() { coins += %d; }\n", i, i)
	}
	_ = os.WriteFile(filepath.Join(uproj, "Assets", "Bulk.cs"), []byte(sb.String()), 0o644)

	// 1) Over 32 KiB response must be wrapped with truncated=true and chunk_id
	wrapped, isErr := ExecuteTool("grg_security_inspect", map[string]any{"project": uproj})
	if isErr {
		t.Fatalf("grg_security_inspect failed: %#v", wrapped)
	}
	if wrapped["truncated"] != true {
		t.Fatalf("expected truncated=true for >32KiB response, got %#v", wrapped["truncated"])
	}
	totalBytes := wrapped["total_bytes"].(int)
	if totalBytes <= InlineBudgetBytes {
		t.Fatalf("expected total_bytes > %d, got %d", InlineBudgetBytes, totalBytes)
	}
	chunkID := wrapped["chunk_id"].(string)
	wrapperJSON, _ := json.MarshalIndent(wrapped, "", "  ")
	if len(wrapperJSON) > InlineBudgetBytes {
		t.Fatalf("truncated wrapper itself exceeded 32 KiB: %d bytes", len(wrapperJSON))
	}

	// 2) Page through full payload using grg_read_chunk and reassemble exact JSON
	var assembled strings.Builder
	offset := 0
	for {
		page, pErr := ExecuteTool("grg_read_chunk", map[string]any{"chunk_id": chunkID, "offset": offset, "limit": 8192})
		if pErr {
			t.Fatalf("grg_read_chunk failed at offset=%d: %#v", offset, page)
		}
		assembled.WriteString(page["content"].(string))
		if page["eof"] == true {
			break
		}
		offset = page["next_offset"].(int)
	}
	if assembled.Len() != totalBytes {
		t.Fatalf("reassembled bytes %d != total_bytes %d", assembled.Len(), totalBytes)
	}
	var full map[string]any
	if err := json.Unmarshal([]byte(assembled.String()), &full); err != nil {
		t.Fatalf("reassembled chunk payload is not valid JSON: %v", err)
	}
	if full["status"] != "INSPECTED" {
		t.Fatalf("unexpected reassembled status: %#v", full["status"])
	}

	// 3) LRU eviction at MaxCachedChunks (16): adding 16 more evicts the oldest
	for i := 0; i < MaxCachedChunks; i++ {
		sessionChunks.Put("grg_security_inspect", []byte(fmt.Sprintf(`{"n":%d}`, i)))
	}
	if miss, mErr := ExecuteTool("grg_read_chunk", map[string]any{"chunk_id": chunkID}); !mErr || miss["code"] != "CHUNK_NOT_FOUND" {
		t.Fatalf("expected evicted chunk to return CHUNK_NOT_FOUND, got err=%v payload=%#v", mErr, miss)
	}

	// 4) Small response (<= 32 KiB) must remain completely unchanged (no truncated key)
	small, sErr := ExecuteTool("grg_plan", map[string]any{"project": uproj})
	if sErr {
		t.Fatalf("grg_plan failed: %#v", small)
	}
	if _, hasTrunc := small["truncated"]; hasTrunc {
		t.Fatalf("small response must not be wrapped: %#v", small)
	}
}

func TestMCPProfileSupportAcrossFiveReadOnlyTools(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	// Pure single-player Unity project -> auto resolves to offline
	uPure := filepath.Join(tmp, "u6_sp")
	_ = os.MkdirAll(filepath.Join(uPure, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(uPure, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(uPure, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	_ = os.WriteFile(filepath.Join(uPure, "Assets", "Player.cs"), []byte("public class Player { public int hp = 10; }\n"), 0o644)

	pureAuto, isErr := ExecuteTool("grg_audit", map[string]any{"project": uPure})
	if isErr || pureAuto["deployment_profile"] != "offline" || pureAuto["profile_source"] != "auto" || pureAuto["status"] == "BLOCKED" {
		t.Fatalf("expected auto->offline grg_audit on single-player, got err=%v payload=%#v", isErr, pureAuto)
	}

	// Multiplayer Unity project -> auto resolves to online and blocks; manual offline overrides cleanly
	uproj := filepath.Join(tmp, "u6")
	_ = os.MkdirAll(filepath.Join(uproj, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(uproj, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(uproj, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	_ = os.WriteFile(filepath.Join(uproj, "Assets", "Api.cs"), []byte("const string U = \"http://api.game-online.test/v1\";\n"), 0o644)

	autoOnline, isErr := ExecuteTool("grg_audit", map[string]any{"project": uproj})
	if isErr || autoOnline["deployment_profile"] != "online" || autoOnline["profile_source"] != "auto" || autoOnline["status"] != "BLOCKED" {
		t.Fatalf("expected auto->online grg_audit BLOCKED, got err=%v payload=%#v", isErr, autoOnline)
	}
	offAudit, isErr := ExecuteTool("grg_audit", map[string]any{"project": uproj, "profile": "offline"})
	if isErr || offAudit["deployment_profile"] != "offline" || offAudit["profile_source"] != "manual" || offAudit["status"] == "BLOCKED" {
		t.Fatalf("expected manual offline grg_audit non-blocked, got err=%v payload=%#v", isErr, offAudit)
	}
	onAudit, isErr := ExecuteTool("grg_audit", map[string]any{"project": uproj, "profile": "online"})
	if isErr || onAudit["deployment_profile"] != "online" || onAudit["profile_source"] != "manual" || onAudit["status"] != "BLOCKED" {
		t.Fatalf("expected manual online grg_audit BLOCKED, got err=%v payload=%#v", isErr, onAudit)
	}

	// Invalid profile rejected cleanly
	badRes, badErr := ExecuteTool("grg_plan", map[string]any{"project": uproj, "profile": "unknown_mode"})
	if !badErr || badRes["code"] != "INVALID_DEPLOYMENT_PROFILE" {
		t.Fatalf("expected INVALID_DEPLOYMENT_PROFILE error, got err=%v payload=%#v", badErr, badRes)
	}

	// grg_plan with auto detects online
	onPlan, pErr := ExecuteTool("grg_plan", map[string]any{"project": uproj})
	if pErr || onPlan["deployment_profile"] != "online" || onPlan["profile_source"] != "auto" {
		t.Fatalf("expected auto online grg_plan, got err=%v payload=%#v", pErr, onPlan)
	}

	// grg_godot_scan with explicit online
	gdproj := filepath.Join(tmp, "gd")
	_ = os.MkdirAll(gdproj, 0o755)
	_ = os.WriteFile(filepath.Join(gdproj, "project.godot"), []byte("config_version=5\n"), 0o644)
	_ = os.WriteFile(filepath.Join(gdproj, "main.gd"), []byte("extends Node\nvar t = TLSOptions.client_unsafe()\n"), 0o644)
	gdOn, gdErr := ExecuteTool("grg_godot_scan", map[string]any{"project": gdproj, "profile": "online"})
	if gdErr || gdOn["deployment_profile"] != "online" || gdOn["status"] != "BLOCKED" {
		t.Fatalf("expected online grg_godot_scan BLOCKED, got err=%v payload=%#v", gdErr, gdOn)
	}
}

func TestMCPPatchCheckOfflineTool(t *testing.T) {
	tmp := t.TempDir()
	b1 := filepath.Join(tmp, "b1")
	b2 := filepath.Join(tmp, "b2")
	_ = os.MkdirAll(b1, 0o755)
	_ = os.MkdirAll(b2, 0o755)
	_ = os.WriteFile(filepath.Join(b1, "Game.exe"), []byte("MZ-1"), 0o644)
	_ = os.WriteFile(filepath.Join(b2, "Game.exe"), []byte("MZ-2"), 0o644)
	_ = os.WriteFile(filepath.Join(b2, "Game.pdb"), []byte("PDB"), 0o644)

	// Verify tool stays 100% air-gapped offline (readOnlyHint=true, openWorldHint=false)
	for _, td := range Tools() {
		if td.Annotations["openWorldHint"] != false {
			t.Fatalf("MCP tool %s must keep openWorldHint=false (air-gapped offline)", td.Name)
		}
	}

	res, isErr := ExecuteTool("grg_patch_check", map[string]any{"target": b2, "baseline": b1})
	if isErr {
		t.Fatalf("grg_patch_check returned tool error: %#v", res)
	}
	if res["status"] != "BLOCKED" || res["patch_detected"] != true || res["re_seal_required"] != true || res["blocking"] != 1 {
		t.Fatalf("unexpected grg_patch_check dirty result: %#v", res)
	}

	_ = os.Remove(filepath.Join(b2, "Game.pdb"))
	resClean, isErr := ExecuteTool("grg_patch_check", map[string]any{"target": b2, "baseline": b1})
	if isErr || resClean["status"] != "PATCH_DETECTED" || resClean["blocking"] != 0 {
		t.Fatalf("unexpected grg_patch_check clean result: err=%v %#v", isErr, resClean)
	}
}

func sendJSONLRaw(t *testing.T, msgs []any) [][]byte {
	t.Helper()
	var in bytes.Buffer
	for _, m := range msgs {
		b, err := json.Marshal(m)
		if err != nil {
			t.Fatal(err)
		}
		in.Write(b)
		in.WriteByte('\n')
	}
	var out bytes.Buffer
	if err := ServeStdio(&in, &out); err != nil {
		t.Fatalf("ServeStdio failed: %v", err)
	}
	var lines [][]byte
	for _, rawLine := range bytes.Split(bytes.TrimRight(out.Bytes(), "\n"), []byte("\n")) {
		if len(bytes.TrimSpace(rawLine)) == 0 {
			continue
		}
		lines = append(lines, rawLine)
	}
	return lines
}

func TestMCPIntegrity460DiffPaginatesUnder32KiBAndPreservesError(t *testing.T) {
	ResetChunkCache()
	tmp := t.TempDir()
	buildDir := filepath.Join(tmp, "build")
	if err := os.MkdirAll(buildDir, 0o755); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 460; i++ {
		rel := filepath.Join(buildDir, fmt.Sprintf("assets/sector_%02d/item_data_%04d_payload_entry.bin", i%10, i))
		if err := os.MkdirAll(filepath.Dir(rel), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(rel, []byte("x"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	// Point verify at a build dir with only Game.exe so all 460 asset files are missing!
	_ = os.WriteFile(filepath.Join(buildDir, "Game.exe"), []byte("MZ"), 0o644)
	manPath := filepath.Join(tmp, "manifest.json")
	created, err := advanced.IntegrityCreate(buildDir, "rel-460", manPath, nil)
	if err != nil {
		t.Fatal(err)
	}
	manSha := created["manifest_sha256"].(string)

	emptyBuild := filepath.Join(tmp, "empty_build")
	if err := os.MkdirAll(emptyBuild, 0o755); err != nil {
		t.Fatal(err)
	}
	_ = os.WriteFile(filepath.Join(emptyBuild, "Game.exe"), []byte("MZ"), 0o644)

	rawLines := sendJSONLRaw(t, []any{
		map[string]any{
			"jsonrpc": "2.0",
			"id":      701,
			"method":  "tools/call",
			"params": map[string]any{
				"name": "grg_integrity_verify",
				"arguments": map[string]any{
					"build":                    emptyBuild,
					"manifest":                 manPath,
					"build_id":                 "rel-460",
					"expected_manifest_sha256": manSha,
				},
			},
		},
	})
	if len(rawLines) != 1 {
		t.Fatalf("expected 1 JSONL line, got %d", len(rawLines))
	}
	if len(rawLines[0]) > InlineBudgetBytes {
		t.Fatalf("460-item integrity diff JSONL line exceeded 32 KiB: %d B > %d B", len(rawLines[0]), InlineBudgetBytes)
	}
	var resp map[string]any
	if err := json.Unmarshal(rawLines[0], &resp); err != nil {
		t.Fatal(err)
	}
	res := resp["result"].(map[string]any)
	if res["isError"] != true {
		t.Fatalf("expected isError=true on 460-item integrity mismatch, got %#v", res["isError"])
	}
	sc := res["structuredContent"].(map[string]any)
	if sc["truncated"] != true || sc["status"] != "INTEGRITY_MISMATCH" || sc["has_more"] != true {
		t.Fatalf("expected truncated error wrapper, got %#v", sc)
	}
	chunkID := sc["chunk_id"].(string)
	wantSHA := sc["sha256"].(string)
	totalBytes := int(sc["total_bytes"].(float64))
	if len(wantSHA) != 64 {
		t.Fatalf("expected 64-hex sha256, got %q", wantSHA)
	}

	// Reassemble using default grg_read_chunk calls (no limit arg) over JSONL wire, verifying EVERY line <= 32768 B
	var assembled bytes.Buffer
	offset := 0
	for {
		pageLines := sendJSONLRaw(t, []any{
			map[string]any{
				"jsonrpc": "2.0",
				"id":      702,
				"method":  "tools/call",
				"params": map[string]any{
					"name":      "grg_read_chunk",
					"arguments": map[string]any{"chunk_id": chunkID, "offset": offset},
				},
			},
		})
		if len(pageLines) != 1 {
			t.Fatalf("expected 1 page line, got %d", len(pageLines))
		}
		if len(pageLines[0]) > InlineBudgetBytes {
			t.Fatalf("default grg_read_chunk JSONL line exceeded 32 KiB: %d B > %d B", len(pageLines[0]), InlineBudgetBytes)
		}
		var pResp map[string]any
		if err := json.Unmarshal(pageLines[0], &pResp); err != nil {
			t.Fatal(err)
		}
		pRes := pResp["result"].(map[string]any)
		if pRes["isError"] != false {
			t.Fatalf("grg_read_chunk failed: %#v", pRes)
		}
		pSC := pRes["structuredContent"].(map[string]any)
		chunkStr := pSC["content"].(string)
		retBytes := int(pSC["returned_bytes"].(float64))
		if len([]byte(chunkStr)) != retBytes {
			t.Fatalf("utf8 byte len %d != returned_bytes %d", len([]byte(chunkStr)), retBytes)
		}
		if strings.ContainsRune(chunkStr, utf8.RuneError) {
			t.Fatalf("unexpected U+FFFD replacement char in chunk")
		}
		assembled.WriteString(chunkStr)
		if pSC["has_more"] == false {
			break
		}
		offset = int(pSC["next_offset"].(float64))
	}
	if assembled.Len() != totalBytes {
		t.Fatalf("reassembled len %d != total_bytes %d", assembled.Len(), totalBytes)
	}
	if gotSHA := guard.DigestBytes(assembled.Bytes()); gotSHA != wantSHA {
		t.Fatalf("reassembled sha256 %s != expected %s", gotSHA, wantSHA)
	}
	var full map[string]any
	if err := json.Unmarshal(assembled.Bytes(), &full); err != nil {
		t.Fatalf("invalid reassembled JSON: %v", err)
	}
	missing := full["result"].(map[string]any)["missing"].([]any)
	if len(missing) != 460 {
		t.Fatalf("expected 460 missing files after reassembly, got %d", len(missing))
	}

	// Also verify max limit=28672 stays strictly <= 32768 B on the complete serialized JSONL line
	maxLines := sendJSONLRaw(t, []any{
		map[string]any{
			"jsonrpc": "2.0",
			"id":      703,
			"method":  "tools/call",
			"params": map[string]any{
				"name":      "grg_read_chunk",
				"arguments": map[string]any{"chunk_id": chunkID, "offset": 0, "limit": MaxChunkLimit},
			},
		},
	})
	if len(maxLines[0]) > InlineBudgetBytes {
		t.Fatalf("grg_read_chunk limit=%d exceeded 32 KiB wire line: %d B", MaxChunkLimit, len(maxLines[0]))
	}
}

func TestMCPBoundaryInlineWireBudgetAndUTF8StrictChunkSlicing(t *testing.T) {
	ResetChunkCache()

	// 1) Boundary inline success vs truncated: build payloads right below and above 32 KiB wire line
	for _, n := range []int{1000, 12000, 15000, 18000, 33000} {
		payload := map[string]any{"status": "OK", "blob": strings.Repeat("a", n)}
		out := applyDeliveryBudget("grg_plan", payload, false, 901)
		wire := serializedWireBytes(buildToolCallResponse(901, out, false))
		if wire > InlineBudgetBytes {
			t.Fatalf("n=%d produced wire line %d B > %d B", n, wire, InlineBudgetBytes)
		}
		if n == 1000 && out["truncated"] == true {
			t.Fatalf("small payload n=%d should stay inline", n)
		}
		if n >= 18000 && out["truncated"] != true {
			t.Fatalf("large payload n=%d should paginate to keep wire line <= 32 KiB", n)
		}
	}

	// 2) Exact 4-byte UTF-8 rune boundary tests (😀 = 4 UTF-8 bytes)
	raw := []byte(`{"status":"OK","file":"prefix_😀_suffix_𠀀_end"}`)
	wantSHA := guard.DigestBytes(raw)
	chunkID := sessionChunks.Put("grg_audit", raw)
	emojiIdx := bytes.Index(raw, []byte("😀"))
	if emojiIdx < 0 {
		t.Fatal("missing 4-byte utf8 rune in fixture")
	}

	// 2a) limit=1 at start of 4-byte UTF-8 char -> LIMIT_TOO_SMALL_FOR_UTF8_CHAR
	pSmall, isErr := ExecuteTool("grg_read_chunk", map[string]any{"chunk_id": chunkID, "offset": emojiIdx, "limit": 1})
	if !isErr || pSmall["code"] != "LIMIT_TOO_SMALL_FOR_UTF8_CHAR" {
		t.Fatalf("expected LIMIT_TOO_SMALL_FOR_UTF8_CHAR for limit=1 on 4-byte char, got err=%v payload=%#v", isErr, pSmall)
	}

	// 2b) mid-character offset (continuation byte) -> INVALID_UTF8_OFFSET
	pMid, isErr := ExecuteTool("grg_read_chunk", map[string]any{"chunk_id": chunkID, "offset": emojiIdx + 1, "limit": 3})
	if !isErr || pMid["code"] != "INVALID_UTF8_OFFSET" {
		t.Fatalf("expected INVALID_UTF8_OFFSET for mid-rune offset, got err=%v payload=%#v", isErr, pMid)
	}

	// 2c) limit=4 at start of 4-byte UTF-8 char -> exact 4 bytes, zero U+FFFD
	pExact, isErr := ExecuteTool("grg_read_chunk", map[string]any{"chunk_id": chunkID, "offset": emojiIdx, "limit": 4})
	if isErr {
		t.Fatalf("limit=4 on 4-byte char failed: %#v", pExact)
	}
	if pExact["returned_bytes"] != 4 || pExact["content"] != "😀" || pExact["next_offset"] != emojiIdx+4 {
		t.Fatalf("unexpected exact 4-byte slice: %#v", pExact)
	}

	// 2d) Full cursor reassembly with small limit=5 across 4-byte UTF-8 chars matches exact SHA-256
	var buf bytes.Buffer
	off := 0
	for {
		pg, pgErr := ExecuteTool("grg_read_chunk", map[string]any{"chunk_id": chunkID, "offset": off, "limit": 5})
		if pgErr {
			t.Fatalf("cursor page failed at offset=%d: %#v", off, pg)
		}
		txt := pg["content"].(string)
		rb := pg["returned_bytes"].(int)
		if len([]byte(txt)) != rb || rb > 5 || strings.ContainsRune(txt, utf8.RuneError) {
			t.Fatalf("invariant violation at offset=%d: rb=%d len=%d txt=%q", off, rb, len([]byte(txt)), txt)
		}
		buf.WriteString(txt)
		if pg["eof"] == true {
			break
		}
		off = pg["next_offset"].(int)
	}
	if got := guard.DigestBytes(buf.Bytes()); got != wantSHA {
		t.Fatalf("full UTF-8 cursor reassembly sha256 %s != %s", got, wantSHA)
	}
}

func TestBatchResponsesFitBothCompleteFrames(t *testing.T) {
	ResetChunkCache()
	project := t.TempDir()
	if err := os.WriteFile(filepath.Join(project, "project.godot"), []byte("config_version=5\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 170; i++ {
		name := fmt.Sprintf("track_%03d_🍊_environment_transition_controller.gd", i)
		if err := os.WriteFile(filepath.Join(project, name), []byte("extends Node\n"), 0o644); err != nil {
			t.Fatal(err)
		}
	}

	ids := []string{"one", "two-🍊"}
	for _, framing := range []string{"jsonl", "framed"} {
		t.Run(framing, func(t *testing.T) {
			batch := make([]map[string]any, 0, len(ids))
			for _, id := range ids {
				batch = append(batch, map[string]any{
					"jsonrpc": "2.0", "id": id, "method": "tools/call",
					"params": map[string]any{
						"name": "grg_godot_scan", "arguments": map[string]any{"project": project},
					},
				})
			}
			var request, response bytes.Buffer
			if err := writeMessage(&request, batch, framing); err != nil {
				t.Fatal(err)
			}
			if err := ServeStdio(&request, &response); err != nil {
				t.Fatal(err)
			}
			if response.Len() > InlineBudgetBytes {
				t.Fatalf("complete frame has %d bytes", response.Len())
			}
			reader := bufio.NewReader(&response)
			decoded, receivedFraming, eof := readMessage(reader)
			got, ok := decoded.([]any)
			if !ok || eof || receivedFraming != framing || len(got) != len(ids) {
				t.Fatalf("expected one batch frame with %d replies", len(ids))
			}
			paged := false
			for i, raw := range got {
				reply := raw.(map[string]any)
				res := reply["result"].(map[string]any)
				if reply["id"] != ids[i] || res["isError"] != false {
					t.Fatalf("mismatched response ID or state for %s", ids[i])
				}
				payload := res["structuredContent"].(map[string]any)
				if chunkID, ok := payload["chunk_id"].(string); ok {
					paged = true
					entry, ok := sessionChunks.Get(chunkID)
					if !ok || guard.DigestBytes(entry.data) != payload["sha256"] {
						t.Fatalf("missing or corrupt cached reply for %s", ids[i])
					}
				}
			}
			if !paged {
				t.Fatal("over-budget batch did not page any result")
			}
		})
	}
}

func TestMCPDemoCheckAnd32KiBPagination(t *testing.T) {
	ResetChunkCache()
	tmp := t.TempDir()
	demoDir := filepath.Join(tmp, "demo_build")
	if err := os.MkdirAll(demoDir, 0o755); err != nil {
		t.Fatal(err)
	}
	_ = os.WriteFile(filepath.Join(demoDir, "Game.exe"), []byte("MZ-DEMO"), 0o644)
	_ = os.WriteFile(filepath.Join(demoDir, "Level01_Tutorial.unity"), []byte("demo-scene"), 0o644)

	// 1. Read-only allowlist preview via grg_demo_check
	prev, isErr := ExecuteTool("grg_demo_check", map[string]any{"build": demoDir, "preview_allowlist": true})
	if isErr || prev["status"] != "PREVIEW" || prev["file_count"] != 2 {
		t.Fatalf("unexpected grg_demo_check preview: err=%v %#v", isErr, prev)
	}

	// Write allowlist on disk and verify CLEAN
	allowPath := filepath.Join(tmp, "allowlist.json")
	if _, err := guard.InitDemoAllowlist(demoDir, allowPath); err != nil {
		t.Fatal(err)
	}
	clean, isErr := ExecuteTool("grg_demo_check", map[string]any{"build": demoDir, "allowlist": allowPath})
	if isErr || clean["status"] != "CLEAN" || clean["unexpected_count"] != 0 {
		t.Fatalf("unexpected grg_demo_check clean: err=%v %#v", isErr, clean)
	}

	// 2. Drop 220 unexpected UTF-8 full-game files to force > 32 KiB JSONL pagination
	for i := 0; i < 220; i++ {
		rel := filepath.Join(demoDir, fmt.Sprintf("未发布关卡/终极Boss_%03d_secret_fullgame_asset.unity", i))
		if err := os.MkdirAll(filepath.Dir(rel), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(rel, []byte("secret"), 0o644); err != nil {
			t.Fatal(err)
		}
	}

	rawLines := sendJSONLRaw(t, []any{
		map[string]any{
			"jsonrpc": "2.0",
			"id":      801,
			"method":  "tools/call",
			"params": map[string]any{
				"name":      "grg_demo_check",
				"arguments": map[string]any{"build": demoDir, "allowlist": allowPath},
			},
		},
	})
	if len(rawLines) != 1 {
		t.Fatalf("expected 1 JSONL line, got %d", len(rawLines))
	}
	if len(rawLines[0])+1 > InlineBudgetBytes {
		t.Fatalf("grg_demo_check JSONL line exceeded 32 KiB: %d B", len(rawLines[0])+1)
	}
	var resp map[string]any
	if err := json.Unmarshal(rawLines[0], &resp); err != nil {
		t.Fatal(err)
	}
	sc := resp["result"].(map[string]any)["structuredContent"].(map[string]any)
	if sc["truncated"] != true || sc["status"] != "BLOCKED" || sc["has_more"] != true {
		t.Fatalf("expected truncated BLOCKED demo-check wrapper, got %#v", sc)
	}
	chunkID := sc["chunk_id"].(string)
	wantSHA := sc["sha256"].(string)

	var assembled bytes.Buffer
	offset := 0
	for {
		pLines := sendJSONLRaw(t, []any{
			map[string]any{
				"jsonrpc": "2.0",
				"id":      802,
				"method":  "tools/call",
				"params": map[string]any{
					"name":      "grg_read_chunk",
					"arguments": map[string]any{"chunk_id": chunkID, "offset": offset},
				},
			},
		})
		if len(pLines) != 1 || len(pLines[0])+1 > InlineBudgetBytes {
			t.Fatalf("grg_read_chunk line exceeded 32 KiB or bad count: n=%d len=%d", len(pLines), len(pLines[0]))
		}
		var pResp map[string]any
		if err := json.Unmarshal(pLines[0], &pResp); err != nil {
			t.Fatal(err)
		}
		pSC := pResp["result"].(map[string]any)["structuredContent"].(map[string]any)
		chunkStr := pSC["content"].(string)
		if !utf8.ValidString(chunkStr) || strings.ContainsRune(chunkStr, utf8.RuneError) {
			t.Fatalf("invalid UTF-8 slice in grg_demo_check pagination")
		}
		assembled.WriteString(chunkStr)
		if pSC["has_more"] == false {
			break
		}
		offset = int(pSC["next_offset"].(float64))
	}
	if guard.DigestBytes(assembled.Bytes()) != wantSHA {
		t.Fatalf("reassembled grg_demo_check sha256 mismatch")
	}
	var full map[string]any
	if err := json.Unmarshal(assembled.Bytes(), &full); err != nil {
		t.Fatal(err)
	}
	if full["status"] != "BLOCKED" || full["unexpected_count"] != float64(220) {
		t.Fatalf("expected reassembled BLOCKED with 220 unexpected files, got status=%v count=%v", full["status"], full["unexpected_count"])
	}
}

func makeMCPSyntheticPE(signed bool) []byte {
	const peOff = 0x80
	const optSize = 240
	const numDirOff = 108
	const secDirOff = 144
	certOff := (peOff + 24 + optSize + 7) &^ 7
	buf := make([]byte, certOff)
	buf[0], buf[1] = 'M', 'Z'
	binary.LittleEndian.PutUint32(buf[0x3C:0x40], uint32(peOff))
	copy(buf[peOff:peOff+4], []byte{'P', 'E', 0, 0})
	binary.LittleEndian.PutUint16(buf[peOff+20:peOff+22], uint16(optSize))
	opt := buf[peOff+24 : peOff+24+optSize]
	binary.LittleEndian.PutUint16(opt[0:2], 0x020B)
	binary.LittleEndian.PutUint32(opt[numDirOff:numDirOff+4], 16)
	if signed {
		cert := make([]byte, 32)
		binary.LittleEndian.PutUint32(cert[0:4], uint32(len(cert)))
		binary.LittleEndian.PutUint16(cert[4:6], 0x0200)
		binary.LittleEndian.PutUint16(cert[6:8], 0x0002)
		copy(cert[8:], []byte("SYNTHETIC-PLACEHOLDER-00"))
		binary.LittleEndian.PutUint32(opt[secDirOff:secDirOff+4], uint32(certOff))
		binary.LittleEndian.PutUint32(opt[secDirOff+4:secDirOff+8], uint32(len(cert)))
		buf = append(buf, cert...)
	}
	return buf
}

func TestMCPAuthenticodeAuditAndGodotScan(t *testing.T) {
	ResetChunkCache()
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	uproj := filepath.Join(tmp, "u6")
	_ = os.MkdirAll(filepath.Join(uproj, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(uproj, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(uproj, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)

	unsignedDir := filepath.Join(tmp, "win_unsigned")
	_ = os.MkdirAll(unsignedDir, 0o755)
	_ = os.WriteFile(filepath.Join(unsignedDir, "Game.exe"), makeMCPSyntheticPE(false), 0o644)

	signedDir := filepath.Join(tmp, "win_signed")
	_ = os.MkdirAll(signedDir, 0o755)
	_ = os.WriteFile(filepath.Join(signedDir, "Game.exe"), makeMCPSyntheticPE(true), 0o644)

	// grg_audit unsigned vs signed
	resU, isErr := ExecuteTool("grg_audit", map[string]any{"project": uproj, "build": unsignedDir})
	if isErr {
		t.Fatalf("grg_audit unsigned failed: %#v", resU)
	}
	authU := resU["authenticode"].(map[string]any)
	if authU["unsigned_count"] != 1 || authU["signed_count"] != 0 {
		t.Fatalf("expected 1 unsigned in grg_audit, got %#v", authU)
	}
	resS, isErr := ExecuteTool("grg_audit", map[string]any{"project": uproj, "build": signedDir})
	if isErr {
		t.Fatalf("grg_audit signed failed: %#v", resS)
	}
	authS := resS["authenticode"].(map[string]any)
	if authS["unsigned_count"] != 0 || authS["signed_count"] != 1 {
		t.Fatalf("expected 1 signed in grg_audit, got %#v", authS)
	}

	// grg_godot_scan with optional --build
	gproj := filepath.Join(tmp, "godot")
	_ = os.MkdirAll(gproj, 0o755)
	_ = os.WriteFile(filepath.Join(gproj, "project.godot"), []byte("config_version=5\n"), 0o644)
	_ = os.WriteFile(filepath.Join(gproj, "main.gd"), []byte("extends Node\n"), 0o644)
	gRes, gErr := ExecuteTool("grg_godot_scan", map[string]any{"project": gproj, "build": unsignedDir})
	if gErr {
		t.Fatalf("grg_godot_scan unsigned failed: %#v", gRes)
	}
	gAuth := gRes["authenticode"].(map[string]any)
	if gAuth["unsigned_count"] != 1 {
		t.Fatalf("expected 1 unsigned in grg_godot_scan, got %#v", gAuth)
	}

	for name, data := range map[string][]byte{
		"Text.exe":  []byte("NOT AN EXECUTABLE"),
		"Short.dll": makeMCPSyntheticPE(true)[:100],
	} {
		if err := os.WriteFile(filepath.Join(signedDir, name), data, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	for _, tc := range []struct{ tool, project string }{{"grg_audit", uproj}, {"grg_godot_scan", gproj}} {
		out, failed := ExecuteTool(tc.tool, map[string]any{"project": tc.project, "build": signedDir})
		counts, ok := out["authenticode"].(map[string]any)
		if failed || !ok || counts["scanned_count"] != 3 || counts["signed_count"] != 1 || counts["unsigned_count"] != 0 || counts["invalid_count"] != 1 || counts["unknown_count"] != 1 {
			t.Fatalf("%s misclassified mixed input: %#v", tc.tool, counts)
		}
	}
}
