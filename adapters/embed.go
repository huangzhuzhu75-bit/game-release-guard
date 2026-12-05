package adapters

import _ "embed"

//go:embed unity/SteamReleaseGuardBuild.cs
var UnityBuildCS []byte

//go:embed unity/SteamReleaseGuard.Editor.asmdef
var UnityEditorAsmdef []byte
