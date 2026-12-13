package guard

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// PatchFileEntry represents one added or removed file in a build patch diff.
type PatchFileEntry struct {
	Path   string `json:"path"`
	Bytes  int64  `json:"bytes"`
	SHA256 string `json:"sha256"`
}

// PatchModifiedEntry represents one modified file in a build patch diff.
type PatchModifiedEntry struct {
	Path      string `json:"path"`
	OldBytes  int64  `json:"old_bytes"`
	NewBytes  int64  `json:"new_bytes"`
	ByteDelta int64  `json:"byte_delta"`
	OldSHA256 string `json:"old_sha256"`
	NewSHA256 string `json:"new_sha256"`
}

// PatchLeak represents a newly introduced leak or security regression inside a patched build.
type PatchLeak struct {
	Path     string `json:"path"`
	Change   string `json:"change"`
	Kind     string `json:"kind"`
	Line     int    `json:"line"`
	Detail   string `json:"detail"`
	Blocking bool   `json:"blocking"`
}

// PatchCheckResult summarizes a 100% offline SHA-256 build patch diff and leak regression check.
type PatchCheckResult struct {
	Status            string               `json:"status"`
	TargetPath        string               `json:"target_path"`
	BaselinePath      string               `json:"baseline_path"`
	BaselineKind      string               `json:"baseline_kind"`
	BaselineFileCount int                  `json:"baseline_file_count"`
	TargetFileCount   int                  `json:"target_file_count"`
	BaselineBytes     int64                `json:"baseline_bytes"`
	TargetBytes       int64                `json:"target_bytes"`
	ByteDelta         int64                `json:"byte_delta"`
	AddedCount        int                  `json:"added_count"`
	ModifiedCount     int                  `json:"modified_count"`
	RemovedCount      int                  `json:"removed_count"`
	UnchangedCount    int                  `json:"unchanged_count"`
	Added             []PatchFileEntry     `json:"added"`
	Modified          []PatchModifiedEntry `json:"modified"`
	Removed           []PatchFileEntry     `json:"removed"`
	PatchDetected     bool                 `json:"patch_detected"`
	ReSealRequired    bool                 `json:"re_seal_required"`
	ReAuditRequired   bool                 `json:"re_audit_required"`
	Blocking          int                  `json:"blocking"`
	PatchLeaks        []PatchLeak          `json:"patch_leaks"`
	Summary           string               `json:"summary"`
}

var (
	rePatchHex64 = regexp.MustCompile(`^[0-9a-fA-F]{64}$`)
	rePatchPEM   = regexp.MustCompile(`-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----`)
)

type fileRecord struct {
	rel    string
	bytes  int64
	sha256 string
}

func scanBuildDirectoryInventory(dir string, ignoreStageMarker bool) (map[string]fileRecord, int64, error) {
	files, err := WalkFiles(dir, nil)
	if err != nil {
		return nil, 0, err
	}
	inv := make(map[string]fileRecord, len(files))
	var totalBytes int64
	for _, fp := range files {
		rel, err := filepath.Rel(dir, fp)
		if err != nil {
			return nil, 0, err
		}
		posix := filepath.ToSlash(rel)
		if ignoreStageMarker && strings.EqualFold(filepath.Base(posix), StageMarker) {
			continue
		}
		st, err := os.Stat(fp)
		if err != nil {
			return nil, 0, err
		}
		sum, err := FileDigest(fp)
		if err != nil {
			return nil, 0, err
		}
		inv[posix] = fileRecord{rel: posix, bytes: st.Size(), sha256: strings.ToLower(sum)}
		totalBytes += st.Size()
	}
	return inv, totalBytes, nil
}

func loadManifestBaselineInventory(manifestPath string) (map[string]fileRecord, int64, bool, error) {
	st, err := os.Stat(manifestPath)
	if err != nil {
		return nil, 0, false, NewError("Baseline manifest file is missing.")
	}
	if st.Size() > 64*1024*1024 {
		return nil, 0, false, NewError("Baseline manifest exceeds the supported 64 MiB limit.")
	}
	raw, err := os.ReadFile(manifestPath)
	if err != nil {
		return nil, 0, false, err
	}
	var doc map[string]any
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if err := dec.Decode(&doc); err != nil {
		return nil, 0, false, NewError("Invalid baseline manifest JSON.")
	}
	rawFiles, ok := doc["files"].([]any)
	if !ok {
		return nil, 0, false, NewError("Baseline manifest JSON must contain a 'files' array.")
	}
	isStageManifest := doc["operation"] == "stage"
	inv := make(map[string]fileRecord, len(rawFiles))
	var totalBytes int64
	for _, item := range rawFiles {
		m, ok := item.(map[string]any)
		if !ok {
			return nil, 0, false, NewError("Invalid file entry in baseline manifest.")
		}
		if loc, _ := m["location"].(string); loc != "" && loc != "release" {
			// Stage manifests separate private symbols out of the release folder.
			isStageManifest = true
			continue
		}
		rel, _ := m["path"].(string)
		if rel == "" {
			rel, _ = m["relative_path"].(string)
		}
		rel = filepath.ToSlash(strings.TrimSpace(rel))
		if err := ValidateRelativePOSIX(rel); err != nil {
			return nil, 0, false, err
		}
		sha, _ := m["sha256"].(string)
		sha = strings.ToLower(strings.TrimSpace(sha))
		if !rePatchHex64.MatchString(sha) {
			return nil, 0, false, NewError("Baseline manifest entry missing valid 64-hex sha256: " + rel)
		}
		var sz int64
		if v, exists := m["bytes"]; exists {
			n, ok := JSONInt64(v)
			if !ok || n < 0 {
				return nil, 0, false, NewError("Invalid bytes value in baseline manifest: " + rel)
			}
			sz = n
		} else if v, exists := m["size"]; exists {
			n, ok := JSONInt64(v)
			if !ok || n < 0 {
				return nil, 0, false, NewError("Invalid size value in baseline manifest: " + rel)
			}
			sz = n
		}
		if _, exists := inv[rel]; exists {
			return nil, 0, false, NewError("Duplicate release path in baseline manifest.")
		}
		inv[rel] = fileRecord{rel: rel, bytes: sz, sha256: sha}
		totalBytes += sz
	}
	return inv, totalBytes, isStageManifest, nil
}

func inspectPatchedFileLeaks(targetRoot, rel, changeKind string) []PatchLeak {
	fullPath, err := LocalPath(targetRoot, rel)
	if err != nil {
		return nil
	}
	var leaks []PatchLeak
	seen := map[string]bool{}
	addLeak := func(kind string, line int, detail string) {
		key := fmt.Sprintf("%s:%d", kind, line)
		if seen[key] {
			return
		}
		seen[key] = true
		leaks = append(leaks, PatchLeak{
			Path:     rel,
			Change:   changeKind,
			Kind:     kind,
			Line:     line,
			Detail:   detail,
			Blocking: true,
		})
	}

	lowerRel := strings.ToLower(rel)
	baseLower := strings.ToLower(filepath.Base(rel))
	if IsPrivateSymbol(rel) {
		addLeak("debug_symbol", 0, "Patched build introduces private debug symbols or do-not-ship debug folder (.pdb/.mdb/.dSYM/.debug/.sym); strip before shipping.")
	}
	if hKind := ClassifyBuildHygiene(rel, fullPath); hKind != "" {
		switch hKind {
		case "debug_symbol":
			addLeak("debug_symbol", 0, "Patched build introduces debug symbol artifact (.pdb/.dwp/.dSYM); strip before shipping.")
		case "sourcemap":
			addLeak("sourcemap", 0, "Patched build introduces source map (.map); strip before shipping.")
		case "inline_sourcemap":
			addLeak("inline_sourcemap", 0, "Patched build introduces inline data-URI sourceMappingURL=data:; strip before shipping.")
		case "dotenv":
			addLeak("dotenv", 0, "Patched build introduces .env configuration file; remove before shipping.")
		case "private_key_file":
			addLeak("private_key_file", 0, "Patched build introduces private key file (.pem/.key/.p8/.p12/.pfx/id_rsa/id_ed25519); keep keys outside the build.")
		case "git_dir":
			addLeak("git_dir", 0, "Patched build introduces .git repository metadata; remove before shipping.")
		}
	}
	if baseLower == "steam_appid.txt" || baseLower == "defaultcrypto.ini" || baseLower == "crypto.json" ||
		strings.Contains("/"+lowerRel+"/", "/script-backup/") {
		addLeak("sensitive_dev_artifact", 0, "Patched build introduces private development/staging artifact (steam_appid.txt, Crypto config, or script-backup); remove before shipping.")
	}

	// Content-level leak regression check (PEM private keys and high-entropy literals, never echoing values)
	if isProfileScanFile(fullPath) {
		st, err := os.Stat(fullPath)
		if err == nil && st.Mode().IsRegular() && st.Size() <= 2_000_000 {
			if raw, err := os.ReadFile(fullPath); err == nil {
				text, _ := DecodeConfig(raw)
				lines := strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n")
				for idx, line := range lines {
					ln := idx + 1
					if rePatchPEM.MatchString(line) {
						addLeak("private_key_material", ln, "Patched file introduces embedded PEM private key material (value redacted).")
					} else if litLen, ent, ok := FindHighEntropyLiteral(line); ok {
						addLeak("high_entropy_literal", ln, fmt.Sprintf("Patched file introduces high-entropy string literal candidate (length=%d, entropy=%.2f bits/char, value redacted); verify and keep secrets out of shipped builds.", litLen, ent))
					}
				}
			}
		}
	}
	return leaks
}

// PatchCheck performs a 100% offline, read-only SHA-256 diff of targetDir against
// baselinePath (either a previous build directory or a previous manifest JSON file),
// reporting added/modified/removed files, byte delta, re-seal requirement, and any
// newly introduced leaks (.pdb/.map/.env/private keys/high-entropy literals) in the patch.
func PatchCheck(targetDir, baselinePath string) (*PatchCheckResult, error) {
	safeTarget, err := SafePath(targetDir)
	if err != nil {
		return nil, err
	}
	tfi, err := os.Stat(safeTarget)
	if err != nil || !tfi.IsDir() {
		return nil, NewError("Target build directory does not exist.")
	}

	safeBase, err := SafePath(baselinePath)
	if err != nil {
		return nil, err
	}
	bfi, err := os.Stat(safeBase)
	if err != nil {
		return nil, NewError("Baseline directory or manifest file does not exist.")
	}

	var baseInv map[string]fileRecord
	var baseBytes int64
	baselineKind := "directory"
	ignoreStageMarker := false
	if bfi.IsDir() {
		baseInv, baseBytes, err = scanBuildDirectoryInventory(safeBase, false)
		if err != nil {
			return nil, err
		}
	} else {
		baselineKind = "manifest"
		baseInv, baseBytes, ignoreStageMarker, err = loadManifestBaselineInventory(safeBase)
		if err != nil {
			return nil, err
		}
	}

	targetInv, targetBytes, err := scanBuildDirectoryInventory(safeTarget, ignoreStageMarker)
	if err != nil {
		return nil, err
	}

	added := []PatchFileEntry{}
	modified := []PatchModifiedEntry{}
	removed := []PatchFileEntry{}
	unchanged := 0

	for rel, tRec := range targetInv {
		bRec, ok := baseInv[rel]
		if !ok {
			added = append(added, PatchFileEntry{Path: rel, Bytes: tRec.bytes, SHA256: tRec.sha256})
		} else if bRec.sha256 != tRec.sha256 || bRec.bytes != tRec.bytes {
			modified = append(modified, PatchModifiedEntry{
				Path:      rel,
				OldBytes:  bRec.bytes,
				NewBytes:  tRec.bytes,
				ByteDelta: tRec.bytes - bRec.bytes,
				OldSHA256: bRec.sha256,
				NewSHA256: tRec.sha256,
			})
		} else {
			unchanged++
		}
	}
	for rel, bRec := range baseInv {
		if _, ok := targetInv[rel]; !ok {
			removed = append(removed, PatchFileEntry{Path: rel, Bytes: bRec.bytes, SHA256: bRec.sha256})
		}
	}

	sort.Slice(added, func(i, j int) bool { return added[i].Path < added[j].Path })
	sort.Slice(modified, func(i, j int) bool { return modified[i].Path < modified[j].Path })
	sort.Slice(removed, func(i, j int) bool { return removed[i].Path < removed[j].Path })

	patchLeaks := []PatchLeak{}
	for _, a := range added {
		patchLeaks = append(patchLeaks, inspectPatchedFileLeaks(safeTarget, a.Path, "added")...)
	}
	for _, m := range modified {
		patchLeaks = append(patchLeaks, inspectPatchedFileLeaks(safeTarget, m.Path, "modified")...)
	}
	sort.Slice(patchLeaks, func(i, j int) bool {
		if patchLeaks[i].Path != patchLeaks[j].Path {
			return patchLeaks[i].Path < patchLeaks[j].Path
		}
		if patchLeaks[i].Line != patchLeaks[j].Line {
			return patchLeaks[i].Line < patchLeaks[j].Line
		}
		return patchLeaks[i].Kind < patchLeaks[j].Kind
	})

	blocking := 0
	for _, l := range patchLeaks {
		if l.Blocking {
			blocking++
		}
	}

	patchDetected := len(added) > 0 || len(modified) > 0 || len(removed) > 0
	byteDelta := targetBytes - baseBytes
	status := "NO_CHANGES"
	summary := "No file changes detected against baseline; existing release seal remains valid."
	if blocking > 0 {
		status = "BLOCKED"
		summary = fmt.Sprintf("Patch detected (%d added, %d modified, %d removed, %+d bytes) with %d blocking leak regression(s); strip leaks before re-sealing.",
			len(added), len(modified), len(removed), byteDelta, blocking)
	} else if patchDetected {
		status = "PATCH_DETECTED"
		summary = fmt.Sprintf("Clean patch detected (%d added, %d modified, %d removed, %+d bytes, 0 blocking leaks); re-seal and re-audit required before shipping.",
			len(added), len(modified), len(removed), byteDelta)
	}

	return &PatchCheckResult{
		Status:            status,
		TargetPath:        safeTarget,
		BaselinePath:      safeBase,
		BaselineKind:      baselineKind,
		BaselineFileCount: len(baseInv),
		TargetFileCount:   len(targetInv),
		BaselineBytes:     baseBytes,
		TargetBytes:       targetBytes,
		ByteDelta:         byteDelta,
		AddedCount:        len(added),
		ModifiedCount:     len(modified),
		RemovedCount:      len(removed),
		UnchangedCount:    unchanged,
		Added:             added,
		Modified:          modified,
		Removed:           removed,
		PatchDetected:     patchDetected,
		ReSealRequired:    patchDetected,
		ReAuditRequired:   patchDetected,
		Blocking:          blocking,
		PatchLeaks:        patchLeaks,
		Summary:           summary,
	}, nil
}
