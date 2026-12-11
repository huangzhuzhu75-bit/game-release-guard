package guard

import (
	"bytes"
	"io"
	"math"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"unicode"
)

const (
	// HighEntropyMinLen is the minimum literal length checked for high Shannon entropy.
	HighEntropyMinLen = 16
	// HighEntropyMaxLen bounds scanned string literals.
	HighEntropyMaxLen = 512
	// HighEntropyThreshold is the Shannon entropy cutoff in bits per character.
	HighEntropyThreshold = 4.0
	// InlineSourceMapScanMaxBytes caps bounded reads when checking JS/CSS for inline data-URI source maps.
	InlineSourceMapScanMaxBytes = 512 * 1024
)

var (
	reQuotedDouble = regexp.MustCompile(`"([^"\\\r\n]{16,512})"`)
	reQuotedSingle = regexp.MustCompile(`'([^'\\\r\n]{16,512})'`)
	reUUID         = regexp.MustCompile(`(?i)^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
	reWinDrive     = regexp.MustCompile(`^[A-Za-z]:[\\/]`)
	reISOTime      = regexp.MustCompile(`^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}`)
	reDottedIdent  = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*)+$`)
	rePlainIdent   = regexp.MustCompile(`^[A-Za-z0-9_.-]+$`)

	nonSecretPathPrefixes = []string{
		"assets/", "content/", "packages/", "projectsettings/", "config/", "resources/",
		"scripts/", "scenes/", "prefabs/", "textures/", "materials/", "audio/", "./", "../", "/",
	}
	nonSecretFileExts = map[string]bool{
		".png": true, ".jpg": true, ".jpeg": true, ".webp": true, ".svg": true,
		".ogg": true, ".wav": true, ".mp3": true, ".json": true, ".xml": true,
		".yaml": true, ".yml": true, ".ini": true, ".cfg": true, ".cs": true,
		".cpp": true, ".h": true, ".hpp": true, ".ts": true, ".js": true,
		".mjs": true, ".cjs": true, ".gd": true, ".gml": true, ".tscn": true,
		".tres": true, ".prefab": true, ".unity": true, ".uasset": true, ".umap": true,
		".mat": true, ".shader": true, ".fbx": true, ".glb": true, ".gltf": true,
		".ttf": true, ".otf": true, ".dll": true, ".exe": true, ".so": true,
		".dylib": true, ".pck": true, ".pak": true, ".map": true, ".txt": true,
		".md": true, ".html": true, ".css": true,
	}
	inlineMapCheckExts = map[string]bool{
		".js": true, ".mjs": true, ".cjs": true, ".css": true,
	}
	privateKeyFileExts = map[string]bool{
		".pem": true, ".key": true, ".p8": true, ".p12": true, ".pfx": true,
	}
)

// ShannonEntropy computes the Shannon entropy of s in bits per Unicode character.
func ShannonEntropy(s string) float64 {
	runes := []rune(s)
	n := len(runes)
	if n == 0 {
		return 0
	}
	counts := make(map[rune]int, n)
	for _, r := range runes {
		counts[r]++
	}
	total := float64(n)
	var h float64
	for _, c := range counts {
		p := float64(c) / total
		h -= p * math.Log2(p)
	}
	return h
}

func isHighEntropyCandidate(lit string) (float64, bool) {
	n := len([]rune(lit))
	if n < HighEntropyMinLen || n > HighEntropyMaxLen {
		return 0, false
	}
	for _, r := range lit {
		if unicode.IsSpace(r) {
			return 0, false
		}
	}
	low := strings.ToLower(lit)
	if strings.Contains(low, "://") || strings.HasPrefix(low, "data:") ||
		strings.HasPrefix(low, "mailto:") || strings.HasPrefix(low, "urn:") {
		return 0, false
	}
	if reUUID.MatchString(lit) || reWinDrive.MatchString(lit) || reISOTime.MatchString(lit) {
		return 0, false
	}
	if strings.Contains(lit, "\\") || strings.Count(lit, "/") >= 2 {
		return 0, false
	}
	for _, pfx := range nonSecretPathPrefixes {
		if strings.HasPrefix(low, pfx) {
			return 0, false
		}
	}
	if ext := strings.ToLower(filepath.Ext(lit)); nonSecretFileExts[ext] {
		return 0, false
	}
	if reDottedIdent.MatchString(lit) {
		return 0, false
	}

	var hasLower, hasUpper, hasDigit, hasSymbol bool
	for _, r := range lit {
		switch {
		case r >= 'a' && r <= 'z':
			hasLower = true
		case r >= 'A' && r <= 'Z':
			hasUpper = true
		case r >= '0' && r <= '9':
			hasDigit = true
		default:
			hasSymbol = true
		}
	}
	if !hasDigit && rePlainIdent.MatchString(lit) {
		return 0, false
	}
	classes := 0
	if hasLower {
		classes++
	}
	if hasUpper {
		classes++
	}
	if hasDigit {
		classes++
	}
	if hasSymbol {
		classes++
	}
	if classes < 3 && !(hasDigit && (hasLower || hasUpper) && hasSymbol) {
		return 0, false
	}
	h := ShannonEntropy(lit)
	if h < HighEntropyThreshold {
		return 0, false
	}
	return math.Round(h*100) / 100, true
}

// FindHighEntropyLiteral inspects quoted string literals on a single line and returns
// the length and rounded Shannon entropy of the strongest candidate without returning
// the literal value itself.
func FindHighEntropyLiteral(line string) (int, float64, bool) {
	bestLen := 0
	bestEnt := 0.0
	found := false
	check := func(re *regexp.Regexp) {
		for _, m := range re.FindAllStringSubmatch(line, -1) {
			if len(m) < 2 {
				continue
			}
			lit := m[1]
			if ent, ok := isHighEntropyCandidate(lit); ok {
				if !found || ent > bestEnt {
					found = true
					bestEnt = ent
					bestLen = len([]rune(lit))
				}
			}
		}
	}
	check(reQuotedDouble)
	check(reQuotedSingle)
	return bestLen, bestEnt, found
}

// IsEnvLeakName reports whether a lowercase filename is a leaked .env file
// (excluding template/example files).
func IsEnvLeakName(baseLower string) bool {
	if baseLower == ".env" {
		return true
	}
	if strings.HasPrefix(baseLower, ".env.") {
		for _, okSuffix := range []string{".example", ".sample", ".template", ".dist"} {
			if strings.HasSuffix(baseLower, okSuffix) {
				return false
			}
		}
		return true
	}
	return false
}

// IsSourceMapPath reports whether a relative POSIX path is a source map file.
func IsSourceMapPath(relPOSIX string) bool {
	baseLower := strings.ToLower(filepath.Base(relPOSIX))
	return strings.HasSuffix(baseLower, ".map")
}

// HasInlineSourceMap checks a JS/CSS file with a bounded read (<= 512 KiB) for
// an inline data-URI sourceMappingURL without ever echoing file contents.
func HasInlineSourceMap(fullPath string) bool {
	ext := strings.ToLower(filepath.Ext(fullPath))
	if !inlineMapCheckExts[ext] {
		return false
	}
	f, err := os.Open(fullPath)
	if err != nil {
		return false
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil || !fi.Mode().IsRegular() {
		return false
	}
	needle := []byte("sourcemappingurl=data:")
	size := fi.Size()
	if size <= InlineSourceMapScanMaxBytes {
		b, err := io.ReadAll(io.LimitReader(f, InlineSourceMapScanMaxBytes))
		if err != nil {
			return false
		}
		return bytes.Contains(bytes.ToLower(b), needle)
	}
	half := int64(InlineSourceMapScanMaxBytes / 2)
	head := make([]byte, half)
	nHead, _ := io.ReadFull(f, head)
	if bytes.Contains(bytes.ToLower(head[:nHead]), needle) {
		return true
	}
	if _, err := f.Seek(size-half, io.SeekStart); err != nil {
		return false
	}
	tail := make([]byte, half)
	nTail, _ := io.ReadFull(f, tail)
	return bytes.Contains(bytes.ToLower(tail[:nTail]), needle)
}

// BuildHygieneKinds identifies a development artifact and a symbol or source map
// independently. A single path may qualify in both groups.
func BuildHygieneKinds(relPOSIX, fullPath string) (artifact, symbol string) {
	lowerRel := strings.ToLower(relPOSIX)
	base := filepath.Base(lowerRel)
	ext := filepath.Ext(base)
	switch {
	case strings.Contains("/"+lowerRel+"/", "/.git/"):
		artifact = "git_dir"
	case IsEnvLeakName(base):
		artifact = "dotenv"
	case base == "id_rsa" || base == "id_ed25519" || privateKeyFileExts[ext]:
		artifact = "private_key_file"
	}
	switch {
	case IsSourceMapPath(relPOSIX):
		symbol = "sourcemap"
	case ext == ".pdb" || ext == ".dwp" || strings.Contains("/"+lowerRel+"/", ".dsym/") || strings.HasSuffix(base, ".dsym"):
		symbol = "debug_symbol"
	case inlineMapCheckExts[ext] && HasInlineSourceMap(fullPath):
		symbol = "inline_sourcemap"
	}
	return artifact, symbol
}

// ClassifyBuildHygiene returns the primary classification for single-finding callers.
func ClassifyBuildHygiene(relPOSIX, fullPath string) string {
	artifact, symbol := BuildHygieneKinds(relPOSIX, fullPath)
	if artifact != "" {
		return artifact
	}
	return symbol
}

// NewReconExposure builds a read-only static exposure summary object without fabricated scores.
func NewReconExposure(exposedScripts int, metadataExposed bool, metadataDetail string, symbolAndSourceMapLeaks, hygieneLeaks, secretAndEntropyHits int, containerStatus, boundaryNote string) map[string]any {
	return map[string]any{
		"exposed_scripts_count":       exposedScripts,
		"metadata_exposed":            metadataExposed,
		"metadata_detail":             metadataDetail,
		"symbol_and_sourcemap_leaks":  symbolAndSourceMapLeaks,
		"hygiene_leaks":               hygieneLeaks,
		"secret_and_entropy_hits":     secretAndEntropyHits,
		"container_protection_status": containerStatus,
		"boundary_note":               boundaryNote,
	}
}
