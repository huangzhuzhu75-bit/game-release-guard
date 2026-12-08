// Package skills embeds the canonical Game Release Guard multi-engine AI Skill
// files directly inside the standalone grg binary so `grg setup-ai` works 100%
// offline without downloading an extra ZIP archive.
package skills

import (
	"embed"
	"io/fs"
	"sort"
	"strings"
)

//go:embed game-release-guard/* game-release-guard/engines/*
var EmbeddedFS embed.FS

// CanonicalRoot is the top-level folder prefix inside EmbeddedFS.
const CanonicalRoot = "game-release-guard"

// RelativePaths returns the sorted list of all embedded skill file paths
// relative to game-release-guard/ (using forward slashes).
func RelativePaths() ([]string, error) {
	var paths []string
	err := fs.WalkDir(EmbeddedFS, CanonicalRoot, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if d.IsDir() {
			return nil
		}
		rel := strings.TrimPrefix(path, CanonicalRoot+"/")
		paths = append(paths, rel)
		return nil
	})
	if err != nil {
		return nil, err
	}
	sort.Strings(paths)
	return paths, nil
}
