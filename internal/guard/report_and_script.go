package guard

import (
	"bytes"
	"encoding/json"
	"fmt"
	"html"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

const reportMarkerContent = "Steam Release Guard report v1\n"

var reShellMeta = regexp.MustCompile(`[\r\n"&|<>^%!]`)

// ValidateReportDirectory verifies that dir is either absent, empty, or already marked
// as a Steam Release Guard report directory. Never overwrites unrelated directories.
func ValidateReportDirectory(dir string) (string, error) {
	abs, err := SafePath(dir)
	if err != nil {
		return "", err
	}
	fi, err := os.Stat(abs)
	if os.IsNotExist(err) {
		return abs, nil
	}
	if err != nil {
		return "", err
	}
	if !fi.IsDir() {
		return "", NewError("Report output must be a directory.")
	}
	entries, err := os.ReadDir(abs)
	if err != nil {
		return "", err
	}
	if len(entries) > 0 {
		marker, mErr := os.ReadFile(filepath.Join(abs, ".srg-report-directory"))
		if mErr != nil || string(marker) != reportMarkerContent {
			return "", NewError("Report directory is not empty and was not created by this tool. Choose a new dedicated report directory.")
		}
	}
	return abs, nil
}

// SaveReport atomically writes report.html, report.json, .srg-report-directory, and .gitignore
// inside directory under the host cooperative lock.
func SaveReport(report map[string]any, directory string) (string, error) {
	var htmlPath string
	err := WithWriterLock("", func() error {
		abs, err := ValidateReportDirectory(directory)
		if err != nil {
			return err
		}
		if err := os.MkdirAll(abs, 0o755); err != nil {
			return err
		}
		if err := AtomicWrite(filepath.Join(abs, ".srg-report-directory"), []byte(reportMarkerContent)); err != nil {
			return err
		}
		if err := AtomicWrite(filepath.Join(abs, ".gitignore"), []byte("*\n")); err != nil {
			return err
		}
		if err := WriteJSON(filepath.Join(abs, "report.json"), report); err != nil {
			return err
		}

		var cards strings.Builder
		if findings, ok := report["findings"].([]Finding); ok {
			for _, f := range findings {
				cards.WriteString(renderFindingCard(f))
			}
		} else if rawList, ok := report["findings"].([]any); ok {
			for _, item := range rawList {
				b, _ := json.Marshal(item)
				var f Finding
				_ = json.Unmarshal(b, &f)
				cards.WriteString(renderFindingCard(f))
			}
		}

		projName := fmt.Sprint(report["project_name"])
		engine := fmt.Sprint(report["engine"])
		engVer := fmt.Sprint(report["engine_version"])
		depProfile := fmt.Sprint(report["deployment_profile"])
		if depProfile == "" || depProfile == "<nil>" {
			depProfile = string(ProfileOffline)
		}
		profSource := fmt.Sprint(report["profile_source"])
		if profSource != "" && profSource != "<nil>" {
			depProfile = fmt.Sprintf("%s (%s)", depProfile, profSource)
		}
		relStatus := fmt.Sprint(report["release_status"])
		created := fmt.Sprint(report["created_utc"])

		var page bytes.Buffer
		page.WriteString(`<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">`)
		page.WriteString(`<title>Game Release Guard report</title><style>body{font:16px/1.6 system-ui,sans-serif;background:#0e1420;color:#e7eef8;margin:0 auto;padding:40px 24px;max-width:1080px}h1{font-size:36px;margin-bottom:4px}header p{color:#abc0d6}article{background:#172235;border-left:4px solid #7194b5;border-radius:8px;padding:18px 24px;margin:16px 0}article.fail{border-color:#ff6868}article.warn{border-color:#eec05a}article.pass{border-color:#42cfa4}span{font-size:12px;letter-spacing:2px;color:#9dc6f0}h2{font-size:19px;margin:6px 0}p{margin:6px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}summary{cursor:pointer}footer{color:#abc0d6;margin-top:28px}</style><header><p>LOCAL RELEASE REVIEW / 本地发布检查</p><h1>Game Release Guard</h1>`)
		fmt.Fprintf(&page, `<p>%s · %s %s · profile: %s</p>`, html.EscapeString(projName), html.EscapeString(engine), html.EscapeString(engVer), html.EscapeString(depProfile))
		fmt.Fprintf(&page, `<h2>%s</h2><p>Configuration, artifact evidence and manual verification are separate. This is not a piracy-proof certificate.</p></header>`, html.EscapeString(relStatus))
		page.WriteString(cards.String())
		fmt.Fprintf(&page, `<footer>v%s · %s · No network requests; no source snippets or key values in this report.</footer></html>`, html.EscapeString(Version), html.EscapeString(created))

		htmlPath = filepath.Join(abs, "report.html")
		return AtomicWrite(htmlPath, page.Bytes())
	})
	return htmlPath, err
}

func renderFindingCard(f Finding) string {
	var evHTML string
	var lines []string
	switch ev := f.Evidence.(type) {
	case []string:
		for _, s := range ev {
			lines = append(lines, html.EscapeString(s))
		}
	case []map[string]any:
		for _, m := range ev {
			b, _ := json.Marshal(m)
			lines = append(lines, html.EscapeString(string(b)))
		}
	case []any:
		for _, item := range ev {
			if s, ok := item.(string); ok {
				lines = append(lines, html.EscapeString(s))
			} else {
				b, _ := json.Marshal(item)
				lines = append(lines, html.EscapeString(string(b)))
			}
		}
	}
	if len(lines) > 0 {
		evHTML = fmt.Sprintf("<details><summary>Evidence / 证据位置 (%d)</summary><pre>%s</pre></details>", len(lines), strings.Join(lines, "\n"))
	}
	return fmt.Sprintf(`<article class="%s"><span>%s</span><h2>%s</h2><p>%s</p>%s</article>`,
		html.EscapeString(strings.ToLower(f.Status)),
		html.EscapeString(strings.ToUpper(f.Status)),
		html.EscapeString(f.Title),
		html.EscapeString(f.Detail),
		evHTML,
	)
}

func powershellLiteral(value string) (string, error) {
	clean := strings.TrimPrefix(value, `\\?\UNC\`)
	if clean != value {
		clean = `\\` + clean
	} else {
		clean = strings.TrimPrefix(value, `\\?\`)
	}
	if reShellMeta.MatchString(clean) {
		return "", NewError("Build command paths must not contain shell metacharacters (including %, !, &, quotes or newlines).")
	}
	return "'" + strings.ReplaceAll(clean, "'", "''") + "'", nil
}

// BuildScript generates a Windows PowerShell release build script for Unity 6 or UE 5.x without executing it.
func BuildScript(p *Project, toolPath, outputPath string) (string, error) {
	if err := RequireSupported(p); err != nil {
		return "", err
	}
	tool, err := AbsolutePath(toolPath)
	if err != nil {
		return "", err
	}
	outDir, err := AbsolutePath(outputPath)
	if err != nil {
		return "", err
	}
	if fi, err := os.Stat(tool); err != nil || fi.IsDir() {
		return "", NewError("Choose the installed Unity.exe or Unreal Engine/Build/BatchFiles/RunUAT.bat.")
	}
	if outDir == p.Root || IsRelativeTo(p.Root, outDir) {
		return "", NewError("Build output cannot be the project root or its parent.")
	}

	var args []string
	if p.Engine == "unity" {
		adapterPath, err := LocalPath(p.Root, UnityAdapterCS)
		if err != nil {
			return "", err
		}
		if fi, err := os.Stat(adapterPath); err != nil || fi.IsDir() {
			return "", NewError("Apply the Unity adapter before generating a build script.")
		}
		if !strings.EqualFold(filepath.Base(tool), "unity.exe") {
			return "", NewError("Select Unity.exe for the project's exact Editor version.")
		}
		args = []string{
			"-batchmode", "-quit",
			"-projectPath", p.Root,
			"-buildTarget", "Win64",
			"-executeMethod", "SteamReleaseGuard.Editor.ReleaseBuilder.BuildWindows",
			"-srgOutput", filepath.Join(outDir, "Game.exe"),
			"-logFile", filepath.Join(p.Root, StateDir, "unity-build.log"),
		}
	} else {
		if !strings.EqualFold(filepath.Base(tool), "runuat.bat") {
			return "", NewError("Select this UE version's Engine/Build/BatchFiles/RunUAT.bat.")
		}
		args = []string{
			"BuildCookRun",
			"-project=" + p.Descriptor,
			"-noP4", "-platform=Win64",
			"-clientconfig=Shipping", "-serverconfig=Shipping",
			"-build", "-cook", "-stage", "-pak", "-package",
			"-archive", "-archivedirectory=" + outDir,
			"-nodebuginfo", "-utf8output",
		}
		gameRaw, _ := ReadOptional(p.Root, "Config/DefaultGame.ini")
		game := INIValues(gameRaw, PackagingSec)
		if strings.EqualFold(game["buseiostore"], "true") || game["buseiostore"] == "1" {
			args = append(args, "-iostore")
		}
	}

	toolLit, err := powershellLiteral(tool)
	if err != nil {
		return "", err
	}
	argLits := make([]string, len(args))
	for i, a := range args {
		lit, err := powershellLiteral(a)
		if err != nil {
			return "", err
		}
		argLits[i] = lit
	}
	outLit, err := powershellLiteral(outDir)
	if err != nil {
		return "", err
	}
	cmd := "& " + toolLit + " " + strings.Join(argLits, " ")
	return "# Generated release build command. Review prerequisites and close the Editor first.\n" +
		"$ErrorActionPreference = 'Stop'\n" +
		"$srgOutput = " + outLit + "\n" +
		"if ((Test-Path -LiteralPath $srgOutput) -and (@(Get-ChildItem -LiteralPath $srgOutput -Force).Count -gt 0)) { throw 'Output must be empty; use a new version directory.' }\n" +
		cmd + "\n" +
		"if ($LASTEXITCODE -ne 0) { throw \"Engine build failed: $LASTEXITCODE\" }\n" +
		"Write-Host 'Engine command completed. Inspect the log, stage private symbols, and audit the exact depot folder.'\n", nil
}
