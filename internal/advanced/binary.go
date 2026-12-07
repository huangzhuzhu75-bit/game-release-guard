package advanced

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

var (
	reImportName = regexp.MustCompile(`^[A-Za-z0-9_.+-]{1,255}$`)
	reBinPrivKey = regexp.MustCompile(`-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----`)
	reBinSecret  = regexp.MustCompile(`(?i)(?:api[_-]?key|client[_-]?secret|password|access[_-]?token)\s*[:=]\s*["']?[A-Za-z0-9_+/=-]{8,}`)
)

type peSec struct {
	rva     uint32
	rawPos  uint32
	rawSize uint32
}

// PEInfo parses bounded PE/PE32+ headers, CLR/BSJB metadata, imports, exports, and debug directory
// without ever loading or executing the binary.
func PEInfo(path string) (map[string]any, error) {
	safe, err := guard.SafePath(path)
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
	size := st.Size()

	at := func(off int64, n int) ([]byte, error) {
		if off < 0 || n < 0 || n > 65536 || off+int64(n) > size {
			return nil, guard.NewError("Malformed/truncated PE bounds.")
		}
		buf := make([]byte, n)
		if _, err := f.ReadAt(buf, off); err != nil {
			return nil, guard.NewError("Binary changed during inspection.")
		}
		return buf, nil
	}
	u16 := func(off int64) (uint16, error) {
		b, err := at(off, 2)
		if err != nil {
			return 0, err
		}
		return binary.LittleEndian.Uint16(b), nil
	}
	u32 := func(off int64) (uint32, error) {
		b, err := at(off, 4)
		if err != nil {
			return 0, err
		}
		return binary.LittleEndian.Uint32(b), nil
	}

	mz, err := at(0, 2)
	if err != nil || string(mz) != "MZ" {
		return nil, guard.NewError("Not a PE executable.")
	}
	peOff32, err := u32(0x3C)
	if err != nil {
		return nil, err
	}
	peOff := int64(peOff32)
	sig, err := at(peOff, 4)
	if err != nil || !bytes.Equal(sig, []byte{'P', 'E', 0, 0}) {
		return nil, guard.NewError("Invalid PE signature.")
	}
	machine, err := u16(peOff + 4)
	if err != nil {
		return nil, err
	}
	sections, err := u16(peOff + 6)
	if err != nil {
		return nil, err
	}
	optSize, err := u16(peOff + 20)
	if err != nil {
		return nil, err
	}
	optOff := peOff + 24
	if sections < 1 || sections > 96 || optSize < 96 {
		return nil, guard.NewError("Invalid PE section/optional header count.")
	}
	magic, err := u16(optOff)
	if err != nil || (magic != 0x10B && magic != 0x20B) {
		return nil, guard.NewError("Unsupported PE optional header.")
	}
	dataOff := int64(96)
	formatName := "PE32"
	if magic == 0x20B {
		dataOff = 112
		formatName = "PE32+"
	}
	if int64(optSize) < dataOff {
		return nil, guard.NewError("Truncated optional header.")
	}
	dirCount, err := u32(optOff + dataOff - 4)
	if err != nil {
		return nil, err
	}
	if uint64(dirCount) > uint64(int64(optSize)-dataOff)/8 {
		return nil, guard.NewError("Invalid PE data directory count.")
	}
	nDirs := int(dirCount)
	if nDirs > 16 {
		nDirs = 16
	}
	dirs := make([][2]uint32, nDirs)
	for i := 0; i < nDirs; i++ {
		b, err := at(optOff+dataOff+int64(i)*8, 8)
		if err != nil {
			return nil, err
		}
		dirs[i] = [2]uint32{binary.LittleEndian.Uint32(b[0:4]), binary.LittleEndian.Uint32(b[4:8])}
	}
	table := make([]peSec, 0, sections)
	for i := 0; i < int(sections); i++ {
		hdr, err := at(optOff+int64(optSize)+int64(i)*40, 40)
		if err != nil {
			return nil, err
		}
		rva := binary.LittleEndian.Uint32(hdr[12:16])
		rawSize := binary.LittleEndian.Uint32(hdr[16:20])
		rawPos := binary.LittleEndian.Uint32(hdr[20:24])
		if rawSize > 0 && int64(rawPos)+int64(rawSize) > size {
			return nil, guard.NewError("PE section extends beyond file.")
		}
		table = append(table, peSec{rva: rva, rawPos: rawPos, rawSize: rawSize})
	}
	locate := func(rva, length uint32) (int64, error) {
		for _, s := range table {
			if s.rva <= rva && uint64(rva)+uint64(length) <= uint64(s.rva)+uint64(s.rawSize) {
				return int64(s.rawPos) + int64(rva-s.rva), nil
			}
		}
		return 0, guard.NewError("PE directory has no backed section.")
	}
	dirAt := func(idx int) (uint32, uint32) {
		if idx < len(dirs) {
			return dirs[idx][0], dirs[idx][1]
		}
		return 0, 0
	}
	readCString := func(rva uint32) (string, error) {
		var out []byte
		for i := uint32(0); i < 256; i++ {
			pos, err := locate(rva+i, 1)
			if err != nil {
				return "", err
			}
			b, err := at(pos, 1)
			if err != nil {
				return "", err
			}
			if b[0] == 0 {
				return string(out), nil
			}
			if b[0] > 127 {
				return "", guard.NewError("Non-ASCII PE import name.")
			}
			out = append(out, b[0])
		}
		return "", guard.NewError("Unterminated PE import name.")
	}

	cliRVA, cliSize := dirAt(14)
	managed := cliRVA != 0
	if managed {
		if cliSize < 0x48 {
			return nil, guard.NewError("Truncated CLR header.")
		}
		cliPos, err := locate(cliRVA, 0x48)
		if err != nil {
			return nil, err
		}
		metaBuf, err := at(cliPos+8, 8)
		if err != nil {
			return nil, err
		}
		metaRVA := binary.LittleEndian.Uint32(metaBuf[0:4])
		metaSize := binary.LittleEndian.Uint32(metaBuf[4:8])
		if metaSize < 16 {
			return nil, guard.NewError("Invalid CLR metadata signature.")
		}
		metaPos, err := locate(metaRVA, 16)
		if err != nil {
			return nil, err
		}
		bsjb, err := at(metaPos, 4)
		if err != nil || string(bsjb) != "BSJB" {
			return nil, guard.NewError("Invalid CLR metadata signature.")
		}
	}

	impRVA, impSize := dirAt(1)
	depSet := map[string]bool{}
	if impRVA != 0 {
		limit := int(impSize / 20)
		if limit > 4096 {
			limit = 4096
		}
		zero20 := make([]byte, 20)
		terminated := false
		for i := 0; i < limit; i++ {
			pos, err := locate(impRVA+uint32(i*20), 20)
			if err != nil {
				return nil, err
			}
			desc, err := at(pos, 20)
			if err != nil {
				return nil, err
			}
			if bytes.Equal(desc, zero20) {
				terminated = true
				break
			}
			nameRVA := binary.LittleEndian.Uint32(desc[12:16])
			name, err := readCString(nameRVA)
			if err != nil || !reImportName.MatchString(name) {
				return nil, guard.NewError("Invalid PE import basename.")
			}
			depSet[name] = true
		}
		if !terminated {
			return nil, guard.NewError("Unterminated/oversized PE import table.")
		}
	}
	deps := make([]string, 0, len(depSet))
	for k := range depSet {
		deps = append(deps, k)
	}
	sort.Strings(deps)

	expRVA, expSize := dirAt(0)
	var exportNames uint32
	if expRVA != 0 && expSize >= 40 {
		if pos, err := locate(expRVA, 40); err == nil {
			if n, err := u32(pos + 24); err == nil {
				exportNames = n
			}
		}
	}
	dbgRVA, dbgSize := dirAt(6)
	return map[string]any{
		"machine":                 fmt.Sprintf("0x%x", machine),
		"format":                  formatName,
		"managed":                 managed,
		"dependencies":            deps,
		"export_name_count":       exportNames,
		"debug_directory_present": dbgRVA != 0 && dbgSize != 0,
		"bytes":                   size,
	}, nil
}

func literalCandidates(path string) []map[string]any {
	f, err := os.Open(path)
	if err != nil {
		return nil
	}
	defer f.Close()
	buf := make([]byte, 65536)
	var carry []byte
	var off int64
	seen := map[string]bool{}
	var out []map[string]any
	rules := []struct {
		name string
		re   *regexp.Regexp
	}{
		{"PRIVATE_KEY_HEADER", reBinPrivKey},
		{"SECRET_ASSIGNMENT", reBinSecret},
	}
	for {
		n, err := f.Read(buf)
		if n > 0 {
			chunk := append(append([]byte(nil), carry...), buf[:n]...)
			for _, r := range rules {
				for _, loc := range r.re.FindAllIndex(chunk, -1) {
					pos := off - int64(len(carry)) + int64(loc[0])
					key := fmt.Sprintf("%s:%d", r.name, pos)
					if !seen[key] {
						seen[key] = true
						out = append(out, map[string]any{"rule": r.name, "byte_offset": pos})
					}
					if len(out) >= 100 {
						return out
					}
				}
			}
			off += int64(n)
			if len(chunk) > 512 {
				carry = append([]byte(nil), chunk[len(chunk)-512:]...)
			} else {
				carry = chunk
			}
		}
		if err == io.EOF || err != nil {
			break
		}
	}
	return out
}

// UnityInspect performs read-only PE, metadata, and private-symbol inspection of a Unity Windows build.
func UnityInspect(p *guard.Project, buildDir string) (map[string]any, error) {
	if p.Engine != "unity" {
		return nil, guard.NewError("Unity metadata inspection requires a Unity project.")
	}
	b, err := guard.SafePath(buildDir)
	if err != nil {
		return nil, err
	}
	if err := guard.RequireDisjoint(p.Root, b, "Build and project directories must be disjoint."); err != nil {
		return nil, err
	}
	if fi, err := os.Stat(b); err != nil || !fi.IsDir() {
		return nil, guard.NewError("Packaged build directory is missing.")
	}
	paths, err := guard.WalkFiles(b, nil)
	if err != nil {
		return nil, err
	}
	findings := []map[string]any{
		makeFinding("METADATA_PROTECTOR", "configuration", "NOT_VERIFIED",
			"No metadata encryption provider approved for this exact Unity version. Engine/loader patches are not performed.", nil),
	}
	foundMeta := false
	plainMeta := false
	var metaVer uint32
	managedCount := 0
	binSecretHits := 0
	symMapLeaks := 0
	hygieneLeaks := 0
	var extraHygiene []map[string]any
	for _, fp := range paths {
		rel, _ := filepath.Rel(b, fp)
		rel = filepath.ToSlash(rel)
		ext := strings.ToLower(filepath.Ext(rel))
		base := strings.ToLower(filepath.Base(rel))
		if ext == ".exe" || ext == ".dll" {
			info, err := PEInfo(fp)
			if err != nil {
				findings = append(findings, makeFinding("PE_STRUCTURE", "artifact", "FAIL",
					"Invalid/truncated executable or DLL; do not delete dependencies to hide it.", []string{rel}))
				continue
			}
			sha, _ := guard.FileDigest(fp)
			ev := map[string]any{"path": rel, "sha256": sha}
			for k, v := range info {
				ev[k] = v
			}
			kind := "NATIVE_MODULE"
			if info["managed"] == true {
				kind = "MANAGED_MODULE"
				managedCount++
			}
			findings = append(findings, makeFinding(kind, "artifact", "REVIEW",
				"Managed code exposes IL; native code remains reversible. Import names are dependencies, not a deletion list.",
				[]map[string]any{ev}))
			if cands := literalCandidates(fp); len(cands) > 0 {
				binSecretHits += len(cands)
				var cEv []map[string]any
				for _, c := range cands {
					cEv = append(cEv, map[string]any{"path": rel, "rule": c["rule"], "byte_offset": c["byte_offset"]})
				}
				findings = append(findings, makeFinding("BINARY_SECRET_CANDIDATE", "artifact", "REVIEW",
					"Potential sensitive literals; confirm locally, never copy values to reports.", cEv))
			}
		}
		if base == "global-metadata.dat" {
			foundMeta = true
			hdr := make([]byte, 8)
			f, err := os.Open(fp)
			n := 0
			if err == nil {
				n, _ = f.Read(hdr)
				_ = f.Close()
			}
			plain := n == 8 && bytes.Equal(hdr[:4], []byte{0xAF, 0x1B, 0xB1, 0xFA})
			sha, _ := guard.FileDigest(fp)
			var hdrVer any = nil
			st := "NOT_VERIFIED"
			detail := "Unknown/missing metadata header is not proof of encryption; it may be corrupted or a different layout."
			if plain {
				plainMeta = true
				st = "REVIEW"
				metaVer = binary.LittleEndian.Uint32(hdr[4:8])
				hdrVer = metaVer
				detail = "Standard metadata header visible; metadata is not encrypted."
			}
			findings = append(findings, makeFinding("IL2CPP_METADATA", "artifact", st, detail,
				[]map[string]any{{"path": rel, "sha256": sha, "header_version": hdrVer}}))
		}
		isSym := guard.IsPrivateSymbol(rel)
		if isSym {
			symMapLeaks++
			findings = append(findings, makeFinding("PRIVATE_SYMBOL", "artifact", "FAIL",
				"Separate debug symbols into private storage using stage; retain crash diagnostics.", []string{rel}))
		}
		if hKind := guard.ClassifyBuildHygiene(rel, fp); hKind != "" {
			hygieneLeaks++
			if hKind == "sourcemap" || hKind == "inline_sourcemap" {
				symMapLeaks++
			}
			if !isSym {
				extraHygiene = append(extraHygiene, map[string]any{"path": rel, "kind": hKind})
			}
		}
	}
	if len(extraHygiene) > 0 {
		findings = append(findings, makeFinding("RELEASE_HYGIENE_LEAK", "artifact", "FAIL",
			"Packaged build contains leaked source maps, inline maps, .env, .git, or private key files; exclude before release.", extraHygiene))
	}
	if !foundMeta {
		findings = append(findings, makeFinding("IL2CPP_METADATA", "artifact", "NOT_VERIFIED",
			"Metadata file not found. Absence does not establish protection.", nil))
	}
	findings = append(findings, makeFinding("NATIVE_RUNTIME", "runtime", "NOT_VERIFIED",
		"Verify plugin loads, saves, reflection, RPC and exact distributed game. No modules modified.", nil))
	metaDetail := "not_found"
	containerStatus := "not_detected"
	switch {
	case managedCount > 0:
		metaDetail = "managed_clr_bsjb"
		containerStatus = "managed_unencrypted"
	case foundMeta && plainMeta:
		metaDetail = fmt.Sprintf("il2cpp_metadata_v%d", metaVer)
		containerStatus = "metadata_header_visible"
	case foundMeta:
		metaDetail = "il2cpp_metadata_unknown"
		containerStatus = "unverified_metadata_layout"
	}
	out := makeResult(p.Engine, p.Version, findings)
	out["recon_exposure"] = guard.NewReconExposure(
		managedCount, (foundMeta && plainMeta) || managedCount > 0, metaDetail,
		symMapLeaks, hygieneLeaks, binSecretHits, containerStatus,
		"Static PE and IL2CPP header inspection only; Unity 6 metadata v108 and runtime behavior require dedicated verification.",
	)
	return out, nil
}
