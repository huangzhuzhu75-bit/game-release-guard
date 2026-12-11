package godot

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"crypto/ed25519"
	"crypto/md5"
	"crypto/rand"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func encryptGodotRegion(t *testing.T, plain, key []byte) []byte {
	t.Helper()
	iv := make([]byte, 16)
	_, _ = rand.Read(iv)
	padLen := (len(plain) + 15) &^ 15
	padded := make([]byte, padLen)
	copy(padded, plain)
	block, err := aes.NewCipher(key)
	if err != nil {
		t.Fatal(err)
	}
	ct := make([]byte, padLen)
	if padLen > 0 {
		cipher.NewCBCEncrypter(block, iv).CryptBlocks(ct, padded)
	}
	sum := md5.Sum(plain)
	var out bytes.Buffer
	out.Write(sum[:])
	_ = binary.Write(&out, binary.LittleEndian, uint64(len(plain)))
	out.Write(iv)
	out.Write(ct)
	return out.Bytes()
}

func TestCrossPlatformAES256PCKv4AndExcludeAssets(t *testing.T) {
	key := make([]byte, 32)
	_, _ = rand.Read(key)

	type item struct {
		name string
		data []byte
		enc  bool
	}
	items := []item{
		{"scripts/table.gd", []byte("extends Node3D\n"), true},
		{"project.binary", []byte("BIN"), true},
		{"art/hero.png", []byte("\x89PNG\r\n\x1a\nDATA"), false},
	}

	var payload, dir bytes.Buffer
	for _, it := range items {
		nb := []byte(it.name)
		for len(nb)%4 != 0 {
			nb = append(nb, 0)
		}
		sum := md5.Sum(it.data)
		_ = binary.Write(&dir, binary.LittleEndian, uint32(len(nb)))
		dir.Write(nb)
		_ = binary.Write(&dir, binary.LittleEndian, uint64(payload.Len()))
		_ = binary.Write(&dir, binary.LittleEndian, uint64(len(it.data)))
		dir.Write(sum[:])
		if it.enc {
			_ = binary.Write(&dir, binary.LittleEndian, uint32(1))
			payload.Write(encryptGodotRegion(t, it.data, key))
		} else {
			_ = binary.Write(&dir, binary.LittleEndian, uint32(0))
			payload.Write(it.data)
		}
	}
	encDir := encryptGodotRegion(t, dir.Bytes(), key)

	var pck bytes.Buffer
	base := uint64(104)
	dirOff := base + uint64(payload.Len())
	pck.WriteString("GDPC")
	_ = binary.Write(&pck, binary.LittleEndian, uint32(4)) // PCK v4
	_ = binary.Write(&pck, binary.LittleEndian, uint32(4))
	_ = binary.Write(&pck, binary.LittleEndian, uint32(7))
	_ = binary.Write(&pck, binary.LittleEndian, uint32(2))
	_ = binary.Write(&pck, binary.LittleEndian, uint32(3)) // relative_file_base | encrypted
	_ = binary.Write(&pck, binary.LittleEndian, base)
	_ = binary.Write(&pck, binary.LittleEndian, dirOff)
	pck.Write(make([]byte, 64))
	pck.Write(payload.Bytes())
	_ = binary.Write(&pck, binary.LittleEndian, uint32(len(items)))
	pck.Write(encDir)

	p := filepath.Join(t.TempDir(), "trial.pck")
	if err := os.WriteFile(p, pck.Bytes(), 0o644); err != nil {
		t.Fatal(err)
	}

	// Without exclude filter -> must reject unencrypted PNG
	if _, err := InspectPCK(p, key, nil); err == nil {
		t.Fatalf("expected PCK_SCOPE_MISMATCH without exclude filter")
	}
	// With *.png excluded -> passes on Windows, macOS, AND Linux with pure Go crypto/aes!
	insp, err := InspectPCK(p, key, []string{"*.png", "*.jpg"})
	if err != nil {
		t.Fatalf("InspectPCK failed: %v", err)
	}
	if insp.Engine != "4.7.2" || insp.EntryCount != 3 || len(insp.EncryptedPaths) != 2 {
		t.Fatalf("unexpected inspection result: %#v", insp)
	}
}

func TestCrossPlatformEd25519ReleaseSignature(t *testing.T) {
	pub, priv, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	manifest := []byte(`{"schema":2,"build_id":"b1"}`)
	sig := ed25519.Sign(priv, append([]byte("GRGRelease-v1\x00"), manifest...))
	if err := VerifyEd25519Release(manifest, sig, pub); err != nil {
		t.Fatalf("valid Ed25519 signature rejected: %v", err)
	}
	// Tamper 1 bit in manifest -> must reject
	manifest[0] ^= 1
	if err := VerifyEd25519Release(manifest, sig, pub); err == nil {
		t.Fatalf("tampered manifest accepted!")
	}
}

func TestTrustedExternalSigningAndVerifyRejectsAllTampering(t *testing.T) {
	tmp := t.TempDir()
	dist := filepath.Join(tmp, "pkg", "dist")
	pkgRoot := filepath.Join(tmp, "pkg")
	trustDir := filepath.Join(tmp, "external_trust")
	_ = os.MkdirAll(dist, 0o755)
	_ = os.MkdirAll(trustDir, 0o755)

	_ = os.WriteFile(filepath.Join(dist, "game.exe"), []byte("MZ_GAME_EXE_DATA"), 0o644)
	_ = os.WriteFile(filepath.Join(dist, "game.pck"), []byte("GDPC_GAME_PCK_DATA"), 0o644)

	seed1Hex := "1111111111111111111111111111111111111111111111111111111111111111"
	seed2Hex := "2222222222222222222222222222222222222222222222222222222222222222"

	// 1) consumeSigningKeyFromEnv rejects missing, wrong version, all-zero seed
	if _, _, _, err := consumeSigningKeyFromEnv(1); err == nil {
		t.Fatalf("expected missing signing seed to fail")
	}
	t.Setenv(EnvSignSeedHex, "0000000000000000000000000000000000000000000000000000000000000000")
	t.Setenv(EnvSignKeyVersion, "1")
	if _, _, _, err := consumeSigningKeyFromEnv(1); err == nil {
		t.Fatalf("expected all-zero signing seed to fail")
	}
	t.Setenv(EnvSignSeedHex, seed1Hex)
	t.Setenv(EnvSignKeyVersion, "2")
	if _, _, _, err := consumeSigningKeyFromEnv(1); err == nil {
		t.Fatalf("expected version mismatch to fail")
	}

	// Valid deterministic keypair from seed1Hex
	t.Setenv(EnvSignSeedHex, seed1Hex)
	t.Setenv(EnvSignKeyVersion, "1")
	priv1, pub1, _, err := consumeSigningKeyFromEnv(1)
	if err != nil {
		t.Fatal(err)
	}
	// Calling again with same seed produces identical public key
	t.Setenv(EnvSignSeedHex, seed1Hex)
	t.Setenv(EnvSignKeyVersion, "1")
	_, pub1Again, _, err := consumeSigningKeyFromEnv(1)
	if err != nil || !bytes.Equal(pub1, pub1Again) {
		t.Fatalf("same seed must yield identical Ed25519 public key")
	}

	signManifest := func(priv ed25519.PrivateKey, ver int, files []map[string]any) ([]byte, []byte) {
		manObj := map[string]any{
			"schema": 2, "algorithm": "SHA256", "build_id": "b-rc3", "plan_sha256": "a" + string(bytes.Repeat([]byte("0"), 63)),
			"files": files, "signer": map[string]any{"key_id": "godot-release", "version": ver, "purpose": "sign"},
		}
		raw, _ := json.Marshal(manObj)
		sig := ed25519.Sign(priv, append([]byte("GRGRelease-v1\x00"), raw...))
		return raw, sig
	}

	exeSha := sha256Hex([]byte("MZ_GAME_EXE_DATA"))
	pckSha := sha256Hex([]byte("GDPC_GAME_PCK_DATA"))
	manBytes, sigBytes := signManifest(priv1, 1, []map[string]any{
		{"path": "game.exe", "bytes": 16, "sha256": exeSha},
		{"path": "game.pck", "bytes": 18, "sha256": pckSha},
	})
	manPath := filepath.Join(pkgRoot, "release-manifest.json")
	sigPath := filepath.Join(pkgRoot, "release.ed25519")
	_ = os.WriteFile(manPath, manBytes, 0o644)
	_ = os.WriteFile(sigPath, sigBytes, 0o644)

	trustedPubPath := filepath.Join(trustDir, "trusted-public.json")
	pubJSON := []byte(`{"signer_version":1,"public_key_hex":"` + hexEncode(pub1) + `"}`)
	_ = os.WriteFile(trustedPubPath, pubJSON, 0o644)

	// Positive pass with external trusted key
	if res, err := VerifyRelease(VerifyReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: trustedPubPath,
	}); err != nil || res["status"] != "VERIFIED" {
		t.Fatalf("expected VERIFIED, got res=%#v err=%v", res, err)
	}

	// Reject trusted key stored alongside manifest or inside distDir!
	besidePub := filepath.Join(pkgRoot, "release-public.json")
	_ = os.WriteFile(besidePub, pubJSON, 0o644)
	if _, err := VerifyRelease(VerifyReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: besidePub,
	}); err == nil {
		t.Fatalf("must reject public key placed beside manifest")
	}

	// Reject 1-byte tamper in PCK
	_ = os.WriteFile(filepath.Join(dist, "game.pck"), []byte("GDPC_GAME_PCK_DATB"), 0o644)
	if _, err := VerifyRelease(VerifyReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: trustedPubPath,
	}); err == nil {
		t.Fatalf("must reject 1-byte tampered PCK")
	}

	// Reject re-signing tampered package with a second keypair (attacker swaps beside-package pubkey too!)
	t.Setenv(EnvSignSeedHex, seed2Hex)
	t.Setenv(EnvSignKeyVersion, "1")
	priv2, pub2, _, _ := consumeSigningKeyFromEnv(1)
	tamperedPckSha := sha256Hex([]byte("GDPC_GAME_PCK_DATB"))
	forgedMan, forgedSig := signManifest(priv2, 1, []map[string]any{
		{"path": "game.exe", "bytes": 16, "sha256": exeSha},
		{"path": "game.pck", "bytes": 18, "sha256": tamperedPckSha},
	})
	_ = os.WriteFile(manPath, forgedMan, 0o644)
	_ = os.WriteFile(sigPath, forgedSig, 0o644)
	_ = os.WriteFile(besidePub, []byte(`{"signer_version":1,"public_key_hex":"`+hexEncode(pub2)+`"}`), 0o644)
	if _, err := VerifyRelease(VerifyReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: trustedPubPath,
	}); err == nil {
		t.Fatalf("must reject package re-signed with untrusted key")
	}

	// Restore valid files & manifest, then test case-sensitive filename mismatch, extra file & missing file refusal
	_ = os.WriteFile(filepath.Join(dist, "game.pck"), []byte("GDPC_GAME_PCK_DATA"), 0o644)
	caseMan, caseSig := signManifest(priv1, 1, []map[string]any{
		{"path": "game.exe", "bytes": 16, "sha256": exeSha},
		{"path": "Game.pck", "bytes": 18, "sha256": pckSha},
	})
	_ = os.WriteFile(manPath, caseMan, 0o644)
	_ = os.WriteFile(sigPath, caseSig, 0o644)
	if _, err := VerifyRelease(VerifyReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: trustedPubPath,
	}); err == nil {
		t.Fatalf("must reject filename casing mismatch (case-sensitive comparison)")
	}
	_ = os.WriteFile(manPath, manBytes, 0o644)
	_ = os.WriteFile(sigPath, sigBytes, 0o644)
	_ = os.WriteFile(filepath.Join(dist, "extra.dll"), []byte("BAD"), 0o644)
	if _, err := VerifyRelease(VerifyReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: trustedPubPath,
	}); err == nil {
		t.Fatalf("must reject extra file in distribution")
	}
	_ = os.Remove(filepath.Join(dist, "extra.dll"))
	_ = os.Remove(filepath.Join(dist, "game.exe"))
	if _, err := VerifyRelease(VerifyReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: trustedPubPath,
	}); err == nil {
		t.Fatalf("must reject missing file in distribution")
	}
}

func sha256Hex(b []byte) string {
	h := sha256.Sum256(b)
	return hex.EncodeToString(h[:])
}

func hexEncode(b []byte) string { return hex.EncodeToString(b) }

func TestGDMaimStageVerifyAndLaunchTOCTOU(t *testing.T) {
	tmp := t.TempDir()

	// 1) GDMaim archive pin refusal on tampered ZIP
	badZip := filepath.Join(tmp, "bad-gdmaim.zip")
	_ = os.WriteFile(badZip, []byte("not-a-pinned-gdmaim-zip"), 0o644)
	if _, _, err := VerifyGDMaimArchive(badZip); err == nil {
		t.Fatalf("VerifyGDMaimArchive must reject unpinned archive bytes")
	}

	// 2) ConfigureGDMaimStage injects plugin into project.godot & rejects active plugins
	stageDir := filepath.Join(tmp, "stage")
	mapDir := filepath.Join(tmp, "maps")
	_ = os.MkdirAll(stageDir, 0o755)
	_ = os.WriteFile(filepath.Join(stageDir, "project.godot"), []byte("config_version=5\n\n[application]\nconfig/name=\"Demo\"\n"), 0o644)
	if err := ConfigureGDMaimStage(stageDir, mapDir, 42, []string{"keep_key"}, []string{"secret_fn"}); err != nil {
		t.Fatalf("ConfigureGDMaimStage failed: %v", err)
	}
	pgBytes, _ := os.ReadFile(filepath.Join(stageDir, "project.godot"))
	if !bytes.Contains(pgBytes, []byte(`res://addons/gdmaim/plugin.cfg`)) {
		t.Fatalf("expected GDMaim plugin enabled in staged project.godot")
	}
	// Reject project with pre-existing enabled editor plugin
	stageBad := filepath.Join(tmp, "stage-bad")
	_ = os.MkdirAll(stageBad, 0o755)
	_ = os.WriteFile(filepath.Join(stageBad, "project.godot"), []byte("[editor_plugins]\nenabled=PackedStringArray(\"res://addons/other/plugin.cfg\")\n"), 0o644)
	if err := ConfigureGDMaimStage(stageBad, filepath.Join(tmp, "maps2"), 42, nil, nil); err == nil {
		t.Fatalf("ConfigureGDMaimStage must reject existing active editor plugins")
	}

	// 3) VerifyGDMaimExport checks map, PCK script SHA-256, whitelist & private leak
	srcProj := filepath.Join(tmp, "src-proj")
	_ = os.MkdirAll(srcProj, 0o755)
	_ = os.WriteFile(filepath.Join(srcProj, "main.gd"), []byte("extends Node\nfunc secret_fn(): pass\n"), 0o644)
	obfCode := "extends Node\nfunc __g1(): pass\n"
	obfSha := sha256Hex([]byte(obfCode))
	goodMap := map[string]any{
		"version": "2.0",
		"scripts": map[string]any{
			"res://main.gd": map[string]any{
				"source_code": "extends Node\nfunc secret_fn(): pass\n",
				"export_code": obfCode,
			},
		},
		"symbols": map[string]any{
			"source": map[string]string{
				"secret_fn": "__g1",
				"keep_key":  "keep_key",
			},
		},
	}
	mapJSON, _ := json.Marshal(goodMap)
	_ = os.WriteFile(filepath.Join(mapDir, "demo.gd.map"), append([]byte{0xff}, mapJSON...), 0o644)
	insp := &PckInspection{
		Entries: []PckEntry{
			{Path: "project.binary", SHA256: sha256Hex([]byte("bin"))},
			{Path: "main.gd", SHA256: obfSha},
		},
	}
	scan := &ScanResult{ScriptCount: 1, Scripts: []string{"main.gd"}, Whitelist: []string{"keep_key"}}
	rep, err := VerifyGDMaimExport(srcProj, mapDir, insp, GDMaimCompletionPrefix+"1\n", scan, []string{"keep_key"}, nil, false, 42)
	if err != nil || rep.RenamedSymbols != 1 || rep.ExportedScripts != 1 {
		t.Fatalf("VerifyGDMaimExport expected pass, got rep=%#v err=%v", rep, err)
	}
	// Reject private artifact leak inside PCK
	leakInsp := &PckInspection{
		Entries: append(append([]PckEntry{}, insp.Entries...), PckEntry{Path: "addons/gdmaim/plugin.gd", SHA256: sha256Hex([]byte("x"))}),
	}
	if _, err := VerifyGDMaimExport(srcProj, mapDir, leakInsp, GDMaimCompletionPrefix+"1\n", scan, []string{"keep_key"}, nil, false, 42); err == nil {
		t.Fatalf("VerifyGDMaimExport must reject private addons/gdmaim artifact inside PCK")
	}

	// 4) LaunchRelease positive execution + tamper refusal (zero process spawned)
	// Use the current test binary itself as a cross-platform signed executable (`-test.run=^$` exits 0 cleanly!)
	selfExe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	selfBytes, err := os.ReadFile(selfExe)
	if err != nil {
		t.Fatal(err)
	}
	dist := filepath.Join(tmp, "launch-dist")
	pkgRoot := filepath.Join(tmp, "launch-pkg")
	trustDir := filepath.Join(tmp, "launch-trust")
	evDir := filepath.Join(tmp, "launch-ev")
	_ = os.MkdirAll(dist, 0o755)
	_ = os.MkdirAll(pkgRoot, 0o755)
	_ = os.MkdirAll(trustDir, 0o755)
	exeName := filepath.Base(selfExe)
	distExe := filepath.Join(dist, exeName)
	if err := os.WriteFile(distExe, selfBytes, 0o755); err != nil {
		t.Fatal(err)
	}
	pckData := []byte("GDPC_LAUNCH_TEST")
	if err := os.WriteFile(filepath.Join(dist, "game.pck"), pckData, 0o644); err != nil {
		t.Fatal(err)
	}

	seedHex := "3333333333333333333333333333333333333333333333333333333333333333"
	t.Setenv(EnvSignSeedHex, seedHex)
	t.Setenv(EnvSignKeyVersion, "1")
	priv, pub, _, err := consumeSigningKeyFromEnv(1)
	if err != nil {
		t.Fatal(err)
	}
	manObj := map[string]any{
		"schema": 2, "algorithm": "SHA256", "build_id": "b-launch", "plan_sha256": "b" + string(bytes.Repeat([]byte("0"), 63)),
		"files": []map[string]any{
			{"path": exeName, "bytes": len(selfBytes), "sha256": sha256Hex(selfBytes)},
			{"path": "game.pck", "bytes": len(pckData), "sha256": sha256Hex(pckData)},
		},
		"signer": map[string]any{"key_id": "godot-release", "version": 1, "purpose": "sign"},
	}
	manBytes, _ := json.Marshal(manObj)
	sigBytes := ed25519.Sign(priv, append([]byte("GRGRelease-v1\x00"), manBytes...))
	manPath := filepath.Join(pkgRoot, "release-manifest.json")
	sigPath := filepath.Join(pkgRoot, "release.ed25519")
	pubPath := filepath.Join(trustDir, "trusted-public.json")
	_ = os.WriteFile(manPath, manBytes, 0o644)
	_ = os.WriteFile(sigPath, sigBytes, 0o644)
	_ = os.WriteFile(pubPath, []byte(`{"signer_version":1,"public_key_hex":"`+hexEncode(pub)+`"}`), 0o644)

	lRes, err := LaunchRelease(LaunchReleaseOptions{
		DistDir:              dist,
		ManifestPath:         manPath,
		SignaturePath:        sigPath,
		TrustedPublicKeyPath: pubPath,
		ExeRelativePath:      exeName,
		EvidenceDir:          evDir,
		IsolatedProfile:      true,
		ExtraArgs:            []string{"-test.run=^$"},
	})
	if err != nil || lRes["status"] != "VERIFIED_AND_EXITED" {
		t.Fatalf("LaunchRelease expected VERIFIED_AND_EXITED, got res=%#v err=%v", lRes, err)
	}
	if _, err := os.Stat(filepath.Join(evDir, "runtime-gate.json")); err != nil {
		t.Fatalf("expected runtime-gate.json written before spawn: %v", err)
	}
	if _, err := os.Stat(filepath.Join(evDir, "runtime-receipt.json")); err != nil {
		t.Fatalf("expected runtime-receipt.json written after exit: %v", err)
	}

	// Tamper 1 byte in PCK -> LaunchRelease must refuse BEFORE spawning and BEFORE writing gate receipt
	evBad := filepath.Join(tmp, "launch-ev-bad")
	_ = os.WriteFile(filepath.Join(dist, "game.pck"), []byte("GDPC_LAUNCH_TESX"), 0o644)
	if _, err := LaunchRelease(LaunchReleaseOptions{
		DistDir:              dist,
		ManifestPath:         manPath,
		SignaturePath:        sigPath,
		TrustedPublicKeyPath: pubPath,
		ExeRelativePath:      exeName,
		EvidenceDir:          evBad,
		ExtraArgs:            []string{"-test.run=^$"},
	}); err == nil {
		t.Fatalf("LaunchRelease must reject 1-byte tampered PCK before spawning")
	}
	if _, err := os.Stat(filepath.Join(evBad, "runtime-gate.json")); err == nil {
		t.Fatalf("runtime-gate.json must NOT be written when verification fails")
	}

	// Restore valid PCK, then test: (a) empty subdirectory rejected by Verify & Launch,
	// (b) file planted during hashing window before gate rejected with zero gate receipt,
	// (c) empty subdir planted during hashing window before gate rejected with zero gate receipt.
	_ = os.WriteFile(filepath.Join(dist, "game.pck"), pckData, 0o644)
	emptySub := filepath.Join(dist, "unexpected-empty-dir")
	_ = os.MkdirAll(emptySub, 0o755)
	if _, err := VerifyRelease(VerifyReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: pubPath,
	}); err == nil {
		t.Fatalf("VerifyRelease must reject unexpected empty subdirectory")
	}
	evSub := filepath.Join(tmp, "launch-ev-subdir")
	if _, err := LaunchRelease(LaunchReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: pubPath,
		ExeRelativePath: exeName, EvidenceDir: evSub, ExtraArgs: []string{"-test.run=^$"},
	}); err == nil {
		t.Fatalf("LaunchRelease must reject unexpected empty subdirectory before spawning")
	}
	if _, err := os.Stat(filepath.Join(evSub, "runtime-gate.json")); err == nil {
		t.Fatalf("runtime-gate.json must NOT be written when empty subdir exists")
	}
	_ = os.Remove(emptySub)

	// Planted DLL right after hashing, before gate & spawn
	evRaceFile := filepath.Join(tmp, "launch-ev-race-file")
	launchAfterHashHook = func(d string) {
		_ = os.WriteFile(filepath.Join(d, "planted.dll"), []byte("EVIL"), 0o644)
	}
	_, errRaceFile := LaunchRelease(LaunchReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: pubPath,
		ExeRelativePath: exeName, EvidenceDir: evRaceFile, ExtraArgs: []string{"-test.run=^$"},
	})
	launchAfterHashHook = nil
	_ = os.Remove(filepath.Join(dist, "planted.dll"))
	if errRaceFile == nil {
		t.Fatalf("LaunchRelease must reject DLL planted between hashing and pre-spawn gate")
	}
	if _, err := os.Stat(filepath.Join(evRaceFile, "runtime-gate.json")); err == nil {
		t.Fatalf("runtime-gate.json must NOT be written when DLL planted in pre-spawn window")
	}

	// Planted empty subdirectory right after hashing, before gate & spawn
	evRaceDir := filepath.Join(tmp, "launch-ev-race-dir")
	launchAfterHashHook = func(d string) {
		_ = os.MkdirAll(filepath.Join(d, "race-subdir"), 0o755)
	}
	_, errRaceDir := LaunchRelease(LaunchReleaseOptions{
		DistDir: dist, ManifestPath: manPath, SignaturePath: sigPath, TrustedPublicKeyPath: pubPath,
		ExeRelativePath: exeName, EvidenceDir: evRaceDir, ExtraArgs: []string{"-test.run=^$"},
	})
	launchAfterHashHook = nil
	_ = os.Remove(filepath.Join(dist, "race-subdir"))
	if errRaceDir == nil {
		t.Fatalf("LaunchRelease must reject empty subdir planted between hashing and pre-spawn gate")
	}
	if _, err := os.Stat(filepath.Join(evRaceDir, "runtime-gate.json")); err == nil {
		t.Fatalf("runtime-gate.json must NOT be written when empty subdir planted in pre-spawn window")
	}
}

func TestOriginalM3ManifestRequiresReleaseSpecificPins(t *testing.T) {
	signedBinding := map[string]any{
		"engine": "godot", "adapter_version": "0.3.0-m3", "plan_sha256": strings.Repeat("a", 64),
		"signer": map[string]any{"key_id": "godot-release", "version": json.Number("1"), "purpose": "sign"},
	}
	manifest := map[string]any{
		"schema": json.Number("2"), "algorithm": "SHA256", "build_id": "local-release",
		"protection": signedBinding,
	}
	pin := strings.Repeat("c", 64)
	plan := signedBinding["plan_sha256"].(string)
	buildID, gotPlan, err := verifyManifestBinding(manifest, 1, "local-release", pin, plan, "local-release")
	if err != nil || gotPlan != plan || buildID != "local-release" {
		t.Fatalf("original policy rejected pinned manifest: %s %s %v", buildID, gotPlan, err)
	}
	for _, test := range []struct {
		name, digest, plan, build string
		version                   int64
	}{
		{"missing digest", "", plan, "local-release", 1},
		{"incorrect plan", pin, strings.Repeat("b", 64), "local-release", 1},
		{"incorrect build", pin, plan, "another-release", 1},
		{"incorrect signer version", pin, plan, "local-release", 2},
	} {
		t.Run(test.name, func(t *testing.T) {
			if _, _, err := verifyManifestBinding(manifest, test.version, test.build, test.digest, test.plan, ""); err == nil {
				t.Fatal("legacy manifest was accepted under mismatched trust metadata")
			}
		})
	}
	manifest["signer"] = nil
	if _, _, err := verifyManifestBinding(manifest, 1, "local-release", pin, plan, ""); err == nil {
		t.Fatal("malformed current metadata must not be treated as legacy")
	}
}
