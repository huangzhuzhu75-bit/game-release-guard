package godot

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"sort"
	"strings"
	"sync"
	"time"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

var reResolution = regexp.MustCompile(`^[1-9][0-9]{0,3}x[1-9][0-9]{0,3}$`)

// launchAfterHashHook is nil in production and used only by unit tests to inject
// deterministic race-window files/directories right between hashing and pre-spawn gate.
var launchAfterHashHook func(distDir string)

// checkExactDistInventory walks distDir and verifies that BOTH files and
// subdirectories match the exact manifest inventory (rejecting any symlink,
// junction, special file, extra file, missing file, or unexpected subdirectory).
func checkExactDistInventory(distDir string, expectedFiles map[string]bool) error {
	expectedDirs := map[string]bool{}
	for p := range expectedFiles {
		for dir := filepath.ToSlash(filepath.Dir(p)); dir != "." && dir != "/" && dir != ""; dir = filepath.ToSlash(filepath.Dir(dir)) {
			expectedDirs[dir] = true
		}
	}
	foundFiles := 0
	err := filepath.WalkDir(distDir, func(fp string, d fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			return guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Cannot inspect distribution entry: "+fp)
		}
		if fp == distDir {
			return nil
		}
		rel, err := filepath.Rel(distDir, fp)
		if err != nil {
			return guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Invalid distribution entry path: "+fp)
		}
		posix := filepath.ToSlash(rel)
		if d.Type()&os.ModeSymlink != 0 || guard.IsLinked(fp) {
			return guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Refusing symlink or junction in distribution directory: "+posix)
		}
		if d.IsDir() {
			if !expectedDirs[posix] {
				return guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Unexpected subdirectory in distribution directory: "+posix)
			}
			return nil
		}
		if !d.Type().IsRegular() {
			return guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Unsupported special file in distribution directory: "+posix)
		}
		if !expectedFiles[posix] {
			return guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Unexpected extra file in distribution directory: "+posix)
		}
		foundFiles++
		return nil
	})
	if err != nil {
		return err
	}
	if foundFiles != len(expectedFiles) {
		return guard.NewCodedError("RELEASE_FILE_MISSING", "One or more signed files are missing from distribution directory.")
	}
	return nil
}

// LaunchReleaseOptions configures zero-Python native verify-then-launch of a
// signed Godot distribution directory with OS-level TOCTOU file-handle locks.
type LaunchReleaseOptions struct {
	DistDir                string
	ManifestPath           string
	SignaturePath          string
	TrustedPublicKeyPath   string
	ExpectedManifestSHA256 string
	ExpectedBuildID        string
	ExeRelativePath        string
	EvidenceDir            string
	ProfileDir             string
	IsolatedProfile        bool
	Resolution             string
	TimeoutSec             float64
	ExtraArgs              []string
}

func scrubLaunchEnv(profileDir string) []string {
	blocked := map[string]bool{
		EnvKeyHex: true, EnvKeyVersion: true, GodotExportKV: true,
		"SCRIPT_AES256_ENCRYPTION_KEY":    true,
		"GRG_RELEASE_SIGNING_SEED_HEX":    true,
		"GRG_RELEASE_SIGNING_KEY_VERSION": true,
	}
	var env []string
	for _, kv := range os.Environ() {
		k, _, _ := strings.Cut(kv, "=")
		ku := strings.ToUpper(k)
		if blocked[ku] {
			continue
		}
		if profileDir != "" && (ku == "APPDATA" || ku == "LOCALAPPDATA" || ku == "XDG_DATA_HOME" || ku == "XDG_CONFIG_HOME") {
			continue
		}
		env = append(env, kv)
	}
	if profileDir != "" {
		roaming := filepath.Join(profileDir, "roaming")
		local := filepath.Join(profileDir, "local")
		_ = os.MkdirAll(roaming, 0o755)
		_ = os.MkdirAll(local, 0o755)
		env = append(env,
			"APPDATA="+roaming,
			"LOCALAPPDATA="+local,
			"XDG_DATA_HOME="+local,
			"XDG_CONFIG_HOME="+roaming,
		)
	}
	return env
}

// LaunchRelease cryptographically verifies a signed Godot distribution against
// an external trusted public key while holding OS-level read-only file locks
// (FILE_SHARE_READ on Windows, O_NOFOLLOW FDs on Unix) across hashing AND the
// full lifetime of the spawned game process. Zero Python and zero external DLLs.
func LaunchRelease(opts LaunchReleaseOptions) (map[string]any, error) {
	tStart := time.Now()
	if opts.Resolution != "" && !reResolution.MatchString(opts.Resolution) {
		return nil, guard.NewCodedError("INVALID_RESOLUTION", "Resolution must be WxH (e.g. 1280x720).")
	}

	distDir, err := guard.SafePath(opts.DistDir)
	if err != nil {
		return nil, err
	}
	manPath, err := guard.SafePath(opts.ManifestPath)
	if err != nil {
		return nil, err
	}
	sigPath, err := guard.SafePath(opts.SignaturePath)
	if err != nil {
		return nil, err
	}
	pubPath, err := guard.SafePath(opts.TrustedPublicKeyPath)
	if err != nil {
		return nil, err
	}
	if err := guard.RequireDisjoint(distDir, manPath, "Release manifest must be stored outside the distribution directory."); err != nil {
		return nil, err
	}
	if err := guard.RequireDisjoint(distDir, sigPath, "Release signature must be stored outside the distribution directory."); err != nil {
		return nil, err
	}
	if err := guard.RequireDisjoint(distDir, pubPath, "Trusted public key must NOT be inside the distribution directory."); err != nil {
		return nil, guard.NewCodedError("UNTRUSTED_KEY_LOCATION", err.Error())
	}
	pubParent := filepath.Dir(pubPath)
	if strings.EqualFold(pubParent, filepath.Dir(manPath)) || strings.EqualFold(pubParent, filepath.Dir(sigPath)) {
		return nil, guard.NewCodedError("UNTRUSTED_KEY_LOCATION", "Trusted public key must be stored independently from the release package (refusing beside-package public key).")
	}

	var evidenceDir string
	if strings.TrimSpace(opts.EvidenceDir) != "" {
		evidenceDir, err = guard.SafePath(opts.EvidenceDir)
		if err != nil {
			return nil, err
		}
		for _, other := range []string{distDir, manPath, sigPath, pubPath} {
			if err := guard.RequireDisjoint(evidenceDir, other, "Evidence directory must be disjoint from distribution and trust files."); err != nil {
				return nil, err
			}
		}
	}
	var profileDir string
	profileMode := "default"
	if strings.TrimSpace(opts.ProfileDir) != "" {
		profileDir, err = guard.SafePath(opts.ProfileDir)
		if err != nil {
			return nil, err
		}
		for _, other := range []string{distDir, manPath, sigPath, pubPath} {
			if err := guard.RequireDisjoint(profileDir, other, "Profile directory must be disjoint from distribution and trust files."); err != nil {
				return nil, err
			}
		}
		if opts.IsolatedProfile {
			profileMode = "isolated"
		} else {
			profileMode = "persistent"
		}
	} else if opts.IsolatedProfile && evidenceDir != "" {
		profileDir = filepath.Join(evidenceDir, "runtime-profile")
		profileMode = "isolated"
	}

	// 1) Parse external trusted public key JSON
	pubRaw, err := os.ReadFile(pubPath)
	if err != nil || len(pubRaw) == 0 || len(pubRaw) > 1024*1024 {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Unable to read trusted public key file.")
	}
	var pubDoc map[string]any
	pDec := json.NewDecoder(bytes.NewReader(pubRaw))
	pDec.UseNumber()
	if err := pDec.Decode(&pubDoc); err != nil {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Trusted public key file is not valid JSON.")
	}
	pubHex, _ := pubDoc["public_key_hex"].(string)
	if !reHex64.MatchString(pubHex) {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Trusted public key file requires a 64-hex public_key_hex.")
	}
	pubBytes, err := hex.DecodeString(pubHex)
	if err != nil || len(pubBytes) != ed25519.PublicKeySize {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Invalid Ed25519 public key bytes.")
	}
	nonZeroPub := false
	for _, b := range pubBytes {
		if b != 0 {
			nonZeroPub = true
			break
		}
	}
	if !nonZeroPub {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Refusing all-zero Ed25519 public key.")
	}
	trustedSignerVer, okVer := guard.JSONInt64(pubDoc["signer_version"])
	if !okVer || trustedSignerVer < 1 || trustedSignerVer > 2147483647 {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Trusted public key file requires a positive integer signer_version.")
	}
	trustedBuildID, _ := pubDoc["build_id"].(string)
	trustedManSha, _ := pubDoc["manifest_sha256"].(string)
	trustedPlanSha, _ := pubDoc["plan_sha256"].(string)

	// 2) Bounded read of manifest + Ed25519 signature verification BEFORE locking/spawning
	manInfo, err := os.Stat(manPath)
	if err != nil || manInfo.IsDir() || manInfo.Size() == 0 || manInfo.Size() > 64*1024*1024 {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Release manifest is missing, empty, or exceeds 64 MiB.")
	}
	manRaw, err := os.ReadFile(manPath)
	if err != nil {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Unable to read release manifest.")
	}
	actualManSha := guard.DigestBytes(manRaw)
	if opts.ExpectedManifestSHA256 != "" {
		if !reHex64.MatchString(opts.ExpectedManifestSHA256) || !strings.EqualFold(actualManSha, opts.ExpectedManifestSHA256) {
			return nil, guard.NewCodedError("RELEASE_MANIFEST_PIN_MISMATCH", "Release manifest SHA-256 does not match --expected-manifest-sha256.")
		}
	}
	if trustedManSha != "" && !strings.EqualFold(actualManSha, trustedManSha) {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_PIN_MISMATCH", "Release manifest SHA-256 does not match trusted-public.json manifest_sha256.")
	}
	sigRaw, err := os.ReadFile(sigPath)
	if err != nil || len(sigRaw) != ed25519.SignatureSize {
		return nil, guard.NewCodedError("RELEASE_SIGNATURE_INVALID", "Release signature file is missing or not 64 bytes.")
	}
	if err := VerifyEd25519Release(manRaw, sigRaw, pubBytes); err != nil {
		return nil, err
	}

	var man map[string]any
	mDec := json.NewDecoder(bytes.NewReader(manRaw))
	mDec.UseNumber()
	if err := mDec.Decode(&man); err != nil {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Invalid release manifest JSON.")
	}
	schema, okSch := guard.JSONInt64(man["schema"])
	if !okSch || schema != 2 || man["algorithm"] != "SHA256" {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Unsupported release manifest schema or algorithm.")
	}
	signerMap, okSigner := man["signer"].(map[string]any)
	if !okSigner {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Release manifest missing signer metadata.")
	}
	signerVer, okSV := guard.JSONInt64(signerMap["version"])
	if signerMap["key_id"] != "godot-release" || !okSV || signerVer != trustedSignerVer {
		return nil, guard.NewCodedError("SIGNER_VERSION_MISMATCH", "Manifest signer key_id or version does not match trusted public key.")
	}
	manBuildID, _ := man["build_id"].(string)
	if opts.ExpectedBuildID != "" && manBuildID != opts.ExpectedBuildID {
		return nil, guard.NewCodedError("RELEASE_BUILD_ID_MISMATCH", "Manifest build_id does not match --build-id.")
	}
	if trustedBuildID != "" && manBuildID != trustedBuildID {
		return nil, guard.NewCodedError("RELEASE_BUILD_ID_MISMATCH", "Manifest build_id does not match trusted-public.json build_id.")
	}
	manPlanSha, _ := man["plan_sha256"].(string)
	if trustedPlanSha != "" && !strings.EqualFold(manPlanSha, trustedPlanSha) {
		return nil, guard.NewCodedError("RELEASE_PLAN_MISMATCH", "Manifest plan_sha256 does not match trusted-public.json plan_sha256.")
	}

	// 3) Parse expected exact file inventory
	rawFiles, okFiles := man["files"].([]any)
	if !okFiles || len(rawFiles) == 0 {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Release manifest contains no files.")
	}
	type expEntry struct {
		path  string
		bytes int64
		sha   string
	}
	expected := map[string]expEntry{}
	expectedPaths := map[string]bool{}
	var expectedOrder []string
	for _, rf := range rawFiles {
		fm, ok := rf.(map[string]any)
		if !ok {
			return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Malformed file entry in manifest.")
		}
		p, okP := fm["path"].(string)
		sz, okSz := guard.JSONInt64(fm["bytes"])
		sha, okSha := fm["sha256"].(string)
		if !okP || !okSz || sz < 0 || !okSha || !reHex64.MatchString(sha) {
			return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Invalid file entry in manifest.")
		}
		if err := guard.ValidateRelativePOSIX(p); err != nil {
			return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Unsafe file path in manifest: "+p)
		}
		if _, dup := expected[p]; dup {
			return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Duplicate file entry in manifest: "+p)
		}
		expected[p] = expEntry{path: p, bytes: sz, sha: strings.ToLower(sha)}
		expectedPaths[p] = true
		expectedOrder = append(expectedOrder, p)
	}
	sort.Strings(expectedOrder)

	// 4) Hold directory handle + exact file inventory handles read-only (LIFO release AFTER process exit)
	var held []*heldHandle
	releaseAll := func() {
		for i := len(held) - 1; i >= 0; i-- {
			held[i].Close()
		}
		held = nil
	}
	defer releaseAll()

	dirH, err := openHeldPath(distDir, true)
	if err != nil {
		return nil, err
	}
	held = append(held, dirH)

	if err := checkExactDistInventory(distDir, expectedPaths); err != nil {
		return nil, err
	}
	actualPaths, err := guard.WalkFiles(distDir, nil)
	if err != nil {
		return nil, err
	}
	actualMap := map[string]string{}
	for _, fp := range actualPaths {
		rel, _ := filepath.Rel(distDir, fp)
		posix := filepath.ToSlash(rel)
		if _, ok := expected[posix]; !ok {
			return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Unexpected extra file in distribution directory: "+posix)
		}
		actualMap[posix] = fp
	}

	type lockedFile struct {
		exp expEntry
		fp  string
		h   *heldHandle
	}
	locked := make([]lockedFile, 0, len(expectedOrder))
	for _, p := range expectedOrder {
		fp, ok := actualMap[p]
		if !ok {
			return nil, guard.NewCodedError("RELEASE_FILE_MISSING", "Missing file from distribution directory: "+p)
		}
		fh, err := openHeldPath(fp, false)
		if err != nil {
			return nil, err
		}
		held = append(held, fh)
		if fh.size != expected[p].bytes {
			return nil, guard.NewCodedError("RELEASE_FILE_CHANGED", "File size mismatch: "+p)
		}
		locked = append(locked, lockedFile{exp: expected[p], fp: fp, h: fh})
	}

	// 5) Hash every held handle in parallel (zero re-open, hardware SHA-256)
	workers := runtime.NumCPU()
	if workers > 8 {
		workers = 8
	}
	if workers < 1 {
		workers = 1
	}
	if workers > len(locked) {
		workers = len(locked)
	}
	jobs := make(chan lockedFile, len(locked))
	for _, lf := range locked {
		jobs <- lf
	}
	close(jobs)

	var firstErr error
	var errMu sync.Mutex
	var wg sync.WaitGroup
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			buf := make([]byte, 1024*1024)
			for lf := range jobs {
				errMu.Lock()
				failed := firstErr != nil
				errMu.Unlock()
				if failed {
					return
				}
				hasher := sha256.New()
				n, rErr := io.CopyBuffer(hasher, lf.h.file, buf)
				if rErr != nil || n != lf.exp.bytes {
					errMu.Lock()
					if firstErr == nil {
						firstErr = guard.NewCodedError("RELEASE_FILE_CHANGED", "File size changed during locked verification: "+lf.exp.path)
					}
					errMu.Unlock()
					return
				}
				got := hex.EncodeToString(hasher.Sum(nil))
				if !strings.EqualFold(got, lf.exp.sha) {
					errMu.Lock()
					if firstErr == nil {
						firstErr = guard.NewCodedError("RELEASE_FILE_CHANGED", "File SHA-256 mismatch: "+lf.exp.path)
					}
					errMu.Unlock()
					return
				}
			}
		}()
	}
	wg.Wait()
	if firstErr != nil {
		return nil, firstErr
	}

	if launchAfterHashHook != nil {
		launchAfterHashHook(distDir)
	}
	// Re-audit FULL directory inventory (files AND subdirectories) right AFTER hashing
	// and BEFORE writing runtime-gate.json or spawning the game process, closing the
	// hashing-window race against planted DLLs/configs/subdirectories.
	if err := checkExactDistInventory(distDir, expectedPaths); err != nil {
		return nil, err
	}

	// Resolve target game executable strictly inside verified manifest inventory
	exeRel := strings.TrimSpace(filepath.ToSlash(opts.ExeRelativePath))
	if exeRel == "" {
		var candidates []string
		for _, p := range expectedOrder {
			low := strings.ToLower(p)
			if strings.HasSuffix(low, ".exe") && !strings.HasSuffix(low, "_console.exe") && !strings.Contains(p, "/") {
				candidates = append(candidates, p)
			}
		}
		if len(candidates) != 1 {
			return nil, guard.NewCodedError("LAUNCH_TARGET_AMBIGUOUS", "Specify --exe <relative-path> to choose the executable inside the signed manifest.")
		}
		exeRel = candidates[0]
	}
	if _, ok := expected[exeRel]; !ok {
		return nil, guard.NewCodedError("LAUNCH_TARGET_UNVERIFIED", "Requested executable is not in the verified release manifest: "+exeRel)
	}
	exePath := actualMap[exeRel]

	verifyMs := float64(time.Since(tStart).Microseconds()) / 1000.0

	// 6) Write atomic pre-spawn gate receipt BEFORE starting child process
	var gateSha string
	if evidenceDir != "" {
		if err := os.MkdirAll(evidenceDir, 0o755); err != nil {
			return nil, err
		}
		gateObj := map[string]any{
			"status":                   "VERIFIED_BEFORE_SPAWN",
			"launcher":                 "go-native",
			"tool_version":             guard.Version,
			"verified_utc":             guard.UTCNow(),
			"dist_dir":                 distDir,
			"exe_relative":             exeRel,
			"build_id":                 manBuildID,
			"plan_sha256":              manPlanSha,
			"signer_version":           trustedSignerVer,
			"public_key_hex":           strings.ToLower(pubHex),
			"verified_manifest_sha256": actualManSha,
			"file_count":               len(expected),
			"verification_ms":          verifyMs,
		}
		gateBytes, _ := json.MarshalIndent(gateObj, "", "  ")
		gateBytes = append(gateBytes, '\n')
		gateSha = guard.DigestBytes(gateBytes)
		if err := guard.AtomicWrite(filepath.Join(evidenceDir, "runtime-gate.json"), gateBytes); err != nil {
			return nil, err
		}
	}

	// 7) Spawn verified game executable while ALL read-only locks remain held!
	var childArgs []string
	if opts.Resolution != "" {
		childArgs = append(childArgs, "--resolution", opts.Resolution)
	}
	childArgs = append(childArgs, opts.ExtraArgs...)

	var ctx context.Context
	var cancel context.CancelFunc
	if opts.TimeoutSec > 0 {
		ctx, cancel = context.WithTimeout(context.Background(), time.Duration(opts.TimeoutSec*float64(time.Second)))
	} else {
		ctx, cancel = context.WithCancel(context.Background())
	}
	defer cancel()

	tSpawn := time.Now()
	startedUTC := guard.UTCNow()
	cmd := exec.CommandContext(ctx, exePath, childArgs...)
	cmd.Dir = distDir
	cmd.Env = scrubLaunchEnv(profileDir)
	var outBuf bytes.Buffer
	if evidenceDir != "" {
		cmd.Stdout = &outBuf
		cmd.Stderr = &outBuf
	} else {
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
	}

	if err := cmd.Start(); err != nil {
		return nil, guard.NewCodedError("LAUNCH_SPAWN_FAILED", "Failed to start verified executable: "+err.Error())
	}
	pid := cmd.Process.Pid

	waitErr := cmd.Wait()
	elapsedMs := float64(time.Since(tSpawn).Microseconds()) / 1000.0
	endedUTC := guard.UTCNow()
	timedOut := ctx.Err() == context.DeadlineExceeded
	exitCode := 0
	if waitErr != nil {
		if ee, ok := waitErr.(*exec.ExitError); ok {
			exitCode = ee.ExitCode()
		} else if !timedOut {
			exitCode = 1
		}
	}

	// 8) Strictly release all held handles AFTER process exit (LIFO)
	releaseAll()

	// Re-verify distribution directory still has exact manifest inventory (files AND subdirectories) after exit
	if err := checkExactDistInventory(distDir, expectedPaths); err != nil {
		return nil, err
	}

	var logSha string
	if evidenceDir != "" {
		logPath := filepath.Join(evidenceDir, "runtime.log")
		_ = guard.AtomicWrite(logPath, outBuf.Bytes())
		logSha = guard.DigestBytes(outBuf.Bytes())
		receiptObj := map[string]any{
			"status":                   "VERIFIED_AND_EXITED",
			"launcher":                 "go-native",
			"tool_version":             guard.Version,
			"profile_mode":             profileMode,
			"profile_dir":              profileDir,
			"process_id":               pid,
			"started_utc":              startedUTC,
			"ended_utc":                endedUTC,
			"exit_code":                exitCode,
			"timed_out":                timedOut,
			"verification_ms":          verifyMs,
			"elapsed_ms":               elapsedMs,
			"verified_manifest_sha256": actualManSha,
			"plan_sha256":              manPlanSha,
			"gate_receipt_sha256":      gateSha,
			"log":                      map[string]any{"path": "runtime.log", "sha256": logSha},
		}
		_ = guard.WriteJSON(filepath.Join(evidenceDir, "runtime-receipt.json"), receiptObj)
	}

	if exitCode != 0 && !timedOut {
		return nil, guard.NewCodedError("WINDOW_EXIT_FAILED", "Verified executable exited with non-zero status.")
	}

	return map[string]any{
		"status":                   "VERIFIED_AND_EXITED",
		"launcher":                 "go-native",
		"build_id":                 manBuildID,
		"signer_version":           trustedSignerVer,
		"public_key_hex":           strings.ToLower(pubHex),
		"verified_manifest_sha256": actualManSha,
		"file_count":               len(expected),
		"exe_relative":             exeRel,
		"process_id":               pid,
		"verification_ms":          verifyMs,
		"elapsed_ms":               elapsedMs,
		"exit_code":                exitCode,
		"timed_out":                timedOut,
		"profile_mode":             profileMode,
		"evidence_dir":             evidenceDir,
	}, nil
}
