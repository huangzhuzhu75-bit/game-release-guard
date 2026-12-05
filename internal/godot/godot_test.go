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
