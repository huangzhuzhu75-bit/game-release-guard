// Package mcp implements a zero-dependency local MCP (Model Context Protocol)
// JSON-RPC 2.0 stdio server supporting both newline-delimited JSONL and
// Content-Length framed transport, MCP 2024-11-05 & 2025-03-26, JSON-RPC
// batching, top-level -32602 unknown-tool protocol errors, 32 KiB inline
// delivery budget with LRU session chunk pagination, and 15 local offline tools.
package mcp

import (
	"bufio"
	"bytes"
	"container/list"
	"encoding/json"
	"io"
	"os"
	"slices"
	"strconv"
	"strings"
	"sync"
	"unicode/utf8"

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
	InlineBudgetBytes      = 32768
	MaxCachedChunks        = 16
	DefaultChunkLimit      = 8192
	MaxChunkLimit          = 28672
	PreviewBytes           = 4096
	defaultBudgetReqID     = "00000000-0000-0000-0000-000000000000"
)

const paginationHint = "Full response exceeded the 32 KiB serialized JSON-RPC response budget and is retained in this MCP session cache. Do NOT re-run the tool; call grg_read_chunk with chunk_id and offset to page through the rest (or offset=0 from start)."

type cachedChunk struct {
	id     string
	tool   string
	data   []byte
	sha256 string
}

type chunkGroup struct {
	id     string
	chunks map[string]*cachedChunk
}

type chunkLRU struct {
	mu      sync.Mutex
	maxSize int
	order   *list.List
	items   map[string]*list.Element
}

func newChunkLRU(maxSize int) *chunkLRU {
	return &chunkLRU{
		maxSize: maxSize,
		order:   list.New(),
		items:   map[string]*list.Element{},
	}
}

func (c *chunkLRU) Put(tool string, data []byte) string {
	return c.putGrouped(tool, data, "")
}

func (c *chunkLRU) putGrouped(tool string, data []byte, group string) string {
	c.mu.Lock()
	defer c.mu.Unlock()
	nonce := guard.RandomHex(8)
	id := "chk-" + nonce
	if group == "" {
		group = id
	} else {
		id = group + "." + nonce
	}
	el := c.items[group]
	if el == nil {
		el = c.order.PushFront(&chunkGroup{id: group, chunks: map[string]*cachedChunk{}})
		c.items[group] = el
	}
	cp := append([]byte(nil), data...)
	el.Value.(*chunkGroup).chunks[id] = &cachedChunk{id: id, tool: tool, data: cp, sha256: guard.DigestBytes(cp)}
	c.order.MoveToFront(el)
	for c.order.Len() > c.maxSize {
		oldest := c.order.Back()
		c.order.Remove(oldest)
		delete(c.items, oldest.Value.(*chunkGroup).id)
	}
	return id
}

func (c *chunkLRU) Get(id string) (*cachedChunk, bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	group, _, _ := strings.Cut(id, ".")
	el, ok := c.items[group]
	if !ok {
		return nil, false
	}
	entry, ok := el.Value.(*chunkGroup).chunks[id]
	if ok {
		c.order.MoveToFront(el)
	}
	return entry, ok
}

func (c *chunkLRU) Reset() {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.order = list.New()
	c.items = map[string]*list.Element{}
}

var sessionChunks = newChunkLRU(MaxCachedChunks)

// ResetChunkCache clears the in-memory session chunk cache (primarily for tests).
func ResetChunkCache() {
	sessionChunks.Reset()
}

func utf8SafeSliceStrict(data []byte, offset, limit int) ([]byte, int, error) {
	total := len(data)
	if offset < 0 {
		return nil, 0, guard.NewError("Argument 'offset' must be >= 0.")
	}
	if offset >= total {
		return nil, total, nil
	}
	if (data[offset] & 0xC0) == 0x80 {
		return nil, offset, guard.NewCodedError("INVALID_UTF8_OFFSET", "Offset falls inside a multi-byte UTF-8 character; pass a valid UTF-8 character boundary offset (such as 0 or a previous next_offset).")
	}
	if limit < 1 {
		return nil, offset, guard.NewError("Argument 'limit' must be >= 1.")
	}
	end := offset + limit
	if end > total {
		end = total
	}
	if end < total {
		for end > offset && (data[end]&0xC0) == 0x80 {
			end--
		}
		if end == offset {
			return nil, offset, guard.NewCodedError("LIMIT_TOO_SMALL_FOR_UTF8_CHAR", "Requested limit is smaller than the UTF-8 byte length of the character at offset; increase limit (at least 4 bytes for any UTF-8 character).")
		}
	}
	slice := data[offset:end]
	if !utf8.Valid(slice) {
		return nil, offset, guard.NewCodedError("INVALID_UTF8_OFFSET", "Selected byte range is not valid UTF-8; pass a valid UTF-8 character boundary offset.")
	}
	return slice, end, nil
}

func buildToolCallResponse(reqID any, payload map[string]any, isErr bool) map[string]any {
	compact, _ := json.Marshal(payload)
	return map[string]any{
		"jsonrpc": "2.0",
		"id":      reqID,
		"result": map[string]any{
			"content":           []map[string]any{{"type": "text", "text": string(compact)}},
			"structuredContent": payload,
			"isError":           isErr,
		},
	}
}

func serializedWireBytes(resp any) int {
	raw, err := json.Marshal(resp)
	if err != nil {
		return InlineBudgetBytes + 1
	}
	return len(raw)
}

func budgetID(reqID any) any {
	if reqID == nil {
		return defaultBudgetReqID
	}
	return reqID
}

func applyDeliveryBudget(toolName string, payload map[string]any, isErr bool, reqID any) map[string]any {
	if toolName == "grg_read_chunk" {
		return payload
	}
	if _, ok := toolIndex[toolName]; !ok {
		return payload
	}
	bID := budgetID(reqID)
	limit := responseBodyLimit("jsonl")
	if serializedWireBytes(buildToolCallResponse(bID, payload, isErr)) <= limit {
		return payload
	}
	return paginateToolPayload(toolName, payload, isErr, bID, limit, "", PreviewBytes)
}

func paginateToolPayload(toolName string, payload map[string]any, isErr bool, reqID any, limit int, group string, previewLimit int) map[string]any {
	raw, err := json.Marshal(payload)
	if err != nil {
		return payload
	}
	chunkID := sessionChunks.putGrouped(toolName, raw, group)
	digest := guard.DigestBytes(raw)
	for {
		var previewBytes []byte
		nextOff := 0
		if previewLimit > 0 {
			pb, no, sErr := utf8SafeSliceStrict(raw, 0, previewLimit)
			if sErr == nil {
				previewBytes = pb
				nextOff = no
			}
		}
		hasMore := nextOff < len(raw)
		var nextField any = nextOff
		if !hasMore {
			nextField = nil
		}
		out := map[string]any{
			"truncated":      true,
			"tool":           toolName,
			"chunk_id":       chunkID,
			"offset":         0,
			"returned_bytes": len(previewBytes),
			"total_bytes":    len(raw),
			"budget_bytes":   InlineBudgetBytes,
			"next_offset":    nextField,
			"has_more":       hasMore,
			"sha256":         digest,
			"preview":        string(previewBytes),
			"hint":           paginationHint,
		}
		if st, ok := payload["status"]; ok {
			out["status"] = st
		}
		if isErr {
			out["is_error"] = true
		}
		if serializedWireBytes(buildToolCallResponse(reqID, out, isErr)) <= limit || previewLimit == 0 {
			return out
		}
		previewLimit /= 2
		if previewLimit < 4 {
			previewLimit = 0
		}
	}
}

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

func normalizeLang(lang string) string {
	s := strings.ToLower(strings.TrimSpace(lang))
	if s == "" {
		s = strings.ToLower(strings.TrimSpace(os.Getenv("GRG_LANG")))
	}
	switch s {
	case "zh", "zh-cn", "zh_cn", "cn":
		return "zh"
	case "en", "en-us", "en_us":
		return "en"
	default:
		return "bilingual"
	}
}

func loc(lang, en, zh string) string {
	switch normalizeLang(lang) {
	case "zh":
		return zh
	case "en":
		return en
	default:
		return en + " / " + zh
	}
}

func Tools() []ToolDef {
	return ToolsForLang("bilingual")
}

func ToolsForLang(lang string) []ToolDef {
	ro := map[string]any{"readOnlyHint": true, "destructiveHint": false, "idempotentHint": true, "openWorldHint": false}
	wr := map[string]any{"readOnlyHint": false, "destructiveHint": false, "idempotentHint": false, "openWorldHint": false}
	profileProp := map[string]any{
		"type":        "string",
		"enum":        []string{"auto", "offline", "online"},
		"default":     "auto",
		"description": loc(lang, "Deployment profile: 'auto' (default, one-click auto-detect: 0 server signals -> offline, >=1 signal -> online), 'offline' (pure single-player local build, zero server), or 'online' (multiplayer with server, adds TLS & client-server boundary checks).", "部署模式：'auto'（默认，一键自动识别：0 个联机/服务端信号判为单机纯本地，发现信号判为联机/含服务端）、'offline'（单机纯本地游戏，零服务器）或 'online'（联机/含服务端游戏，额外开启 TLS 与客户端-服务端边界检查）。"),
	}
	return []ToolDef{
		{
			Name:        "grg_plan",
			Description: loc(lang, "Read-only release adaptation preview for a Unity 6 (6000.x) or Unreal Engine 5.x project.", "只读预览 Unity 6 (6000.x) 或 Unreal Engine 5.x 工程的发布适配改动（不改文件）。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project":           map[string]any{"type": "string", "description": loc(lang, "Absolute path to Unity project root or UE .uproject/root.", "Unity 工程根目录或 UE .uproject / 根目录绝对路径。")},
					"encrypt_pak_index": map[string]any{"type": "boolean", "default": false, "description": loc(lang, "UE only: preview Pak-index encryption (requires existing 256-bit key).", "仅 UE：预览 Pak 索引加密（需已有 256 位密钥）。")},
					"profile":           profileProp,
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name: "grg_audit",
			Description: loc(lang,
				"Read-only release readiness audit of a Unity 6 or UE 5.x project and optional packaged build directory. Never modifies inspected project/build files and never writes HTML/JSON report files; acquires the 0-byte host cooperative lock file writer.lock under SRG_LOCK_DIRECTORY on first call to serialize against concurrent write operations.",
				"只读审计 Unity 6 或 UE 5.x 工程及可选打包目录。不修改工程或产物文件，也不落盘 HTML/JSON 报告；首次调用会在 SRG_LOCK_DIRECTORY 下创建 0 字节协作锁 writer.lock 防止并发脏读。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": loc(lang, "Absolute path to Unity project root or UE .uproject/root.", "Unity 工程根目录或 UE .uproject / 根目录绝对路径。")},
					"build":   map[string]any{"type": "string", "description": loc(lang, "Optional packaged build directory (never the source project root).", "可选打包产物目录（必须与源工程目录互斥）。")},
					"profile": profileProp,
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_security_inspect",
			Description: loc(lang, "Read-only static triage of C#/C++/INI/GDScript/GML files for secret literals, client economy writes, cheat hooks, and authority clues.", "只读静态扫描 C#/C++/INI/GDScript/GML 源码中的明文密钥、客户端经济写入、作弊入口与权威校验线索。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": loc(lang, "Absolute path to Unity or UE project root.", "Unity 或 UE 工程根目录绝对路径。")},
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_unity_inspect",
			Description: loc(lang, "Read-only inspection of a Unity Windows build (PE/DLL imports, Managed vs IL2CPP indicators, metadata).", "只读检查 Unity Windows 打包产物（PE/DLL 导入、Mono/IL2CPP 指标与 metadata）。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": loc(lang, "Absolute path to Unity project root.", "Unity 工程根目录绝对路径。")},
					"build":   map[string]any{"type": "string", "description": loc(lang, "Absolute path to packaged Unity Windows build directory.", "已打包的 Unity Windows 产物目录绝对路径。")},
				},
				"required":             []string{"project", "build"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_integrity_verify",
			Description: loc(lang, "Read-only SHA-256 verification of a packaged build directory against an independently pinned manifest.", "按外部固定可信 SHA-256 清单逐文件只读校验打包目录完整性。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"build":                    map[string]any{"type": "string", "description": loc(lang, "Absolute path to packaged build directory.", "已打包发布目录绝对路径。")},
					"manifest":                 map[string]any{"type": "string", "description": loc(lang, "Absolute path to release manifest JSON.", "发布清单 JSON 文件绝对路径。")},
					"build_id":                 map[string]any{"type": "string", "description": loc(lang, "Expected build identifier.", "预期构建号 build_id。")},
					"expected_manifest_sha256": map[string]any{"type": "string", "description": loc(lang, "Independently trusted 64-hex SHA-256 of the manifest file.", "包外独立可信的 64 位清单 SHA-256。")},
				},
				"required":             []string{"build", "manifest", "build_id", "expected_manifest_sha256"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_unreal_plan",
			Description: loc(lang, "Read-only preview of Unreal Engine 5.x container policy (pak-only / pak+iostore) and CryptoKeys config changes.", "只读预览 Unreal Engine 5.x 容器策略（pak-only / pak+iostore）与 CryptoKeys 配置变更。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": loc(lang, "Absolute path to UE .uproject or project root.", "UE .uproject 或工程根目录绝对路径。")},
					"config":  map[string]any{"type": "string", "description": loc(lang, "Absolute path to Unreal policy JSON (schema 2).", "Unreal schema 2 策略配置 JSON 路径。")},
				},
				"required":             []string{"project", "config"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_godot_scan",
			Description: loc(lang, "Read-only Godot 4.6.3 / 4.7.2 project scan and optional packaged Windows build Authenticode check reporting GDScript files, auto-preserved dict-key whitelist, and review findings.", "只读扫描 Godot 4.6.3 / 4.7.2 工程及可选 Windows 打包目录 Authenticode 签名检查：输出 GDScript 列表、自动提取字典键白名单及待复核项。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": loc(lang, "Absolute path to Godot project directory containing project.godot.", "含 project.godot 的 Godot 工程目录绝对路径。")},
					"build":   map[string]any{"type": "string", "description": loc(lang, "Optional packaged Godot build directory (never the source project root).", "可选 Godot 打包产物目录（必须与源工程目录互斥）。")},
					"profile": profileProp,
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_cocos_scan",
			Description: loc(lang, "Read-only Cocos Creator 3.x / 4.x project scan and optional packaged build audit (Creator version, cc/env guards, Native Encrypt JS/.jsc & script-backup leak checks, Web boundary).", "只读扫描 Cocos Creator 3.x / 4.x 工程及可选打包目录（核验 creator.version、cc/env 守卫、script-backup/.map/debug 泄露与 Native JSC/Web 边界）。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": loc(lang, "Absolute path to Cocos Creator project root directory.", "Cocos Creator 工程根目录绝对路径。")},
					"build":   map[string]any{"type": "string", "description": loc(lang, "Optional packaged Cocos build directory (<project>/build/<target> or a separate directory outside the project root).", "可选 Cocos 打包产物目录（支持默认 <project>/build/<target> 或源工程外的独立目录）。")},
					"profile": profileProp,
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_gamemaker_scan",
			Description: loc(lang, "Read-only GameMaker project scan and optional packaged build audit (.yyp IDEVersion vs Runtime, GML debug_mode/secrets, Included Files audit, data.win IFF VM vs YYC check).", "只读扫描 GameMaker 工程及可选打包目录（解析 .yyp、区分 IDEVersion 与 Runtime、扫描 GML 与 datafiles 高危文件，并对 data.win/game.unx 做 IFF VM/YYC 指标检查）。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project": map[string]any{"type": "string", "description": loc(lang, "Absolute path to GameMaker project directory or .yyp file.", "GameMaker 工程目录或 .yyp 文件绝对路径。")},
					"build":   map[string]any{"type": "string", "description": loc(lang, "Optional packaged GameMaker build directory (must be separate from project root).", "可选 GameMaker 打包产物目录（必须与源工程目录互斥）。")},
					"profile": profileProp,
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_patch_check",
			Description: loc(lang, "100% offline read-only SHA-256 build patch diff comparing a new build directory against a previous build directory or manifest JSON, reporting added/modified/removed files, byte delta, re-seal requirement, and newly introduced leak regressions (.pdb/.map/.env/private keys/high-entropy literals).", "100% 纯离线只读构建补丁差异与泄露回归检查：按 SHA-256 对比新构建目录与上一版构建目录或清单 JSON，输出新增/修改/删除文件、字节增量、是否需要重新封包审计，并拦截补丁中新混入的 .pdb/.map/.env/私钥/高熵泄露。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"target":   map[string]any{"type": "string", "description": loc(lang, "Absolute path to the new/patched build directory.", "新构建或已打补丁的发布目录绝对路径。")},
					"baseline": map[string]any{"type": "string", "description": loc(lang, "Absolute path to the previous build directory OR a previous manifest JSON file.", "上一版构建目录或上一版封包/暂存/完整性清单 JSON 文件绝对路径。")},
				},
				"required":             []string{"target", "baseline"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_demo_check",
			Description: loc(lang, "100% offline read-only Demo-scope and unreleased-content guard comparing a public Demo/Playtest build directory against a deterministic allowlist JSON (or previewing an allowlist without writing), blocking unexpected full-game scenes, scripts, or asset leaks and flagging missing files or optional --strict-hash drift.", "100% 纯离线只读试玩包防漏检：对照确定性白名单 JSON 校验 Demo/Playtest 打包目录（或只读预览白名单），拦截误混入的正式版关卡、脚本或资源泄露，报告缺失文件及可选严格 SHA-256 漂移。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"build":             map[string]any{"type": "string", "description": loc(lang, "Absolute path to the packaged Demo/Playtest build directory.", "待检查的 Demo/Playtest 打包目录绝对路径。")},
					"allowlist":         map[string]any{"type": "string", "description": loc(lang, "Absolute path to the Demo allowlist JSON file (required unless preview_allowlist is true).", "Demo 白名单 JSON 文件绝对路径（preview_allowlist 为 true 时省略）。")},
					"strict_hash":       map[string]any{"type": "boolean", "default": false, "description": loc(lang, "Enforce SHA-256 digest matching for non-mutable allowed files (explicitly declared mutable_paths are skipped and listed in unchecked_mutable_paths).", "开启严格 SHA-256 校验（显式声明的 mutable_paths 会跳过哈希并在 unchecked_mutable_paths 中明确列出）。")},
					"preview_allowlist": map[string]any{"type": "boolean", "default": false, "description": loc(lang, "When true, scans the clean Demo build read-only and returns a deterministic allowlist preview without writing to disk.", "为 true 时仅只读扫描干净试玩包并返回确定性白名单预览，不写盘。")},
				},
				"required":             []string{"build"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_read_chunk",
			Description: loc(lang, "Read-only paginated retrieval of a cached MCP tool response that exceeded the 32 KiB inline delivery budget.", "只读分页读取超出 32 KiB 内联交付预算并保留在本次 MCP 会话内存缓存中的完整结果切片。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"chunk_id": map[string]any{"type": "string", "description": loc(lang, "Chunk identifier returned by a truncated read-only MCP tool response.", "被截断的只读 MCP 工具响应返回的 chunk_id。")},
					"offset":   map[string]any{"type": "integer", "default": 0, "minimum": 0, "description": loc(lang, "UTF-8 byte offset to start reading from (default 0).", "起始 UTF-8 字节偏移量（默认 0）。")},
					"limit":    map[string]any{"type": "integer", "default": DefaultChunkLimit, "minimum": 1, "maximum": MaxChunkLimit, "description": loc(lang, "Maximum UTF-8 bytes to return (default 8192, capped at 28672; dynamically trimmed to keep the complete JSON-RPC line <= 32768 B).", "单次最大返回 UTF-8 字节数（默认 8192，上限 28672；自动裁剪以确保完整 JSON-RPC 响应行 <= 32768 B）。")},
				},
				"required":             []string{"chunk_id"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_backup_verify",
			Description: loc(lang, "Read-only SHA-256 verification of a full project backup created by Game Release Guard.", "只读核验 Game Release Guard 生成的工程外完整备份 SHA-256 清单。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"backup": map[string]any{"type": "string", "description": loc(lang, "Absolute path to the backup folder containing srg-project-backup.json.", "含 srg-project-backup.json 的备份目录绝对路径。")},
				},
				"required":             []string{"backup"},
				"additionalProperties": false,
			},
			Annotations: ro,
		},
		{
			Name:        "grg_backup",
			Description: loc(lang, "Preview (default dry_run=true) or create (requires dry_run=false and confirm=true) a full verified project backup.", "预览（默认 dry_run=true）或在双门控（dry_run=false 且 confirm=true）下创建工程外完整校验备份。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"project":    map[string]any{"type": "string", "description": loc(lang, "Absolute path to source project directory.", "源工程目录绝对路径。")},
					"backup_dir": map[string]any{"type": "string", "description": loc(lang, "Optional parent folder outside the project for the backup.", "可选工程外备份存放父目录。")},
					"dry_run":    map[string]any{"type": "boolean", "default": true, "description": loc(lang, "Preview only when true (default).", "为 true 时仅预览不写盘（默认）。")},
					"confirm":    map[string]any{"type": "boolean", "default": false, "description": loc(lang, "Explicit owner consent required when dry_run is false.", "dry_run=false 时必须显式置 true 确认写入。")},
				},
				"required":             []string{"project"},
				"additionalProperties": false,
			},
			Annotations: wr,
		},
		{
			Name:        "grg_stage",
			Description: loc(lang, "Preview (default dry_run=true) or execute (requires dry_run=false and confirm=true) release staging and private symbol separation.", "预览（默认 dry_run=true）或执行（需 dry_run=false 且 confirm=true）发布暂存与私有调试符号分离。"),
			InputSchema: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"build":   map[string]any{"type": "string", "description": loc(lang, "Absolute path to raw packaged engine build directory.", "引擎原始打包目录绝对路径。")},
					"release": map[string]any{"type": "string", "description": loc(lang, "Absolute path to a new empty release depot directory.", "新建或空的公开发布目标目录绝对路径。")},
					"symbols": map[string]any{"type": "string", "description": loc(lang, "Absolute path to a new empty private symbols directory.", "新建或空的私有符号目标目录绝对路径。")},
					"project": map[string]any{"type": "string", "description": loc(lang, "Optional source project root to enforce disjointness.", "可选源工程目录，用于校验路径互不嵌套。")},
					"dry_run": map[string]any{"type": "boolean", "default": true, "description": loc(lang, "Preview only when true (default).", "为 true 时仅预览不写盘（默认）。")},
					"confirm": map[string]any{"type": "boolean", "default": false, "description": loc(lang, "Explicit owner consent required when dry_run is false.", "dry_run=false 时必须显式置 true 确认写入。")},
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

func optInt(args map[string]any, key string, def int) (int, error) {
	v, ok := args[key]
	if !ok || v == nil {
		return def, nil
	}
	iv, ok := guard.JSONInt64(v)
	if !ok {
		return 0, guard.NewError("Expected integer for argument '" + key + "'.")
	}
	return int(iv), nil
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
	return executeToolWithBudget(name, args, nil)
}

func executeToolWithBudget(name string, args map[string]any, reqID any) (map[string]any, bool) {
	payload, isErr := executeToolRaw(name, args, reqID, responseBodyLimit("jsonl"))
	return applyDeliveryBudget(name, payload, isErr, reqID), isErr
}

func executeToolRaw(name string, args map[string]any, reqID any, bodyLimit int) (map[string]any, bool) {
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
		profRaw, err := optStr(args, "profile")
		if err != nil {
			return errPayload(err), true
		}
		prof, err := guard.ParseDeploymentProfile(profRaw)
		if err != nil {
			return errPayload(err), true
		}
		proj, err := guard.DetectProject(projPath)
		if err != nil {
			return errPayload(err), true
		}
		detectRoots, skipDirs := guard.ProjectScanRoots(proj)
		profRes, err := guard.ResolveEffectiveProfile(prof, proj.Root, detectRoots, "", skipDirs)
		if err != nil {
			return errPayload(err), true
		}
		changes, err := guard.Plan(proj, encIdx)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{
			"status":                   "PLANNED",
			"requested_profile":        string(profRes.Requested),
			"deployment_profile":       string(profRes.Active),
			"profile_source":           profRes.Source,
			"profile_detected_signals": profRes.DetectedSignals,
			"update_channel_detected":  profRes.UpdateChannelDetected,
			"update_channel_kind":      profRes.UpdateChannelKind,
			"update_channel_signals":   profRes.UpdateChannelSignals,
			"update_channel_guidance":  profRes.UpdateChannelGuidance,
			"profile_guidance":         profRes.Guidance,
			"engine":                   proj.Engine,
			"version":                  proj.Version,
			"project_root":             proj.Root,
			"change_count":             len(changes),
			"changes":                  changes,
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
		profRaw, err := optStr(args, "profile")
		if err != nil {
			return errPayload(err), true
		}
		prof, err := guard.ParseDeploymentProfile(profRaw)
		if err != nil {
			return errPayload(err), true
		}
		proj, err := guard.DetectProject(projPath)
		if err != nil {
			return errPayload(err), true
		}
		rep, err := guard.AuditWithProfile(proj, buildPath, prof)
		if err != nil {
			return errPayload(err), true
		}
		out := map[string]any{
			"status":                   rep["release_status"],
			"automated_gate":           rep["automated_gate"],
			"requested_profile":        rep["requested_profile"],
			"deployment_profile":       rep["deployment_profile"],
			"profile_source":           rep["profile_source"],
			"profile_detected_signals": rep["profile_detected_signals"],
			"update_channel_detected":  rep["update_channel_detected"],
			"update_channel_kind":      rep["update_channel_kind"],
			"update_channel_signals":   rep["update_channel_signals"],
			"update_channel_guidance":  rep["update_channel_guidance"],
			"profile_guidance":         rep["profile_guidance"],
			"engine":                   rep["engine"],
			"engine_version":           rep["engine_version"],
			"recon_exposure":           rep["recon_exposure"],
			"findings":                 rep["findings"],
		}
		if aSum, ok := rep["authenticode"].(guard.AuthenticodeSummary); ok {
			out["authenticode"] = aSum.Counts()
		}
		return out, false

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
		buildPath, err := optStr(args, "build")
		if err != nil {
			return errPayload(err), true
		}
		profRaw, err := optStr(args, "profile")
		if err != nil {
			return errPayload(err), true
		}
		prof, err := guard.ParseDeploymentProfile(profRaw)
		if err != nil {
			return errPayload(err), true
		}
		scanned, err := godot.ScanProjectWithProfileAndBuild(projPath, buildPath, prof)
		if err != nil {
			return errPayload(err), true
		}
		out := map[string]any{
			"status":                   scanned.Status,
			"automated_gate":           scanned.AutomatedGate,
			"requested_profile":        scanned.RequestedProfile,
			"deployment_profile":       scanned.DeploymentProfile,
			"profile_source":           scanned.ProfileSource,
			"profile_detected_signals": scanned.ProfileDetectedSignals,
			"update_channel_detected":  scanned.UpdateChannelDetected,
			"update_channel_kind":      scanned.UpdateChannelKind,
			"update_channel_signals":   scanned.UpdateChannelSignals,
			"update_channel_guidance":  scanned.UpdateChannelGuidance,
			"profile_guidance":         scanned.ProfileGuidance,
			"project_root":             scanned.ProjectRoot,
			"script_count":             scanned.ScriptCount,
			"scripts":                  scanned.Scripts,
			"resources":                scanned.Resources,
			"whitelist_count":          scanned.WhitelistCount,
			"whitelist":                scanned.Whitelist,
			"pending_review":           scanned.PendingReview,
			"findings":                 scanned.Findings,
			"profile_findings":         scanned.ProfileFindings,
		}
		if scanned.Authenticode != nil {
			out["authenticode"] = scanned.Authenticode.Counts()
		}
		return out, false

	case "grg_cocos_scan":
		projPath, err := reqStr(args, "project")
		if err != nil {
			return errPayload(err), true
		}
		buildPath, err := optStr(args, "build")
		if err != nil {
			return errPayload(err), true
		}
		profRaw, err := optStr(args, "profile")
		if err != nil {
			return errPayload(err), true
		}
		prof, err := guard.ParseDeploymentProfile(profRaw)
		if err != nil {
			return errPayload(err), true
		}
		res, err := cocos.ScanWithProfile(projPath, buildPath, prof)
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
		profRaw, err := optStr(args, "profile")
		if err != nil {
			return errPayload(err), true
		}
		prof, err := guard.ParseDeploymentProfile(profRaw)
		if err != nil {
			return errPayload(err), true
		}
		res, err := gamemaker.ScanWithProfile(projPath, buildPath, prof)
		if err != nil {
			return errPayload(err), true
		}
		return res, false

	case "grg_patch_check":
		targetPath, err := reqStr(args, "target")
		if err != nil {
			return errPayload(err), true
		}
		baselinePath, err := reqStr(args, "baseline")
		if err != nil {
			return errPayload(err), true
		}
		res, err := guard.PatchCheck(targetPath, baselinePath)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{
			"status":              res.Status,
			"target_path":         res.TargetPath,
			"baseline_path":       res.BaselinePath,
			"baseline_kind":       res.BaselineKind,
			"baseline_file_count": res.BaselineFileCount,
			"target_file_count":   res.TargetFileCount,
			"baseline_bytes":      res.BaselineBytes,
			"target_bytes":        res.TargetBytes,
			"byte_delta":          res.ByteDelta,
			"added_count":         res.AddedCount,
			"modified_count":      res.ModifiedCount,
			"removed_count":       res.RemovedCount,
			"unchanged_count":     res.UnchangedCount,
			"added":               res.Added,
			"modified":            res.Modified,
			"removed":             res.Removed,
			"patch_detected":      res.PatchDetected,
			"re_seal_required":    res.ReSealRequired,
			"re_audit_required":   res.ReAuditRequired,
			"blocking":            res.Blocking,
			"patch_leaks":         res.PatchLeaks,
			"summary":             res.Summary,
		}, false

	case "grg_demo_check":
		buildPath, err := reqStr(args, "build")
		if err != nil {
			return errPayload(err), true
		}
		allowPath, err := optStr(args, "allowlist")
		if err != nil {
			return errPayload(err), true
		}
		strictHash, err := optBool(args, "strict_hash", false)
		if err != nil {
			return errPayload(err), true
		}
		previewAllowlist, err := optBool(args, "preview_allowlist", false)
		if err != nil {
			return errPayload(err), true
		}
		if previewAllowlist && allowPath != "" {
			return errPayload(guard.NewError("Specify either 'allowlist' or 'preview_allowlist: true', not both.")), true
		}
		if previewAllowlist {
			res, err := guard.PreviewDemoAllowlist(buildPath)
			if err != nil {
				return errPayload(err), true
			}
			return map[string]any{
				"status":     res.Status,
				"mode":       res.Mode,
				"build_path": res.BuildPath,
				"file_count": res.FileCount,
				"allowlist":  res.Allowlist,
				"summary":    res.Summary,
			}, false
		}
		if allowPath == "" {
			return errPayload(guard.NewError("Expected non-empty string for argument 'allowlist' (or set preview_allowlist: true).")), true
		}
		res, err := guard.DemoCheck(buildPath, allowPath, strictHash)
		if err != nil {
			return errPayload(err), true
		}
		return map[string]any{
			"status":                  res.Status,
			"mode":                    res.Mode,
			"build_path":              res.BuildPath,
			"allowlist_path":          res.AllowlistPath,
			"strict_hash":             res.StrictHash,
			"scanned_file_count":      res.ScannedFileCount,
			"allowed_path_count":      res.AllowedPathCount,
			"allowed_glob_count":      res.AllowedGlobCount,
			"unexpected_count":        res.UnexpectedCount,
			"missing_count":           res.MissingCount,
			"hash_mismatch_count":     res.HashMismatchCount,
			"blocking":                res.Blocking,
			"unexpected_files":        res.UnexpectedFiles,
			"missing_files":           res.MissingFiles,
			"hash_mismatches":         res.HashMismatches,
			"unchecked_mutable_paths": res.UncheckedMutablePaths,
			"findings":                res.Findings,
			"summary":                 res.Summary,
		}, false

	case "grg_read_chunk":
		chunkID, err := reqStr(args, "chunk_id")
		if err != nil {
			return errPayload(err), true
		}
		offset, err := optInt(args, "offset", 0)
		if err != nil {
			return errPayload(err), true
		}
		if offset < 0 {
			return errPayload(guard.NewError("Argument 'offset' must be >= 0.")), true
		}
		limit, err := optInt(args, "limit", DefaultChunkLimit)
		if err != nil {
			return errPayload(err), true
		}
		if limit < 1 {
			return errPayload(guard.NewError("Argument 'limit' must be >= 1.")), true
		}
		if limit > MaxChunkLimit {
			limit = MaxChunkLimit
		}
		entry, ok := sessionChunks.Get(chunkID)
		if !ok {
			return errPayload(guard.NewCodedError("CHUNK_NOT_FOUND", "Chunk ID not found or evicted from session cache.")), true
		}
		bID := budgetID(reqID)
		effLimit := limit
		for {
			sliceBytes, nextOff, sErr := utf8SafeSliceStrict(entry.data, offset, effLimit)
			if sErr != nil {
				return errPayload(sErr), true
			}
			eof := nextOff >= len(entry.data)
			var nextField any = nextOff
			if eof {
				nextField = nil
			}
			page := map[string]any{
				"status":         "CHUNK",
				"chunk_id":       chunkID,
				"tool":           entry.tool,
				"offset":         offset,
				"returned_bytes": len(sliceBytes),
				"total_bytes":    len(entry.data),
				"next_offset":    nextField,
				"has_more":       !eof,
				"eof":            eof,
				"sha256":         entry.sha256,
				"content":        string(sliceBytes),
			}
			wireLen := serializedWireBytes(buildToolCallResponse(bID, page, false))
			if wireLen <= bodyLimit || len(sliceBytes) == 0 {
				return page, false
			}
			nextLimit := (len(sliceBytes) * (bodyLimit - 1024)) / wireLen
			if nextLimit >= len(sliceBytes) {
				nextLimit = len(sliceBytes) - 1
			}
			if nextLimit < 1 {
				return errPayload(guard.NewCodedError("RESPONSE_BUDGET_EXCEEDED", "Chunk cannot fit within the 32 KiB serialized JSON-RPC response budget.")), true
			}
			effLimit = nextLimit
		}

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

// Server holds the startup policy for one stdio session.
type Server struct {
	Lang     string
	ReadOnly bool
}

func (s Server) allows(name string) bool {
	return !s.ReadOnly || toolIndex[name].Annotations["readOnlyHint"] == true
}

func (s Server) handleOne(msg any, bodyLimit int) map[string]any {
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
		tools := ToolsForLang(s.Lang)
		tools = slices.DeleteFunc(tools, func(t ToolDef) bool { return !s.allows(t.Name) })
		return map[string]any{"jsonrpc": "2.0", "id": reqID, "result": map[string]any{"tools": tools}}
	case "tools/call":
		toolName, ok := params["name"].(string)
		if !ok || toolName == "" {
			return map[string]any{"jsonrpc": "2.0", "id": reqID, "error": map[string]any{"code": -32602, "message": "tools/call requires a string 'name' parameter."}}
		}
		if _, exists := toolIndex[toolName]; !exists {
			return map[string]any{"jsonrpc": "2.0", "id": reqID, "error": map[string]any{"code": -32602, "message": "Unknown tool: " + toolName}}
		}
		if !s.allows(toolName) {
			err := guard.NewCodedError("READ_ONLY", toolName+" is disabled in --readonly mode.")
			return buildToolCallResponse(reqID, errPayload(err), true)
		}
		var args map[string]any
		if rawArgs, exists := params["arguments"]; exists && rawArgs != nil {
			var ok bool
			args, ok = rawArgs.(map[string]any)
			if !ok {
				return map[string]any{"jsonrpc": "2.0", "id": reqID, "error": map[string]any{"code": -32602, "message": "Tool arguments must be a JSON object."}}
			}
		}
		if !canReturnToolResult(reqID, toolName, bodyLimit) {
			return rpcError(reqID, -32600, "Request ID leaves insufficient room for a tool response within the 32 KiB frame budget.")
		}
		payload, isErr := executeToolRaw(toolName, args, reqID, bodyLimit)
		return buildToolCallResponse(reqID, payload, isErr)
	default:
		return map[string]any{"jsonrpc": "2.0", "id": reqID, "error": map[string]any{"code": -32601, "message": "Method not found: " + method}}
	}
}

// HandlePayload processes one decoded JSON value (single object or JSON-RPC batch array).
func HandlePayload(val any) any {
	return HandlePayloadWithLang(val, "bilingual")
}

// HandlePayloadWithLang processes one decoded JSON value using the chosen tool description language.
func HandlePayloadWithLang(val any, lang string) any {
	return Server{Lang: lang}.handlePayloadWithLimit(val, responseBodyLimit("jsonl"))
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

// ServeStdio runs the JSON-RPC 2.0 MCP server loop over r and w until EOF (bilingual descriptions by default).
func ServeStdio(r io.Reader, w io.Writer) error {
	return ServeStdioWithLang(r, w, "")
}

// ServeStdioWithLang runs the MCP stdio server with the requested tool description language (bilingual, zh, en).
func ServeStdioWithLang(r io.Reader, w io.Writer, lang string) error {
	return Server{Lang: lang}.ServeStdio(r, w)
}

// ServeStdio applies the same policy to every frame, including each batch member.
func (s Server) ServeStdio(r io.Reader, w io.Writer) error {
	s.Lang = normalizeLang(s.Lang)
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
		if resp := s.handlePayloadWithLimit(val, responseBodyLimit(framing)); resp != nil {
			if err := writeMessage(w, resp, framing); err != nil {
				return err
			}
		}
	}
}
