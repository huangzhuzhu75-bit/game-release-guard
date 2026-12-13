package guard

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"os"
	"sort"
	"strings"
)

const (
	// RuleWinUnsignedPESACRisk is the audit finding ID for unsigned Windows PE binaries
	// that risk being hard-blocked at launch by Windows 11 Smart App Control (0x11C7).
	RuleWinUnsignedPESACRisk = "WIN_UNSIGNED_PE_SAC_RISK"

	// MaxAuthenticodeEvidencePaths bounds the evidence array emitted in findings so
	// large builds stay cleanly inside the 32 KiB MCP delivery frame budget.
	MaxAuthenticodeEvidencePaths = 64

	peMagic32              = 0x010B
	peMagic64              = 0x020B
	winCertTypePKCSSigned  = 0x0002
	maxWinCertTableEntries = 16
)

// PEBinaryTarget pairs a host file path with its build-relative POSIX path.
type PEBinaryTarget struct {
	FullPath string
	RelPath  string
}

// PEAuthenticodeResult describes the offline pure-byte PE Certificate Table inspection result.
type PEAuthenticodeResult struct {
	RelPath         string `json:"rel_path"`
	Format          string `json:"format,omitempty"`
	Signed          bool   `json:"signed"`
	Reason          string `json:"reason"`
	CertTableOffset uint32 `json:"cert_table_offset,omitempty"`
	CertTableSize   uint32 `json:"cert_table_size,omitempty"`
	CertRevision    uint16 `json:"cert_revision,omitempty"`
	CertType        uint16 `json:"cert_type,omitempty"`
}

// AuthenticodeSummary aggregates pure-byte PE Authenticode inspection across a build.
type AuthenticodeSummary struct {
	ScannedCount  int      `json:"scanned_count"`
	SignedCount   int      `json:"signed_count"`
	UnsignedCount int      `json:"unsigned_count"`
	SignedFiles   []string `json:"signed_files"`
	UnsignedFiles []string `json:"unsigned_files"`
}

func incompleteBinaryReadError(relLabel string) error {
	return NewError(fmt.Sprintf(
		"Inspection incomplete: cannot read Windows binary %q. Close the editor or check file access, then retry.",
		relLabel,
	))
}

// InspectPEAuthenticode inspects a Windows .exe or .dll using pure-byte PE header parsing
// (zero dependency on Windows signtool.exe). It checks the DOS header, PE signature, COFF
// header, Optional Header DataDirectory[4] (IMAGE_DIRECTORY_ENTRY_SECURITY), and
// WIN_CERTIFICATE PKCS#7 SignedData header sanity offline without online CA chain validation.
// If the file cannot be opened or read (e.g. OS lock), it returns an explicit
// "Inspection incomplete" GuardError rather than silently skipping.
func InspectPEAuthenticode(fullPath, relLabel string) (PEAuthenticodeResult, error) {
	if relLabel == "" {
		relLabel = fullPath
	}
	res := PEAuthenticodeResult{RelPath: relLabel}

	f, err := os.Open(fullPath)
	if err != nil {
		return res, incompleteBinaryReadError(relLabel)
	}
	defer f.Close()

	st, err := f.Stat()
	if err != nil || !st.Mode().IsRegular() {
		return res, incompleteBinaryReadError(relLabel)
	}
	fileSize := st.Size()

	readExact := func(off int64, n int) ([]byte, bool, error) {
		if off < 0 || n < 0 || off > fileSize || int64(n) > fileSize-off {
			return nil, false, nil
		}
		buf := make([]byte, n)
		got, rErr := f.ReadAt(buf, off)
		if rErr != nil || got != n {
			return nil, false, incompleteBinaryReadError(relLabel)
		}
		return buf, true, nil
	}

	if fileSize < 64 {
		// Still probe readability for non-empty tiny files so locked stubs fail closed.
		if fileSize > 0 {
			if _, _, err := readExact(0, int(fileSize)); err != nil {
				return res, err
			}
		}
		res.Reason = "file_too_small"
		return res, nil
	}

	dosHdr, ok, err := readExact(0, 64)
	if err != nil {
		return res, err
	}
	if !ok || dosHdr[0] != 'M' || dosHdr[1] != 'Z' {
		res.Reason = "not_pe_mz"
		return res, nil
	}

	eLFANew := int64(binary.LittleEndian.Uint32(dosHdr[0x3C:0x40]))
	if eLFANew < 0 || eLFANew+24 > fileSize {
		res.Reason = "truncated_pe_header"
		return res, nil
	}

	peCoff, ok, err := readExact(eLFANew, 24)
	if err != nil {
		return res, err
	}
	if !ok || !bytes.Equal(peCoff[0:4], []byte{'P', 'E', 0, 0}) {
		res.Reason = "invalid_pe_signature"
		return res, nil
	}

	optSize := int(binary.LittleEndian.Uint16(peCoff[20:22]))
	optOff := eLFANew + 24
	if optSize < 2 || optOff+int64(optSize) > fileSize {
		res.Reason = "truncated_optional_header"
		return res, nil
	}

	optHdr, ok, err := readExact(optOff, optSize)
	if err != nil {
		return res, err
	}
	if !ok {
		res.Reason = "truncated_optional_header"
		return res, nil
	}

	magic := binary.LittleEndian.Uint16(optHdr[0:2])
	var numDirOff, secDirOff, minOptSize int
	switch magic {
	case peMagic32:
		res.Format = "PE32"
		numDirOff = 92
		secDirOff = 128 // 96 + 4*8
		minOptSize = 136
	case peMagic64:
		res.Format = "PE32+"
		numDirOff = 108
		secDirOff = 144 // 112 + 4*8
		minOptSize = 152
	default:
		res.Reason = "unsupported_optional_header_magic"
		return res, nil
	}

	if optSize < minOptSize {
		res.Reason = "no_security_directory_slot"
		return res, nil
	}

	numRvaAndSizes := binary.LittleEndian.Uint32(optHdr[numDirOff : numDirOff+4])
	if numRvaAndSizes <= 4 {
		res.Reason = "no_security_directory"
		return res, nil
	}

	certTableOffset := binary.LittleEndian.Uint32(optHdr[secDirOff : secDirOff+4])
	certTableSize := binary.LittleEndian.Uint32(optHdr[secDirOff+4 : secDirOff+8])
	res.CertTableOffset = certTableOffset
	res.CertTableSize = certTableSize

	if certTableOffset == 0 && certTableSize == 0 {
		res.Reason = "unsigned_no_certificate_table"
		return res, nil
	}
	if certTableOffset == 0 || certTableSize < 8 {
		res.Reason = "invalid_certificate_table"
		return res, nil
	}

	tableStart := int64(certTableOffset)
	tableEnd := tableStart + int64(certTableSize)
	if tableStart < 0 || tableEnd > fileSize {
		res.Reason = "truncated_certificate_table"
		return res, nil
	}

	// Walk WIN_CERTIFICATE entries (8-byte aligned) inside the Certificate Table.
	pos := tableStart
	for entry := 0; entry < maxWinCertTableEntries && pos+8 <= tableEnd; entry++ {
		certHdr, ok, err := readExact(pos, 8)
		if err != nil {
			return res, err
		}
		if !ok {
			break
		}
		dwLength := binary.LittleEndian.Uint32(certHdr[0:4])
		wRevision := binary.LittleEndian.Uint16(certHdr[4:6])
		wCertType := binary.LittleEndian.Uint16(certHdr[6:8])
		if dwLength < 8 || pos+int64(dwLength) > tableEnd {
			break
		}
		if wCertType == winCertTypePKCSSigned {
			res.Signed = true
			res.CertRevision = wRevision
			res.CertType = wCertType
			res.Reason = "embedded_authenticode_pkcs7_present"
			return res, nil
		}
		aligned := (int64(dwLength) + 7) &^ 7
		if aligned <= 0 {
			break
		}
		pos += aligned
	}

	res.Reason = "invalid_win_certificate"
	return res, nil
}

func boundEvidencePaths(paths []string, kindLabel string) ([]string, bool) {
	if len(paths) <= MaxAuthenticodeEvidencePaths {
		out := make([]string, len(paths))
		copy(out, paths)
		return out, false
	}
	out := make([]string, 0, MaxAuthenticodeEvidencePaths+1)
	out = append(out, paths[:MaxAuthenticodeEvidencePaths]...)
	out = append(out, fmt.Sprintf("... (+%d more %s Windows PE binaries omitted)", len(paths)-MaxAuthenticodeEvidencePaths, kindLabel))
	return out, true
}

// AuditWindowsAuthenticode inspects all supplied Windows .exe and .dll targets and
// returns a Finding (nil if no .exe/.dll files exist) plus a structured summary.
func AuditWindowsAuthenticode(targets []PEBinaryTarget) (*Finding, AuthenticodeSummary, error) {
	summary := AuthenticodeSummary{
		SignedFiles:   []string{},
		UnsignedFiles: []string{},
	}
	if len(targets) == 0 {
		return nil, summary, nil
	}

	ordered := make([]PEBinaryTarget, len(targets))
	copy(ordered, targets)
	sort.Slice(ordered, func(i, j int) bool {
		return ordered[i].RelPath < ordered[j].RelPath
	})

	for _, t := range ordered {
		info, err := InspectPEAuthenticode(t.FullPath, t.RelPath)
		if err != nil {
			return nil, summary, err
		}
		summary.ScannedCount++
		if info.Signed {
			summary.SignedCount++
			summary.SignedFiles = append(summary.SignedFiles, t.RelPath)
		} else {
			summary.UnsignedCount++
			summary.UnsignedFiles = append(summary.UnsignedFiles, t.RelPath)
		}
	}

	if summary.UnsignedCount > 0 {
		ev, truncated := boundEvidencePaths(summary.UnsignedFiles, "unsigned")
		detail := fmt.Sprintf(
			"Found %d unsigned Windows PE binary(ies) out of %d scanned (.exe/.dll). "+
				"On clean Windows 11 installations with Smart App Control (SAC) enabled, unsigned Windows .exe or bundled .dll binaries can be hard-blocked at launch with error 0x11C7 with no per-app user whitelist option. "+
				"Apply for an Authenticode code-signing certificate 1 to 2 weeks before release and verify the signed build on a Windows 11 machine with SAC enabled. "+
				"Offline pure-byte inspection verifies embedded PE Certificate Table structure (DataDirectory[4] WIN_CERTIFICATE PKCS#7) only without online CA chain validation.",
			summary.UnsignedCount, summary.ScannedCount,
		)
		if truncated {
			detail += fmt.Sprintf(" Evidence list bounded to the first %d of %d unsigned binaries.", MaxAuthenticodeEvidencePaths, summary.UnsignedCount)
		}
		f := Finding{
			ID:       RuleWinUnsignedPESACRisk,
			Status:   "warn",
			Category: "signing",
			Title:    "Windows Authenticode & Smart App Control (0x11C7) check",
			Detail:   detail,
			Evidence: ev,
		}
		return &f, summary, nil
	}

	ev, truncated := boundEvidencePaths(summary.SignedFiles, "signed")
	detail := fmt.Sprintf(
		"All %d scanned Windows PE binary(ies) (.exe/.dll) contain a valid embedded Authenticode Certificate Table structure (DataDirectory[4] WIN_CERTIFICATE PKCS#7). "+
			"Offline pure-byte inspection verifies embedded signature structure only without online CA chain validation; still verify the signed build on a Windows 11 machine with Smart App Control (SAC) enabled.",
		summary.ScannedCount,
	)
	if truncated {
		detail += fmt.Sprintf(" Evidence list bounded to the first %d of %d signed binaries.", MaxAuthenticodeEvidencePaths, summary.ScannedCount)
	}
	f := Finding{
		ID:       RuleWinUnsignedPESACRisk,
		Status:   "pass",
		Category: "signing",
		Title:    "Windows Authenticode & Smart App Control (0x11C7) check",
		Detail:   detail,
		Evidence: ev,
	}
	return &f, summary, nil
}

// IsWindowsPEFilename reports whether a relative or base path has a Windows .exe or .dll suffix.
func IsWindowsPEFilename(name string) bool {
	lower := strings.ToLower(name)
	return strings.HasSuffix(lower, ".exe") || strings.HasSuffix(lower, ".dll")
}
