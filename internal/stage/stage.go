// Package stage copies a packaged build into disjoint release and private-symbol
// directories while leaving the original build untouched.
package stage

import (
	"io"
	"os"
	"path/filepath"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

const (
	JournalName    = "srg-stage-journal.json"
	SymbolManifest = "srg-symbol-manifest.json"
)

type StagedFile struct {
	Path     string `json:"path"`
	SHA256   string `json:"sha256"`
	Bytes    int64  `json:"bytes"`
	Location string `json:"location"`
}

func checkEmptyOrNew(dir string) error {
	fi, err := os.Stat(dir)
	if os.IsNotExist(err) {
		return nil
	}
	if err != nil {
		return err
	}
	if !fi.IsDir() {
		return guard.NewError("Release and private-symbol folders must be new or empty. Existing builds are never overwritten.")
	}
	entries, err := os.ReadDir(dir)
	if err != nil {
		return err
	}
	if len(entries) > 0 {
		return guard.NewError("Release and private-symbol folders must be new or empty. Existing builds are never overwritten.")
	}
	return nil
}

// Preview inspects a packaged build and classifies every file as release vs private_symbols.
func Preview(buildDir, releaseDir, symbolsDir string) (map[string]any, error) {
	b, err := guard.SafePath(buildDir)
	if err != nil {
		return nil, err
	}
	r, err := guard.SafePath(releaseDir)
	if err != nil {
		return nil, err
	}
	s, err := guard.SafePath(symbolsDir)
	if err != nil {
		return nil, err
	}
	for _, pair := range [][2]string{{b, r}, {b, s}, {r, s}} {
		if err := guard.RequireDisjoint(pair[0], pair[1], "Build, release and private-symbol folders must be disjoint, not nested."); err != nil {
			return nil, err
		}
	}
	bfi, err := os.Stat(b)
	if err != nil || !bfi.IsDir() {
		return nil, guard.NewError("Build folder does not exist.")
	}
	if err := checkEmptyOrNew(r); err != nil {
		return nil, err
	}
	if err := checkEmptyOrNew(s); err != nil {
		return nil, err
	}
	paths, err := guard.WalkFiles(b, nil)
	if err != nil {
		return nil, err
	}
	if len(paths) == 0 {
		return nil, guard.NewError("Cannot stage an empty build.")
	}
	files := make([]StagedFile, 0, len(paths))
	var totalBytes int64
	for _, fp := range paths {
		rel, err := filepath.Rel(b, fp)
		if err != nil {
			return nil, err
		}
		posix := filepath.ToSlash(rel)
		for _, part := range strings.Split(posix, "/") {
			l := strings.ToLower(part)
			if l == ".git" || l == guard.StateDir || l == guard.StageMarker || l == JournalName || l == SymbolManifest || strings.Contains(l, ".srg-part-") {
				return nil, guard.NewError("Build contains source-control/private-state/staging data; select only original packaged content.")
			}
		}
		sum, err := guard.FileDigest(fp)
		if err != nil {
			return nil, err
		}
		st, err := os.Stat(fp)
		if err != nil {
			return nil, err
		}
		loc := "release"
		if guard.IsPrivateSymbol(posix) {
			loc = "private_symbols"
		}
		files = append(files, StagedFile{Path: posix, SHA256: sum, Bytes: st.Size(), Location: loc})
		totalBytes += st.Size()
	}
	return map[string]any{
		"build":      b,
		"release":    r,
		"symbols":    s,
		"files":      files,
		"file_count": len(files),
		"bytes":      totalBytes,
	}, nil
}

func copyVerified(src, dst, expectedSha string) error {
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		return err
	}
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	out, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
	if err != nil {
		return err
	}
	if _, err := io.CopyBuffer(out, in, make([]byte, 1024*1024)); err != nil {
		_ = out.Close()
		return err
	}
	if err := out.Sync(); err != nil {
		_ = out.Close()
		return err
	}
	if err := out.Close(); err != nil {
		return err
	}
	got, err := guard.FileDigest(dst)
	if err != nil || got != expectedSha {
		return guard.NewError("Staged copy SHA-256 mismatch: " + dst)
	}
	return nil
}

// Stage copies a packaged build into disjoint release and private-symbol directories.
func Stage(buildDir, releaseDir, symbolsDir, projectRoot string) (map[string]any, error) {
	var journal map[string]any
	err := guard.WithWriterLock(projectRoot, func() error {
		planned, err := Preview(buildDir, releaseDir, symbolsDir)
		if err != nil {
			return err
		}
		b := planned["build"].(string)
		r := planned["release"].(string)
		s := planned["symbols"].(string)
		files := planned["files"].([]StagedFile)
		if projectRoot != "" {
			pr, err := guard.SafePath(projectRoot)
			if err != nil {
				return err
			}
			for _, d := range []string{r, s} {
				if err := guard.RequireDisjoint(pr, d, "Release and private-symbol folders must be disjoint from the source project."); err != nil {
					return err
				}
			}
		}
		if err := os.MkdirAll(r, 0o755); err != nil {
			return err
		}
		if err := os.MkdirAll(s, 0o755); err != nil {
			return err
		}
		tx := guard.RandomHex(16)
		created := guard.UTCNow()
		journal = map[string]any{
			"schema":              2,
			"operation":           "stage",
			"tool_version":        guard.Version,
			"transaction":         tx,
			"created_utc":         created,
			"status":              "INCOMPLETE",
			"originals_untouched": true,
			"build":               b,
			"release":             r,
			"symbols":             s,
			"files":               files,
			"file_count":          len(files),
			"bytes":               planned["bytes"],
		}
		jPath := filepath.Join(s, JournalName)
		mPath := filepath.Join(r, guard.StageMarker)
		if _, err := guard.SealMap(journal); err != nil {
			return err
		}
		if err := guard.WriteJSON(jPath, journal); err != nil {
			return err
		}
		marker := map[string]any{
			"schema":           2,
			"operation":        "stage",
			"transaction":      tx,
			"status":           "INCOMPLETE",
			"file_count":       len(files),
			"release_approved": false,
		}
		if err := guard.WriteJSON(mPath, marker); err != nil {
			return err
		}
		for _, f := range files {
			srcP, err := guard.LocalPath(b, f.Path)
			if err != nil {
				return err
			}
			base := r
			if f.Location == "private_symbols" {
				base = s
			}
			dstP, err := guard.LocalPath(base, f.Path)
			if err != nil {
				return err
			}
			if err := copyVerified(srcP, dstP, f.SHA256); err != nil {
				return err
			}
		}
		if err := guard.WriteJSON(filepath.Join(s, SymbolManifest), map[string]any{
			"schema":              2,
			"created_utc":         created,
			"files":               files,
			"originals_untouched": true,
		}); err != nil {
			return err
		}
		journal["status"] = "COMPLETE"
		if _, err := guard.SealMap(journal); err != nil {
			return err
		}
		if err := guard.WriteJSON(jPath, journal); err != nil {
			return err
		}
		marker["status"] = "COMPLETE"
		return guard.WriteJSON(mPath, marker)
	})
	return journal, err
}
