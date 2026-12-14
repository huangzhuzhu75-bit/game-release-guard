// Package godot provides cross-platform Godot 4.6.3 / 4.7.2 project scanning,
// native AES-256 PCK v3/v4 inspection (pure Go crypto/aes), and Ed25519
// release signature verification (pure Go crypto/ed25519).
package godot

import (
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

var (
	reIdent = regexp.MustCompile(`^[A-Za-z_][A-Za-z_0-9]*$`)
	reSplit = regexp.MustCompile(`[/:%]`)

	dynNames = map[string]bool{
		"call": true, "callv": true, "call_deferred": true, "rpc": true, "rpc_id": true,
		"has_method": true, "has_signal": true, "emit_signal": true, "connect": true,
		"disconnect": true, "is_connected": true, "set": true, "get": true, "set_deferred": true,
		"set_indexed": true, "get_indexed": true, "add_to_group": true, "remove_from_group": true,
		"is_in_group": true,
	}
	nodeFuncs = map[string]bool{
		"get_node": true, "get_node_or_null": true, "has_node": true,
		"find_child": true, "find_children": true, "NodePath": true,
	}
	resFuncs = map[string]bool{
		"load": true, "preload": true, "load_threaded_request": true,
		"load_threaded_get": true, "change_scene_to_file": true,
	}
	opaqueExts    = map[string]bool{".scn": true, ".res": true}
	otherCodeExts = map[string]bool{".cs": true, ".csproj": true, ".gdextension": true, ".gdc": true, ".gdshader": true, ".gdshaderinc": true}
	sceneExts     = map[string]bool{".tscn": true, ".tres": true}
)

type ScanFinding struct {
	Path    string   `json:"path"`
	Line    int      `json:"line"`
	Column  int      `json:"column"`
	Kind    string   `json:"kind"`
	Detail  string   `json:"detail"`
	Symbols []string `json:"symbols"`
	Value   *string  `json:"value"`
	Review  bool     `json:"review"`
}

func (f ScanFinding) ReviewID() string {
	return f.Path + ":" + itoa(f.Line) + ":" + itoa(f.Column) + ":" + f.Kind
}

func itoa(n int) string {
	if n == 0 {
		return "0"
	}
	var b [20]byte
	i := len(b)
	neg := n < 0
	if neg {
		n = -n
	}
	for n > 0 {
		i--
		b[i] = byte('0' + n%10)
		n /= 10
	}
	if neg {
		i--
		b[i] = '-'
	}
	return string(b[i:])
}

type ScanResult struct {
	RequestedProfile       string            `json:"requested_profile"`
	DeploymentProfile      string            `json:"deployment_profile"`
	ProfileSource          string            `json:"profile_source"`
	ProfileDetectedSignals []string          `json:"profile_detected_signals"`
	UpdateChannelDetected  bool              `json:"update_channel_detected"`
	UpdateChannelKind      string            `json:"update_channel_kind"`
	UpdateChannelSignals   []string          `json:"update_channel_signals"`
	UpdateChannelGuidance  string            `json:"update_channel_guidance,omitempty"`
	ProfileGuidance        guard.ProfileSpec `json:"profile_guidance"`
	Status                 string            `json:"status"`
	AutomatedGate          string            `json:"automated_gate"`
	ProjectRoot            string            `json:"project_root"`
	ScriptCount            int               `json:"script_count"`
	Scripts                []string          `json:"scripts"`
	Resources              []string          `json:"resources"`
	WhitelistCount         int               `json:"whitelist_count"`
	Whitelist              []string          `json:"whitelist"`
	PendingReview          []string          `json:"pending_review"`
	Findings               []ScanFinding              `json:"findings"`
	ProfileFindings        []guard.Finding            `json:"profile_findings"`
	Authenticode           *guard.AuthenticodeSummary `json:"authenticode,omitempty"`
}

type token struct {
	val  string
	kind string // string, word, punct
	line int
	col  int
}

func tokenizeGD(text string) []token {
	var out []token
	line := 1
	col := 1
	n := len(text)
	i := 0
	for i < n {
		c := text[i]
		// Comment
		if c == '#' {
			for i < n && text[i] != '\n' {
				i++
			}
			continue
		}
		// Whitespace
		if c == ' ' || c == '\t' || c == '\r' || c == '\n' {
			if c == '\n' {
				line++
				col = 1
			} else {
				col++
			}
			i++
			continue
		}
		// String (&"...", ^"...", "...", '...', """...""", '''...''')
		if c == '"' || c == '\'' || ((c == '&' || c == '^') && i+1 < n && (text[i+1] == '"' || text[i+1] == '\'')) {
			startLine, startCol, startIdx := line, col, i
			if c == '&' || c == '^' {
				i++
				col++
			}
			q := text[i]
			triple := i+2 < n && text[i+1] == q && text[i+2] == q
			if triple {
				i += 3
				col += 3
				for i < n {
					if text[i] == '\\' && i+1 < n {
						if text[i+1] == '\n' {
							line++
							col = 1
						} else {
							col += 2
						}
						i += 2
						continue
					}
					if i+2 < n && text[i] == q && text[i+1] == q && text[i+2] == q {
						i += 3
						col += 3
						break
					}
					if text[i] == '\n' {
						line++
						col = 1
					} else {
						col++
					}
					i++
				}
				out = append(out, token{val: text[startIdx:i], kind: "string", line: startLine, col: startCol})
				continue
			}
			i++
			col++
			closed := false
			for i < n && text[i] != '\n' {
				if text[i] == '\\' && i+1 < n {
					i += 2
					col += 2
					continue
				}
				if text[i] == q {
					i++
					col++
					closed = true
					break
				}
				i++
				col++
			}
			if closed {
				out = append(out, token{val: text[startIdx:i], kind: "string", line: startLine, col: startCol})
			} else {
				out = append(out, token{val: string(q), kind: "punct", line: startLine, col: startCol})
				i = startIdx + 1
				col = startCol + 1
			}
			continue
		}
		// Identifier / word
		if (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '_' {
			startIdx, startCol := i, col
			for i < n && ((text[i] >= 'A' && text[i] <= 'Z') || (text[i] >= 'a' && text[i] <= 'z') || (text[i] >= '0' && text[i] <= '9') || text[i] == '_') {
				i++
				col++
			}
			out = append(out, token{val: text[startIdx:i], kind: "word", line: line, col: startCol})
			continue
		}
		// Punctuation / digit
		out = append(out, token{val: string(c), kind: "punct", line: line, col: col})
		i++
		col++
	}
	return out
}

func literalString(toks []token) (string, bool) {
	if len(toks) != 1 || toks[0].kind != "string" {
		return "", false
	}
	s := strings.TrimLeft(toks[0].val, "&^")
	if strings.Contains(s, "\\") || strings.HasPrefix(s, `"""`) || strings.HasPrefix(s, `'''`) || len(s) < 2 {
		return "", false
	}
	return s[1 : len(s)-1], true
}

func parseArgs(toks []token, openIdx int) ([][]token, int) {
	var stack []string
	var args [][]token
	start := openIdx + 1
	closes := map[string]string{"(": ")", "[": "]", "{": "}"}
	for i := start; i < len(toks); i++ {
		v := toks[i].val
		if cl, ok := closes[v]; ok {
			stack = append(stack, cl)
		} else if v == ")" || v == "]" || v == "}" {
			if len(stack) == 0 && v == ")" {
				args = append(args, toks[start:i])
				return args, i + 1
			}
			if len(stack) == 0 || stack[len(stack)-1] != v {
				break
			}
			stack = stack[:len(stack)-1]
		} else if v == "," && len(stack) == 0 {
			args = append(args, toks[start:i])
			start = i + 1
		}
	}
	return nil, len(toks)
}

func pathSymbols(v string) []string {
	set := map[string]bool{}
	for _, p := range reSplit.Split(v, -1) {
		if reIdent.MatchString(p) {
			set[p] = true
		}
	}
	out := make([]string, 0, len(set))
	for k := range set {
		out = append(out, k)
	}
	sort.Strings(out)
	return out
}

func makeRef(path string, tok token, kind, val string, ok bool, dynamic bool) ScanFinding {
	if kind == "resource_path" && ok && strings.HasPrefix(val, "res://") {
		v := val
		return ScanFinding{Path: path, Line: tok.line, Column: tok.col, Kind: kind, Detail: tok.val, Symbols: []string{}, Value: &v}
	}
	if kind == "node_path" && ok && val != "" && !strings.HasPrefix(val, "uid://") {
		v := val
		return ScanFinding{Path: path, Line: tok.line, Column: tok.col, Kind: kind, Detail: tok.val, Symbols: pathSymbols(val), Value: &v}
	}
	if kind == "dynamic_name" && dynamic && ok && reIdent.MatchString(val) {
		v := val
		return ScanFinding{Path: path, Line: tok.line, Column: tok.col, Kind: kind, Detail: tok.val, Symbols: []string{val}, Value: &v}
	}
	return ScanFinding{Path: path, Line: tok.line, Column: tok.col, Kind: kind, Detail: tok.val + ": review computed, escaped or unsupported reference", Symbols: []string{}, Review: true}
}

func scanScript(rel, text string) []ScanFinding {
	toks := tokenizeGD(text)
	signals := map[string]bool{}
	methods := map[string]bool{}
	for i := 0; i+1 < len(toks); i++ {
		if toks[i].val == "signal" && toks[i+1].kind == "word" {
			signals[toks[i+1].val] = true
		}
		if toks[i].val == "func" && toks[i+1].kind == "word" {
			methods[toks[i+1].val] = true
		}
	}
	var out []ScanFinding
	for i, tok := range toks {
		name := tok.val
		nextVal := ""
		if i+1 < len(toks) {
			nextVal = toks[i+1].val
		}
		prevVal := ""
		if i > 0 {
			prevVal = toks[i-1].val
		}
		if name == "@" && (strings.HasPrefix(nextVal, "export") || nextVal == "rpc" || nextVal == "tool") {
			target := i + 2
			if target < len(toks) && toks[target].val == "(" {
				_, target = parseArgs(toks, target)
			}
			if nextVal == "export_group" || nextVal == "export_subgroup" || nextVal == "export_category" {
				continue
			}
			for target+1 < len(toks) && toks[target].val == "static" {
				target++
			}
			kind := "export_field"
			expectKW := "var"
			if nextVal == "rpc" {
				kind = "rpc_method"
				expectKW = "func"
			}
			if target+1 < len(toks) && toks[target].val == expectKW && reIdent.MatchString(toks[target+1].val) {
				out = append(out, ScanFinding{Path: rel, Line: tok.line, Column: tok.col, Kind: kind, Detail: nextVal, Symbols: []string{toks[target+1].val}})
			} else if nextVal == "tool" {
				out = append(out, ScanFinding{Path: rel, Line: tok.line, Column: tok.col, Kind: "tool_script", Detail: "Script executes in the editor", Symbols: []string{}, Review: true})
			} else {
				out = append(out, ScanFinding{Path: rel, Line: tok.line, Column: tok.col, Kind: kind, Detail: "Review @" + nextVal + " declaration", Symbols: []string{}, Review: true})
			}
		} else if (name == "$" || name == "%") && nextVal != "" && prevVal != "%" && prevVal != "$" {
			foll := toks[i+1]
			if name == "%" && foll.kind != "string" && foll.col != tok.col+1 {
				continue
			}
			nodes, ok := literalString([]token{foll})
			if foll.kind == "word" {
				nodes, ok = foll.val, true
				end := i + 2
				for end+1 < len(toks) && toks[end].val == "/" && toks[end+1].kind == "word" {
					nodes += "/" + toks[end+1].val
					end += 2
				}
			}
			out = append(out, makeRef(rel, tok, "node_path", nodes, ok, false))
		} else if tok.kind == "string" && strings.HasPrefix(name, "^") {
			v, ok := literalString([]token{tok})
			out = append(out, makeRef(rel, tok, "node_path", v, ok, false))
		} else if tok.kind == "string" && (strings.HasPrefix(strings.TrimLeft(name, "&")[1:], "res://") || strings.HasPrefix(strings.TrimLeft(name, "&")[1:], "uid://")) {
			v, ok := literalString([]token{tok})
			out = append(out, makeRef(rel, tok, "resource_path", v, ok, false))
		} else if tok.kind == "string" && nextVal == ":" && (prevVal == "{" || prevVal == ",") {
			if key, ok := literalString([]token{tok}); ok && reIdent.MatchString(key) {
				k := key
				out = append(out, ScanFinding{Path: rel, Line: tok.line, Column: tok.col, Kind: "dict_key", Detail: "Dictionary literal key", Symbols: []string{key}, Value: &k})
			}
		} else if nextVal == "(" && prevVal != "func" && (dynNames[name] || nodeFuncs[name] || resFuncs[name] || name == "Callable") {
			args, _ := parseArgs(toks, i+1)
			if (name == "connect" || name == "disconnect" || name == "is_connected") && i > 1 && prevVal == "." && signals[toks[i-2].val] {
				cb := ""
				if len(args) > 0 {
					for _, t := range args[0] {
						cb += t.val
					}
				}
				m := strings.TrimPrefix(cb, "self.")
				keep := []string{toks[i-2].val}
				rev := !methods[m]
				det := "Review indirect signal callback"
				if methods[m] {
					keep = append(keep, m)
					det = "Signal object connection"
				}
				out = append(out, ScanFinding{Path: rel, Line: tok.line, Column: tok.col, Kind: "script_signal", Detail: det, Symbols: keep, Review: rev})
				continue
			}
			argIdx := 0
			if name == "Callable" || name == "rpc_id" {
				argIdx = 1
			}
			val, ok := "", false
			if len(args) > argIdx {
				val, ok = literalString(args[argIdx])
			}
			kind := "dynamic_name"
			if nodeFuncs[name] || name == "set_indexed" || name == "get_indexed" {
				kind = "node_path"
			} else if resFuncs[name] {
				kind = "resource_path"
			}
			out = append(out, makeRef(rel, tok, kind, val, ok, kind == "dynamic_name"))
		}
	}
	return out
}

func scanProjectGodot(rel, text string) []ScanFinding {
	var out []ScanFinding
	sec := ""
	for idx, line := range strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n") {
		ln := idx + 1
		s := strings.TrimSpace(line)
		if s == "" || strings.HasPrefix(s, ";") || strings.HasPrefix(s, "#") {
			continue
		}
		if strings.HasPrefix(s, "[") {
			sec = s
			continue
		}
		k, v, hasEq := strings.Cut(s, "=")
		k = strings.TrimSpace(k)
		if sec == "[autoload]" {
			target, ok := literalString(tokenizeGD(v))
			clean := strings.TrimPrefix(target, "*")
			if hasEq && ok && strings.HasPrefix(clean, "res://") && reIdent.MatchString(k) {
				cv := clean
				out = append(out, ScanFinding{Path: rel, Line: ln, Column: 1, Kind: "autoload", Detail: "Autoload name and resource", Symbols: []string{k}, Value: &cv})
			} else {
				out = append(out, ScanFinding{Path: rel, Line: ln, Column: 1, Kind: "autoload", Detail: "Review unrecognized autoload declaration", Symbols: []string{}, Review: true})
			}
		} else if hasEq && (k == "run/main_scene" || k == "config/icon" || k == "boot_splash/image") {
			target, ok := literalString(tokenizeGD(v))
			out = append(out, makeRef(rel, token{val: k, kind: "word", line: ln, col: 1}, "resource_path", target, ok, false))
		}
	}
	return out
}

// ScanProject performs read-only Godot 4.6.3 / 4.7.2 project scanning using the
// default one-click automatic deployment profile detection (auto).
func ScanProject(projectDir string) (*ScanResult, error) {
	return ScanProjectWithProfile(projectDir, guard.ProfileAuto)
}

// ScanProjectWithProfile performs read-only Godot 4.6.3 / 4.7.2 project scanning and extracts
// GDScript dictionary-key and scene/autoload whitelist symbols plus profile-specific checks.
func ScanProjectWithProfile(projectDir string, profile guard.DeploymentProfile) (*ScanResult, error) {
	return ScanProjectWithProfileAndBuild(projectDir, "", profile)
}

// ScanProjectWithProfileAndBuild performs read-only Godot 4.6.3 / 4.7.2 project scanning and
// optional packaged Windows build Authenticode / Smart App Control (0x11C7) inspection.
func ScanProjectWithProfileAndBuild(projectDir, buildDir string, profile guard.DeploymentProfile) (*ScanResult, error) {
	normProfile, err := guard.ParseDeploymentProfile(string(profile))
	if err != nil {
		return nil, err
	}
	root, err := guard.SafePath(projectDir)
	if err != nil {
		return nil, err
	}
	desc, err := guard.LocalPath(root, "project.godot")
	if err != nil {
		return nil, err
	}
	if fi, err := os.Stat(desc); err != nil || fi.IsDir() {
		return nil, guard.NewError("Expected a Godot project directory containing project.godot.")
	}
	absBuild := ""
	if strings.TrimSpace(buildDir) != "" {
		ab, err := guard.SafePath(buildDir)
		if err != nil {
			return nil, err
		}
		bfi, err := os.Stat(ab)
		if err != nil || !bfi.IsDir() {
			return nil, guard.NewError("The packaged Godot build folder does not exist.")
		}
		if ab == root || guard.IsRelativeTo(root, ab) {
			return nil, guard.NewError("Select a packaged Godot build folder, not the source project or its parent.")
		}
		absBuild = ab
	}
	skip := map[string]bool{".git": true, ".godot": true, ".gdmaim": true, guard.StateDir: true}
	files, err := guard.WalkFiles(root, skip)
	if err != nil {
		return nil, err
	}
	scripts := []string{}
	resources := []string{}
	findings := []ScanFinding{}
	wlSet := map[string]bool{}
	revSet := map[string]bool{}
	peTargets := []guard.PEBinaryTarget{}

	for _, fp := range files {
		rel, _ := filepath.Rel(root, fp)
		rel = filepath.ToSlash(rel)
		if rel != "project.godot" {
			hidden := false
			for _, p := range strings.Split(rel, "/") {
				if strings.HasPrefix(p, ".") {
					hidden = true
					break
				}
			}
			if hidden {
				continue
			}
		}
		ext := strings.ToLower(filepath.Ext(rel))
		if absBuild == "" && guard.IsWindowsPEFilename(rel) {
			peTargets = append(peTargets, guard.PEBinaryTarget{FullPath: fp, RelPath: rel})
		}
		if opaqueExts[ext] || sceneExts[ext] {
			resources = append(resources, rel)
		}
		if opaqueExts[ext] || otherCodeExts[ext] {
			reason := "Additional code format needs review"
			if opaqueExts[ext] {
				reason = "Binary resource needs export and runtime evidence"
			}
			findings = append(findings, ScanFinding{Path: rel, Line: 1, Column: 1, Kind: "unsupported_format", Detail: reason, Symbols: []string{}, Review: true})
		}
		if !sceneExts[ext] && ext != ".gd" && rel != "project.godot" {
			continue
		}
		if ext == ".gd" {
			scripts = append(scripts, rel)
		}
		raw, err := os.ReadFile(fp)
		if err != nil {
			return nil, err
		}
		text, _ := guard.DecodeConfig(raw)
		switch {
		case ext == ".gd":
			findings = append(findings, scanScript(rel, text)...)
		case rel == "project.godot":
			findings = append(findings, scanProjectGodot(rel, text)...)
		default:
			for idx, line := range strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n") {
				ln := idx + 1
				s := strings.TrimSpace(line)
				if s == "" || strings.HasPrefix(s, ";") || strings.HasPrefix(s, "#") {
					continue
				}
				if strings.HasPrefix(s, "[") {
					toks := tokenizeGD(s)
					if len(toks) >= 2 {
						hdr := toks[1].val
						props := map[string]string{}
						for j := 0; j+2 < len(toks); j++ {
							if toks[j].kind == "word" && toks[j+1].val == "=" {
								if v, ok := literalString([]token{toks[j+2]}); ok {
									props[toks[j].val] = v
								}
							}
						}
						switch hdr {
						case "connection":
							sig, meth := props["signal"], props["method"]
							fromP, toP := props["from"], props["to"]
							valid := reIdent.MatchString(sig) && reIdent.MatchString(meth)
							syms := []string{}
							if valid {
								syms = []string{sig, meth}
							}
							findings = append(findings, ScanFinding{Path: rel, Line: ln, Column: 1, Kind: "scene_connection", Detail: "Serialized signal connection", Symbols: syms, Review: !(valid && fromP != "" && toP != "")})
						case "node":
							for _, k := range []string{"name", "parent", "owner"} {
								if v := props[k]; v != "" {
									vv := v
									findings = append(findings, ScanFinding{Path: rel, Line: ln, Column: 1, Kind: "scene_node_path", Detail: k, Symbols: pathSymbols(v), Value: &vv})
								}
							}
						case "sub_resource":
							if props["type"] == "GDScript" {
								findings = append(findings, ScanFinding{Path: rel, Line: ln, Column: 1, Kind: "embedded_script", Detail: "Embedded script requires export and runtime review", Symbols: []string{}, Review: true})
							}
						}
					}
				}
			}
		}
	}

	for _, f := range findings {
		for _, s := range f.Symbols {
			wlSet[s] = true
		}
		if f.Review {
			revSet[f.ReviewID()] = true
		}
	}
	wl := make([]string, 0, len(wlSet))
	for k := range wlSet {
		wl = append(wl, k)
	}
	sort.Strings(wl)
	rev := make([]string, 0, len(revSet))
	for k := range revSet {
		rev = append(rev, k)
	}
	sort.Strings(rev)

	if absBuild != "" {
		buildFiles, err := guard.WalkFiles(absBuild, nil)
		if err != nil {
			return nil, err
		}
		for _, fp := range buildFiles {
			rel, _ := filepath.Rel(absBuild, fp)
			rel = filepath.ToSlash(rel)
			if guard.IsWindowsPEFilename(rel) {
				peTargets = append(peTargets, guard.PEBinaryTarget{FullPath: fp, RelPath: rel})
			}
		}
	}

	profRes, err := guard.ResolveEffectiveProfile(normProfile, root, []string{root}, absBuild, skip)
	if err != nil {
		return nil, err
	}
	profFindings, err := guard.ScanProfileFindings(profRes.Active, root, []string{root}, absBuild, skip)
	if err != nil {
		return nil, err
	}
	if profFindings == nil {
		profFindings = []guard.Finding{}
	}
	if uf := guard.UpdateChannelFinding(profRes); uf != nil {
		profFindings = append(profFindings, *uf)
	}
	authFinding, authSummary, err := guard.AuditWindowsAuthenticode(peTargets)
	if err != nil {
		return nil, err
	}
	var authPtr *guard.AuthenticodeSummary
	if absBuild != "" || authSummary.ScannedCount > 0 {
		sumCopy := authSummary
		authPtr = &sumCopy
	}
	if authFinding != nil {
		profFindings = append(profFindings, *authFinding)
	}
	status := "SCANNED"
	gate := "passed_with_manual_review"
	for _, pf := range profFindings {
		if pf.Status == "fail" {
			status = "BLOCKED"
			gate = "failed"
			break
		}
	}

	return &ScanResult{
		RequestedProfile:       string(profRes.Requested),
		DeploymentProfile:      string(profRes.Active),
		ProfileSource:          profRes.Source,
		ProfileDetectedSignals: profRes.DetectedSignals,
		UpdateChannelDetected:  profRes.UpdateChannelDetected,
		UpdateChannelKind:      profRes.UpdateChannelKind,
		UpdateChannelSignals:   profRes.UpdateChannelSignals,
		UpdateChannelGuidance:  profRes.UpdateChannelGuidance,
		ProfileGuidance:        profRes.Guidance,
		Status:                 status,
		AutomatedGate:          gate,
		ProjectRoot:            root,
		ScriptCount:            len(scripts),
		Scripts:                scripts,
		Resources:              resources,
		WhitelistCount:         len(wl),
		Whitelist:              wl,
		PendingReview:          rev,
		Findings:               findings,
		ProfileFindings:        profFindings,
		Authenticode:           authPtr,
	}, nil
}
