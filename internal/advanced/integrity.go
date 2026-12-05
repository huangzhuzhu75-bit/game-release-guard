package advanced

import (
	"encoding/json"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

var (
	reBuildID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`)
	reHex64   = regexp.MustCompile(`^[0-9a-fA-F]{64}$`)
)

type ManifestEntry struct {
	Path   string `json:"path"`
	Bytes  int64  `json:"bytes"`
	SHA256 string `json:"sha256"`
}

type IntegrityManifest struct {
	Schema     int             `json:"schema"`
	Algorithm  string          `json:"algorithm"`
	BuildID    string          `json:"build_id"`
	CreatedUTC string          `json:"created_utc"`
	Files      []ManifestEntry `json:"files"`
	Mutable    []string        `json:"mutable"`
}

func validateBuildID(id string) error {
	if !reBuildID.MatchString(id) {
		return guard.NewError("Use a nonempty, bounded build ID (letters, digits, dot, dash, underscore).")
	}
	return nil
}

func validateMutablePatterns(patterns []string) error {
	if len(patterns) > 100 {
		return guard.NewError("Invalid mutable-path list.")
	}
	for _, pat := range patterns {
		if err := guard.ValidateRelativePOSIX(pat); err != nil {
			return err
		}
		if pat == "*" || pat == "**" {
			return guard.NewError("A whole-build mutable pattern would disable integrity checking.")
		}
	}
	return nil
}

func matchAnyPattern(rel string, patterns []string) bool {
	low := strings.ToLower(rel)
	for _, pat := range patterns {
		if ok, _ := path.Match(strings.ToLower(pat), low); ok {
			return true
		}
	}
	return false
}

func buildInventory(buildDir string, mutable []string) ([]ManifestEntry, []string, error) {
	safeBuild, err := guard.SafePath(buildDir)
	if err != nil {
		return nil, nil, err
	}
	if fi, err := os.Stat(safeBuild); err != nil || !fi.IsDir() {
		return nil, nil, guard.NewError("Build directory is missing.")
	}
	paths, err := guard.WalkFiles(safeBuild, nil)
	if err != nil {
		return nil, nil, err
	}
	var files []ManifestEntry
	var ignored []string
	seen := map[string]bool{}
	for _, fp := range paths {
		rel, err := filepath.Rel(safeBuild, fp)
		if err != nil {
			return nil, nil, err
		}
		posix := filepath.ToSlash(rel)
		if err := guard.ValidateRelativePOSIX(posix); err != nil {
			return nil, nil, err
		}
		low := strings.ToLower(posix)
		if seen[low] {
			return nil, nil, guard.NewError("Case-colliding release paths are not portable.")
		}
		seen[low] = true
		if matchAnyPattern(posix, mutable) {
			ignored = append(ignored, posix)
			continue
		}
		st1, err := os.Stat(fp)
		if err != nil {
			return nil, nil, err
		}
		sum, err := guard.FileDigest(fp)
		if err != nil {
			return nil, nil, err
		}
		st2, err := os.Stat(fp)
		if err != nil || st1.Size() != st2.Size() || !st1.ModTime().Equal(st2.ModTime()) {
			return nil, nil, guard.NewError("Build changed during hashing; stop the game/updater and retry.")
		}
		files = append(files, ManifestEntry{Path: posix, Bytes: st1.Size(), SHA256: sum})
	}
	if len(files) == 0 {
		return nil, nil, guard.NewError("No immutable build files selected.")
	}
	sort.Slice(files, func(i, j int) bool { return files[i].Path < files[j].Path })
	sort.Strings(ignored)
	return files, ignored, nil
}

// IntegrityCreate creates a SHA-256 release manifest outside the build directory.
func IntegrityCreate(buildDir, buildID, outputPath string, mutable []string) (map[string]any, error) {
	var res map[string]any
	err := guard.WithWriterLock("", func() error {
		if err := validateBuildID(buildID); err != nil {
			return err
		}
		if err := validateMutablePatterns(mutable); err != nil {
			return err
		}
		b, err := guard.SafePath(buildDir)
		if err != nil {
			return err
		}
		out, err := guard.SafePath(outputPath)
		if err != nil {
			return err
		}
		if guard.IsRelativeTo(out, b) {
			return guard.NewError("Manifest output must be a new file OUTSIDE the build.")
		}
		if _, err := os.Stat(out); !os.IsNotExist(err) {
			return guard.NewError("Manifest output must be a new file OUTSIDE the build.")
		}
		files, _, err := buildInventory(b, mutable)
		if err != nil {
			return err
		}
		mut := mutable
		if mut == nil {
			mut = []string{}
		}
		man := IntegrityManifest{
			Schema:     1,
			Algorithm:  "SHA256",
			BuildID:    buildID,
			CreatedUTC: guard.UTCNow(),
			Files:      files,
			Mutable:    mut,
		}
		raw, err := json.MarshalIndent(man, "", "  ")
		if err != nil {
			return err
		}
		raw = append(raw, '\n')
		if err := os.MkdirAll(filepath.Dir(out), 0o755); err != nil {
			return err
		}
		f, err := os.OpenFile(out, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
		if err != nil {
			return err
		}
		if _, err := f.Write(raw); err != nil {
			_ = f.Close()
			return err
		}
		if err := f.Sync(); err != nil {
			_ = f.Close()
			return err
		}
		if err := f.Close(); err != nil {
			return err
		}
		sha, err := guard.FileDigest(out)
		if err != nil {
			return err
		}
		res = map[string]any{
			"status":          "CREATED",
			"build_id":        buildID,
			"manifest":        out,
			"manifest_sha256": sha,
			"file_count":      len(files),
			"runtime":         "NOT_VERIFIED",
			"instruction":     "Pin this manifest hash outside the client (trusted CI/release record/server).",
		}
		return nil
	})
	return res, err
}

// IntegrityVerify verifies a build directory against an externally pinned SHA-256 manifest.
func IntegrityVerify(buildDir, manifestPath, buildID, expectedHash string) (map[string]any, error) {
	if err := validateBuildID(buildID); err != nil {
		return nil, err
	}
	if !reHex64.MatchString(expectedHash) {
		return nil, guard.NewError("An externally trusted manifest SHA256 is required.")
	}
	safeMan, err := guard.SafePath(manifestPath)
	if err != nil {
		return nil, err
	}
	st, err := os.Stat(safeMan)
	if err != nil {
		return nil, guard.NewError("Manifest file is missing.")
	}
	if st.Size() > 64*1024*1024 {
		return nil, guard.NewError("Manifest exceeds the supported 64 MiB limit.")
	}
	raw, err := os.ReadFile(safeMan)
	if err != nil {
		return nil, err
	}
	if !strings.EqualFold(guard.DigestBytes(raw), expectedHash) {
		return nil, guard.NewError("Manifest hash does not match the trusted pin; no baseline trusted.")
	}
	var man IntegrityManifest
	if err := json.Unmarshal(raw, &man); err != nil {
		return nil, guard.NewError("Invalid manifest JSON.")
	}
	if man.Schema != 1 || man.Algorithm != "SHA256" || man.BuildID != buildID || len(man.Files) == 0 {
		return nil, guard.NewError("Manifest schema/algorithm/build ID mismatch; updates require a new trusted baseline.")
	}
	if err := validateMutablePatterns(man.Mutable); err != nil {
		return nil, err
	}
	expectedMap := map[string]ManifestEntry{}
	for _, entry := range man.Files {
		if err := guard.ValidateRelativePOSIX(entry.Path); err != nil {
			return nil, err
		}
		if entry.Bytes < 0 || !reHex64.MatchString(entry.SHA256) {
			return nil, guard.NewError("Invalid entry in release manifest.")
		}
		low := strings.ToLower(entry.Path)
		if _, dup := expectedMap[low]; dup || matchAnyPattern(entry.Path, man.Mutable) {
			return nil, guard.NewError("Duplicate or mutable entry in immutable manifest.")
		}
		expectedMap[low] = entry
	}

	actual, ignored, err := buildInventory(buildDir, man.Mutable)
	if err != nil {
		return nil, err
	}
	actualMap := map[string]ManifestEntry{}
	for _, e := range actual {
		actualMap[strings.ToLower(e.Path)] = e
	}
	missing := []string{}
	unexpected := []string{}
	changed := []string{}
	for k, exp := range expectedMap {
		act, ok := actualMap[k]
		if !ok {
			missing = append(missing, exp.Path)
		} else if act.Bytes != exp.Bytes || !strings.EqualFold(act.SHA256, exp.SHA256) || act.Path != exp.Path {
			changed = append(changed, exp.Path)
		}
	}
	for k, act := range actualMap {
		if _, ok := expectedMap[k]; !ok {
			unexpected = append(unexpected, act.Path)
		}
	}
	sort.Strings(missing)
	sort.Strings(unexpected)
	sort.Strings(changed)
	if ignored == nil {
		ignored = []string{}
	}
	matched := len(missing) == 0 && len(unexpected) == 0 && len(changed) == 0
	status := "INTEGRITY_MISMATCH"
	action := "Pause this check during authorized updates. Offer Steam file verification/repair; preserve saves/mods; never delete files or auto-ban."
	if matched {
		status = "INTEGRITY_MATCH"
		action = "No action required for this file check."
	}
	return map[string]any{
		"status":                    status,
		"build_id":                  buildID,
		"manifest_sha256":           strings.ToLower(expectedHash),
		"missing":                   missing,
		"unexpected":                unexpected,
		"changed":                   changed,
		"mutable_files_not_checked": ignored,
		"runtime":                   "NOT_VERIFIED",
		"protection":                "NOT_VERIFIED",
		"scope":                     "File bytes/inventory only. Client checks can be patched; trust the manifest pin independently.",
		"action":                    action,
	}, nil
}
