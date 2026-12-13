package guard_test

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/advanced"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/stage"
)

func TestUpdateCheckSemverAndHTTPStates(t *testing.T) {
	// Semver comparisons
	cmp, err := guard.CompareSemver("v0.8.5", "v0.8.4")
	if err != nil || cmp <= 0 {
		t.Fatalf("expected v0.8.5 > v0.8.4, got (%d, %v)", cmp, err)
	}
	cmp, err = guard.CompareSemver("0.8.4", "v0.8.4")
	if err != nil || cmp != 0 {
		t.Fatalf("expected 0.8.4 == v0.8.4, got (%d, %v)", cmp, err)
	}
	cmp, err = guard.CompareSemver("v0.8.4", "v0.8.4-rc1")
	if err != nil || cmp <= 0 {
		t.Fatalf("expected stable > rc1, got (%d, %v)", cmp, err)
	}
	cmp, err = guard.CompareSemver("v0.8.3", "v0.8.4")
	if err != nil || cmp >= 0 {
		t.Fatalf("expected v0.8.3 < v0.8.4, got (%d, %v)", cmp, err)
	}

	// 1) UP_TO_DATE via local httptest.NewServer
	upSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"tag_name": "v0.8.4",
			"html_url": "https://github.com/huangzhuzhu75-bit/game-release-guard/releases/tag/v0.8.4",
			"assets": []map[string]any{
				{
					"name":                 "SHA256SUMS.txt",
					"browser_download_url": "https://github.com/huangzhuzhu75-bit/game-release-guard/releases/download/v0.8.4/SHA256SUMS.txt",
				},
			},
		})
	}))
	defer upSrv.Close()

	resUp := guard.CheckForUpdate("0.8.4", upSrv.URL)
	if resUp.Status != "UP_TO_DATE" || !resUp.CheckedOnline || resUp.CurrentVersion != "v0.8.4" || resUp.LatestVersion != "v0.8.4" {
		t.Fatalf("expected UP_TO_DATE, got %+v", resUp)
	}
	if !strings.HasSuffix(resUp.SHA256SumsURL, "/v0.8.4/SHA256SUMS.txt") {
		t.Fatalf("unexpected sha256sums_url: %s", resUp.SHA256SumsURL)
	}

	// 2) UPDATE_AVAILABLE via local httptest.NewServer
	newSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"tag_name": "v0.9.0",
			"html_url": "https://github.com/huangzhuzhu75-bit/game-release-guard/releases/tag/v0.9.0",
			"assets":   []any{},
		})
	}))
	defer newSrv.Close()

	resAvail := guard.CheckForUpdate("0.8.4", newSrv.URL)
	if resAvail.Status != "UPDATE_AVAILABLE" || !resAvail.CheckedOnline || resAvail.LatestVersion != "v0.9.0" {
		t.Fatalf("expected UPDATE_AVAILABLE, got %+v", resAvail)
	}
	if !strings.Contains(resAvail.SHA256SumsURL, "v0.9.0/SHA256SUMS.txt") {
		t.Fatalf("expected fallback sha256sums_url for v0.9.0, got %s", resAvail.SHA256SumsURL)
	}

	// 3) OFFLINE on HTTP 503 and unreachable server
	errSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusServiceUnavailable)
	}))
	defer errSrv.Close()

	resErr := guard.CheckForUpdate("0.8.4", errSrv.URL)
	if resErr.Status != "OFFLINE" || !resErr.CheckedOnline || resErr.LatestVersion != "" {
		t.Fatalf("expected OFFLINE on 503, got %+v", resErr)
	}

	closedSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {}))
	closedURL := closedSrv.URL
	closedSrv.Close()
	resOffline := guard.CheckForUpdate("0.8.4", closedURL)
	if resOffline.Status != "OFFLINE" || !resOffline.CheckedOnline {
		t.Fatalf("expected OFFLINE on closed endpoint, got %+v", resOffline)
	}
}

func TestDuplicateReleasePathIsNotAValidBaseline(t *testing.T) {
	target := t.TempDir()
	baseline := filepath.Join(t.TempDir(), "before.json")
	data, err := json.Marshal(map[string]any{"files": []map[string]any{
		{"path": "demo.json", "bytes": 49, "sha256": strings.Repeat("0", 64)},
		{"path": "demo.json", "bytes": 49, "sha256": strings.Repeat("1", 64)},
	}})
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(baseline, data, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := guard.PatchCheck(target, baseline); err == nil {
		t.Fatal("accepted duplicate release path")
	}
}

func TestPatchCheckDirectoryManifestAndLeakRegressions(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	baseDir := filepath.Join(tmp, "build-v1")
	_ = os.MkdirAll(filepath.Join(baseDir, "data"), 0o755)
	_ = os.WriteFile(filepath.Join(baseDir, "Game.exe"), []byte("MZ-v1-binary"), 0o644)
	_ = os.WriteFile(filepath.Join(baseDir, "data", "level1.bin"), []byte("level1-v1"), 0o644)
	_ = os.WriteFile(filepath.Join(baseDir, "data", "obsolete.bin"), []byte("old-data"), 0o644)

	// 1) Identical copy -> NO_CHANGES
	sameDir := filepath.Join(tmp, "build-v1-copy")
	_ = os.MkdirAll(filepath.Join(sameDir, "data"), 0o755)
	_ = os.WriteFile(filepath.Join(sameDir, "Game.exe"), []byte("MZ-v1-binary"), 0o644)
	_ = os.WriteFile(filepath.Join(sameDir, "data", "level1.bin"), []byte("level1-v1"), 0o644)
	_ = os.WriteFile(filepath.Join(sameDir, "data", "obsolete.bin"), []byte("old-data"), 0o644)

	noChg, err := guard.PatchCheck(sameDir, baseDir)
	if err != nil {
		t.Fatal(err)
	}
	if noChg.Status != "NO_CHANGES" || noChg.PatchDetected || noChg.ReSealRequired || noChg.Blocking != 0 || noChg.UnchangedCount != 3 {
		t.Fatalf("expected NO_CHANGES, got %+v", noChg)
	}

	// 2) Patched build with 1 modified + 1 removed + added clean file + leaked .pdb/.map/.env + high-entropy literal -> BLOCKED
	dirtyPatch := filepath.Join(tmp, "build-v2-dirty")
	_ = os.MkdirAll(filepath.Join(dirtyPatch, "data"), 0o755)
	_ = os.WriteFile(filepath.Join(dirtyPatch, "Game.exe"), []byte("MZ-v2-patched-binary"), 0o644)
	_ = os.WriteFile(filepath.Join(dirtyPatch, "data", "level1.bin"), []byte("level1-v1"), 0o644)
	_ = os.WriteFile(filepath.Join(dirtyPatch, "data", "dlc.bin"), []byte("clean-dlc-payload"), 0o644)
	_ = os.WriteFile(filepath.Join(dirtyPatch, "Game.pdb"), []byte("PDB-SYMBOLS"), 0o644)
	_ = os.WriteFile(filepath.Join(dirtyPatch, "bundle.js.map"), []byte(`{"version":3}`), 0o644)
	_ = os.WriteFile(filepath.Join(dirtyPatch, ".env"), []byte("DB_PASS=synthetic_only\n"), 0o644)
	_ = os.WriteFile(filepath.Join(dirtyPatch, "data", "config.json"), []byte(`{"token":"Q7x9Lm2Kp4Rz8Vn1Ty6Wb3Hc5Df0Jg!"}`), 0o644)

	dirtyRes, err := guard.PatchCheck(dirtyPatch, baseDir)
	if err != nil {
		t.Fatal(err)
	}
	if dirtyRes.Status != "BLOCKED" || !dirtyRes.PatchDetected || !dirtyRes.ReSealRequired || dirtyRes.Blocking < 4 {
		t.Fatalf("expected BLOCKED with >=4 leaks, got %+v", dirtyRes)
	}
	if dirtyRes.ModifiedCount != 1 || dirtyRes.RemovedCount != 1 || dirtyRes.AddedCount != 5 {
		t.Fatalf("unexpected diff counts: mod=%d rem=%d add=%d", dirtyRes.ModifiedCount, dirtyRes.RemovedCount, dirtyRes.AddedCount)
	}
	seenKinds := map[string]bool{}
	for _, lk := range dirtyRes.PatchLeaks {
		seenKinds[lk.Kind] = true
		if strings.Contains(lk.Detail, "Q7x9Lm2Kp4Rz8Vn1Ty6Wb3Hc5Df0Jg!") {
			t.Fatalf("high-entropy literal value must NEVER be echoed: %+v", lk)
		}
	}
	for _, want := range []string{"debug_symbol", "sourcemap", "dotenv", "high_entropy_literal"} {
		if !seenKinds[want] {
			t.Fatalf("missing expected leak kind %s in %v", want, seenKinds)
		}
	}

	// 3) Clean patch against manifest baseline (created via advanced.IntegrityCreate)
	manifestPath := filepath.Join(tmp, "v1-manifest.json")
	if _, err := advanced.IntegrityCreate(baseDir, "v1.0.0", manifestPath, nil); err != nil {
		t.Fatal(err)
	}
	cleanPatch := filepath.Join(tmp, "build-v2-clean")
	_ = os.MkdirAll(filepath.Join(cleanPatch, "data"), 0o755)
	_ = os.WriteFile(filepath.Join(cleanPatch, "Game.exe"), []byte("MZ-v2-patched-binary"), 0o644)
	_ = os.WriteFile(filepath.Join(cleanPatch, "data", "level1.bin"), []byte("level1-v1"), 0o644)
	_ = os.WriteFile(filepath.Join(cleanPatch, "data", "obsolete.bin"), []byte("old-data"), 0o644)
	_ = os.WriteFile(filepath.Join(cleanPatch, "data", "dlc.bin"), []byte("clean-dlc-payload"), 0o644)

	cleanRes, err := guard.PatchCheck(cleanPatch, manifestPath)
	if err != nil {
		t.Fatal(err)
	}
	if cleanRes.Status != "PATCH_DETECTED" || cleanRes.BaselineKind != "manifest" || !cleanRes.PatchDetected || !cleanRes.ReSealRequired || cleanRes.Blocking != 0 {
		t.Fatalf("expected clean PATCH_DETECTED against manifest, got %+v", cleanRes)
	}
	if cleanRes.AddedCount != 1 || cleanRes.ModifiedCount != 1 || cleanRes.RemovedCount != 0 || cleanRes.ByteDelta <= 0 {
		t.Fatalf("unexpected clean patch metrics: %+v", cleanRes)
	}

	// 4) Stage journal baseline ignores private_symbols and .srg-stage.json cleanly
	relOut := filepath.Join(tmp, "staged-release")
	symOut := filepath.Join(tmp, "staged-symbols")
	_ = os.WriteFile(filepath.Join(baseDir, "Game.pdb"), []byte("SYM"), 0o644)
	if _, err := stage.Stage(baseDir, relOut, symOut, ""); err != nil {
		t.Fatal(err)
	}
	stageJournal := filepath.Join(symOut, stage.JournalName)
	stageCheck, err := guard.PatchCheck(relOut, stageJournal)
	if err != nil {
		t.Fatal(err)
	}
	if stageCheck.Status != "NO_CHANGES" || stageCheck.PatchDetected {
		t.Fatalf("staged release should match its own stage journal with NO_CHANGES, got %+v", stageCheck)
	}
}

func TestAutoDetectUpdateChannelRecognition(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	// 1) Single-player Unity game with PatchDownloader + Addressables remote catalog + AssetBundle remote URL
	projPatch := filepath.Join(tmp, "SinglePlayerWithPatches")
	_ = os.MkdirAll(filepath.Join(projPatch, "Assets", "Scripts"), 0o755)
	_ = os.MkdirAll(filepath.Join(projPatch, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(projPatch, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	_ = os.WriteFile(filepath.Join(projPatch, "Assets", "Scripts", "DlcUpdater.cs"), []byte(strings.Join([]string{
		"public class DlcUpdater {",
		"    PatchDownloader downloader;",
		`    void Check() { Addressables.CheckForCatalogUpdates(); UnityWebRequestAssetBundle.GetAssetBundle("https://cdn.mygame.invalid/dlc.bundle"); }`,
		"}",
	}, "\n")), 0o644)
	_ = os.WriteFile(filepath.Join(projPatch, "Assets", "project.manifest"), []byte(`{"version":"1.0.1"}`), 0o644)

	proj, err := guard.DetectProject(projPatch)
	if err != nil {
		t.Fatal(err)
	}
	rep, err := guard.Audit(proj, "")
	if err != nil {
		t.Fatal(err)
	}
	if rep["update_channel_detected"] != true || rep["update_channel_kind"] != "third_party_hot_update" {
		t.Fatalf("expected update_channel_detected=true third_party_hot_update, got det=%v kind=%v sigs=%#v",
			rep["update_channel_detected"], rep["update_channel_kind"], rep["update_channel_signals"])
	}
	updSigs := strings.Join(rep["update_channel_signals"].([]string), "\n")
	for _, want := range []string{"PatchDownloader", "Addressables", "AssetBundle", "project.manifest"} {
		if !strings.Contains(updSigs, want) {
			t.Fatalf("missing update channel signal %q in:\n%s", want, updSigs)
		}
	}
	guid, _ := rep["update_channel_guidance"].(string)
	if !strings.Contains(guid, "HTTPS") || !strings.Contains(guid, "Ed25519") {
		t.Fatalf("expected HTTPS + Ed25519 guidance, got %q", guid)
	}
	foundReview := false
	for _, f := range rep["findings"].([]guard.Finding) {
		if f.ID == "UPDATE_CHANNEL_SECURITY_REVIEW" {
			foundReview = true
			break
		}
	}
	if !foundReview {
		t.Fatalf("expected UPDATE_CHANNEL_SECURITY_REVIEW finding in audit report")
	}

	// 2) Single-player Unity game using SteamAutoUpdate only -> stays offline, platform_steam
	projSteam := filepath.Join(tmp, "SinglePlayerSteamOnly")
	_ = os.MkdirAll(filepath.Join(projSteam, "Assets", "Scripts"), 0o755)
	_ = os.MkdirAll(filepath.Join(projSteam, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(projSteam, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	_ = os.WriteFile(filepath.Join(projSteam, "Assets", "Scripts", "SteamCheck.cs"), []byte("public class SteamCheck { bool SteamAutoUpdate = true; }\n"), 0o644)

	pSteam, err := guard.DetectProject(projSteam)
	if err != nil {
		t.Fatal(err)
	}
	repSteam, err := guard.Audit(pSteam, "")
	if err != nil {
		t.Fatal(err)
	}
	if repSteam["deployment_profile"] != "offline" || repSteam["update_channel_detected"] != true || repSteam["update_channel_kind"] != "platform_steam" {
		t.Fatalf("expected offline + platform_steam, got prof=%v det=%v kind=%v",
			repSteam["deployment_profile"], repSteam["update_channel_detected"], repSteam["update_channel_kind"])
	}
}
