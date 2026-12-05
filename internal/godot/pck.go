package godot

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"crypto/ed25519"
	"crypto/md5"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"io"
	"os"
	"path"
	"sort"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

const (
	pckEncrypted        = uint32(1)
	pckRelativeFileBase = uint32(2)
	pckHeaderSize       = 4 + 5*4 + 2*8 // 40 bytes
	pckHeaderTotal      = pckHeaderSize + 64
	pckEncRegionSize    = 16 + 8 + 16 // md5(16) + len(8) + iv(16)
	pckEntryFixedSize   = 8 + 8 + 16 + 4
)

type PckEntry struct {
	Path      string `json:"path"`
	Offset    uint64 `json:"offset"`
	Size      uint64 `json:"size"`
	Encrypted bool   `json:"encrypted"`
	SHA256    string `json:"sha256"`
}

type PckInspection struct {
	Engine         string     `json:"engine"`
	FormatVersion  uint32     `json:"format_version"`
	HeaderFlags    uint32     `json:"header_flags"`
	DirEncrypted   bool       `json:"directory_encrypted"`
	EntryCount     int        `json:"entry_count"`
	EncryptedPaths []string   `json:"encrypted_paths"`
	Entries        []PckEntry `json:"entries"`
}

func cipherSize(n uint64) uint64 {
	return (n + 15) &^ 15
}

func decryptGodotRegion(r io.Reader, key []byte, expectedSize *uint64, expectedMD5 []byte) ([]byte, error) {
	hdr := make([]byte, pckEncRegionSize)
	if _, err := io.ReadFull(r, hdr); err != nil {
		return nil, guard.NewCodedError("PCK_INVALID", "Truncated Godot encrypted region header.")
	}
	md5Exp := hdr[0:16]
	plainLen := binary.LittleEndian.Uint64(hdr[16:24])
	iv := hdr[24:40]
	if expectedSize != nil && plainLen != *expectedSize {
		return nil, guard.NewCodedError("PCK_INVALID", "Encrypted region disagrees with PCK index size.")
	}
	if expectedMD5 != nil && !bytes.Equal(md5Exp, expectedMD5) {
		return nil, guard.NewCodedError("PCK_INVALID", "Encrypted region disagrees with PCK index MD5.")
	}
	cLen := cipherSize(plainLen)
	if cLen > 256*1024*1024 {
		return nil, guard.NewCodedError("PCK_INVALID", "Encrypted PCK region exceeds inspection limit.")
	}
	ct := make([]byte, cLen)
	if _, err := io.ReadFull(r, ct); err != nil {
		return nil, guard.NewCodedError("PCK_INVALID", "Truncated encrypted PCK payload.")
	}
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, guard.NewCodedError("PCK_INVALID", "Invalid AES-256 key.")
	}
	pt := make([]byte, len(ct))
	if len(ct) > 0 {
		// Godot FileAccessEncrypted uses AES-256-CBC with zero padding.
		cipher.NewCBCDecrypter(block, iv).CryptBlocks(pt, ct)
	}
	// Verify zero padding matches Godot's FileAccessEncrypted
	for i := plainLen; i < cLen; i++ {
		if pt[i] != 0 {
			return nil, guard.NewCodedError("PCK_INVALID", "Godot encrypted region has invalid decoded padding.")
		}
	}
	plain := pt[:plainLen]
	sum := md5.Sum(plain)
	if !bytes.Equal(sum[:], md5Exp) {
		return nil, guard.NewCodedError("PCK_INVALID", "Godot encrypted region failed its decoded MD5 checksum.")
	}
	return plain, nil
}

func isExcludedPath(rel string, patterns []string) bool {
	if len(patterns) == 0 {
		return false
	}
	low := strings.ToLower(rel)
	base := path.Base(low)
	for _, pat := range patterns {
		pl := strings.ToLower(strings.TrimSpace(pat))
		if pl == "" {
			continue
		}
		if ok, _ := path.Match(pl, low); ok {
			return true
		}
		if ok, _ := path.Match(pl, base); ok {
			return true
		}
	}
	return false
}

// InspectPCK inspects a standalone Godot 4.6.3 (v3) or 4.7.2 (v4) PCK file on any OS
// (Windows, macOS, or Linux) using pure Go crypto/aes. Pass key=nil for plaintext PCKs.
func InspectPCK(pckPath string, key []byte, excludePatterns []string) (*PckInspection, error) {
	safe, err := guard.SafePath(pckPath)
	if err != nil {
		return nil, err
	}
	f, err := os.Open(safe)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil {
		return nil, err
	}
	fileSize := uint64(st.Size())

	hdr := make([]byte, pckHeaderSize)
	if _, err := io.ReadFull(f, hdr); err != nil {
		return nil, guard.NewCodedError("PCK_INVALID", "Truncated PCK header.")
	}
	if string(hdr[0:4]) != "GDPC" {
		return nil, guard.NewCodedError("PCK_INVALID", "Not a Godot GDPC pack.")
	}
	pckVer := binary.LittleEndian.Uint32(hdr[4:8])
	major := binary.LittleEndian.Uint32(hdr[8:12])
	minor := binary.LittleEndian.Uint32(hdr[12:16])
	patch := binary.LittleEndian.Uint32(hdr[16:20])
	flags := binary.LittleEndian.Uint32(hdr[20:24])
	base := binary.LittleEndian.Uint64(hdr[24:32])
	dirOff := binary.LittleEndian.Uint64(hdr[32:40])

	var engineLabel string
	switch {
	case pckVer == 3 && major == 4 && minor == 6 && patch == 3:
		engineLabel = "4.6.3"
	case pckVer == 4 && major == 4 && minor == 7 && patch == 2:
		engineLabel = "4.7.2"
	default:
		return nil, guard.NewCodedError("PCK_INVALID", "Expected a standalone Godot 4.6.3 (v3) or 4.7.2 (v4) PCK.")
	}
	if flags != pckRelativeFileBase && flags != (pckRelativeFileBase|pckEncrypted) {
		return nil, guard.NewCodedError("PCK_INVALID", "Unsupported PCK header flags.")
	}
	dirEnc := (flags & pckEncrypted) != 0
	if dirEnc && len(key) != 32 {
		return nil, guard.NewCodedError("PCK_INVALID", "Encrypted PCK directory requires a 32-byte AES-256 key.")
	}
	if base < pckHeaderTotal || base > dirOff || dirOff+4 > fileSize {
		return nil, guard.NewCodedError("PCK_INVALID", "Invalid PCK index or payload bounds.")
	}

	if _, err := f.Seek(int64(dirOff), io.SeekStart); err != nil {
		return nil, err
	}
	var count uint32
	if err := binary.Read(f, binary.LittleEndian, &count); err != nil || count == 0 || count > 1_000_000 {
		return nil, guard.NewCodedError("PCK_INVALID", "Invalid PCK entry count.")
	}
	var idxReader io.Reader = f
	if dirEnc {
		plainIdx, err := decryptGodotRegion(f, key, nil, nil)
		if err != nil {
			return nil, err
		}
		idxReader = bytes.NewReader(plainIdx)
	}

	type rawEntry struct {
		name   string
		offset uint64
		size   uint64
		md5Sum [16]byte
		flags  uint32
	}
	rawEntries := make([]rawEntry, 0, count)
	seen := map[string]bool{}
	for i := uint32(0); i < count; i++ {
		var nameLen uint32
		if err := binary.Read(idxReader, binary.LittleEndian, &nameLen); err != nil || nameLen == 0 || nameLen > 65536 || nameLen%4 != 0 {
			return nil, guard.NewCodedError("PCK_INVALID", "Invalid PCK entry path length.")
		}
		nb := make([]byte, nameLen)
		if _, err := io.ReadFull(idxReader, nb); err != nil {
			return nil, guard.NewCodedError("PCK_INVALID", "Truncated PCK entry path.")
		}
		name := string(bytes.TrimRight(nb, "\x00"))
		if err := guard.ValidateRelativePOSIX(name); err != nil {
			return nil, guard.NewCodedError("PCK_INVALID", "Invalid PCK entry path: "+name)
		}
		low := strings.ToLower(name)
		if seen[low] {
			return nil, guard.NewCodedError("PCK_INVALID", "Duplicate PCK entry path: "+name)
		}
		seen[low] = true
		var off, sz uint64
		var md5b [16]byte
		var ef uint32
		if err := binary.Read(idxReader, binary.LittleEndian, &off); err != nil {
			return nil, guard.NewCodedError("PCK_INVALID", "Truncated PCK entry.")
		}
		if err := binary.Read(idxReader, binary.LittleEndian, &sz); err != nil {
			return nil, guard.NewCodedError("PCK_INVALID", "Truncated PCK entry.")
		}
		if _, err := io.ReadFull(idxReader, md5b[:]); err != nil {
			return nil, guard.NewCodedError("PCK_INVALID", "Truncated PCK entry.")
		}
		if err := binary.Read(idxReader, binary.LittleEndian, &ef); err != nil {
			return nil, guard.NewCodedError("PCK_INVALID", "Truncated PCK entry.")
		}
		if ef != 0 && ef != pckEncrypted {
			return nil, guard.NewCodedError("PCK_INVALID", "Unsupported PCK entry flags.")
		}
		rawEntries = append(rawEntries, rawEntry{name: name, offset: off + base, size: sz, md5Sum: md5b, flags: ef})
	}

	entries := make([]PckEntry, 0, len(rawEntries))
	encPaths := []string{}
	for _, re := range rawEntries {
		if _, err := f.Seek(int64(re.offset), io.SeekStart); err != nil {
			return nil, err
		}
		var data []byte
		if (re.flags & pckEncrypted) != 0 {
			if len(key) != 32 {
				return nil, guard.NewCodedError("PCK_INVALID", "Encrypted entry encountered without 32-byte AES key.")
			}
			sz := re.size
			data, err = decryptGodotRegion(f, key, &sz, re.md5Sum[:])
			if err != nil {
				return nil, err
			}
			encPaths = append(encPaths, re.name)
		} else {
			data = make([]byte, re.size)
			if _, err := io.ReadFull(f, data); err != nil {
				return nil, guard.NewCodedError("PCK_INVALID", "Truncated plaintext PCK entry.")
			}
			sum := md5.Sum(data)
			if !bytes.Equal(sum[:], re.md5Sum[:]) {
				return nil, guard.NewCodedError("PCK_INVALID", "PCK entry failed MD5 verification: "+re.name)
			}
		}
		sha := sha256.Sum256(data)
		entries = append(entries, PckEntry{
			Path:      re.name,
			Offset:    re.offset,
			Size:      re.size,
			Encrypted: (re.flags & pckEncrypted) != 0,
			SHA256:    hex.EncodeToString(sha[:]),
		})
	}
	sort.Strings(encPaths)
	sort.Slice(entries, func(i, j int) bool { return entries[i].Path < entries[j].Path })

	if len(key) == 32 {
		expectedEnc := []string{}
		for _, e := range entries {
			if !isExcludedPath(e.Path, excludePatterns) {
				expectedEnc = append(expectedEnc, e.Path)
			}
		}
		sort.Strings(expectedEnc)
		if strings.Join(encPaths, "\n") != strings.Join(expectedEnc, "\n") {
			return nil, guard.NewCodedError("PCK_SCOPE_MISMATCH", "Actual PCK file encryption flags differ from the approved scope.")
		}
	}

	return &PckInspection{
		Engine:         engineLabel,
		FormatVersion:  pckVer,
		HeaderFlags:    flags,
		DirEncrypted:   dirEnc,
		EntryCount:     len(entries),
		EncryptedPaths: encPaths,
		Entries:        entries,
	}, nil
}

// VerifyEd25519Release verifies a GRGRelease-v1 Ed25519 detached signature using pure Go crypto/ed25519
// (zero libsodium dependency, works on Windows, macOS, and Linux).
func VerifyEd25519Release(manifestBytes, sigBytes, pubKey []byte) error {
	if len(pubKey) != ed25519.PublicKeySize || len(sigBytes) != ed25519.SignatureSize {
		return guard.NewCodedError("RELEASE_SIGNATURE_INVALID", "Invalid Ed25519 public key or signature length.")
	}
	domain := append([]byte("GRGRelease-v1\x00"), manifestBytes...)
	if !ed25519.Verify(ed25519.PublicKey(pubKey), domain, sigBytes) {
		return guard.NewCodedError("RELEASE_SIGNATURE_INVALID", "Ed25519 release signature verification failed.")
	}
	return nil
}
