## Summary / 改动摘要

- What changed and why / 改动内容与目的：
- Related Issue or Discussion / 关联 Issue 或讨论帖：

## Verification & Evidence / 验证与证据层级

- [ ] `go vet ./...` & `go test -count=1 ./...` passed (Windows / macOS / Linux as applicable)
- [ ] `python scripts/package_skill.py --check` passed
- [ ] `python -m unittest discover -s tests` passed
- [ ] Clearly distinguished `Implemented · Tested` vs `NOT_VERIFIED` (no exaggerated security claims)

## Safety & Privacy Checklist / 安全与边界自检

- [ ] No encryption/signing keys, tokens, credentials, private game code, or private local paths included
- [ ] Existing backup/rollback, read-only defaults, CSRF, and symlink/disjoint-path boundaries preserved
- [ ] Bilingual docs (`README.md` / `README.en.md` / Skill files) kept in sync where applicable
