// Package webui serves an embedded, zero-dependency local web dashboard on
// 127.0.0.1 with a per-session random CSRF token so any Windows/macOS/Linux
// user can run Game Release Guard visually without Python or tkinter.
package webui

import (
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"os/exec"
	"runtime"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/mcp"
)

const pageHTML = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Game Release Guard — Zero-Python Native UI</title>
<style>
  :root { --bg:#0d1117; --card:#161b22; --border:#30363d; --fg:#e6edf3; --muted:#8b949e; --accent:#58a6ff; --ok:#3fb950; --warn:#d29922; --err:#f85149; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--fg); padding:24px; }
  .wrap { max-width:960px; margin:0 auto; }
  h1 { margin:0 0 6px; font-size:24px; }
  .sub { color:var(--muted); margin-bottom:20px; font-size:14px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:18px; margin-bottom:16px; }
  label { display:block; font-size:13px; color:var(--muted); margin:10px 0 4px; }
  input, select { width:100%; padding:10px; border-radius:6px; border:1px solid var(--border); background:#0d1117; color:var(--fg); font-size:14px; }
  .row { display:flex; gap:10px; flex-wrap:wrap; margin-top:14px; }
  button { padding:10px 16px; border:none; border-radius:6px; background:var(--accent); color:#0d1117; font-weight:600; cursor:pointer; font-size:14px; }
  button.sec { background:#21262d; color:var(--fg); border:1px solid var(--border); }
  button.warn { background:var(--warn); color:#0d1117; }
  pre { background:#010409; border:1px solid var(--border); border-radius:8px; padding:14px; overflow:auto; max-height:460px; font-size:13px; line-height:1.45; }
  .badge { display:inline-block; padding:2px 8px; border-radius:999px; font-size:12px; background:#1f6feb33; color:var(--accent); margin-left:8px; }
</style>
</head>
<body>
<div class="wrap">
  <h1>Game Release Guard <span class="badge">{{VERSION}} · 零 Python 原生单文件</span></h1>
  <div class="sub">仅监听本机 127.0.0.1 · 离线运行 · 不上传工程 · 支持 Unity 6 / Unreal 5 / Godot 4.6.3–4.7.2</div>

  <div class="card">
    <label>工程目录（Unity / Unreal .uproject / Godot 根目录）</label>
    <input id="proj" placeholder="例如 D:/Games/MyGame-Copy 或 /Users/you/Games/MyGame"/>
    <label>可选：已打包发布目录（用于 Audit / Unity 检查 / Stage）</label>
    <input id="build" placeholder="例如 D:/Builds/MyGame-v1（留空则只检查工程配置）"/>
    <div class="row">
      <button onclick="callTool('grg_plan', {project:v('proj')})">预览适配 (Plan)</button>
      <button onclick="callTool('grg_audit', {project:v('proj'), ...(v('build')?{build:v('build')}:{})})">发布检查 (Audit)</button>
      <button onclick="callTool('grg_security_inspect', {project:v('proj')})">源码安全扫描</button>
      <button onclick="callTool('grg_godot_scan', {project:v('proj')})">Godot 4.x 扫描</button>
      <button class="sec" onclick="callTool('grg_unity_inspect', {project:v('proj'), build:v('build')})">Unity 产物检查</button>
      <button class="sec" onclick="callTool('grg_backup', {project:v('proj'), dry_run:true})">完整备份预览</button>
      <button class="warn" onclick="confirmBackup()">执行完整备份</button>
    </div>
  </div>

  <div class="card">
    <div style="font-size:13px;color:var(--muted);margin-bottom:8px;">执行结果（JSON）</div>
    <pre id="out">输入工程目录后点击上方按钮即可开始检查。</pre>
  </div>
</div>
<script>
const TOKEN = "{{TOKEN}}";
const v = id => document.getElementById(id).value.trim();
async function callTool(name, args) {
  const out = document.getElementById('out');
  out.textContent = '正在运行 ' + name + ' ...';
  try {
    const res = await fetch('/api/tool', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-GRG-Token': TOKEN},
      body: JSON.stringify({name, arguments: args})
    });
    const data = await res.json();
    out.textContent = JSON.stringify(data, null, 2);
  } catch (e) {
    out.textContent = '请求失败: ' + e;
  }
}
function confirmBackup() {
  if (!v('proj')) { alert('请先填写工程目录'); return; }
  if (!confirm('确认在工程外创建完整验证备份？原工程不会被修改。')) return;
  callTool('grg_backup', {project: v('proj'), dry_run: false, confirm: true});
}
</script>
</body>
</html>`

func openBrowser(url string) {
	var cmd *exec.Cmd
	switch runtime.GOOS {
	case "windows":
		cmd = exec.Command("cmd", "/c", "start", "", url)
	case "darwin":
		cmd = exec.Command("open", url)
	default:
		cmd = exec.Command("xdg-open", url)
	}
	_ = cmd.Start()
}

// Serve launches the loopback-only local Web UI and opens the user's browser.
func Serve(open bool) error {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return err
	}
	token := guard.RandomHex(24)
	rendered := strings.ReplaceAll(pageHTML, "{{VERSION}}", guard.Version)
	rendered = strings.ReplaceAll(rendered, "{{TOKEN}}", token)

	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("X-Frame-Options", "DENY")
		w.Header().Set("Content-Security-Policy", "default-src 'self' 'unsafe-inline'")
		_, _ = w.Write([]byte(rendered))
	})
	mux.HandleFunc("/api/tool", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.Header.Get("X-GRG-Token") != token {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		var req struct {
			Name      string         `json:"name"`
			Arguments map[string]any `json:"arguments"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, "bad json", http.StatusBadRequest)
			return
		}
		payload, isErr := mcp.ExecuteTool(req.Name, req.Arguments)
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		if isErr {
			w.WriteHeader(http.StatusBadRequest)
		}
		_ = json.NewEncoder(w).Encode(payload)
	})

	url := "http://" + ln.Addr().String()
	fmt.Printf("Game Release Guard UI listening on %s (press Ctrl+C to stop)\n", url)
	if open {
		openBrowser(url)
	}
	return http.Serve(ln, mux)
}
