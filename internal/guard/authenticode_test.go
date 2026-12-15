package guard_test

import (
	"encoding/binary"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

// makeSyntheticPE builds a minimal, purely synthetic PE32 or PE32+ byte buffer
// for testing DataDirectory[4] / WIN_CERTIFICATE parsing without any real
// certificates, keys, or executable code.
func makeSyntheticPE(pe64 bool, certMode string) []byte {
	const peOff = 0x80
	var optSize int
	var magic uint16
	var numDirOff int
	var secDirOff int
	if pe64 {
		magic = 0x020B
		optSize = 240
		numDirOff = 108
		secDirOff = 144 // 112 + 4*8
	} else {
		magic = 0x010B
		optSize = 224
		numDirOff = 92
		secDirOff = 128 // 96 + 4*8
	}

	hdrEnd := peOff + 24 + optSize
	// Align certificate table start to 8 bytes.
	certOff := (hdrEnd + 7) &^ 7
	buf := make([]byte, certOff)

	// DOS header: MZ + e_lfanew
	buf[0] = 'M'
	buf[1] = 'Z'
	binary.LittleEndian.PutUint32(buf[0x3C:0x40], uint32(peOff))

	// PE signature + COFF header
	copy(buf[peOff:peOff+4], []byte{'P', 'E', 0, 0})
	binary.LittleEndian.PutUint16(buf[peOff+20:peOff+22], uint16(optSize))

	// Optional header
	opt := buf[peOff+24 : peOff+24+optSize]
	binary.LittleEndian.PutUint16(opt[0:2], magic)
	binary.LittleEndian.PutUint32(opt[numDirOff:numDirOff+4], 16)

	switch certMode {
	case "unsigned":
		// DataDirectory[4] stays 0, 0
	case "signed":
		// Purely synthetic WIN_CERTIFICATE struct: dwLength=32, wRevision=0x0200, wCertificateType=0x0002 (PKCS#7)
		// followed by synthetic zero/pattern placeholder bytes (NOT a real certificate).
		cert := make([]byte, 32)
		binary.LittleEndian.PutUint32(cert[0:4], uint32(len(cert)))
		binary.LittleEndian.PutUint16(cert[4:6], 0x0200)
		binary.LittleEndian.PutUint16(cert[6:8], 0x0002)
		copy(cert[8:], []byte("SYNTHETIC-PLACEHOLDER-00"))
		binary.LittleEndian.PutUint32(opt[secDirOff:secDirOff+4], uint32(certOff))
		binary.LittleEndian.PutUint32(opt[secDirOff+4:secDirOff+8], uint32(len(cert)))
		buf = append(buf, cert...)
	case "truncated":
		// Points past EOF (out-of-bounds DataDirectory[4]).
		binary.LittleEndian.PutUint32(opt[secDirOff:secDirOff+4], uint32(certOff))
		binary.LittleEndian.PutUint32(opt[secDirOff+4:secDirOff+8], 4096)
		buf = append(buf, make([]byte, 16)...)
	case "wrong_cert_type":
		cert := make([]byte, 24)
		binary.LittleEndian.PutUint32(cert[0:4], uint32(len(cert)))
		binary.LittleEndian.PutUint16(cert[4:6], 0x0200)
		binary.LittleEndian.PutUint16(cert[6:8], 0x0001) // X.509, not PKCS#7 0x0002
		binary.LittleEndian.PutUint32(opt[secDirOff:secDirOff+4], uint32(certOff))
		binary.LittleEndian.PutUint32(opt[secDirOff+4:secDirOff+8], uint32(len(cert)))
		buf = append(buf, cert...)
	}
	return buf
}

func TestInspectPEAuthenticodeFormatsAndEdgeCases(t *testing.T) {
	tmp := t.TempDir()

	cases := []struct {
		name       string
		data       []byte
		wantSigned bool
		wantFormat string
		wantReason string
	}{
		{"unsigned_pe32.exe", makeSyntheticPE(false, "unsigned"), false, "PE32", "unsigned_no_certificate_table"},
		{"unsigned_pe64.dll", makeSyntheticPE(true, "unsigned"), false, "PE32+", "unsigned_no_certificate_table"},
		{"signed_pe32.exe", makeSyntheticPE(false, "signed"), true, "PE32", "embedded_authenticode_pkcs7_present"},
		{"signed_pe64.dll", makeSyntheticPE(true, "signed"), true, "PE32+", "embedded_authenticode_pkcs7_present"},
		{"truncated_cert.exe", makeSyntheticPE(true, "truncated"), false, "PE32+", "truncated_certificate_table"},
		{"wrong_type.dll", makeSyntheticPE(true, "wrong_cert_type"), false, "PE32+", "invalid_win_certificate"},
		{"not_pe.exe", []byte("NOT-A-PE-BINARY-AT-ALL" + strings.Repeat("A", 64)), false, "", "not_pe_mz"},
	}

	for _, tc := range cases {
		p := filepath.Join(tmp, tc.name)
		if err := os.WriteFile(p, tc.data, 0o644); err != nil {
			t.Fatal(err)
		}
		res, err := guard.InspectPEAuthenticode(p, tc.name)
		if err != nil {
			t.Fatalf("%s unexpected error: %v", tc.name, err)
		}
		if res.Signed != tc.wantSigned || res.Format != tc.wantFormat || res.Reason != tc.wantReason {
			t.Fatalf("%s: got %+v, want signed=%v format=%q reason=%q", tc.name, res, tc.wantSigned, tc.wantFormat, tc.wantReason)
		}
	}
}

func TestAuditWindowsAuthenticodeIntegrationAnd64PathCap(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	uproj := filepath.Join(tmp, "unity6")
	_ = os.MkdirAll(filepath.Join(uproj, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(uproj, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(uproj, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	proj, err := guard.DetectProject(uproj)
	if err != nil {
		t.Fatal(err)
	}

	findByID := func(rep map[string]any, id string) *guard.Finding {
		for _, f := range rep["findings"].([]guard.Finding) {
			if f.ID == id {
				cp := f
				return &cp
			}
		}
		return nil
	}

	// 1. Unsigned PE32 + PE32+ build -> WIN_UNSIGNED_PE_SAC_RISK warn (not blocked by default)
	unsignedBuild := filepath.Join(tmp, "build_unsigned")
	_ = os.MkdirAll(filepath.Join(unsignedBuild, "Game_Data", "il2cpp_data", "Metadata"), 0o755)
	_ = os.WriteFile(filepath.Join(unsignedBuild, "Game.exe"), makeSyntheticPE(true, "unsigned"), 0o644)
	_ = os.WriteFile(filepath.Join(unsignedBuild, "GameAssembly.dll"), makeSyntheticPE(false, "unsigned"), 0o644)
	_ = os.WriteFile(filepath.Join(unsignedBuild, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), []byte("meta"), 0o644)

	repUnsigned, err := guard.Audit(proj, unsignedBuild)
	if err != nil {
		t.Fatal(err)
	}
	if repUnsigned["automated_gate"] != "no_detected_blocker" {
		t.Fatalf("expected non-blocking default gate for unsigned warn, got %#v", repUnsigned["automated_gate"])
	}
	fUnsigned := findByID(repUnsigned, guard.RuleWinUnsignedPESACRisk)
	if fUnsigned == nil || fUnsigned.Status != "warn" {
		t.Fatalf("expected WIN_UNSIGNED_PE_SAC_RISK warn, got %#v", fUnsigned)
	}
	if !strings.Contains(fUnsigned.Detail, "0x11C7") || !strings.Contains(fUnsigned.Detail, "1 to 2 weeks") {
		t.Fatalf("missing SAC 0x11C7 / 1 to 2 weeks guidance in detail: %s", fUnsigned.Detail)
	}

	// 2. All signed synthetic PE build -> WIN_UNSIGNED_PE_SAC_RISK pass (0 warnings)
	signedBuild := filepath.Join(tmp, "build_signed")
	_ = os.MkdirAll(filepath.Join(signedBuild, "Game_Data", "il2cpp_data", "Metadata"), 0o755)
	_ = os.WriteFile(filepath.Join(signedBuild, "Game.exe"), makeSyntheticPE(true, "signed"), 0o644)
	_ = os.WriteFile(filepath.Join(signedBuild, "GameAssembly.dll"), makeSyntheticPE(true, "signed"), 0o644)
	_ = os.WriteFile(filepath.Join(signedBuild, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), []byte("meta"), 0o644)

	repSigned, err := guard.Audit(proj, signedBuild)
	if err != nil {
		t.Fatal(err)
	}
	fSigned := findByID(repSigned, guard.RuleWinUnsignedPESACRisk)
	if fSigned == nil || fSigned.Status != "pass" {
		t.Fatalf("expected WIN_UNSIGNED_PE_SAC_RISK pass on signed build, got %#v", fSigned)
	}

	// 3. Truncated DataDirectory[4] build -> WIN_UNSIGNED_PE_SAC_RISK warn
	truncBuild := filepath.Join(tmp, "build_trunc")
	_ = os.MkdirAll(truncBuild, 0o755)
	_ = os.WriteFile(filepath.Join(truncBuild, "Game.exe"), makeSyntheticPE(true, "truncated"), 0o644)
	repTrunc, err := guard.Audit(proj, truncBuild)
	if err != nil {
		t.Fatal(err)
	}
	fTrunc := findByID(repTrunc, guard.RuleWinUnsignedPESACRisk)
	if fTrunc == nil || fTrunc.Status != "warn" {
		t.Fatalf("expected WIN_UNSIGNED_PE_SAC_RISK warn on truncated cert table, got %#v", fTrunc)
	}

	// 4. Non-PE build (Linux/Web only, zero .exe/.dll) -> 0 false positives
	nonPEBuild := filepath.Join(tmp, "build_non_pe")
	_ = os.MkdirAll(nonPEBuild, 0o755)
	_ = os.WriteFile(filepath.Join(nonPEBuild, "Game.x86_64"), []byte("\x7fELF"), 0o644)
	_ = os.WriteFile(filepath.Join(nonPEBuild, "index.html"), []byte("<html></html>"), 0o644)
	repNonPE, err := guard.Audit(proj, nonPEBuild)
	if err != nil {
		t.Fatal(err)
	}
	if f := findByID(repNonPE, guard.RuleWinUnsignedPESACRisk); f != nil {
		t.Fatalf("expected zero WIN_UNSIGNED_PE_SAC_RISK findings on non-PE build, got %#v", f)
	}

	// 5. 64-path cap when > 64 unsigned DLLs exist
	manyDir := filepath.Join(tmp, "many_dlls")
	_ = os.MkdirAll(manyDir, 0o755)
	var targets []guard.PEBinaryTarget
	unsignedBytes := makeSyntheticPE(true, "unsigned")
	for i := 0; i < 70; i++ {
		name := fmt.Sprintf("plug_%03d.dll", i)
		full := filepath.Join(manyDir, name)
		_ = os.WriteFile(full, unsignedBytes, 0o644)
		targets = append(targets, guard.PEBinaryTarget{FullPath: full, RelPath: name})
	}
	fMany, sumMany, err := guard.AuditWindowsAuthenticode(targets)
	if err != nil {
		t.Fatal(err)
	}
	if sumMany.ScannedCount != 70 || sumMany.UnsignedCount != 70 {
		t.Fatalf("unexpected summary for 70 DLLs: %+v", sumMany)
	}
	ev := fMany.Evidence.([]string)
	if len(ev) != guard.MaxAuthenticodeEvidencePaths+1 || !strings.Contains(ev[len(ev)-1], "+6 more unsigned") {
		t.Fatalf("expected evidence capped at 64 + summary line, got len=%d last=%q", len(ev), ev[len(ev)-1])
	}
}

func TestAuthenticodeUncertainInputs(t *testing.T) {
	dir := t.TempDir()
	emptyCert := makeSyntheticPE(true, "signed")
	binary.LittleEndian.PutUint32(emptyCert[len(emptyCert)-32:], 8)
	badDirs := makeSyntheticPE(true, "unsigned")
	binary.LittleEndian.PutUint32(badDirs[0x80+24+108:], 17)
	noDir := makeSyntheticPE(false, "unsigned")
	binary.LittleEndian.PutUint32(noDir[0x80+24+92:], 4)
	cases := []struct {
		name         string
		data         []byte
		kind, reason string
	}{
		{"Game.exe", []byte("NOT AN EXECUTABLE"), "invalid", "file_too_small"},
		{"Text.dll", make([]byte, 80), "invalid", "not_pe_mz"},
		{"Header.exe", makeSyntheticPE(false, "unsigned")[:100], "unknown", "truncated_pe_header"},
		{"NoDir.dll", noDir, "unknown", "no_security_directory"},
		{"BadDirs.exe", badDirs, "unknown", "invalid_directory_count"},
		{"Short.dll", makeSyntheticPE(true, "truncated"), "unknown", "truncated_certificate_table"},
		{"Wrong.exe", makeSyntheticPE(false, "wrong_cert_type"), "unknown", "invalid_win_certificate"},
		{"Empty.dll", emptyCert, "unknown", "invalid_win_certificate"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			path := filepath.Join(dir, tc.name)
			if err := os.WriteFile(path, tc.data, 0o600); err != nil {
				t.Fatal(err)
			}
			finding, summary, err := guard.AuditWindowsAuthenticode([]guard.PEBinaryTarget{{FullPath: path, RelPath: tc.name}})
			if err != nil {
				t.Fatal(err)
			}
			if summary.ScannedCount != 1 || summary.SignedCount != 0 || summary.UnsignedCount != 0 || len(summary.SignedFiles)+len(summary.UnsignedFiles) != 0 {
				t.Fatalf("invalid or inconclusive input classified as signed or unsigned: %+v", summary)
			}
			if finding == nil || finding.Status != "warn" || !strings.Contains(finding.Detail, tc.reason) {
				t.Fatalf("missing reason for manual review: %+v", finding)
			}
			if tc.kind == "invalid" && finding.ID == guard.RuleWinUnsignedPESACRisk {
				t.Fatalf("non-PE triggered SAC risk: %+v", finding)
			}
			raw, err := json.Marshal(summary)
			if err != nil {
				t.Fatal(err)
			}
			var counts map[string]any
			if err := json.Unmarshal(raw, &counts); err != nil || counts[tc.kind+"_count"] != float64(1) {
				t.Fatalf("missing %s count: %s (%v)", tc.kind, raw, err)
			}
		})
	}
}
