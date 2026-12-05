package godot

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"crypto/ed25519"
	"crypto/md5"
	"crypto/rand"
	"encoding/binary"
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
