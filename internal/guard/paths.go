package guard

import (
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"sync"
)

// AbsolutePath returns a cleaned absolute path (resolving existing ancestors so
// non-existent child paths on macOS /var -> /private/var remain consistent with
// existing parents for disjointness checks).
func AbsolutePath(raw string) (string, error) {
	if strings.TrimSpace(raw) == "" {
		return "", NewError("Path must not be empty.")
	}
	expanded := raw
	if strings.HasPrefix(expanded, "~/") || expanded == "~" {
		if home, err := os.UserHomeDir(); err == nil {
			expanded = filepath.Join(home, strings.TrimPrefix(expanded, "~"))
		}
	}
	abs, err := filepath.Abs(expanded)
	if err != nil {
		return "", err
	}
	clean := filepath.Clean(abs)
	if resolved, err := filepath.EvalSymlinks(clean); err == nil {
		return filepath.Clean(resolved), nil
	}
	// Resolve the deepest existing ancestor so missing leaves still share the
	// canonical root prefix (important on macOS /var -> /private/var).
	cur := clean
	var tail []string
	for {
		parent := filepath.Dir(cur)
		if parent == cur {
			break
		}
		tail = append(tail, filepath.Base(cur))
		cur = parent
		if resolved, err := filepath.EvalSymlinks(cur); err == nil {
			parts := make([]string, 0, len(tail)+1)
			parts = append(parts, filepath.Clean(resolved))
			for i := len(tail) - 1; i >= 0; i-- {
				parts = append(parts, tail[i])
			}
			return filepath.Clean(filepath.Join(parts...)), nil
		}
	}
	return clean, nil
}

// isDarwinSystemRootLink reports whether cur is one of macOS's built-in root
// symlinks (/var -> private/var, /tmp -> private/tmp, /etc -> private/etc).
func isDarwinSystemRootLink(cur string) bool {
	if runtime.GOOS != "darwin" {
		return false
	}
	if cur != "/var" && cur != "/tmp" && cur != "/etc" {
		return false
	}
	target, err := os.Readlink(cur)
	if err != nil {
		return false
	}
	return target == "private"+cur || target == "/private"+cur
}

// RejectLinkedChain fails if path or any of its existing ancestors is a symlink or junction.
func RejectLinkedChain(raw string) error {
	abs, err := filepath.Abs(raw)
	if err != nil {
		return err
	}
	cur := filepath.Clean(abs)
	for {
		if IsLinked(cur) && !isDarwinSystemRootLink(cur) {
			return NewError("Path must not contain symlinks or junctions.")
		}
		parent := filepath.Dir(cur)
		if parent == cur {
			break
		}
		cur = parent
	}
	return nil
}

// SafePath validates no symlinks/junctions exist in raw's chain and returns its cleaned absolute path.
func SafePath(raw string) (string, error) {
	if err := RejectLinkedChain(raw); err != nil {
		return "", err
	}
	return AbsolutePath(raw)
}

// IsRelativeTo checks whether child equals base or lies strictly inside base.
func IsRelativeTo(child, base string) bool {
	c := filepath.Clean(child)
	b := filepath.Clean(base)
	if runtime.GOOS == "windows" {
		c = strings.ToLower(c)
		b = strings.ToLower(b)
	}
	if c == b {
		return true
	}
	sep := string(os.PathSeparator)
	if !strings.HasSuffix(b, sep) {
		b += sep
	}
	return strings.HasPrefix(c, b)
}

// RequireDisjoint fails if two paths are equal or nested inside each other.
func RequireDisjoint(a, b, msg string) error {
	if IsRelativeTo(a, b) || IsRelativeTo(b, a) {
		return NewError(msg)
	}
	return nil
}

// ValidateRelativePOSIX verifies a clean POSIX relative path with no traversal or drive prefixes.
func ValidateRelativePOSIX(rel string) error {
	if rel == "" || strings.Contains(rel, "\\") || strings.Contains(rel, ":") || strings.HasPrefix(rel, "/") {
		return NewError("Invalid relative path: " + rel)
	}
	for _, p := range strings.Split(rel, "/") {
		if p == "" || p == "." || p == ".." {
			return NewError("Invalid relative path: " + rel)
		}
	}
	return nil
}

// LocalPath joins root with a clean relative path, rejecting traversal and symlinks/junctions.
func LocalPath(root, relative string) (string, error) {
	norm := strings.ReplaceAll(relative, "\\", "/")
	if err := ValidateRelativePOSIX(norm); err != nil {
		return "", err
	}
	cur := root
	for _, part := range strings.Split(norm, "/") {
		cur = filepath.Join(cur, part)
		if IsLinked(cur) {
			return "", NewError("Refusing a symlink/junction: " + relative)
		}
	}
	if !IsRelativeTo(cur, root) {
		return "", NewError("Path escapes project: " + relative)
	}
	return cur, nil
}

// WalkFiles deterministically walks regular files under root, refusing symlinks/junctions
// and skipping directories whose casefolded base name is in excluded.
func WalkFiles(root string, excluded map[string]bool) ([]string, error) {
	skip := make(map[string]bool, len(excluded))
	for k, v := range excluded {
		if v {
			skip[strings.ToLower(k)] = true
		}
	}
	var out []string
	err := filepath.WalkDir(root, func(p string, d fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			return NewError("Cannot fully inspect directory: " + p)
		}
		if p == root {
			return nil
		}
		if d.IsDir() && skip[strings.ToLower(d.Name())] {
			return filepath.SkipDir
		}
		if d.Type()&os.ModeSymlink != 0 || IsLinked(p) {
			return NewError("Inspection is incomplete: a file or directory is a symlink/junction.")
		}
		if d.IsDir() {
			return nil
		}
		if !d.Type().IsRegular() {
			return NewError("Unsupported special file encountered: " + p)
		}
		out = append(out, p)
		return nil
	})
	if err != nil {
		return nil, err
	}
	sort.Strings(out)
	return out, nil
}

// LockDirectory returns the host cooperative lock directory (SRG_LOCK_DIRECTORY or <temp>/steam-release-guard-locks).
func LockDirectory() string {
	if env := strings.TrimSpace(os.Getenv("SRG_LOCK_DIRECTORY")); env != "" {
		return env
	}
	return filepath.Join(os.TempDir(), "steam-release-guard-locks")
}

var (
	inProcLockMu sync.Mutex
	inProcLocks  = map[string]int{}
)

// WithWriterLock acquires the host cooperative writer.lock (and optional project lock),
// returning a release function. Compatible with Python steam_release_guard/operations.py.
func WithWriterLock(projectRoot string, fn func() error) error {
	paths := []string{filepath.Join(LockDirectory(), "writer.lock")}
	if projectRoot != "" {
		lp, err := LocalPath(projectRoot, StateDir+"/operation.lock")
		if err != nil {
			return err
		}
		paths = append(paths, lp)
	}
	var opened []*os.File
	var keys []string
	defer func() {
		for i := len(opened) - 1; i >= 0; i-- {
			releaseOSLock(opened[i])
		}
		inProcLockMu.Lock()
		for _, k := range keys {
			inProcLocks[k]--
			if inProcLocks[k] <= 0 {
				delete(inProcLocks, k)
			}
		}
		inProcLockMu.Unlock()
	}()
	for _, p := range paths {
		abs, err := filepath.Abs(p)
		if err != nil {
			return err
		}
		key := abs
		if runtime.GOOS == "windows" {
			key = strings.ToLower(key)
		}
		inProcLockMu.Lock()
		held := inProcLocks[key] > 0
		if held {
			inProcLocks[key]++
			keys = append(keys, key)
			inProcLockMu.Unlock()
			continue
		}
		inProcLockMu.Unlock()

		f, err := acquireOSLock(abs)
		if err != nil {
			return err
		}
		opened = append(opened, f)
		inProcLockMu.Lock()
		inProcLocks[key] = 1
		keys = append(keys, key)
		inProcLockMu.Unlock()
	}
	return fn()
}
