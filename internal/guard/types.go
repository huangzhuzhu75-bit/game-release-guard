// Package guard provides zero-dependency core project detection, safe path
// handling, cooperative host locking, INI patching, planning, auditing, and
// transactional apply/rollback for Game Release Guard.
package guard

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const (
	Version        = "0.5.0-go-rc1"
	StateDir       = ".steam-release-guard"
	PackagingSec   = "/Script/UnrealEd.ProjectPackagingSettings"
	CryptoSec      = "/Script/CryptoKeys.CryptoKeysSettings"
	UnityAdapterCS = "Assets/SteamReleaseGuard/Editor/SteamReleaseGuardBuild.cs"
	UnityAsmdef    = "Assets/SteamReleaseGuard/Editor/SteamReleaseGuard.Editor.asmdef"
	StageMarker    = ".srg-stage.json"
)

// GuardError is a safe, user-facing error whose message never contains secrets.
type GuardError struct {
	Code    string
	Message string
}

func (e *GuardError) Error() string { return e.Message }

func NewError(msg string) *GuardError {
	return &GuardError{Code: "GUARD_ERROR", Message: msg}
}

func NewCodedError(code, msg string) *GuardError {
	return &GuardError{Code: code, Message: msg}
}

func AsGuardError(err error) (*GuardError, bool) {
	var ge *GuardError
	if errors.As(err, &ge) {
		return ge, true
	}
	return nil, false
}

// Project describes a detected Unity 6 or Unreal Engine 5.x project.
type Project struct {
	Root       string `json:"root"`
	Engine     string `json:"engine"`
	Version    string `json:"version"`
	Descriptor string `json:"descriptor"`
}

// Change describes one planned file write.
type Change struct {
	Path         string  `json:"path"`
	Data         []byte  `json:"-"`
	Purpose      string  `json:"purpose"`
	BeforeSHA256 *string `json:"before_sha256"`
}

// Finding describes one audit check result.
type Finding struct {
	ID       string `json:"id"`
	Status   string `json:"status"`
	Category string `json:"category"`
	Title    string `json:"title"`
	Detail   string `json:"detail"`
	Evidence any    `json:"evidence"`
}

func UTCNow() string {
	return time.Now().UTC().Format(time.RFC3339)
}

func RandomHex(nBytes int) string {
	b := make([]byte, nBytes)
	if _, err := rand.Read(b); err != nil {
		panic(fmt.Sprintf("crypto/rand failed: %v", err))
	}
	return hex.EncodeToString(b)
}

func DigestBytes(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

func FileDigest(path string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.CopyBuffer(h, f, make([]byte, 1024*1024)); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// AtomicWrite writes data to a temporary sibling file, fsyncs it, and renames it into place.
func AtomicWrite(path string, data []byte) error {
	if err := RejectLinkedChain(path); err != nil {
		return NewError("Write path must not contain symlinks or junctions.")
	}
	abs, err := AbsolutePath(path)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(abs), 0o755); err != nil {
		return err
	}
	tmp := abs + ".srg-" + RandomHex(8) + ".tmp"
	f, err := os.OpenFile(tmp, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
	if err != nil {
		return err
	}
	ok := false
	defer func() {
		if !ok {
			_ = os.Remove(tmp)
		}
	}()
	if _, err := f.Write(data); err != nil {
		_ = f.Close()
		return err
	}
	if err := f.Sync(); err != nil {
		_ = f.Close()
		return err
	}
	if err := f.Close(); err != nil {
		return err
	}
	if err := os.Rename(tmp, abs); err != nil {
		return err
	}
	ok = true
	return nil
}

// WriteJSON writes formatted JSON atomically.
func WriteJSON(path string, v any) error {
	b, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	return AtomicWrite(path, append(b, '\n'))
}

// SealMap computes a canonical SHA-256 over a JSON map (excluding integrity_sha256)
// and stores it in m["integrity_sha256"].
func SealMap(m map[string]any) (map[string]any, error) {
	cp := make(map[string]any, len(m))
	for k, v := range m {
		if k != "integrity_sha256" {
			cp[k] = v
		}
	}
	// encoding/json sorts map keys lexicographically, matching Python's sort_keys=True.
	raw, err := json.Marshal(cp)
	if err != nil {
		return nil, err
	}
	m["integrity_sha256"] = DigestBytes(raw)
	return m, nil
}

// VerifyJournal loads and verifies a schema-2 sealed JSON journal.
func VerifyJournal(path, expectedOp string) (map[string]any, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, NewError("Transaction journal integrity/schema check failed. Preserve it for manual recovery.")
	}
	var m map[string]any
	if err := json.Unmarshal(raw, &m); err != nil {
		return nil, NewError("Transaction journal integrity/schema check failed. Preserve it for manual recovery.")
	}
	schema, ok := m["schema"].(float64)
	if !ok || int(schema) != 2 {
		return nil, NewError("Transaction journal integrity/schema check failed. Preserve it for manual recovery.")
	}
	if op, _ := m["operation"].(string); op != expectedOp {
		return nil, NewError("Transaction journal integrity/schema check failed. Preserve it for manual recovery.")
	}
	expected, _ := m["integrity_sha256"].(string)
	if len(expected) != 64 {
		return nil, NewError("Transaction journal integrity/schema check failed. Preserve it for manual recovery.")
	}
	check := make(map[string]any, len(m))
	for k, v := range m {
		if k != "integrity_sha256" {
			check[k] = v
		}
	}
	canon, err := json.Marshal(check)
	if err != nil || !strings.EqualFold(DigestBytes(canon), expected) {
		return nil, NewError("Transaction journal integrity/schema check failed. Preserve it for manual recovery.")
	}
	return m, nil
}
