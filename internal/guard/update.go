package guard

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"
)

const (
	// DefaultReleasesAPIURL is the official GitHub Releases API endpoint used ONLY
	// when the user explicitly invokes `grg update-check` or clicks "Check Updates" in WebUI.
	// Game Release Guard NEVER performs network requests on startup.
	DefaultReleasesAPIURL = "https://api.github.com/repos/huangzhuzhu75-bit/game-release-guard/releases/latest"
	DefaultReleaseBaseURL = "https://github.com/huangzhuzhu75-bit/game-release-guard/releases"
	UpdateCheckTimeout    = 5 * time.Second
)

// UpdateCheckResult is the structured JSON response from an explicit opt-in update check.
type UpdateCheckResult struct {
	Status         string `json:"status"`
	CurrentVersion string `json:"current_version"`
	LatestVersion  string `json:"latest_version"`
	ReleaseURL     string `json:"release_url"`
	SHA256SumsURL  string `json:"sha256sums_url"`
	CheckedOnline  bool   `json:"checked_online"`
	Message        string `json:"message"`
	OfflineReason  string `json:"offline_reason,omitempty"`
}

type semverParts struct {
	major int
	minor int
	patch int
	pre   string
}

func parseSemver(raw string) (semverParts, error) {
	s := strings.TrimSpace(raw)
	s = strings.TrimPrefix(strings.TrimPrefix(s, "v"), "V")
	if idx := strings.IndexByte(s, '+'); idx >= 0 {
		s = s[:idx]
	}
	pre := ""
	if idx := strings.IndexByte(s, '-'); idx >= 0 {
		pre = s[idx+1:]
		s = s[:idx]
	}
	parts := strings.Split(s, ".")
	if len(parts) < 2 || len(parts) > 3 {
		return semverParts{}, fmt.Errorf("invalid semver %q", raw)
	}
	maj, err := strconv.Atoi(parts[0])
	if err != nil || maj < 0 {
		return semverParts{}, fmt.Errorf("invalid semver major %q", raw)
	}
	min, err := strconv.Atoi(parts[1])
	if err != nil || min < 0 {
		return semverParts{}, fmt.Errorf("invalid semver minor %q", raw)
	}
	pat := 0
	if len(parts) == 3 {
		pat, err = strconv.Atoi(parts[2])
		if err != nil || pat < 0 {
			return semverParts{}, fmt.Errorf("invalid semver patch %q", raw)
		}
	}
	return semverParts{major: maj, minor: min, patch: pat, pre: pre}, nil
}

// CompareSemver compares two semantic version strings (with or without leading "v").
// Returns -1 if a < b, 0 if a == b, +1 if a > b.
func CompareSemver(a, b string) (int, error) {
	pa, err := parseSemver(a)
	if err != nil {
		return 0, err
	}
	pb, err := parseSemver(b)
	if err != nil {
		return 0, err
	}
	if pa.major != pb.major {
		if pa.major < pb.major {
			return -1, nil
		}
		return 1, nil
	}
	if pa.minor != pb.minor {
		if pa.minor < pb.minor {
			return -1, nil
		}
		return 1, nil
	}
	if pa.patch != pb.patch {
		if pa.patch < pb.patch {
			return -1, nil
		}
		return 1, nil
	}
	if pa.pre == pb.pre {
		return 0, nil
	}
	// Stable release (empty pre) is newer than any prerelease of the same X.Y.Z.
	if pa.pre == "" {
		return 1, nil
	}
	if pb.pre == "" {
		return -1, nil
	}
	if pa.pre < pb.pre {
		return -1, nil
	}
	return 1, nil
}

func normalizeVersionTag(v string) string {
	s := strings.TrimSpace(v)
	if s == "" {
		return ""
	}
	if strings.HasPrefix(s, "v") || strings.HasPrefix(s, "V") {
		return "v" + s[1:]
	}
	return "v" + s
}

type githubReleasePayload struct {
	TagName string `json:"tag_name"`
	HTMLURL string `json:"html_url"`
	Assets  []struct {
		Name               string `json:"name"`
		BrowserDownloadURL string `json:"browser_download_url"`
	} `json:"assets"`
}

// CheckForUpdate performs an explicit, opt-in check against GitHub Releases API
// (or a caller-supplied --api-url for deterministic local testing).
// Respects HTTP_PROXY / HTTPS_PROXY environment variables and enforces a 5-second timeout.
// Never panics or fails hard when offline: returns Status="OFFLINE" cleanly.
func CheckForUpdate(currentVersion, apiURL string) UpdateCheckResult {
	cur := strings.TrimSpace(currentVersion)
	if cur == "" {
		cur = Version
	}
	curTag := normalizeVersionTag(cur)
	endpoint := strings.TrimSpace(apiURL)
	if endpoint == "" {
		endpoint = DefaultReleasesAPIURL
	}

	offline := func(reason string) UpdateCheckResult {
		return UpdateCheckResult{
			Status:         "OFFLINE",
			CurrentVersion: curTag,
			LatestVersion:  "",
			ReleaseURL:     "",
			SHA256SumsURL:  "",
			CheckedOnline:  true,
			Message:        "Unable to reach update endpoint; continuing in offline mode.",
			OfflineReason:  reason,
		}
	}

	parsedURL, err := url.Parse(endpoint)
	if err != nil || (parsedURL.Scheme != "https" && parsedURL.Scheme != "http") || parsedURL.Host == "" {
		return offline("invalid update API URL")
	}

	client := &http.Client{
		Timeout: UpdateCheckTimeout,
		Transport: &http.Transport{
			Proxy: http.ProxyFromEnvironment,
		},
	}
	req, err := http.NewRequest(http.MethodGet, endpoint, nil)
	if err != nil {
		return offline("failed to build HTTP request")
	}
	req.Header.Set("User-Agent", "GameReleaseGuard/"+strings.TrimPrefix(curTag, "v"))
	req.Header.Set("Accept", "application/vnd.github+json")

	resp, err := client.Do(req)
	if err != nil {
		return offline("network unreachable or timed out")
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return offline(fmt.Sprintf("HTTP %d from release API", resp.StatusCode))
	}

	raw, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return offline("failed to read release metadata")
	}

	var rel githubReleasePayload
	if err := json.Unmarshal(raw, &rel); err != nil || strings.TrimSpace(rel.TagName) == "" {
		return offline("invalid release metadata JSON")
	}

	latestTag := normalizeVersionTag(rel.TagName)
	cmp, err := CompareSemver(latestTag, curTag)
	if err != nil {
		return offline("unparseable latest release version tag")
	}

	releaseURL := strings.TrimSpace(rel.HTMLURL)
	if releaseURL == "" {
		releaseURL = DefaultReleaseBaseURL + "/tag/" + latestTag
	}
	shaURL := ""
	for _, a := range rel.Assets {
		if strings.EqualFold(strings.TrimSpace(a.Name), "SHA256SUMS.txt") && strings.TrimSpace(a.BrowserDownloadURL) != "" {
			shaURL = strings.TrimSpace(a.BrowserDownloadURL)
			break
		}
	}
	if shaURL == "" {
		shaURL = DefaultReleaseBaseURL + "/download/" + latestTag + "/SHA256SUMS.txt"
	}

	if cmp > 0 {
		return UpdateCheckResult{
			Status:         "UPDATE_AVAILABLE",
			CurrentVersion: curTag,
			LatestVersion:  latestTag,
			ReleaseURL:     releaseURL,
			SHA256SumsURL:  shaURL,
			CheckedOnline:  true,
			Message:        fmt.Sprintf("Update available: %s -> %s. Verify SHA256SUMS.txt before replacing your binary.", curTag, latestTag),
		}
	}
	return UpdateCheckResult{
		Status:         "UP_TO_DATE",
		CurrentVersion: curTag,
		LatestVersion:  latestTag,
		ReleaseURL:     releaseURL,
		SHA256SumsURL:  shaURL,
		CheckedOnline:  true,
		Message:        fmt.Sprintf("Game Release Guard %s is up to date (latest: %s).", curTag, latestTag),
	}
}
