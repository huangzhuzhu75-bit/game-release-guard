// Package backup implements verified full project backups outside the source
// project, with SHA-256 verification and new-directory-only restoration.
package backup

import (
	"crypto/sha256"
	"encoding/hex"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

const (
	ManifestName = "srg-project-backup.json"
	PayloadDir   = "project"
)

type FileRecord struct {
	Path   string `json:"path"`
	Size   int64  `json:"size"`
	SHA256 string `json:"sha256"`
}

func resolveBackupRoot(projectRoot, destination string) (string, error) {
	src, err := guard.SafePath(projectRoot)
	if err != nil {
		return "", err
	}
	dest := destination
	if strings.TrimSpace(dest) == "" {
		name := filepath.Base(src)
		if len(name) >= 180 {
			name = name[:100] + "-" + guard.DigestBytes([]byte(src))[:8]
		}
		dest = filepath.Join(filepath.Dir(src), name+".srg-backups")
	}
	root, err := guard.SafePath(dest)
	if err != nil {
		return "", err
	}
	if err := guard.RequireDisjoint(src, root, "Backup, original project and restored project must be in separate, non-nested directories."); err != nil {
		return "", err
	}
	if fi, err := os.Stat(root); err == nil && !fi.IsDir() {
		return "", guard.NewError("Choose a directory for full project backups.")
	}
	return root, nil
}

func inventory(root string) ([]FileRecord, []string, int64, error) {
	safeRoot, err := guard.SafePath(root)
	if err != nil {
		return nil, nil, 0, err
	}
	fi, err := os.Stat(safeRoot)
	if err != nil || !fi.IsDir() {
		return nil, nil, 0, guard.NewError("Full backup source directory is missing.")
	}
	var files []FileRecord
	var dirs []string
	seen := map[string]bool{}
	var totalBytes int64
	err = filepath.WalkDir(safeRoot, func(p string, d fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			return guard.NewError("Cannot read backup source: " + p)
		}
		if p == safeRoot {
			return nil
		}
		if d.Type()&os.ModeSymlink != 0 || guard.IsLinked(p) {
			return guard.NewError("Full backup refuses symlinks/junctions; no files will be silently omitted.")
		}
		rel, err := filepath.Rel(safeRoot, p)
		if err != nil {
			return err
		}
		posix := filepath.ToSlash(rel)
		if err := guard.ValidateRelativePOSIX(posix); err != nil {
			return err
		}
		low := strings.ToLower(posix)
		if seen[low] {
			return guard.NewError("Case-colliding paths cannot be backed up portably.")
		}
		seen[low] = true
		if d.IsDir() {
			dirs = append(dirs, posix)
			return nil
		}
		if !d.Type().IsRegular() {
			return guard.NewError("Full backup requires regular files and directories; special files are unsupported.")
		}
		info, err := d.Info()
		if err != nil {
			return err
		}
		files = append(files, FileRecord{Path: posix, Size: info.Size()})
		totalBytes += info.Size()
		return nil
	})
	if err != nil {
		return nil, nil, 0, err
	}
	sort.Slice(files, func(i, j int) bool { return files[i].Path < files[j].Path })
	sort.Strings(dirs)
	return files, dirs, totalBytes, nil
}

// Preview scans a project for full backup without writing any files.
func Preview(p *guard.Project, destination string) (map[string]any, error) {
	root, err := resolveBackupRoot(p.Root, destination)
	if err != nil {
		return nil, err
	}
	files, dirs, total, err := inventory(p.Root)
	if err != nil {
		return nil, err
	}
	return map[string]any{
		"source":          p.Root,
		"backup_root":     root,
		"file_count":      len(files),
		"directory_count": len(dirs),
		"total_bytes":     total,
		"scope":           "All regular files, hidden files and empty directories inside the project; no exclusions.",
		"restore":         "A new directory only; never overwrite the current project.",
	}, nil
}

func copyFileVerify(src, dst string) (string, error) {
	in, err := os.Open(src)
	if err != nil {
		return "", err
	}
	defer in.Close()
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		return "", err
	}
	out, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
	if err != nil {
		return "", err
	}
	h := sha256.New()
	if _, err := io.CopyBuffer(io.MultiWriter(out, h), in, make([]byte, 1024*1024)); err != nil {
		_ = out.Close()
		return "", err
	}
	if err := out.Sync(); err != nil {
		_ = out.Close()
		return "", err
	}
	if err := out.Close(); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// Create executes a verified full project backup under destination (or sibling <project>.srg-backups).
func Create(p *guard.Project, destination string) (map[string]any, error) {
	var res map[string]any
	err := guard.WithWriterLock("", func() error {
		root, err := resolveBackupRoot(p.Root, destination)
		if err != nil {
			return err
		}
		files, dirs, total, err := inventory(p.Root)
		if err != nil {
			return err
		}
		stamp := strings.NewReplacer(":", "", "-", "").Replace(guard.UTCNow()) + "-" + guard.RandomHex(4)
		snapshot := filepath.Join(root, stamp)
		if err := os.MkdirAll(snapshot, 0o755); err != nil {
			return err
		}
		manifestPath := filepath.Join(snapshot, ManifestName)
		payloadRoot := filepath.Join(snapshot, PayloadDir)
		if err := os.MkdirAll(payloadRoot, 0o755); err != nil {
			return err
		}
		for _, d := range dirs {
			dp, err := guard.LocalPath(payloadRoot, d)
			if err != nil {
				return err
			}
			if err := os.MkdirAll(dp, 0o755); err != nil {
				return err
			}
		}
		records := make([]map[string]any, len(files))
		for i, f := range files {
			srcP, err := guard.LocalPath(p.Root, f.Path)
			if err != nil {
				return err
			}
			dstP, err := guard.LocalPath(payloadRoot, f.Path)
			if err != nil {
				return err
			}
			sum, err := copyFileVerify(srcP, dstP)
			if err != nil {
				return err
			}
			// Re-read copy & source to confirm integrity
			copySum, err := guard.FileDigest(dstP)
			if err != nil || copySum != sum {
				return guard.NewError("Full backup copy verification mismatch: " + f.Path)
			}
			srcSum, err := guard.FileDigest(srcP)
			if err != nil || srcSum != sum {
				return guard.NewError("Project changed during full backup; close the editor and retry.")
			}
			records[i] = map[string]any{"path": f.Path, "size": f.Size, "sha256": sum}
		}
		journal := map[string]any{
			"schema":        2,
			"operation":     "project-backup",
			"status":        "COMPLETE",
			"tool_version":  guard.Version,
			"source":        p.Root,
			"engine":        p.Engine,
			"engine_version": p.Version,
			"project_roots": []string{p.Root},
			"created_utc":   guard.UTCNow(),
			"directories":   dirs,
			"file_count":    len(records),
			"files":         records,
		}
		if _, err := guard.SealMap(journal); err != nil {
			return err
		}
		if err := guard.WriteJSON(manifestPath, journal); err != nil {
			return err
		}
		res = map[string]any{
			"status":          "COMPLETE",
			"source":          p.Root,
			"backup_root":     root,
			"backup_path":     snapshot,
			"manifest":        manifestPath,
			"file_count":      len(records),
			"directory_count": len(dirs),
			"total_bytes":     total,
		}
		return nil
	})
	return res, err
}

// Verify checks a completed backup directory against its sealed srg-project-backup.json.
func Verify(backupDir string) (map[string]any, error) {
	snapshot, err := guard.SafePath(backupDir)
	if err != nil {
		return nil, err
	}
	manifestPath := filepath.Join(snapshot, ManifestName)
	journal, err := guard.VerifyJournal(manifestPath, "project-backup")
	if err != nil {
		return nil, err
	}
	if journal["status"] != "COMPLETE" {
		return nil, guard.NewError("Full backup is INCOMPLETE; it cannot be used for restoration.")
	}
	payloadRoot := filepath.Join(snapshot, PayloadDir)
	actualFiles, actualDirs, total, err := inventory(payloadRoot)
	if err != nil {
		return nil, err
	}
	rawFiles, _ := journal["files"].([]any)
	rawDirs, _ := journal["directories"].([]any)
	if len(actualFiles) != len(rawFiles) || len(actualDirs) != len(rawDirs) {
		return nil, guard.NewError("Full backup inventory mismatch: missing or unexpected files/directories.")
	}
	expectedDirs := make([]string, 0, len(rawDirs))
	for _, rd := range rawDirs {
		ds, ok := rd.(string)
		if !ok {
			return nil, guard.NewError("Invalid directory entry in full backup manifest.")
		}
		if err := guard.ValidateRelativePOSIX(ds); err != nil {
			return nil, err
		}
		expectedDirs = append(expectedDirs, ds)
	}
	sort.Strings(expectedDirs)
	for i := range actualDirs {
		if actualDirs[i] != expectedDirs[i] {
			return nil, guard.NewError("Full backup directory inventory mismatch.")
		}
	}
	expected := map[string]FileRecord{}
	for _, r := range rawFiles {
		m, _ := r.(map[string]any)
		p, okP := m["path"].(string)
		sz, okSz := guard.JSONInt64(m["size"])
		sha, okSha := m["sha256"].(string)
		if !okP || !okSz || sz < 0 || !okSha || len(sha) != 64 {
			return nil, guard.NewError("Invalid file record in full backup manifest.")
		}
		if err := guard.ValidateRelativePOSIX(p); err != nil {
			return nil, err
		}
		expected[p] = FileRecord{Path: p, Size: sz, SHA256: sha}
	}
	for _, f := range actualFiles {
		exp, ok := expected[f.Path]
		if !ok || exp.Size != f.Size {
			return nil, guard.NewError("Full backup file integrity check failed.")
		}
		fp, err := guard.LocalPath(payloadRoot, f.Path)
		if err != nil {
			return nil, err
		}
		sum, err := guard.FileDigest(fp)
		if err != nil || !strings.EqualFold(sum, exp.SHA256) {
			return nil, guard.NewError("Full backup file integrity check failed: " + f.Path)
		}
	}
	return map[string]any{
		"status":          "VERIFIED",
		"backup_path":     snapshot,
		"file_count":      len(actualFiles),
		"directory_count": len(actualDirs),
		"total_bytes":     total,
	}, nil
}

// Restore copies a verified backup into a brand-new output directory (never overwrites).
func Restore(backupDir, outputDir string) (map[string]any, error) {
	var res map[string]any
	err := guard.WithWriterLock("", func() error {
		ver, err := Verify(backupDir)
		if err != nil {
			return err
		}
		snapshot := ver["backup_path"].(string)
		target, err := guard.SafePath(outputDir)
		if err != nil {
			return err
		}
		if err := guard.RequireDisjoint(snapshot, target, "Backup and restore target must be disjoint."); err != nil {
			return err
		}
		if _, err := os.Stat(target); !os.IsNotExist(err) {
			return guard.NewError("Restore output directory already exists; choose a brand-new path.")
		}
		journal, err := guard.VerifyJournal(filepath.Join(snapshot, ManifestName), "project-backup")
		if err != nil {
			return err
		}
		if err := os.MkdirAll(target, 0o755); err != nil {
			return err
		}
		rawDirs, _ := journal["directories"].([]any)
		for _, d := range rawDirs {
			ds, _ := d.(string)
			dp, err := guard.LocalPath(target, ds)
			if err != nil {
				return err
			}
			if err := os.MkdirAll(dp, 0o755); err != nil {
				return err
			}
		}
		payloadRoot := filepath.Join(snapshot, PayloadDir)
		rawFiles, _ := journal["files"].([]any)
		for _, r := range rawFiles {
			m, _ := r.(map[string]any)
			rel, _ := m["path"].(string)
			expSha, _ := m["sha256"].(string)
			srcP, err := guard.LocalPath(payloadRoot, rel)
			if err != nil {
				return err
			}
			dstP, err := guard.LocalPath(target, rel)
			if err != nil {
				return err
			}
			sum, err := copyFileVerify(srcP, dstP)
			if err != nil || sum != expSha {
				return guard.NewError("Restored file integrity check failed: " + rel)
			}
		}
		res = map[string]any{
			"status":     "COMPLETE",
			"backup":     snapshot,
			"output":     target,
			"file_count": len(rawFiles),
		}
		return nil
	})
	return res, err
}
