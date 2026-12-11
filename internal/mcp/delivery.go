package mcp

import (
	"encoding/json"
	"fmt"
	"io"
	"sort"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

func responseBodyLimit(framing string) int {
	if framing == "framed" {
		return InlineBudgetBytes - len("Content-Length: 32768\r\n\r\n")
	}
	return InlineBudgetBytes - 1
}

func requestTool(msg any) string {
	request, _ := msg.(map[string]any)
	if request["method"] != "tools/call" {
		return ""
	}
	params, _ := request["params"].(map[string]any)
	name, _ := params["name"].(string)
	return name
}

func rpcError(id any, code int, message string) map[string]any {
	return map[string]any{"jsonrpc": "2.0", "id": id, "error": map[string]any{"code": code, "message": message}}
}

func boundedProtocolError(reply map[string]any, limit int) map[string]any {
	code := -32600
	if oldError, ok := reply["error"].(map[string]any); ok {
		if oldCode, ok := oldError["code"].(int); ok {
			code = oldCode
		}
	}
	small := rpcError(reply["id"], code, "Response cannot fit within the 32 KiB frame budget.")
	if serializedWireBytes(small) > limit {
		small["id"] = nil // Even the request ID cannot be represented in a response.
	}
	return small
}

func canReturnToolResult(id any, tool string, limit int) bool {
	if serializedWireBytes(id) <= limit/2 {
		return true
	}
	// Reserve room for continuation metadata before a tool with side effects runs.
	reservation := map[string]any{
		"truncated": true, "tool": tool, "chunk_id": "chk-0000000000000000.0000000000000000",
		"sha256":      "0000000000000000000000000000000000000000000000000000000000000000",
		"total_bytes": int64(1) << 62, "budget_bytes": InlineBudgetBytes,
		"offset": 0, "returned_bytes": 0, "next_offset": 0, "has_more": true, "preview": "",
		"status": "REQUIRES_MANUAL_REVIEW", "is_error": true, "hint": paginationHint,
	}
	return serializedWireBytes(buildToolCallResponse(id, reservation, true)) <= limit
}

type pendingReply struct {
	response map[string]any
	tool     string
	size     int
}

func collectReply(msg any, lang string, limit int, group string) pendingReply {
	r := handleOne(msg, lang, limit)
	if r == nil {
		return pendingReply{}
	}
	result := pendingReply{response: r, tool: requestTool(msg), size: serializedWireBytes(r)}
	if result.size <= limit {
		return result
	}
	preview := PreviewBytes
	if group != "" {
		preview = 0
	}
	result.compactTool(limit, group, preview)
	if result.size > limit {
		result.response = boundedProtocolError(result.response, limit)
		result.size = serializedWireBytes(result.response)
	}
	return result
}

func (r *pendingReply) compactTool(limit int, group string, preview int) {
	if r.tool == "" || r.tool == "grg_read_chunk" {
		return
	}
	res, _ := r.response["result"].(map[string]any)
	payload, ok := res["structuredContent"].(map[string]any)
	if !ok || payload["truncated"] == true {
		return
	}
	isErr, _ := res["isError"].(bool)
	id := r.response["id"]
	page := paginateToolPayload(r.tool, payload, isErr, id, limit, group, preview)
	resp := buildToolCallResponse(id, page, isErr)
	if n := serializedWireBytes(resp); n < r.size {
		r.response, r.size = resp, n
	}
}

func handlePayloadWithLimit(val any, lang string, limit int) any {
	arr, batch := val.([]any)
	if !batch {
		reply := collectReply(val, lang, limit, "").response
		if reply == nil {
			return nil
		}
		return reply
	}
	if len(arr) == 0 {
		return rpcError(nil, -32600, "Invalid JSON-RPC 2.0 Request: empty batch.")
	}
	group := "chk-" + guard.RandomHex(8)
	var replies []pendingReply
	size := 1 // Brackets and a comma per member, minus the last comma.
	for _, item := range arr {
		reply := collectReply(item, lang, limit-2, group)
		if reply.response != nil {
			replies = append(replies, reply)
			size += reply.size + 1
		}
	}
	if len(replies) == 0 {
		return nil
	}
	if size > limit {
		order := make([]int, len(replies))
		for i := range order {
			order[i] = i
		}
		sort.SliceStable(order, func(i, j int) bool { return replies[order[i]].size > replies[order[j]].size })
		for _, i := range order {
			if size <= limit || replies[i].size <= 2048 {
				break
			}
			before := replies[i].size
			replies[i].compactTool(limit-2, group, 0)
			size -= before - replies[i].size
		}
	}
	out := make([]map[string]any, 0, len(replies))
	for _, reply := range replies {
		out = append(out, reply.response)
	}
	return out
}

func writeMessage(w io.Writer, payload any, framing string) error {
	limit := responseBodyLimit(framing)
	emit := func(raw []byte) error {
		if len(raw) > limit {
			return fmt.Errorf("MCP response exceeded the %d-byte frame budget", InlineBudgetBytes)
		}
		if framing == "framed" {
			if _, err := fmt.Fprintf(w, "Content-Length: %d\r\n\r\n", len(raw)); err != nil {
				return err
			}
		} else {
			raw = append(raw, '\n')
		}
		_, err := w.Write(raw)
		return err
	}
	raw, err := json.Marshal(payload)
	if err != nil {
		return err
	}
	batch, ok := payload.([]map[string]any)
	if !ok || len(raw) <= limit {
		return emit(raw)
	}

	// Ordinary batches fit a single array after pagination. If even the
	// remaining envelopes exceed the frame budget, keep complete members
	// in successive arrays so the client can still correlate every ID.
	frame := []byte{'['}
	for _, member := range batch {
		data, err := json.Marshal(member)
		if err != nil {
			return err
		}
		if len(frame)+len(data)+2 > limit && len(frame) > 1 {
			if err := emit(append(frame, ']')); err != nil {
				return err
			}
			frame = []byte{'['}
		}
		if len(frame) > 1 {
			frame = append(frame, ',')
		}
		frame = append(frame, data...)
	}
	return emit(append(frame, ']'))
}
