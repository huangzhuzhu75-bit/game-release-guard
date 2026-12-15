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
	RuleWinUnsignedPESACRisk  = "WIN_UNSIGNED_PE_SAC_RISK"
	RuleWinPESignatureUnknown = "WIN_PE_SIGNATURE_UNKNOWN"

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
	ScannedCount      int               `json:"scanned_count"`
	SignedCount       int               `json:"signed_count"`
	UnsignedCount     int               `json:"unsigned_count"`
	SignedFiles       []string          `json:"signed_files"`
	UnsignedFiles     []string          `json:"unsigned_files"`
	InvalidCount      int               `json:"invalid_count"`
	UnknownCount      int               `json:"unknown_count"`
	InvalidFiles      []string          `json:"invalid_files"`
	UnknownFiles      []string          `json:"unknown_files"`
	InspectionReasons map[string]string `json:"inspection_reasons,omitempty"`
}

func emptyAuthenticodeSummary() AuthenticodeSummary {
	return AuthenticodeSummary{
		SignedFiles: []string{}, UnsignedFiles: []string{},
		InvalidFiles: []string{}, UnknownFiles: []string{},
		InspectionReasons: make(map[string]string),
	}
}

func (s AuthenticodeSummary) Counts() map[string]any {
	return map[string]any{
		"scanned_count": s.ScannedCount, "signed_count": s.SignedCount, "unsigned_count": s.UnsignedCount,
		"invalid_count": s.InvalidCount, "unknown_count": s.UnknownCount,
	}
}

func (s AuthenticodeSummary) FirstEvidencePath() string {
	for _, files := range [][]string{s.UnsignedFiles, s.UnknownFiles, s.InvalidFiles, s.SignedFiles} {
		if len(files) > 0 {
			return files[0]
		}
	}
	return ""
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
// WIN_CERTIFICATE record headers. It does not verify the payload or certificate chain.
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
	if eLFANew < 64 || eLFANew+24 > fileSize {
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

	if numRvaAndSizes > uint32((optSize-numDirOff-4)/8) {
		res.Reason = "invalid_directory_count"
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
	if int64(certTableOffset) < optOff+int64(optSize) || certTableOffset%8 != 0 || certTableSize < 8 {
		res.Reason = "invalid_certificate_table"
		return res, nil
	}

	tableStart := int64(certTableOffset)
	tableEnd := tableStart + int64(certTableSize)
	if tableEnd > fileSize {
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
		aligned := (int64(dwLength) + 7) &^ 7
		if dwLength <= 8 || pos+aligned > tableEnd || (wRevision != 0x0100 && wRevision != 0x0200) {
			break
		}
		if wCertType == winCertTypePKCSSigned {
			res.CertRevision = wRevision
			res.CertType = wCertType
		}
		pos += aligned
	}
	if pos == tableEnd && res.CertType == winCertTypePKCSSigned {
		res.Signed = true
		res.Reason = "embedded_authenticode_pkcs7_present"
		return res, nil
	}

	res.Reason = "invalid_win_certificate"
	return res, nil
}

func boundEvidencePaths(paths []string, kindLabel string) []string {
	if len(paths) <= MaxAuthenticodeEvidencePaths {
		out := make([]string, len(paths))
		copy(out, paths)
		return out
	}
	out := make([]string, 0, MaxAuthenticodeEvidencePaths+1)
	out = append(out, paths[:MaxAuthenticodeEvidencePaths]...)
	out = append(out, fmt.Sprintf("... (+%d more %s files omitted)", len(paths)-MaxAuthenticodeEvidencePaths, kindLabel))
	return out
}

// AuditWindowsAuthenticode inspects all supplied Windows .exe and .dll targets and
// returns a Finding (nil if no .exe/.dll files exist) plus a structured summary.
func AuditWindowsAuthenticode(targets []PEBinaryTarget) (*Finding, AuthenticodeSummary, error) {
	summary := emptyAuthenticodeSummary()
	if len(targets) == 0 {
		return nil, summary, nil
	}

	ordered := make([]PEBinaryTarget, len(targets))
	copy(ordered, targets)
	sort.Slice(ordered, func(i, j int) bool {
		return ordered[i].RelPath < ordered[j].RelPath
	})

	reasons := make(map[string]bool)
	for _, t := range ordered {
		info, err := InspectPEAuthenticode(t.FullPath, t.RelPath)
		if err != nil {
			return nil, emptyAuthenticodeSummary(), err
		}
		summary.ScannedCount++
		switch info.Reason {
		case "embedded_authenticode_pkcs7_present":
			summary.SignedFiles = append(summary.SignedFiles, t.RelPath)
		case "unsigned_no_certificate_table":
			summary.UnsignedFiles = append(summary.UnsignedFiles, t.RelPath)
		default:
			reasons[info.Reason] = true
			summary.InspectionReasons[t.RelPath] = info.Reason
			switch info.Reason {
			case "file_too_small", "not_pe_mz", "invalid_pe_signature":
				summary.InvalidFiles = append(summary.InvalidFiles, t.RelPath)
			default:
				summary.UnknownFiles = append(summary.UnknownFiles, t.RelPath)
			}
		}
	}
	summary.SignedCount = len(summary.SignedFiles)
	summary.UnsignedCount = len(summary.UnsignedFiles)
	summary.InvalidCount = len(summary.InvalidFiles)
	summary.UnknownCount = len(summary.UnknownFiles)

	f := Finding{
		ID: RuleWinUnsignedPESACRisk, Category: "signing", Status: "warn",
		Title: "Windows embedded signature check",
	}
	paths := summary.UnsignedFiles
	kind := "unsigned"
	if summary.UnsignedCount > 0 {
		f.Detail = fmt.Sprintf("Found %d unsigned Windows PE file(s) with an empty Certificate Table directory. "+
			"Windows 11 Smart App Control may block launch (0x11C7). Allow 1 to 2 weeks to arrange code signing and test the release build.", summary.UnsignedCount)
	}
	if len(reasons) > 0 {
		// Preserve the existing warning ID for malformed certificate tables.
		if summary.UnsignedCount == 0 && !reasons["invalid_certificate_table"] && !reasons["truncated_certificate_table"] && !reasons["invalid_win_certificate"] {
			f.ID = RuleWinPESignatureUnknown
		}
		labels := make([]string, 0, len(reasons))
		for reason := range reasons {
			labels = append(labels, reason)
		}
		sort.Strings(labels)
		f.Detail += fmt.Sprintf(" Signature undetermined for %d invalid input(s) and %d inconclusive PE inspection(s) (%s). Check the files before release.",
			summary.InvalidCount, summary.UnknownCount, strings.Join(labels, ", "))
		kind = "flagged"
		paths = append(paths, summary.UnknownFiles...)
		paths = append(paths, summary.InvalidFiles...)
	}
	if summary.SignedCount == summary.ScannedCount {
		f.Status = "pass"
		f.Detail = fmt.Sprintf("Found a WIN_CERTIFICATE record marked as PKCS#7 in all %d scanned PE file(s).", summary.SignedCount)
		paths = summary.SignedFiles
		kind = "signed"
	}
	f.Detail = strings.TrimSpace(f.Detail) + " This offline check only inspects embedded table structure. Signature validity and certificate trust are unverified."
	f.Evidence = boundEvidencePaths(paths, kind)
	return &f, summary, nil
}

// IsWindowsPEFilename reports whether a relative or base path has a Windows .exe or .dll suffix.
func IsWindowsPEFilename(name string) bool {
	lower := strings.ToLower(name)
	return strings.HasSuffix(lower, ".exe") || strings.HasSuffix(lower, ".dll")
}
