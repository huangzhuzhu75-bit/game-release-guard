package advanced

import (
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

var reUE56 = regexp.MustCompile(`^5\.[0-6](?:\.\d+)?$`)

type UnrealPolicy struct {
	Schema          int             `json:"schema"`
	EngineVersion   string          `json:"engine_version"`
	ContainerPolicy string          `json:"container_policy"`
	Pak             map[string]bool `json:"pak"`
	Assets          []AssetRule     `json:"assets"`
}

type AssetRule struct {
	Path    string `json:"path"`
	Grade   string `json:"grade"`
	Loading string `json:"loading"`
}

var unrealFlags = map[string]string{
	"index":      "bEncryptPakIndex",
	"ini":        "bEncryptPakIniFiles",
	"uasset":     "bEncryptUAssetFiles",
	"all_assets": "bEncryptAllAssetFiles",
	"signing":    "bEnablePakSigning",
}

func versionMatches(p *guard.Project, exact string) bool {
	return reUE56.MatchString(exact) && (exact == p.Version || strings.HasPrefix(exact, p.Version+"."))
}

func checkSigningShape(vals map[string]string) error {
	for _, key := range []string{"signingmodulus", "signingprivateexponent", "signingpublicexponent"} {
		raw := strings.Trim(strings.TrimSpace(vals[key]), `"`)
		var data []byte
		var err error
		if strings.HasPrefix(raw, "0x") || strings.HasPrefix(raw, "0X") {
			data, err = hex.DecodeString(raw[2:])
		} else {
			data, err = base64.StdEncoding.DecodeString(raw)
		}
		if err != nil {
			return guard.NewError("Existing signing material has an unsupported encoding; validate it in the exact UE Editor.")
		}
		nonzero := false
		for _, b := range data {
			if b != 0 {
				nonzero = true
				break
			}
		}
		if len(data) == 0 || len(data) > 1024 || !nonzero {
			return guard.NewError("Existing signing material is missing, zero or malformed; no keys are generated.")
		}
	}
	return nil
}

// LoadAndValidateUnrealPolicy reads and validates a schema-2 UE 5.0-5.6 policy JSON.
func LoadAndValidateUnrealPolicy(p *guard.Project, configPath string) (*UnrealPolicy, error) {
	if p.Engine != "unreal" {
		return nil, guard.NewError("grg_unreal_plan requires an Unreal Engine project.")
	}
	safeCfg, err := guard.SafePath(configPath)
	if err != nil {
		return nil, err
	}
	raw, err := os.ReadFile(safeCfg)
	if err != nil {
		return nil, guard.NewError("Unable to read Unreal policy config.")
	}
	var pol UnrealPolicy
	if err := json.Unmarshal(raw, &pol); err != nil {
		return nil, guard.NewError("Invalid Unreal policy JSON.")
	}
	if pol.Schema == 1 {
		return nil, guard.NewError("UE policy schema 1 does not explicitly select Pak. Review and migrate to schema 2 with container_policy: pak-only, iostore-only or pak+iostore.")
	}
	if pol.Schema != 2 || !versionMatches(p, pol.EngineVersion) {
		return nil, guard.NewError("Reviewed UE 5.0-5.6 settings profile must match the project version; other versions need review.")
	}
	switch pol.ContainerPolicy {
	case "pak-only", "pak+iostore":
	case "iostore-only":
		return nil, guard.NewError("IoStore-only is NOT_VERIFIED for this Windows/UAT profile. No files changed and Pak will not be enabled automatically.")
	default:
		return nil, guard.NewError("Explicitly select container_policy: pak-only, iostore-only or pak+iostore.")
	}
	if len(pol.Pak) != len(unrealFlags) {
		return nil, guard.NewError("Each CryptoKeys option (index, ini, uasset, all_assets, signing) must be explicitly provided.")
	}
	for k := range unrealFlags {
		if _, ok := pol.Pak[k]; !ok {
			return nil, guard.NewError("Missing CryptoKeys boolean flag: " + k)
		}
	}
	cryptoBytes, err := guard.ReadOptional(p.Root, "Config/DefaultCrypto.ini")
	if err != nil {
		return nil, err
	}
	if (pol.Pak["index"] || pol.Pak["ini"] || pol.Pak["uasset"] || pol.Pak["all_assets"]) && !guard.ValidCryptoKey(cryptoBytes) {
		return nil, guard.NewError("Encryption requires an existing valid nonzero 32-byte AES key; no key changes are made.")
	}
	if pol.Pak["signing"] {
		if err := checkSigningShape(guard.INIValues(cryptoBytes, guard.CryptoSec)); err != nil {
			return nil, err
		}
	}
	if len(pol.Assets) > 1000 {
		return nil, guard.NewError("Invalid resource classification list.")
	}
	for _, r := range pol.Assets {
		if err := guard.ValidateRelativePOSIX(r.Path); err != nil {
			return nil, err
		}
		if !strings.HasPrefix(r.Path, "Content/") ||
			(r.Grade != "A" && r.Grade != "B" && r.Grade != "C") ||
			(r.Loading != "startup" && r.Loading != "streamed" && r.Loading != "dlc" && r.Loading != "public") {
			return nil, guard.NewError("Asset rules require Content/... paths, A/B/C grade and a documented loading mode.")
		}
	}
	return &pol, nil
}

// UnrealPlan previews DefaultGame.ini and DefaultCrypto.ini changes for an explicit schema-2 policy.
func UnrealPlan(p *guard.Project, configPath string) (*UnrealPolicy, []guard.Change, error) {
	pol, err := LoadAndValidateUnrealPolicy(p, configPath)
	if err != nil {
		return nil, nil, err
	}
	baseChanges, err := guard.Plan(p, false)
	if err != nil {
		return nil, nil, err
	}
	var out []guard.Change
	for _, ch := range baseChanges {
		if ch.Path == ".gitignore" {
			out = append(out, ch)
		}
	}
	useIoStore := "False"
	if pol.ContainerPolicy == "pak+iostore" {
		useIoStore = "True"
	}
	gameOrig, err := guard.ReadOptional(p.Root, "Config/DefaultGame.ini")
	if err != nil {
		return nil, nil, err
	}
	gamePatched := guard.PatchINI(gameOrig, guard.PackagingSec, map[string]string{
		"BuildConfiguration": "PPBC_Shipping",
		"IncludeDebugFiles":  "False",
		"UsePakFile":         "True",
		"bUseIoStore":        useIoStore,
	})
	var gameBefore *string
	if len(gameOrig) > 0 {
		h := guard.DigestBytes(gameOrig)
		gameBefore = &h
	}
	if string(gameOrig) != string(gamePatched) {
		out = append(out, guard.Change{
			Path:         "Config/DefaultGame.ini",
			Data:         gamePatched,
			Purpose:      "Shipping packaging; explicit " + pol.ContainerPolicy + " choice",
			BeforeSHA256: gameBefore,
		})
	}
	cryptoOrig, err := guard.ReadOptional(p.Root, "Config/DefaultCrypto.ini")
	if err != nil {
		return nil, nil, err
	}
	cUpdates := map[string]string{}
	for k, iniKey := range unrealFlags {
		if pol.Pak[k] {
			cUpdates[iniKey] = "True"
		} else {
			cUpdates[iniKey] = "False"
		}
	}
	cryptoPatched := guard.PatchINI(cryptoOrig, guard.CryptoSec, cUpdates)
	var cryptoBefore *string
	if len(cryptoOrig) > 0 {
		h := guard.DigestBytes(cryptoOrig)
		cryptoBefore = &h
	}
	if string(cryptoOrig) != string(cryptoPatched) {
		out = append(out, guard.Change{
			Path:         "Config/DefaultCrypto.ini",
			Data:         cryptoPatched,
			Purpose:      "Independent CryptoKeys switches; preserve existing key bytes/values",
			BeforeSHA256: cryptoBefore,
		})
	}
	return pol, out, nil
}

// AssetPlan classifies Content/ files into A/B/C grades without changing any assets.
func AssetPlan(p *guard.Project, configPath string) (map[string]any, error) {
	pol, err := LoadAndValidateUnrealPolicy(p, configPath)
	if err != nil {
		return nil, err
	}
	contentDir := filepath.Join(p.Root, "Content")
	var rows []map[string]any
	if fi, err := os.Stat(contentDir); err == nil && fi.IsDir() {
		files, err := guard.WalkFiles(contentDir, nil)
		if err != nil {
			return nil, err
		}
		for _, fp := range files {
			rel, _ := filepath.Rel(p.Root, fp)
			rel = filepath.ToSlash(rel)
			var matched []AssetRule
			for _, r := range pol.Assets {
				if ok, _ := path.Match(r.Path, rel); ok {
					matched = append(matched, r)
				}
			}
			if len(matched) != 1 {
				reason := "No rule"
				if len(matched) > 1 {
					reason = "Ambiguous rules"
				}
				rows = append(rows, map[string]any{"path": rel, "status": "REVIEW", "reason": reason})
				continue
			}
			r := matched[0]
			advice := map[string]string{
				"A": "Use an explicitly reviewed chunk/container and existing key; verify actual assets and DLC dependencies.",
				"B": "Measure loading/patch cost before selecting content encryption.",
				"C": "Keep required public/direct-load content usable; encryption may offer little benefit.",
			}[r.Grade]
			rows = append(rows, map[string]any{
				"path": rel, "grade": r.Grade, "loading": r.Loading, "status": "REVIEW", "advice": advice,
			})
		}
	}
	return map[string]any{
		"resources":            rows,
		"status":               "REVIEW",
		"scope":                "Classification only. No chunks, secondary keys, AssetManager rules or content files are changed.",
		"all_asset_encryption": pol.Pak["all_assets"],
	}, nil
}
