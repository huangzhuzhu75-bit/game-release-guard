package guard

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

const (
	DemoScopeMode            = "demo-scope"
	DemoAllowlistSchema      = 1
	maxDemoAllowlistBytes    = 64 * 1024 * 1024
)

// DemoAllowlist defines the deterministic allowed file manifest for a public Demo/Playtest build.
type DemoAllowlist struct {
	Schema       int               `json:"schema"`
	Version      string            `json:"version"`
	Mode         string            `json:"mode"`
	FileCount    int               `json:"file_count"`
	AllowedPaths []string          `json:"allowed_paths"`
	AllowedGlobs []string          `json:"allowed_globs"`
	MutablePaths []string          `json:"mutable_paths"`
	SHA256       map[string]string `json:"sha256"`
}

// DemoFileEntry describes one file discovered during a demo-scope inspection.
type DemoFileEntry struct {
	Path   string `json:"path"`
	Bytes  int64  `json:"bytes"`
	SHA256 string `json:"sha256"`
}

// DemoHashMismatch describes a file whose SHA-256 drifted from the pinned Demo allowlist.
type DemoHashMismatch struct {
	Path           string `json:"path"`
	ExpectedSHA256 string `json:"expected_sha256"`
	ActualSHA256   string `json:"actual_sha256"`
}

// DemoFinding describes one structured demo-scope finding.
type DemoFinding struct {
	ID       string `json:"id"`
	Status   string `json:"status"`
	Category string `json:"category"`
	Path     string `json:"path"`
	Detail   string `json:"detail"`
}

// DemoCheckResult summarizes a read-only demo-scope and unreleased-content inspection.
type DemoCheckResult struct {
	Status                string             `json:"status"`
	Mode                  string             `json:"mode"`
	BuildPath             string             `json:"build_path"`
	AllowlistPath         string             `json:"allowlist_path"`
	StrictHash            bool               `json:"strict_hash"`
	ScannedFileCount      int                `json:"scanned_file_count"`
	AllowedPathCount      int                `json:"allowed_path_count"`
	AllowedGlobCount      int                `json:"allowed_glob_count"`
	UnexpectedCount       int                `json:"unexpected_count"`
	MissingCount          int                `json:"missing_count"`
	HashMismatchCount     int                `json:"hash_mismatch_count"`
	Blocking              int                `json:"blocking"`
	UnexpectedFiles       []DemoFileEntry    `json:"unexpected_files"`
	MissingFiles          []string           `json:"missing_files"`
	HashMismatches        []DemoHashMismatch `json:"hash_mismatches"`
	UncheckedMutablePaths []string           `json:"unchecked_mutable_paths"`
	Findings              []DemoFinding      `json:"findings"`
	Summary               string             `json:"summary"`
}

// DemoInitResult summarizes deterministic allowlist generation or preview for a clean Demo build.
type DemoInitResult struct {
	Status        string         `json:"status"`
	Mode          string         `json:"mode"`
	BuildPath     string         `json:"build_path"`
	AllowlistPath string         `json:"allowlist_path,omitempty"`
	FileCount     int            `json:"file_count"`
	Allowlist     *DemoAllowlist `json:"allowlist"`
	Summary       string         `json:"summary"`
}

func scanDemoBuildInventory(buildDir string) (string, map[string]DemoFileEntry, error) {
	safeBuild, err := SafePath(buildDir)
	if err != nil {
		return "", nil, NewError("Inspection incomplete: demo build path must not contain symlinks or junctions.")
	}
	fi, err := os.Stat(safeBuild)
	if err != nil || !fi.IsDir() {
		return "", nil, NewError("Demo build directory does not exist.")
	}
	files, err := WalkFiles(safeBuild, nil)
	if err != nil {
		return "", nil, err
	}
	inv := make(map[string]DemoFileEntry, len(files))
	for _, fp := range files {
		rel, err := filepath.Rel(safeBuild, fp)
		if err != nil {
			return "", nil, NewError("Inspection incomplete: cannot resolve demo build file path.")
		}
		posix := filepath.ToSlash(rel)
		if IsLinked(fp) {
			return "", nil, NewError(fmt.Sprintf("Inspection incomplete: demo build file %q is a symlink/junction.", posix))
		}
		st, err := os.Stat(fp)
		if err != nil || !st.Mode().IsRegular() {
			return "", nil, NewError(fmt.Sprintf("Inspection incomplete: cannot read demo build file %q. Close the editor or check file access, then retry.", posix))
		}
		sum, err := FileDigest(fp)
		if err != nil {
			return "", nil, NewError(fmt.Sprintf("Inspection incomplete: cannot read demo build file %q. Close the editor or check file access, then retry.", posix))
		}
		inv[posix] = DemoFileEntry{
			Path:   posix,
			Bytes:  st.Size(),
			SHA256: strings.ToLower(sum),
		}
	}
	return safeBuild, inv, nil
}

// PreviewDemoAllowlist scans a clean Demo build directory read-only and constructs a deterministic,
// sorted DemoAllowlist without writing to disk.
func PreviewDemoAllowlist(buildDir string) (*DemoInitResult, error) {
	safeBuild, inv, err := scanDemoBuildInventory(buildDir)
	if err != nil {
		return nil, err
	}
	paths := make([]string, 0, len(inv))
	hashes := make(map[string]string, len(inv))
	for rel, rec := range inv {
		paths = append(paths, rel)
		hashes[rel] = rec.SHA256
	}
	sort.Strings(paths)
	manifest := &DemoAllowlist{
		Schema:       DemoAllowlistSchema,
		Version:      Version,
		Mode:         DemoScopeMode,
		FileCount:    len(paths),
		AllowedPaths: paths,
		AllowedGlobs: []string{},
		MutablePaths: []string{},
		SHA256:       hashes,
	}
	return &DemoInitResult{
		Status:    "PREVIEW",
		Mode:      DemoScopeMode,
		BuildPath: safeBuild,
		FileCount: len(paths),
		Allowlist: manifest,
		Summary:   fmt.Sprintf("Demo allowlist preview generated from %d file(s) with SHA-256 digests.", len(paths)),
	}, nil
}

// InitDemoAllowlist scans a verified clean Demo build directory and writes a deterministic,
// sorted JSON allowlist manifest outside the build directory.
func InitDemoAllowlist(buildDir, allowlistPath string) (*DemoInitResult, error) {
	if strings.TrimSpace(allowlistPath) == "" {
		return nil, NewError("Allowlist output path must not be empty.")
	}
	safeOut, err := SafePath(allowlistPath)
	if err != nil {
		return nil, NewError("Allowlist output path must not contain symlinks or junctions.")
	}
	prev, err := PreviewDemoAllowlist(buildDir)
	if err != nil {
		return nil, err
	}
	if IsRelativeTo(safeOut, prev.BuildPath) {
		return nil, NewError("Allowlist file must be written outside the Demo build directory.")
	}
	if err := WriteJSON(safeOut, prev.Allowlist); err != nil {
		return nil, err
	}
	prev.Status = "INITIALIZED"
	prev.AllowlistPath = safeOut
	prev.Summary = fmt.Sprintf("Demo allowlist initialized with %d file(s) and SHA-256 digests.", prev.FileCount)
	return prev, nil
}

// checkDuplicateJSONKeys walks the JSON token stream recursively to reject duplicate object keys.
func checkDuplicateJSONKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	var walk func() error
	walk = func() error {
		tok, err := dec.Token()
		if err != nil {
			return err
		}
		delim, ok := tok.(json.Delim)
		if !ok {
			return nil
		}
		switch delim {
		case '{':
			seen := map[string]bool{}
			for dec.More() {
				kt, err := dec.Token()
				if err != nil {
					return err
				}
				key, ok := kt.(string)
				if !ok {
					return NewError("Invalid Demo allowlist JSON.")
				}
				if seen[key] {
					return NewError("Duplicate key in Demo allowlist JSON: " + key)
				}
				seen[key] = true
				if err := walk(); err != nil {
					return err
				}
			}
			_, err := dec.Token() // closing '}'
			return err
		case '[':
			for dec.More() {
				if err := walk(); err != nil {
					return err
				}
			}
			_, err := dec.Token() // closing ']'
			return err
		}
		return nil
	}
	if err := walk(); err != nil {
		return err
	}
	if _, err := dec.Token(); err != io.EOF {
		return NewError("Invalid trailing data in Demo allowlist JSON.")
	}
	return nil
}

func validateDemoGlob(pattern string) (string, *regexp.Regexp, error) {
	norm := strings.ReplaceAll(strings.TrimSpace(pattern), "\\", "/")
	if norm == "" || strings.HasPrefix(norm, "/") || strings.Contains(norm, ":") {
		return "", nil, NewError("Invalid allowlist glob pattern: " + pattern)
	}
	for _, seg := range strings.Split(norm, "/") {
		if seg == "" || seg == "." || seg == ".." {
			return "", nil, NewError("Invalid allowlist glob pattern: " + pattern)
		}
	}
	var b strings.Builder
	b.WriteString("^")
	for i := 0; i < len(norm); {
		switch norm[i] {
		case '*':
			if i+1 < len(norm) && norm[i+1] == '*' {
				if i+2 < len(norm) && norm[i+2] == '/' {
					b.WriteString("(?:.*/)?")
					i += 3
				} else {
					b.WriteString(".*")
					i += 2
				}
			} else {
				b.WriteString("[^/]*")
				i++
			}
		case '?':
			b.WriteString("[^/]")
			i++
		default:
			b.WriteString(regexp.QuoteMeta(string(norm[i])))
			i++
		}
	}
	b.WriteString("$")
	re, err := regexp.Compile(b.String())
	if err != nil {
		return "", nil, NewError("Invalid allowlist glob pattern: " + pattern)
	}
	return norm, re, nil
}

type parsedDemoAllowlist struct {
	safePath      string
	allowedPaths  map[string]bool
	allowedOrder  []string
	allowedGlobs  []*regexp.Regexp
	mutablePaths  map[string]bool
	mutableOrder  []string
	sha256Map     map[string]string
}

func loadDemoAllowlist(allowlistPath string) (*parsedDemoAllowlist, error) {
	safePath, err := SafePath(allowlistPath)
	if err != nil {
		return nil, NewError("Allowlist path must not contain symlinks or junctions.")
	}
	st, err := os.Stat(safePath)
	if err != nil || !st.Mode().IsRegular() {
		return nil, NewError("Demo allowlist file is missing.")
	}
	if st.Size() > maxDemoAllowlistBytes {
		return nil, NewError("Demo allowlist exceeds the supported 64 MiB limit.")
	}
	raw, err := os.ReadFile(safePath)
	if err != nil {
		return nil, NewError("Inspection incomplete: cannot read Demo allowlist file.")
	}
	raw = bytes.TrimPrefix(raw, []byte{0xEF, 0xBB, 0xBF})
	if err := checkDuplicateJSONKeys(raw); err != nil {
		if _, ok := AsGuardError(err); ok {
			return nil, err
		}
		return nil, NewError("Invalid Demo allowlist JSON.")
	}
	var doc map[string]any
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if err := dec.Decode(&doc); err != nil {
		return nil, NewError("Invalid Demo allowlist JSON.")
	}
	mode, _ := doc["mode"].(string)
	if strings.TrimSpace(mode) != DemoScopeMode {
		return nil, NewError("Demo allowlist JSON must declare mode \"demo-scope\".")
	}

	parsePathList := func(field string, required bool) ([]string, map[string]bool, error) {
		rawVal, exists := doc[field]
		if !exists || rawVal == nil {
			if required {
				return nil, nil, NewError(fmt.Sprintf("Demo allowlist JSON must contain %q array.", field))
			}
			return []string{}, map[string]bool{}, nil
		}
		arr, ok := rawVal.([]any)
		if !ok {
			return nil, nil, NewError(fmt.Sprintf("Demo allowlist field %q must be a JSON array.", field))
		}
		out := make([]string, 0, len(arr))
		seen := make(map[string]bool, len(arr))
		for _, item := range arr {
			s, ok := item.(string)
			if !ok {
				return nil, nil, NewError(fmt.Sprintf("Demo allowlist field %q must contain strings.", field))
			}
			norm := strings.ReplaceAll(strings.TrimSpace(s), "\\", "/")
			if err := ValidateRelativePOSIX(norm); err != nil {
				return nil, nil, err
			}
			if seen[norm] {
				return nil, nil, NewError(fmt.Sprintf("Duplicate path in Demo allowlist %s: %s", field, norm))
			}
			seen[norm] = true
			out = append(out, norm)
		}
		sort.Strings(out)
		return out, seen, nil
	}

	allowedOrder, allowedSet, err := parsePathList("allowed_paths", true)
	if err != nil {
		return nil, err
	}
	mutableOrder, mutableSet, err := parsePathList("mutable_paths", false)
	if err != nil {
		return nil, err
	}

	var globs []*regexp.Regexp
	if rawGlobs, exists := doc["allowed_globs"]; exists && rawGlobs != nil {
		arr, ok := rawGlobs.([]any)
		if !ok {
			return nil, NewError("Demo allowlist field \"allowed_globs\" must be a JSON array.")
		}
		seenGlobs := map[string]bool{}
		for _, item := range arr {
			s, ok := item.(string)
			if !ok {
				return nil, NewError("Demo allowlist field \"allowed_globs\" must contain strings.")
			}
			norm, re, err := validateDemoGlob(s)
			if err != nil {
				return nil, err
			}
			if seenGlobs[norm] {
				return nil, NewError("Duplicate glob pattern in Demo allowlist: " + norm)
			}
			seenGlobs[norm] = true
			globs = append(globs, re)
		}
	}

	shaMap := map[string]string{}
	if rawSha, exists := doc["sha256"]; exists && rawSha != nil {
		m, ok := rawSha.(map[string]any)
		if !ok {
			return nil, NewError("Demo allowlist field \"sha256\" must be a JSON object.")
		}
		for k, v := range m {
			norm := strings.ReplaceAll(strings.TrimSpace(k), "\\", "/")
			if err := ValidateRelativePOSIX(norm); err != nil {
				return nil, err
			}
			sv, ok := v.(string)
			if !ok {
				return nil, NewError("Demo allowlist sha256 value must be a 64-hex string: " + norm)
			}
			sv = strings.ToLower(strings.TrimSpace(sv))
			if !rePatchHex64.MatchString(sv) {
				return nil, NewError("Demo allowlist entry missing valid 64-hex sha256: " + norm)
			}
			if _, dup := shaMap[norm]; dup {
				return nil, NewError("Duplicate path in Demo allowlist sha256: " + norm)
			}
			shaMap[norm] = sv
		}
	}

	if rawCount, exists := doc["file_count"]; exists && rawCount != nil {
		n, ok := JSONInt64(rawCount)
		if !ok || n < 0 {
			return nil, NewError("Invalid file_count in Demo allowlist JSON.")
		}
	}

	return &parsedDemoAllowlist{
		safePath:     safePath,
		allowedPaths: allowedSet,
		allowedOrder: allowedOrder,
		allowedGlobs: globs,
		mutablePaths: mutableSet,
		mutableOrder: mutableOrder,
		sha256Map:    shaMap,
	}, nil
}

// DemoCheck verifies a packaged Demo/Playtest build strictly against a demo-scope allowlist,
// flagging unexpected unreleased files (BLOCKED), missing required Demo files (WARN), and
// optional strict SHA-256 drift while skipping explicitly declared mutable_paths.
func DemoCheck(buildDir, allowlistPath string, strictHash bool) (*DemoCheckResult, error) {
	al, err := loadDemoAllowlist(allowlistPath)
	if err != nil {
		return nil, err
	}
	safeBuild, inv, err := scanDemoBuildInventory(buildDir)
	if err != nil {
		return nil, err
	}

	matchesGlob := func(rel string) bool {
		for _, re := range al.allowedGlobs {
			if re.MatchString(rel) {
				return true
			}
		}
		return false
	}

	unexpected := []DemoFileEntry{}
	missing := []string{}
	mismatches := []DemoHashMismatch{}
	uncheckedMutable := []string{}
	findings := []DemoFinding{}

	invKeys := make([]string, 0, len(inv))
	for rel := range inv {
		invKeys = append(invKeys, rel)
	}
	sort.Strings(invKeys)

	for _, rel := range invKeys {
		rec := inv[rel]
		inAllowed := al.allowedPaths[rel]
		inMutable := al.mutablePaths[rel]
		inGlob := !inAllowed && !inMutable && matchesGlob(rel)
		if !inAllowed && !inMutable && !inGlob {
			unexpected = append(unexpected, rec)
			findings = append(findings, DemoFinding{
				ID:       "DEMO_SCOPE_UNEXPECTED_FILE",
				Status:   "fail",
				Category: "demo_scope",
				Path:     rel,
				Detail:   "Unexpected file outside the approved Demo allowlist (possible unreleased full-game scene, script, or asset leak).",
			})
			continue
		}
		if inMutable {
			uncheckedMutable = append(uncheckedMutable, rel)
			continue
		}
		if strictHash {
			expected, hasHash := al.sha256Map[rel]
			if hasHash {
				if rec.SHA256 != expected {
					mismatches = append(mismatches, DemoHashMismatch{
						Path:           rel,
						ExpectedSHA256: expected,
						ActualSHA256:   rec.SHA256,
					})
					findings = append(findings, DemoFinding{
						ID:       "DEMO_SCOPE_HASH_MISMATCH",
						Status:   "fail",
						Category: "demo_scope",
						Path:     rel,
						Detail:   "Demo file SHA-256 does not match the pinned allowlist digest under --strict-hash.",
					})
				}
			} else if inAllowed {
				mismatches = append(mismatches, DemoHashMismatch{
					Path:           rel,
					ExpectedSHA256: "",
					ActualSHA256:   rec.SHA256,
				})
				findings = append(findings, DemoFinding{
					ID:       "DEMO_SCOPE_HASH_MISMATCH",
					Status:   "fail",
					Category: "demo_scope",
					Path:     rel,
					Detail:   "Allowlist entry is missing a pinned SHA-256 digest required by --strict-hash.",
				})
			}
		}
	}

	for _, reqPath := range al.allowedOrder {
		if _, exists := inv[reqPath]; !exists {
			missing = append(missing, reqPath)
			findings = append(findings, DemoFinding{
				ID:       "DEMO_SCOPE_MISSING_FILE",
				Status:   "warn",
				Category: "demo_scope",
				Path:     reqPath,
				Detail:   "Approved Demo file declared in allowlist is missing from the build directory.",
			})
		}
	}

	sort.Strings(missing)
	sort.Strings(uncheckedMutable)

	blocking := len(unexpected) + len(mismatches)
	status := "CLEAN"
	summary := fmt.Sprintf(
		"Demo scope is clean (%d scanned, 0 unexpected, 0 missing, 0 hash mismatches).",
		len(inv),
	)
	if blocking > 0 {
		status = "BLOCKED"
		summary = fmt.Sprintf(
			"Demo scope blocked (%d unexpected file(s), %d hash mismatch(es), %d missing file(s) out of %d scanned); remove unreleased full-game content before shipping.",
			len(unexpected), len(mismatches), len(missing), len(inv),
		)
	} else if len(missing) > 0 {
		status = "WARN"
		summary = fmt.Sprintf(
			"Demo scope has %d missing expected file(s) (0 unexpected, 0 hash mismatches out of %d scanned).",
			len(missing), len(inv),
		)
	}

	return &DemoCheckResult{
		Status:                status,
		Mode:                  DemoScopeMode,
		BuildPath:             safeBuild,
		AllowlistPath:         al.safePath,
		StrictHash:            strictHash,
		ScannedFileCount:      len(inv),
		AllowedPathCount:      len(al.allowedOrder),
		AllowedGlobCount:      len(al.allowedGlobs),
		UnexpectedCount:       len(unexpected),
		MissingCount:          len(missing),
		HashMismatchCount:     len(mismatches),
		Blocking:              blocking,
		UnexpectedFiles:       unexpected,
		MissingFiles:          missing,
		HashMismatches:        mismatches,
		UncheckedMutablePaths: uncheckedMutable,
		Findings:              findings,
		Summary:               summary,
	}, nil
}
