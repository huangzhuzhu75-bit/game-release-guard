/*
 * Deterministic Win64 verified windowed launcher for Godot M3 signed releases.
 *
 * Security contract (1-to-1 with steam_release_guard.protection.godot.release):
 *  1. Strictly check all path & string lengths BEFORE copying or joining; reject any
 *     over-limit or truncated path/string with a readable JSON error (exit 2) before launch.
 *  2. Reject symlinks / junctions / reparse points on all path ancestors.
 *  3. Enforce disjointness between release dir, manifest, signature, evidence, and profile dir.
 *  4. Verify libsodium.dll (pinned SHA-256 + NTFS identity + version "1.0.21") and
 *     grg_sha256_mb8_win64.dll (pinned SHA-256 + NTFS identity) under held FILE_SHARE_READ locks.
 *  5. Verify manifest bounded read + SHA-256 pin + detached Ed25519 signature in "GRGRelease-v1\0".
 *  6. Enumerate and exclusively hold (FILE_SHARE_READ) the exact 4 regular distribution files
 *     (COPYRIGHT.txt, LICENSE.txt, trial.exe, trial.pck) across verification AND process lifetime.
 *  7. Verify every signed file and 1 MiB chunk (8-way AVX2 MB8 + FIPS 180-4 SHA-256 fallback).
 *  8. Write atomic runtime-gate.json BEFORE CreateProcessW, then runtime-spawn.json and runtime.json.
 *  9. Reuse persistent player-profile (or isolated runtime-profile with --isolated-profile).
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#define PATH_CAP            (MAX_PATH * 4U)  /* 1040 wchar_t (1039 chars + NUL) */
#define CMD_CAP             (MAX_PATH * 8U)  /* 2080 wchar_t (2079 chars + NUL) */
#define CHUNK_BYTES         (1024U * 1024U)
#define MANIFEST_LIMIT      (64U * 1024U * 1024U)
#define MB8_MAX_BYTES       (256U * 1024U)
#define SODIUM_VER_STR      "1.0.21"
#define MB8_PINNED_SHA      "0176d7969ec2e5af9b658ca2d001ddfcf3da94b4095cbedc6e0134e0d4af80f8"
#define RELEASE_DOMAIN      "GRGRelease-v1"
#define RELEASE_DOM_LEN     14U /* includes trailing NUL */
#define MAX_CHUNKS_PER_FILE 4096U

static const char *const REQUIRED_FILES[4] = {
    "COPYRIGHT.txt", "LICENSE.txt", "trial.exe", "trial.pck"
};

static const wchar_t *const REQUIRED_FILES_W[4] = {
    L"COPYRIGHT.txt", L"LICENSE.txt", L"trial.exe", L"trial.pck"
};

/* ---------- Error reporting & bounds-checked string/path helpers ---------- */
static void fail_json(const char *code, const char *msg) {
    fprintf(stderr, "{\"status\":\"REJECTED\",\"code\":\"%s\",\"message\":\"%s\"}\n", code, msg);
    ExitProcess(2);
}

static int try_wcopy(wchar_t *dst, size_t cap, const wchar_t *src) {
    if (!dst || !src || cap == 0) return 0;
    size_t n = wcslen(src);
    if (n >= cap) {
        dst[0] = L'\0';
        return 0;
    }
    memcpy(dst, src, (n + 1U) * sizeof(wchar_t));
    return 1;
}

static void safe_wcopy(wchar_t *dst, size_t cap, const wchar_t *src, const char *code, const char *msg) {
    if (!try_wcopy(dst, cap, src)) fail_json(code, msg);
}

static int try_acopy(char *dst, size_t cap, const char *src) {
    if (!dst || !src || cap == 0) return 0;
    size_t n = strlen(src);
    if (n >= cap) {
        dst[0] = '\0';
        return 0;
    }
    memcpy(dst, src, n + 1U);
    return 1;
}

static int try_wfmt(wchar_t *dst, size_t cap, const wchar_t *fmt, ...) {
    if (!dst || !fmt || cap == 0) return 0;
    va_list ap;
    va_start(ap, fmt);
    int n = _vsnwprintf(dst, cap, fmt, ap);
    va_end(ap);
    if (n < 0 || (size_t)n >= cap) {
        dst[0] = L'\0';
        return 0;
    }
    return 1;
}

static void safe_wfmt(wchar_t *dst, size_t cap, const char *code, const char *msg, const wchar_t *fmt, ...) {
    if (!dst || !fmt || cap == 0) fail_json(code, msg);
    va_list ap;
    va_start(ap, fmt);
    int n = _vsnwprintf(dst, cap, fmt, ap);
    va_end(ap);
    if (n < 0 || (size_t)n >= cap) {
        dst[0] = L'\0';
        fail_json(code, msg);
    }
}

static void safe_sfmt(char *dst, size_t cap, const char *code, const char *msg, const char *fmt, ...) {
    if (!dst || !fmt || cap == 0) fail_json(code, msg);
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(dst, cap, fmt, ap);
    va_end(ap);
    if (n < 0 || (size_t)n >= cap) {
        dst[0] = '\0';
        fail_json(code, msg);
    }
}

/* ---------- Inline FIPS 180-4 SHA-256 (for pre-DLL pin checks & fallback) ---------- */
typedef struct {
    uint32_t h[8];
    uint64_t total;
    uint8_t  buf[64];
    size_t   used;
} sha256_ctx;

static const uint32_t SHA256_K[64] = {
    0x428a2f98u,0x71374491u,0xb5c0fbcfu,0xe9b5dba5u,0x3956c25bu,0x59f111f1u,0x923f82a4u,0xab1c5ed5u,
    0xd807aa98u,0x12835b01u,0x243185beu,0x550c7dc3u,0x72be5d74u,0x80deb1feu,0x9bdc06a7u,0xc19bf174u,
    0xe49b69c1u,0xefbe4786u,0x0fc19dc6u,0x240ca1ccu,0x2de92c6fu,0x4a7484aau,0x5cb0a9dcu,0x76f988dau,
    0x983e5152u,0xa831c66du,0xb00327c8u,0xbf597fc7u,0xc6e00bf3u,0xd5a79147u,0x06ca6351u,0x14292967u,
    0x27b70a85u,0x2e1b2138u,0x4d2c6dfcu,0x53380d13u,0x650a7354u,0x766a0abbu,0x81c2c92eu,0x92722c85u,
    0xa2bfe8a1u,0xa81a664bu,0xc24b8b70u,0xc76c51a3u,0xd192e819u,0xd6990624u,0xf40e3585u,0x106aa070u,
    0x19a4c116u,0x1e376c08u,0x2748774cu,0x34b0bcb5u,0x391c0cb3u,0x4ed8aa4au,0x5b9cca4fu,0x682e6ff3u,
    0x748f82eeu,0x78a5636fu,0x84c87814u,0x8cc70208u,0x90befffau,0xa4506cebu,0xbef9a3f7u,0xc67178f2u
};

static inline uint32_t rotr32(uint32_t x, unsigned n) { return (x >> n) | (x << (32u - n)); }

static void sha256_block(uint32_t h[8], const uint8_t blk[64]) {
    uint32_t w[64];
    for (int i = 0; i < 16; ++i) {
        w[i] = ((uint32_t)blk[i*4] << 24) | ((uint32_t)blk[i*4+1] << 16)
             | ((uint32_t)blk[i*4+2] << 8) | (uint32_t)blk[i*4+3];
    }
    for (int i = 16; i < 64; ++i) {
        uint32_t s0 = rotr32(w[i-15], 7) ^ rotr32(w[i-15], 18) ^ (w[i-15] >> 3);
        uint32_t s1 = rotr32(w[i-2], 17) ^ rotr32(w[i-2], 19) ^ (w[i-2] >> 10);
        w[i] = w[i-16] + s0 + w[i-7] + s1;
    }
    uint32_t a=h[0], b=h[1], c=h[2], d=h[3], e=h[4], f=h[5], g=h[6], hh=h[7];
    for (int i = 0; i < 64; ++i) {
        uint32_t S1 = rotr32(e, 6) ^ rotr32(e, 11) ^ rotr32(e, 25);
        uint32_t ch = (e & f) ^ ((~e) & g);
        uint32_t t1 = hh + S1 + ch + SHA256_K[i] + w[i];
        uint32_t S0 = rotr32(a, 2) ^ rotr32(a, 13) ^ rotr32(a, 22);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t t2 = S0 + maj;
        hh = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    h[0]+=a; h[1]+=b; h[2]+=c; h[3]+=d; h[4]+=e; h[5]+=f; h[6]+=g; h[7]+=hh;
}

static void sha256_init(sha256_ctx *ctx) {
    ctx->h[0]=0x6a09e667u; ctx->h[1]=0xbb67ae85u; ctx->h[2]=0x3c6ef372u; ctx->h[3]=0xa54ff53au;
    ctx->h[4]=0x510e527fu; ctx->h[5]=0x9b05688cu; ctx->h[6]=0x1f83d9abu; ctx->h[7]=0x5be0cd19u;
    ctx->total = 0;
    ctx->used = 0;
}

static void sha256_update(sha256_ctx *ctx, const uint8_t *data, size_t len) {
    ctx->total += len;
    if (ctx->used > 0) {
        size_t take = 64 - ctx->used;
        if (take > len) take = len;
        memcpy(ctx->buf + ctx->used, data, take);
        ctx->used += take; data += take; len -= take;
        if (ctx->used == 64) { sha256_block(ctx->h, ctx->buf); ctx->used = 0; }
    }
    while (len >= 64) { sha256_block(ctx->h, data); data += 64; len -= 64; }
    if (len > 0) { memcpy(ctx->buf, data, len); ctx->used = len; }
}

static void sha256_final(sha256_ctx *ctx, uint8_t out[32]) {
    uint64_t bits = ctx->total * 8ULL;
    ctx->buf[ctx->used++] = 0x80;
    if (ctx->used > 56) {
        memset(ctx->buf + ctx->used, 0, 64 - ctx->used);
        sha256_block(ctx->h, ctx->buf);
        ctx->used = 0;
    }
    memset(ctx->buf + ctx->used, 0, 56 - ctx->used);
    for (int i = 0; i < 8; ++i) ctx->buf[56 + i] = (uint8_t)(bits >> (56 - i * 8));
    sha256_block(ctx->h, ctx->buf);
    for (int i = 0; i < 8; ++i) {
        out[i*4]   = (uint8_t)(ctx->h[i] >> 24);
        out[i*4+1] = (uint8_t)(ctx->h[i] >> 16);
        out[i*4+2] = (uint8_t)(ctx->h[i] >> 8);
        out[i*4+3] = (uint8_t)(ctx->h[i]);
    }
}

static void sha256_bytes(const uint8_t *data, size_t len, uint8_t out[32]) {
    sha256_ctx c; sha256_init(&c); sha256_update(&c, data, len); sha256_final(&c, out);
}

static void hex_encode(const uint8_t *in, size_t len, char *out) {
    static const char *H = "0123456789abcdef";
    for (size_t i = 0; i < len; ++i) { out[i*2] = H[in[i] >> 4]; out[i*2+1] = H[in[i] & 0xF]; }
    out[len*2] = '\0';
}

static int hex_decode(const char *hex, uint8_t *out, size_t out_len) {
    if (strlen(hex) != out_len * 2) return 0;
    for (size_t i = 0; i < out_len; ++i) {
        unsigned char a = (unsigned char)hex[i*2], b = (unsigned char)hex[i*2+1];
        int va = (a>='0'&&a<='9')?(a-'0'):(a>='a'&&a<='f')?(a-'a'+10):(a>='A'&&a<='F')?(a-'A'+10):-1;
        int vb = (b>='0'&&b<='9')?(b-'0'):(b>='a'&&b<='f')?(b-'a'+10):(b>='A'&&b<='F')?(b-'A'+10):-1;
        if (va < 0 || vb < 0) return 0;
        out[i] = (uint8_t)((va << 4) | vb);
    }
    return 1;
}

static int is_lower_sha256(const char *s) {
    if (!s || strlen(s) != 64) return 0;
    for (int i = 0; i < 64; ++i) {
        char c = s[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 0;
    }
    return 1;
}

/* ---------- UTF-8 / UTF-16 & JSON escaping (all rejection-on-truncation) ---------- */
static int utf8_to_wide(const char *s, wchar_t *out, int cap) {
    if (!s || !out || cap <= 0) return 0;
    int req = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, NULL, 0);
    if (req <= 0 || req > cap) return 0;
    return MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, out, cap) == req;
}

static int wide_to_utf8(const wchar_t *w, char *out, int cap) {
    if (!w || !out || cap <= 0) return 0;
    int req = WideCharToMultiByte(CP_UTF8, 0, w, -1, NULL, 0, NULL, NULL);
    if (req <= 0 || req > cap) return 0;
    return WideCharToMultiByte(CP_UTF8, 0, w, -1, out, cap, NULL, NULL) == req;
}

static int json_escape(const char *in, char *out, size_t cap) {
    if (!in || !out || cap == 0) return 0;
    size_t j = 0;
    for (size_t i = 0; in[i]; ++i) {
        unsigned char c = (unsigned char)in[i];
        if (c == '\\' || c == '"') {
            if (j + 2 >= cap) return 0;
            out[j++] = '\\'; out[j++] = (char)c;
        } else if (c == '\n') {
            if (j + 2 >= cap) return 0;
            out[j++] = '\\'; out[j++] = 'n';
        } else if (c == '\r') {
            if (j + 2 >= cap) return 0;
            out[j++] = '\\'; out[j++] = 'r';
        } else if (c == '\t') {
            if (j + 2 >= cap) return 0;
            out[j++] = '\\'; out[j++] = 't';
        } else if (c < 0x20) {
            if (j + 6 >= cap) return 0;
            int n = snprintf(out + j, cap - j, "\\u%04x", c);
            if (n < 0 || (size_t)n >= cap - j) return 0;
            j += (size_t)n;
        } else {
            if (j + 1 >= cap) return 0;
            out[j++] = (char)c;
        }
    }
    out[j] = '\0';
    return 1;
}

static void utc_iso_now(char out[64]) {
    SYSTEMTIME st;
    GetSystemTime(&st);
    safe_sfmt(out, 64, "NOT_VERIFIED", "Failed formatting UTC timestamp.",
              "%04u-%02u-%02uT%02u:%02u:%02u.%03u000+00:00",
              st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond, st.wMilliseconds);
}

static double qpc_ms(LARGE_INTEGER t0, LARGE_INTEGER t1, LARGE_INTEGER freq) {
    return (double)(t1.QuadPart - t0.QuadPart) * 1000.0 / (double)freq.QuadPart;
}

/* ---------- Path safety: length-checked, no reparse points, disjointness ---------- */
static void strip_trailing_sep(wchar_t *p) {
    size_t len = wcslen(p);
    while (len > 3 && (p[len-1] == L'\\' || p[len-1] == L'/')) {
        p[--len] = L'\0';
    }
}

static int safe_abs_path(const wchar_t *in, wchar_t out[PATH_CAP]) {
    if (!in || !in[0] || wcslen(in) >= PATH_CAP) return 0;
    DWORD n = GetFullPathNameW(in, (DWORD)PATH_CAP, out, NULL);
    if (n == 0 || n >= PATH_CAP) {
        out[0] = L'\0';
        return 0;
    }
    strip_trailing_sep(out);
    wchar_t cur[PATH_CAP];
    if (!try_wcopy(cur, PATH_CAP, out)) return 0;
    for (;;) {
        DWORD attrs = GetFileAttributesW(cur);
        if (attrs != INVALID_FILE_ATTRIBUTES && (attrs & FILE_ATTRIBUTE_REPARSE_POINT)) {
            return 0;
        }
        wchar_t *slash = wcsrchr(cur, L'\\');
        if (!slash || slash <= cur + 2) break;
        *slash = L'\0';
    }
    return 1;
}

static int paths_disjoint(const wchar_t *a, const wchar_t *b) {
    wchar_t la[PATH_CAP], lb[PATH_CAP];
    if (!try_wcopy(la, PATH_CAP, a) || !try_wcopy(lb, PATH_CAP, b)) return 0;
    strip_trailing_sep(la); strip_trailing_sep(lb);
    _wcslwr(la); _wcslwr(lb);
    size_t na = wcslen(la), nb = wcslen(lb);
    if (na == nb && wcscmp(la, lb) == 0) return 0;
    if (nb > na && wcsncmp(lb, la, na) == 0 && lb[na] == L'\\') return 0;
    if (na > nb && wcsncmp(la, lb, nb) == 0 && la[nb] == L'\\') return 0;
    return 1;
}

static int create_dirs_recursive(const wchar_t *path) {
    if (!path || !path[0] || wcslen(path) >= PATH_CAP) return 0;
    DWORD a = GetFileAttributesW(path);
    if (a != INVALID_FILE_ATTRIBUTES) return (a & FILE_ATTRIBUTE_DIRECTORY) != 0;
    wchar_t tmp[PATH_CAP];
    if (!try_wcopy(tmp, PATH_CAP, path)) return 0;
    wchar_t *slash = wcsrchr(tmp, L'\\');
    if (slash && slash > tmp + 2) {
        *slash = L'\0';
        if (!create_dirs_recursive(tmp)) return 0;
    }
    if (CreateDirectoryW(path, NULL)) return 1;
    return GetLastError() == ERROR_ALREADY_EXISTS;
}

/* ---------- Locked Win32 file handles & verified DLL loading ---------- */
static HANDLE open_locked(const wchar_t *path, int is_dir) {
    if (!path || !path[0] || wcslen(path) >= PATH_CAP) return INVALID_HANDLE_VALUE;
    DWORD access = is_dir ? FILE_READ_ATTRIBUTES : GENERIC_READ;
    DWORD flags  = FILE_FLAG_OPEN_REPARSE_POINT | (is_dir ? FILE_FLAG_BACKUP_SEMANTICS : FILE_ATTRIBUTE_NORMAL);
    HANDLE h = CreateFileW(path, access, FILE_SHARE_READ, NULL, OPEN_EXISTING, flags, NULL);
    if (h == INVALID_HANDLE_VALUE) return INVALID_HANDLE_VALUE;
    FILE_ATTRIBUTE_TAG_INFO tag;
    if (!GetFileInformationByHandleEx(h, FileAttributeTagInfo, &tag, sizeof(tag))) {
        CloseHandle(h); return INVALID_HANDLE_VALUE;
    }
    if ((tag.FileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DEVICE)) != 0 ||
        ((tag.FileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0) != (is_dir != 0)) {
        CloseHandle(h); return INVALID_HANDLE_VALUE;
    }
    return h;
}

static int hash_handle_sha256(HANDLE h, uint64_t expected_size, uint8_t out[32]) {
    LARGE_INTEGER zero = {0};
    if (!SetFilePointerEx(h, zero, NULL, FILE_BEGIN)) return 0;
    uint8_t *buf = (uint8_t *)malloc(CHUNK_BYTES);
    if (!buf) return 0;
    sha256_ctx ctx; sha256_init(&ctx);
    uint64_t total = 0;
    DWORD got = 0;
    int ok = 1;
    while (ReadFile(h, buf, CHUNK_BYTES, &got, NULL)) {
        if (got == 0) break;
        sha256_update(&ctx, buf, got);
        total += got;
    }
    free(buf);
    if (expected_size != (uint64_t)-1 && total != expected_size) ok = 0;
    sha256_final(&ctx, out);
    return ok;
}

static uint8_t *read_bounded_file(const wchar_t *path, size_t max_bytes, size_t *out_len) {
    HANDLE h = open_locked(path, 0);
    if (h == INVALID_HANDLE_VALUE) return NULL;
    LARGE_INTEGER sz;
    if (!GetFileSizeEx(h, &sz) || sz.QuadPart <= 0 || (uint64_t)sz.QuadPart > max_bytes) {
        CloseHandle(h); return NULL;
    }
    size_t len = (size_t)sz.QuadPart;
    uint8_t *buf = (uint8_t *)malloc(len + 1);
    if (!buf) { CloseHandle(h); return NULL; }
    size_t off = 0;
    while (off < len) {
        DWORD chunk = (len - off > 16U*1024U*1024U) ? (16U*1024U*1024U) : (DWORD)(len - off);
        DWORD got = 0;
        if (!ReadFile(h, buf + off, chunk, &got, NULL) || got == 0) {
            free(buf); CloseHandle(h); return NULL;
        }
        off += got;
    }
    DWORD extra = 0; uint8_t one = 0;
    if (ReadFile(h, &one, 1, &extra, NULL) && extra != 0) {
        free(buf); CloseHandle(h); return NULL;
    }
    CloseHandle(h);
    buf[len] = 0;
    *out_len = len;
    return buf;
}

static HMODULE load_verified_dll(const wchar_t *dll_path, const char *expected_sha_hex, uint64_t max_bytes) {
    wchar_t safe[PATH_CAP];
    if (!safe_abs_path(dll_path, safe)) return NULL;
    wchar_t parent[PATH_CAP];
    if (!try_wcopy(parent, PATH_CAP, safe)) return NULL;
    wchar_t *sl = wcsrchr(parent, L'\\');
    if (!sl) return NULL;
    *sl = L'\0';
    HANDLE hp = open_locked(parent, 1);
    if (hp == INVALID_HANDLE_VALUE) return NULL;
    HANDLE hf = open_locked(safe, 0);
    if (hf == INVALID_HANDLE_VALUE) { CloseHandle(hp); return NULL; }
    BY_HANDLE_FILE_INFORMATION fi;
    if (!GetFileInformationByHandle(hf, &fi)) { CloseHandle(hf); CloseHandle(hp); return NULL; }
    uint64_t fsz = ((uint64_t)fi.nFileSizeHigh << 32) | fi.nFileSizeLow;
    if (fsz == 0 || (max_bytes && fsz > max_bytes)) { CloseHandle(hf); CloseHandle(hp); return NULL; }
    uint8_t digest[32];
    if (!hash_handle_sha256(hf, fsz, digest)) { CloseHandle(hf); CloseHandle(hp); return NULL; }
    char hex[65]; hex_encode(digest, 32, hex);
    if (expected_sha_hex && _stricmp(hex, expected_sha_hex) != 0) {
        CloseHandle(hf); CloseHandle(hp); return NULL;
    }
    HMODULE hm = LoadLibraryExW(safe, NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!hm) { CloseHandle(hf); CloseHandle(hp); return NULL; }
    wchar_t mod_path[PATH_CAP];
    DWORD mn = GetModuleFileNameW(hm, mod_path, (DWORD)PATH_CAP);
    int same = 0;
    if (mn > 0 && mn < PATH_CAP) {
        HANDLE hmod = open_locked(mod_path, 0);
        if (hmod != INVALID_HANDLE_VALUE) {
            BY_HANDLE_FILE_INFORMATION mfi;
            if (GetFileInformationByHandle(hmod, &mfi) &&
                mfi.dwVolumeSerialNumber == fi.dwVolumeSerialNumber &&
                mfi.nFileIndexHigh == fi.nFileIndexHigh &&
                mfi.nFileIndexLow == fi.nFileIndexLow) {
                same = 1;
            }
            CloseHandle(hmod);
        }
    }
    CloseHandle(hf);
    CloseHandle(hp);
    if (!same) { FreeLibrary(hm); return NULL; }
    return hm;
}

/* ---------- Minimal bounds-checked JSON helpers (reject truncation!) ---------- */
static const char *skip_ws(const char *p, const char *end) {
    while (p < end && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) ++p;
    return p;
}

static const char *parse_json_string(const char *p, const char *end, char *out, size_t cap) {
    p = skip_ws(p, end);
    if (p >= end || *p != '"') return NULL;
    ++p;
    size_t j = 0;
    while (p < end && *p != '"') {
        char c = *p++;
        if (c == '\\') {
            if (p >= end) return NULL;
            char esc = *p++;
            if (esc == '"' || esc == '\\' || esc == '/') c = esc;
            else if (esc == 'n') c = '\n';
            else if (esc == 'r') c = '\r';
            else if (esc == 't') c = '\t';
            else return NULL;
        }
        if (out) {
            if (j + 1 >= cap) return NULL; /* reject truncation instead of silently cutting! */
            out[j++] = c;
        }
    }
    if (p >= end || *p != '"') return NULL;
    if (out) out[j] = '\0';
    return p + 1;
}

static const char *parse_json_uint64(const char *p, const char *end, uint64_t *val) {
    p = skip_ws(p, end);
    if (p >= end || *p < '0' || *p > '9') return NULL;
    uint64_t v = 0;
    while (p < end && *p >= '0' && *p <= '9') {
        uint64_t digit = (uint64_t)(*p - '0');
        if (v > (UINT64_MAX - digit) / 10ULL) return NULL;
        v = v * 10ULL + digit;
        ++p;
    }
    *val = v;
    return p;
}

static const char *find_key_in_span(const char *start, const char *end, const char *key) {
    size_t klen = strlen(key);
    const char *p = start;
    while (p < end) {
        if (*p == '"') {
            const char *ks = p + 1;
            const char *ke = ks;
            while (ke < end && *ke != '"') {
                if (*ke == '\\' && ke + 1 < end) ke += 2;
                else ++ke;
            }
            if (ke >= end) return NULL;
            const char *after = skip_ws(ke + 1, end);
            if (after < end && *after == ':' && (size_t)(ke - ks) == klen && memcmp(ks, key, klen) == 0) {
                return skip_ws(after + 1, end);
            }
            p = ke + 1;
        } else {
            ++p;
        }
    }
    return NULL;
}

static const char *skip_balanced(const char *p, const char *end, char open_c, char close_c) {
    p = skip_ws(p, end);
    if (p >= end || *p != open_c) return NULL;
    int depth = 0;
    int in_str = 0;
    while (p < end) {
        char c = *p++;
        if (in_str) {
            if (c == '\\' && p < end) ++p;
            else if (c == '"') in_str = 0;
        } else {
            if (c == '"') in_str = 1;
            else if (c == open_c) ++depth;
            else if (c == close_c) { if (--depth == 0) return p; }
        }
    }
    return NULL;
}

typedef struct {
    uint64_t offset;
    uint64_t bytes;
    uint8_t  sha256[32];
} chunk_spec;

typedef struct {
    char       path[64];
    uint64_t   bytes;
    uint8_t    sha256[32];
    char       sha256_hex[65];
    chunk_spec *chunks;
    size_t     chunk_count;
} dist_file_spec;

/* ---------- Multi-threaded AVX2 MB8 verifier ---------- */
typedef int (*mb8_supported_fn)(void);
typedef int (*mb8_equal_fn)(const void *const *ptrs, size_t len, uint8_t *out256, volatile int *stop_flag);

typedef struct {
    const uint8_t *base;
    const chunk_spec *chunks;
    size_t full_count;
    size_t group_count;
    volatile LONG next_group;
    volatile int stop_flag;
    volatile LONG failed;
    mb8_equal_fn mb8_equal;
} mb8_work;

static DWORD WINAPI mb8_worker_proc(LPVOID arg) {
    mb8_work *w = (mb8_work *)arg;
    uint8_t out[256];
    for (;;) {
        if (w->stop_flag) return 0;
        LONG gi = InterlockedIncrement(&w->next_group) - 1;
        if ((size_t)gi >= w->group_count) return 0;
        size_t start = (size_t)gi * 8U;
        size_t cnt = w->full_count - start;
        if (cnt > 8U) cnt = 8U;
        const void *ptrs[8];
        for (size_t i = 0; i < 8U; ++i) {
            size_t idx = start + (i < cnt ? i : cnt - 1U);
            ptrs[i] = w->base + w->chunks[idx].offset;
        }
        int rc = w->mb8_equal(ptrs, CHUNK_BYTES, out, &w->stop_flag);
        if (rc == 1 || w->stop_flag) return 0;
        if (rc != 0) {
            w->stop_flag = 1;
            InterlockedExchange(&w->failed, 1);
            return 1;
        }
        for (size_t i = 0; i < cnt; ++i) {
            if (memcmp(out + i * 32U, w->chunks[start + i].sha256, 32U) != 0) {
                w->stop_flag = 1;
                InterlockedExchange(&w->failed, 1);
                return 1;
            }
        }
    }
}

static int verify_mapped_chunks(const uint8_t *base, const dist_file_spec *spec, mb8_equal_fn mb8_equal) {
    size_t full_count = 0;
    for (size_t i = 0; i < spec->chunk_count; ++i) {
        if (spec->chunks[i].bytes == CHUNK_BYTES) ++full_count;
    }
    if (mb8_equal && full_count >= 8U && full_count == spec->chunk_count - (spec->chunks[spec->chunk_count - 1].bytes != CHUNK_BYTES ? 1U : 0U)) {
        mb8_work work;
        memset(&work, 0, sizeof(work));
        work.base = base;
        work.chunks = spec->chunks;
        work.full_count = full_count;
        work.group_count = (full_count + 7U) / 8U;
        work.mb8_equal = mb8_equal;

        SYSTEM_INFO si; GetSystemInfo(&si);
        DWORD ncpu = si.dwNumberOfProcessors ? si.dwNumberOfProcessors : 1;
        if (ncpu > 12) ncpu = 12;
        if (ncpu > work.group_count) ncpu = (DWORD)work.group_count;

        HANDLE threads[12];
        DWORD started = 0;
        for (DWORD i = 0; i < ncpu; ++i) {
            HANDLE t = CreateThread(NULL, 0, mb8_worker_proc, &work, 0, NULL);
            if (t) threads[started++] = t;
        }
        if (full_count < spec->chunk_count) {
            const chunk_spec *tail = &spec->chunks[spec->chunk_count - 1];
            uint8_t dig[32];
            sha256_bytes(base + tail->offset, (size_t)tail->bytes, dig);
            if (memcmp(dig, tail->sha256, 32U) != 0) {
                work.stop_flag = 1;
                InterlockedExchange(&work.failed, 1);
            }
        }
        if (started > 0) {
            WaitForMultipleObjects(started, threads, TRUE, INFINITE);
            for (DWORD i = 0; i < started; ++i) CloseHandle(threads[i]);
        }
        return work.failed == 0;
    }
    for (size_t i = 0; i < spec->chunk_count; ++i) {
        uint8_t dig[32];
        sha256_bytes(base + spec->chunks[i].offset, (size_t)spec->chunks[i].bytes, dig);
        if (memcmp(dig, spec->chunks[i].sha256, 32U) != 0) return 0;
    }
    return 1;
}

/* ---------- Atomic JSON write ---------- */
static int atomic_write_text(const wchar_t *path, const char *text, char out_sha_hex[65]) {
    size_t len = strlen(text);
    uint8_t dig[32];
    sha256_bytes((const uint8_t *)text, len, dig);
    if (out_sha_hex) hex_encode(dig, 32, out_sha_hex);

    wchar_t tmp[PATH_CAP];
    if (!try_wfmt(tmp, PATH_CAP, L"%ls.tmp-%lu", path, (unsigned long)GetCurrentProcessId())) return 0;
    HANDLE h = CreateFileW(tmp, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return 0;
    DWORD written = 0;
    BOOL ok = WriteFile(h, text, (DWORD)len, &written, NULL) && written == (DWORD)len;
    CloseHandle(h);
    if (!ok) { DeleteFileW(tmp); return 0; }
    if (!MoveFileExW(tmp, path, MOVEFILE_REPLACE_EXISTING)) { DeleteFileW(tmp); return 0; }
    return 1;
}

/* ---------- Window close helper on timeout ---------- */
static BOOL CALLBACK enum_close_cb(HWND hwnd, LPARAM lparam) {
    DWORD pid = 0;
    GetWindowThreadProcessId(hwnd, &pid);
    if (pid == (DWORD)lparam) PostMessageW(hwnd, WM_CLOSE, 0, 0);
    return TRUE;
}

/* ---------- Child environment builder (strips GODOT_* & key env vars) ---------- */
static int env_key_blocked(const wchar_t *entry) {
    const wchar_t *eq = wcschr(entry, L'=');
    if (!eq || eq == entry) return 0;
    size_t klen = (size_t)(eq - entry);
    if (klen >= 6 && _wcsnicmp(entry, L"GODOT_", 6) == 0) return 1;
    static const wchar_t *const BLOCKED[] = {
        L"APPDATA", L"LOCALAPPDATA", L"TEMP", L"TMP", L"TMPDIR",
        L"GRG_GODOT_ASSET_KEY_HEX", L"GRG_GODOT_ASSET_KEY_VERSION",
        L"SCRIPT_AES256_ENCRYPTION_KEY", L"GODOT_SCRIPT_ENCRYPTION_KEY",
        L"GRG_RELEASE_SIGNING_SEED_HEX", L"GRG_RELEASE_SIGNING_KEY_VERSION"
    };
    for (size_t i = 0; i < sizeof(BLOCKED)/sizeof(BLOCKED[0]); ++i) {
        if (wcslen(BLOCKED[i]) == klen && _wcsnicmp(entry, BLOCKED[i], klen) == 0) return 1;
    }
    return 0;
}

static wchar_t *build_child_env(const wchar_t *prof, const wchar_t *tmp_dir) {
    LPWCH cur = GetEnvironmentStringsW();
    if (!cur) return NULL;
    size_t cap = 65536, used = 0;
    wchar_t *buf = (wchar_t *)malloc(cap * sizeof(wchar_t));
    if (!buf) { FreeEnvironmentStringsW(cur); return NULL; }

    for (const wchar_t *p = cur; *p; p += wcslen(p) + 1) {
        if (env_key_blocked(p)) continue;
        size_t n = wcslen(p) + 1;
        while (used + n + 4096 > cap) {
            cap *= 2;
            wchar_t *nb = (wchar_t *)realloc(buf, cap * sizeof(wchar_t));
            if (!nb) { free(buf); FreeEnvironmentStringsW(cur); return NULL; }
            buf = nb;
        }
        memcpy(buf + used, p, n * sizeof(wchar_t));
        used += n;
    }
    FreeEnvironmentStringsW(cur);

    const wchar_t *keys[5] = { L"APPDATA", L"LOCALAPPDATA", L"TEMP", L"TMP", L"TMPDIR" };
    const wchar_t *vals[5] = { prof, prof, tmp_dir, tmp_dir, tmp_dir };
    for (int i = 0; i < 5; ++i) {
        wchar_t line[PATH_CAP + 32U];
        if (!try_wfmt(line, PATH_CAP + 32U, L"%ls=%ls", keys[i], vals[i])) {
            free(buf);
            return NULL;
        }
        size_t n = wcslen(line) + 1U;
        while (used + n + 4 > cap) {
            cap *= 2;
            wchar_t *nb = (wchar_t *)realloc(buf, cap * sizeof(wchar_t));
            if (!nb) { free(buf); return NULL; }
            buf = nb;
        }
        memcpy(buf + used, line, n * sizeof(wchar_t));
        used += n;
    }
    buf[used++] = L'\0';
    return buf;
}

static int valid_resolution_w(const wchar_t *s) {
    const wchar_t *x = wcschr(s, L'x');
    if (!x || x == s || !x[1] || wcschr(x + 1, L'x')) return 0;
    size_t l1 = (size_t)(x - s), l2 = wcslen(x + 1);
    if (l1 < 1 || l1 > 4 || l2 < 1 || l2 > 4 || s[0] == L'0' || x[1] == L'0') return 0;
    for (size_t i = 0; i < l1; ++i) if (s[i] < L'0' || s[i] > L'9') return 0;
    for (size_t i = 0; i < l2; ++i) if (x[1+i] < L'0' || x[1+i] > L'9') return 0;
    return 1;
}

static int check_dist_dir_exact(const wchar_t *dist_dir, const char **err_code) {
    wchar_t pat[PATH_CAP];
    if (!try_wfmt(pat, PATH_CAP, L"%ls\\*", dist_dir)) {
        *err_code = "INVALID_LAUNCH_OPTIONS";
        return 0;
    }
    WIN32_FIND_DATAW fd;
    HANDLE hf = FindFirstFileW(pat, &fd);
    if (hf == INVALID_HANDLE_VALUE) { *err_code = "RELEASE_FILE_MISSING"; return 0; }
    int seen[4] = {0, 0, 0, 0};
    int dirty = 0;
    do {
        if (wcscmp(fd.cFileName, L".") == 0 || wcscmp(fd.cFileName, L"..") == 0) continue;
        int matched = -1;
        for (int i = 0; i < 4; ++i) {
            if (wcscmp(fd.cFileName, REQUIRED_FILES_W[i]) == 0) { matched = i; break; }
        }
        if (matched < 0 || (fd.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT))) {
            dirty = 1;
        } else {
            seen[matched] = 1;
        }
    } while (FindNextFileW(hf, &fd));
    FindClose(hf);
    for (int i = 0; i < 4; ++i) {
        if (!seen[i]) { *err_code = "RELEASE_FILE_MISSING"; return 0; }
    }
    if (dirty) { *err_code = "RELEASE_CANDIDATE_DIRTY"; return 0; }
    return 1;
}

typedef const char *(*sodium_ver_fn)(void);
typedef int (*sodium_init_fn)(void);
typedef int (*sodium_verify_fn)(const uint8_t *sig, const uint8_t *m, uint64_t mlen, const uint8_t *pk);

int wmain(int argc, wchar_t **argv) {
    LARGE_INTEGER freq, t_start;
    QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&t_start);

    double timeout_sec = 0.0;
    int isolated_profile = 0;
    wchar_t root_arg[PATH_CAP] = {0};
    wchar_t profile_override[PATH_CAP] = {0};
    wchar_t evidence_override[PATH_CAP] = {0};
    wchar_t capture_arg[PATH_CAP] = {0};
    wchar_t resolution[32] = L"1280x800";

    const char *PATH_TOO_LONG = "Path argument exceeds supported maximum length (1039 characters); choose a shorter path.";

    for (int i = 1; i < argc; ++i) {
        if (wcscmp(argv[i], L"--isolated-profile") == 0) {
            isolated_profile = 1;
        } else if (wcscmp(argv[i], L"--root") == 0) {
            if (i + 1 >= argc) fail_json("INVALID_LAUNCH_OPTIONS", "Missing value for --root.");
            safe_wcopy(root_arg, PATH_CAP, argv[++i], "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        } else if (wcsncmp(argv[i], L"--root=", 7) == 0) {
            safe_wcopy(root_arg, PATH_CAP, argv[i] + 7, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        } else if (wcscmp(argv[i], L"--profile-dir") == 0) {
            if (i + 1 >= argc) fail_json("INVALID_LAUNCH_OPTIONS", "Missing value for --profile-dir.");
            safe_wcopy(profile_override, PATH_CAP, argv[++i], "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        } else if (wcsncmp(argv[i], L"--profile-dir=", 14) == 0) {
            safe_wcopy(profile_override, PATH_CAP, argv[i] + 14, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        } else if (wcscmp(argv[i], L"--evidence") == 0) {
            if (i + 1 >= argc) fail_json("INVALID_LAUNCH_OPTIONS", "Missing value for --evidence.");
            safe_wcopy(evidence_override, PATH_CAP, argv[++i], "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        } else if (wcsncmp(argv[i], L"--evidence=", 11) == 0) {
            safe_wcopy(evidence_override, PATH_CAP, argv[i] + 11, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        } else if (wcscmp(argv[i], L"--capture") == 0) {
            if (i + 1 >= argc) fail_json("INVALID_LAUNCH_OPTIONS", "Missing value for --capture.");
            safe_wcopy(capture_arg, PATH_CAP, argv[++i], "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        } else if (wcsncmp(argv[i], L"--capture=", 10) == 0) {
            safe_wcopy(capture_arg, PATH_CAP, argv[i] + 10, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        } else if (wcscmp(argv[i], L"--resolution") == 0) {
            if (i + 1 >= argc) fail_json("INVALID_LAUNCH_OPTIONS", "Missing value for --resolution.");
            safe_wcopy(resolution, 32, argv[++i], "INVALID_LAUNCH_OPTIONS", "Invalid window resolution.");
        } else if (wcsncmp(argv[i], L"--resolution=", 13) == 0) {
            safe_wcopy(resolution, 32, argv[i] + 13, "INVALID_LAUNCH_OPTIONS", "Invalid window resolution.");
        } else if (argv[i][0] != L'-') {
            wchar_t *ep = NULL;
            timeout_sec = wcstod(argv[i], &ep);
            if (!ep || *ep != L'\0' || timeout_sec < 0.0) fail_json("INVALID_LAUNCH_OPTIONS", "Invalid timeout value.");
        } else {
            fail_json("INVALID_LAUNCH_OPTIONS", "Unknown CLI argument.");
        }
    }
    if (!valid_resolution_w(resolution)) fail_json("INVALID_LAUNCH_OPTIONS", "Invalid window resolution.");

    wchar_t exe_path[PATH_CAP], exe_dir[PATH_CAP];
    DWORD en = GetModuleFileNameW(NULL, exe_path, (DWORD)PATH_CAP);
    if (en == 0 || en >= PATH_CAP) fail_json("INVALID_LAUNCH_OPTIONS", "Launcher executable path exceeds supported length.");
    safe_wcopy(exe_dir, PATH_CAP, exe_path, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
    wchar_t *esl = wcsrchr(exe_dir, L'\\');
    if (!esl) fail_json("NOT_VERIFIED", "Invalid launcher directory.");
    *esl = L'\0';

    wchar_t root_dir[PATH_CAP];
    if (!safe_abs_path(root_arg[0] ? root_arg : exe_dir, root_dir)) {
        fail_json("INVALID_LAUNCH_OPTIONS", "Root directory is too long, invalid, or contains a symlink/junction.");
    }

    wchar_t dist_dir[PATH_CAP], auth_dir[PATH_CAP], man_path[PATH_CAP], sig_path[PATH_CAP], pub_path[PATH_CAP];
    safe_wfmt(dist_dir, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\m3-signed-release", root_dir);
    safe_wfmt(auth_dir, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\m3-authority", root_dir);
    safe_wfmt(man_path, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\release.json", auth_dir);
    safe_wfmt(sig_path, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\release.ed25519", auth_dir);
    safe_wfmt(pub_path, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\trusted-public.json", auth_dir);

    wchar_t s_dist[PATH_CAP], s_man[PATH_CAP], s_sig[PATH_CAP], s_pub[PATH_CAP];
    if (!safe_abs_path(dist_dir, s_dist) || !safe_abs_path(man_path, s_man) ||
        !safe_abs_path(sig_path, s_sig) || !safe_abs_path(pub_path, s_pub)) {
        fail_json("INVALID_LAUNCH_OPTIONS", "Release or authority path exceeds supported length or contains symlink/junction.");
    }
    if (!paths_disjoint(s_dist, s_man) || !paths_disjoint(s_dist, s_sig)) {
        fail_json("RELEASE_MANIFEST_INVALID", "Authority files must be outside release directory.");
    }

    /* Evidence directory (brand-new per launch) */
    wchar_t s_ev[PATH_CAP];
    if (evidence_override[0]) {
        if (!safe_abs_path(evidence_override, s_ev)) {
            fail_json("INVALID_LAUNCH_OPTIONS", "Evidence path exceeds supported length or contains symlink/junction.");
        }
    } else {
        wchar_t ev_root[PATH_CAP], ev_raw[PATH_CAP];
        safe_wfmt(ev_root, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\manual-launch-evidence", root_dir);
        SYSTEMTIME st; GetSystemTime(&st);
        LARGE_INTEGER now_q; QueryPerformanceCounter(&now_q);
        safe_wfmt(ev_raw, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG,
                  L"%ls\\run-%04u%02u%02uT%02u%02u%02u%03uZ-%lu-%llu",
                  ev_root, st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond, st.wMilliseconds,
                  (unsigned long)GetCurrentProcessId(), (unsigned long long)(now_q.QuadPart & 0xFFFFFu));
        if (!safe_abs_path(ev_raw, s_ev)) {
            fail_json("INVALID_LAUNCH_OPTIONS", "Evidence path exceeds supported length or contains symlink/junction.");
        }
    }
    if (GetFileAttributesW(s_ev) != INVALID_FILE_ATTRIBUTES) {
        fail_json("OUTPUT_EXISTS", "Evidence directory already exists.");
    }
    if (!paths_disjoint(s_dist, s_ev) || !paths_disjoint(s_ev, s_man) || !paths_disjoint(s_ev, s_sig)) {
        fail_json("RELEASE_MANIFEST_INVALID", "Evidence directory must be disjoint from release and authority.");
    }

    /* Pre-validate derived receipt paths fit within PATH_CAP before any I/O */
    wchar_t gate_path[PATH_CAP], spawn_path[PATH_CAP], runtime_path[PATH_CAP], log_path[PATH_CAP];
    safe_wfmt(gate_path, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\runtime-gate.json", s_ev);
    safe_wfmt(spawn_path, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\runtime-spawn.json", s_ev);
    safe_wfmt(runtime_path, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\runtime.json", s_ev);
    safe_wfmt(log_path, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\runtime.log", s_ev);
    {
        wchar_t tmp_probe[PATH_CAP];
        safe_wfmt(tmp_probe, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls.tmp-%lu", spawn_path, (unsigned long)GetCurrentProcessId());
    }

    /* Profile directory validation (including derived \tmp / \runtime-profile length check) */
    wchar_t s_prof[PATH_CAP] = {0};
    wchar_t prof_use[PATH_CAP], tmp_use[PATH_CAP];
    const char *prof_mode;
    if (isolated_profile) {
        safe_wfmt(prof_use, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\runtime-profile", s_ev);
        safe_wcopy(tmp_use, PATH_CAP, prof_use, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        prof_mode = "isolated";
    } else {
        wchar_t prof_raw[PATH_CAP];
        if (profile_override[0]) {
            safe_wcopy(prof_raw, PATH_CAP, profile_override, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        } else {
            safe_wfmt(prof_raw, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\player-profile", root_dir);
        }
        if (!safe_abs_path(prof_raw, s_prof)) {
            fail_json("INVALID_LAUNCH_OPTIONS", "Profile path exceeds supported length or contains symlink/junction.");
        }
        if (!paths_disjoint(s_prof, s_dist) || !paths_disjoint(s_prof, s_ev) ||
            !paths_disjoint(s_prof, s_man) || !paths_disjoint(s_prof, s_sig)) {
            fail_json("INVALID_LAUNCH_OPTIONS", "Persistent profile directory must be disjoint from release, authority and evidence.");
        }
        safe_wcopy(prof_use, PATH_CAP, s_prof, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        safe_wfmt(tmp_use, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\tmp", prof_use);
        prof_mode = "persistent";
    }

    /* Pre-validate trial.exe + full child command line fit within bounds before verification */
    wchar_t exe_trial[PATH_CAP], cmdline[CMD_CAP];
    safe_wfmt(exe_trial, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\trial.exe", s_dist);
    if (capture_arg[0]) {
        wchar_t cap_posix[PATH_CAP];
        safe_wcopy(cap_posix, PATH_CAP, capture_arg, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG);
        for (wchar_t *q = cap_posix; *q; ++q) if (*q == L'\\') *q = L'/';
        safe_wfmt(cmdline, CMD_CAP, "INVALID_LAUNCH_OPTIONS", "Launch command line exceeds supported maximum length.",
                  L"\"%ls\" --windowed --resolution %ls -- \"--capture=%ls\"", exe_trial, resolution, cap_posix);
    } else {
        safe_wfmt(cmdline, CMD_CAP, "INVALID_LAUNCH_OPTIONS", "Launch command line exceeds supported maximum length.",
                  L"\"%ls\" --windowed --resolution %ls", exe_trial, resolution);
    }

    /* Parse trusted-public.json */
    size_t pub_len = 0;
    uint8_t *pub_raw = read_bounded_file(s_pub, 65536, &pub_len);
    if (!pub_raw) fail_json("RELEASE_MANIFEST_INVALID", "Cannot read trusted-public.json.");
    const char *ps = (const char *)pub_raw, *pe = ps + pub_len;
    char build_id[128]={0}, plan_sha[80]={0}, man_sha_pin[80]={0}, pk_hex[80]={0}, sod_rel[512]={0}, sod_sha[80]={0};
    uint64_t signer_ver = 0;
    const char *v;
    if (!(v = find_key_in_span(ps, pe, "build_id")) || !parse_json_string(v, pe, build_id, sizeof(build_id)) ||
        !(v = find_key_in_span(ps, pe, "plan_sha256")) || !parse_json_string(v, pe, plan_sha, sizeof(plan_sha)) ||
        !(v = find_key_in_span(ps, pe, "manifest_sha256")) || !parse_json_string(v, pe, man_sha_pin, sizeof(man_sha_pin)) ||
        !(v = find_key_in_span(ps, pe, "signer_version")) || !parse_json_uint64(v, pe, &signer_ver) ||
        !(v = find_key_in_span(ps, pe, "public_key_hex")) || !parse_json_string(v, pe, pk_hex, sizeof(pk_hex)) ||
        !(v = find_key_in_span(ps, pe, "libsodium_sha256")) || !parse_json_string(v, pe, sod_sha, sizeof(sod_sha))) {
        fail_json("RELEASE_MANIFEST_INVALID", "trusted-public.json missing or overlong required fields.");
    }
    if ((v = find_key_in_span(ps, pe, "libsodium_rel")) != NULL) {
        if (!parse_json_string(v, pe, sod_rel, sizeof(sod_rel))) {
            fail_json("RELEASE_MANIFEST_INVALID", "Invalid or overlong libsodium_rel in trusted-public.json.");
        }
    } else {
        if (!try_acopy(sod_rel, sizeof(sod_rel), "runtime-deps/libsodium.dll")) {
            fail_json("RELEASE_MANIFEST_INVALID", "Invalid default libsodium_rel.");
        }
    }
    free(pub_raw);

    uint8_t pub_key[32];
    if (!is_lower_sha256(plan_sha) || !is_lower_sha256(man_sha_pin) || !is_lower_sha256(sod_sha) || !hex_decode(pk_hex, pub_key, 32)) {
        fail_json("RELEASE_SIGNER_UNTRUSTED", "Invalid pin or public key in trusted-public.json.");
    }

    /* Read & pin release.json */
    size_t man_len = 0;
    uint8_t *man_raw = read_bounded_file(s_man, MANIFEST_LIMIT, &man_len);
    if (!man_raw) fail_json("RELEASE_MANIFEST_INVALID", "Cannot read bounded release.json.");
    uint8_t man_dig[32]; char man_hex[65];
    sha256_bytes(man_raw, man_len, man_dig);
    hex_encode(man_dig, 32, man_hex);
    if (strcmp(man_hex, man_sha_pin) != 0) fail_json("RELEASE_MANIFEST_PIN", "release.json differs from pinned SHA-256.");

    /* Read detached 64-byte Ed25519 signature */
    size_t sig_len = 0;
    uint8_t *sig_raw = read_bounded_file(s_sig, 64, &sig_len);
    if (!sig_raw || sig_len != 64) fail_json("RELEASE_SIGNATURE_INVALID", "release.ed25519 missing or wrong size.");
    uint8_t sig_dig[32]; char sig_hex[65];
    sha256_bytes(sig_raw, 64, sig_dig);
    hex_encode(sig_dig, 32, sig_hex);

    /* Load verified libsodium.dll (1.0.21) & verify Ed25519 in GRGRelease-v1\0 domain */
    wchar_t sod_rel_w[512], sod_path[PATH_CAP];
    if (!utf8_to_wide(sod_rel, sod_rel_w, 512)) fail_json("INVALID_LAUNCH_OPTIONS", "Invalid or overlong libsodium_rel path.");
    for (wchar_t *q = sod_rel_w; *q; ++q) if (*q == L'/') *q = L'\\';
    safe_wfmt(sod_path, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\%ls", root_dir, sod_rel_w);
    HMODULE h_sod = load_verified_dll(sod_path, sod_sha, 0);
    if (!h_sod) fail_json("NOT_VERIFIED", "Failed to verify and load pinned libsodium.dll.");
    sodium_ver_fn fn_sver = (sodium_ver_fn)GetProcAddress(h_sod, "sodium_version_string");
    sodium_init_fn fn_sinit = (sodium_init_fn)GetProcAddress(h_sod, "sodium_init");
    sodium_verify_fn fn_verify = (sodium_verify_fn)GetProcAddress(h_sod, "crypto_sign_verify_detached");
    if (!fn_sver || !fn_sinit || !fn_verify || strcmp(fn_sver(), SODIUM_VER_STR) != 0 || fn_sinit() < 0) {
        fail_json("NOT_VERIFIED", "Unsupported libsodium version or init failure.");
    }

    uint8_t *dom_msg = (uint8_t *)malloc(RELEASE_DOM_LEN + man_len);
    if (!dom_msg) fail_json("NOT_VERIFIED", "Out of memory.");
    memcpy(dom_msg, RELEASE_DOMAIN, RELEASE_DOM_LEN);
    memcpy(dom_msg + RELEASE_DOM_LEN, man_raw, man_len);
    int vrc = fn_verify(sig_raw, dom_msg, (uint64_t)(RELEASE_DOM_LEN + man_len), pub_key);
    free(dom_msg);
    if (vrc != 0) fail_json("RELEASE_SIGNATURE_INVALID", "Ed25519 rejected release.json in GRGRelease-v1 domain.");

    /* Parse verified release.json fields, 4 files, and file_chunks */
    const char *ms = (const char *)man_raw, *me = ms + man_len;
    char m_bid[128]={0}, m_alg[32]={0}, m_created[64]={0};
    uint64_t m_schema = 0;
    if (!(v = find_key_in_span(ms, me, "schema")) || !parse_json_uint64(v, me, &m_schema) || m_schema != 2 ||
        !(v = find_key_in_span(ms, me, "algorithm")) || !parse_json_string(v, me, m_alg, sizeof(m_alg)) || strcmp(m_alg, "SHA256") != 0 ||
        !(v = find_key_in_span(ms, me, "build_id")) || !parse_json_string(v, me, m_bid, sizeof(m_bid)) || strcmp(m_bid, build_id) != 0 ||
        !(v = find_key_in_span(ms, me, "created_utc")) || !parse_json_string(v, me, m_created, sizeof(m_created))) {
        fail_json("RELEASE_MANIFEST_INVALID", "Manifest header fields mismatch.");
    }

    const char *prot_start = find_key_in_span(ms, me, "protection");
    const char *prot_end = prot_start ? skip_balanced(prot_start, me, '{', '}') : NULL;
    if (!prot_start || !prot_end) fail_json("RELEASE_MANIFEST_INVALID", "Missing protection object.");
    char p_plan[80]={0}, p_eng[32]={0}, p_tgt[32]={0}, p_adap[32]={0};
    if (!(v = find_key_in_span(prot_start, prot_end, "plan_sha256")) || !parse_json_string(v, prot_end, p_plan, sizeof(p_plan)) ||
        strcmp(p_plan, plan_sha) != 0) {
        fail_json("RELEASE_PLAN_MISMATCH", "Manifest plan_sha256 disagrees with independent pin.");
    }
    if (!(v = find_key_in_span(prot_start, prot_end, "engine")) || !parse_json_string(v, prot_end, p_eng, sizeof(p_eng)) || strcmp(p_eng, "godot") != 0 ||
        !(v = find_key_in_span(prot_start, prot_end, "target")) || !parse_json_string(v, prot_end, p_tgt, sizeof(p_tgt)) || strcmp(p_tgt, "windows-x86_64") != 0 ||
        !(v = find_key_in_span(prot_start, prot_end, "adapter_version")) || !parse_json_string(v, prot_end, p_adap, sizeof(p_adap)) || strcmp(p_adap, "0.3.0-m3") != 0) {
        fail_json("RELEASE_MANIFEST_INVALID", "Invalid protection engine/target/adapter.");
    }
    const char *sig_obj = find_key_in_span(prot_start, prot_end, "signer");
    const char *sig_obj_end = sig_obj ? skip_balanced(sig_obj, prot_end, '{', '}') : NULL;
    uint64_t m_sver = 0;
    if (!sig_obj || !sig_obj_end || !(v = find_key_in_span(sig_obj, sig_obj_end, "version")) ||
        !parse_json_uint64(v, sig_obj_end, &m_sver) || m_sver != signer_ver) {
        fail_json("RELEASE_SIGNER_UNTRUSTED", "Manifest signer version mismatch.");
    }

    const char *files_arr = find_key_in_span(ms, prot_start, "files");
    const char *files_end = files_arr ? skip_balanced(files_arr, prot_start, '[', ']') : NULL;
    if (!files_arr || !files_end) fail_json("RELEASE_MANIFEST_INVALID", "Missing top-level files array.");

    dist_file_spec specs[4];
    memset(specs, 0, sizeof(specs));
    const char *fp = skip_ws(files_arr + 1, files_end);
    for (int i = 0; i < 4; ++i) {
        const char *oe = skip_balanced(fp, files_end, '{', '}');
        if (!oe) fail_json("RELEASE_MANIFEST_INVALID", "Expected 4 immutable distribution files.");
        if (!(v = find_key_in_span(fp, oe, "path")) || !parse_json_string(v, oe, specs[i].path, sizeof(specs[i].path)) ||
            strcmp(specs[i].path, REQUIRED_FILES[i]) != 0 ||
            !(v = find_key_in_span(fp, oe, "bytes")) || !parse_json_uint64(v, oe, &specs[i].bytes) || specs[i].bytes == 0 ||
            !(v = find_key_in_span(fp, oe, "sha256")) || !parse_json_string(v, oe, specs[i].sha256_hex, sizeof(specs[i].sha256_hex)) ||
            !hex_decode(specs[i].sha256_hex, specs[i].sha256, 32)) {
            fail_json("RELEASE_MANIFEST_INVALID", "Invalid immutable file entry.");
        }
        fp = skip_ws(oe, files_end);
        if (fp < files_end && *fp == ',') fp = skip_ws(fp + 1, files_end);
    }

    const char *fc_obj = find_key_in_span(prot_start, prot_end, "file_chunks");
    const char *fc_end = fc_obj ? skip_balanced(fc_obj, prot_end, '{', '}') : NULL;
    if (!fc_obj || !fc_end) fail_json("RELEASE_MANIFEST_INVALID", "Missing file_chunks policy.");
    uint64_t fc_ver = 0, fc_cbytes = 0;
    if (!(v = find_key_in_span(fc_obj, fc_end, "version")) || !parse_json_uint64(v, fc_end, &fc_ver) || fc_ver != 1 ||
        !(v = find_key_in_span(fc_obj, fc_end, "chunk_bytes")) || !parse_json_uint64(v, fc_end, &fc_cbytes) || fc_cbytes != CHUNK_BYTES) {
        fail_json("RELEASE_MANIFEST_INVALID", "Unsupported file_chunks version or chunk_bytes.");
    }
    const char *fcf_arr = find_key_in_span(fc_obj, fc_end, "files");
    const char *fcf_end = fcf_arr ? skip_balanced(fcf_arr, fc_end, '[', ']') : NULL;
    if (!fcf_arr || !fcf_end) fail_json("RELEASE_MANIFEST_INVALID", "Missing file_chunks.files.");
    const char *cp = skip_ws(fcf_arr + 1, fcf_end);
    for (int i = 0; i < 4; ++i) {
        const char *oe = skip_balanced(cp, fcf_end, '{', '}');
        if (!oe) fail_json("RELEASE_MANIFEST_INVALID", "Incomplete file_chunks.files.");
        char cpath[64]={0}, cfsha[80]={0};
        if (!(v = find_key_in_span(cp, oe, "path")) || !parse_json_string(v, oe, cpath, sizeof(cpath)) || strcmp(cpath, specs[i].path) != 0 ||
            !(v = find_key_in_span(cp, oe, "file_sha256")) || !parse_json_string(v, oe, cfsha, sizeof(cfsha)) || strcmp(cfsha, specs[i].sha256_hex) != 0) {
            fail_json("RELEASE_MANIFEST_INVALID", "Chunk file metadata disagrees with files inventory.");
        }
        const char *carr = find_key_in_span(cp, oe, "chunks");
        const char *cend = carr ? skip_balanced(carr, oe, '[', ']') : NULL;
        if (!carr || !cend) fail_json("RELEASE_MANIFEST_INVALID", "Missing chunks array.");
        size_t expected_cnt = (size_t)((specs[i].bytes + CHUNK_BYTES - 1ULL) / CHUNK_BYTES);
        if (expected_cnt == 0 || expected_cnt > MAX_CHUNKS_PER_FILE) fail_json("RELEASE_MANIFEST_INVALID", "Chunk count out of bounds.");
        specs[i].chunks = (chunk_spec *)calloc(expected_cnt, sizeof(chunk_spec));
        if (!specs[i].chunks) fail_json("NOT_VERIFIED", "Out of memory.");
        specs[i].chunk_count = expected_cnt;
        const char *ep = skip_ws(carr + 1, cend);
        for (size_t ci = 0; ci < expected_cnt; ++ci) {
            const char *ce = skip_balanced(ep, cend, '{', '}');
            if (!ce) fail_json("RELEASE_MANIFEST_INVALID", "Truncated chunks list.");
            uint64_t off = 0, cb = 0; char csha[80]={0};
            uint64_t exp_off = (uint64_t)ci * CHUNK_BYTES;
            uint64_t rem = specs[i].bytes - exp_off;
            uint64_t exp_b = rem < CHUNK_BYTES ? rem : CHUNK_BYTES;
            if (!(v = find_key_in_span(ep, ce, "offset")) || !parse_json_uint64(v, ce, &off) || off != exp_off ||
                !(v = find_key_in_span(ep, ce, "bytes")) || !parse_json_uint64(v, ce, &cb) || cb != exp_b ||
                !(v = find_key_in_span(ep, ce, "sha256")) || !parse_json_string(v, ce, csha, sizeof(csha)) ||
                !hex_decode(csha, specs[i].chunks[ci].sha256, 32)) {
                fail_json("RELEASE_MANIFEST_INVALID", "Invalid chunk entry.");
            }
            specs[i].chunks[ci].offset = off;
            specs[i].chunks[ci].bytes = cb;
            ep = skip_ws(ce, cend);
            if (ep < cend && *ep == ',') ep = skip_ws(ep + 1, cend);
        }
        cp = skip_ws(oe, fcf_end);
        if (cp < fcf_end && *cp == ',') cp = skip_ws(cp + 1, fcf_end);
    }

    const char *dir_err = NULL;
    if (!check_dist_dir_exact(s_dist, &dir_err)) {
        fail_json(dir_err, "Distribution directory missing required file or contains unexpected entry.");
    }

    /* Load verified AVX2 MB8 helper next to launcher EXE (fallback to scalar SHA-256 if unsupported) */
    mb8_equal_fn fn_mb8 = NULL;
    wchar_t mb8_path[PATH_CAP];
    if (try_wfmt(mb8_path, PATH_CAP, L"%ls\\grg_sha256_mb8_win64.dll", exe_dir)) {
        HMODULE h_mb8 = load_verified_dll(mb8_path, MB8_PINNED_SHA, MB8_MAX_BYTES);
        if (h_mb8) {
            mb8_supported_fn fn_sup = (mb8_supported_fn)GetProcAddress(h_mb8, "grg_sha256_mb8_supported");
            mb8_equal_fn fn_eq = (mb8_equal_fn)GetProcAddress(h_mb8, "grg_sha256_mb8_equal");
            if (fn_sup && fn_eq && fn_sup() == 1) fn_mb8 = fn_eq;
        }
    }

    HANDLE h_dir = open_locked(s_dist, 1);
    if (h_dir == INVALID_HANDLE_VALUE) fail_json("RELEASE_FILE_CHANGED", "Cannot lock distribution directory.");
    HANDLE h_files[4] = { INVALID_HANDLE_VALUE, INVALID_HANDLE_VALUE, INVALID_HANDLE_VALUE, INVALID_HANDLE_VALUE };
    HANDLE h_maps[4]  = { NULL, NULL, NULL, NULL };
    void  *p_views[4] = { NULL, NULL, NULL, NULL };
    uint64_t total_hashed = 0;
    int read_calls = 0;

    for (int i = 0; i < 4; ++i) {
        wchar_t fp_w[PATH_CAP];
        safe_wfmt(fp_w, PATH_CAP, "INVALID_LAUNCH_OPTIONS", PATH_TOO_LONG, L"%ls\\%ls", s_dist, REQUIRED_FILES_W[i]);
        h_files[i] = open_locked(fp_w, 0);
        if (h_files[i] == INVALID_HANDLE_VALUE) fail_json("RELEASE_FILE_CHANGED", "Cannot lock distribution file.");
        BY_HANDLE_FILE_INFORMATION fi_before, fi_after;
        if (!GetFileInformationByHandle(h_files[i], &fi_before)) fail_json("RELEASE_FILE_CHANGED", "Cannot stat locked file.");
        uint64_t actual_sz = ((uint64_t)fi_before.nFileSizeHigh << 32) | fi_before.nFileSizeLow;
        if (actual_sz != specs[i].bytes) fail_json("RELEASE_FILE_CHANGED", "Distribution file size differs from signed manifest.");

        if (specs[i].chunk_count > 1) {
            h_maps[i] = CreateFileMappingW(h_files[i], NULL, PAGE_READONLY, 0, 0, NULL);
            if (!h_maps[i]) fail_json("RELEASE_FILE_CHANGED", "Cannot map distribution file.");
            p_views[i] = MapViewOfFile(h_maps[i], FILE_MAP_READ, 0, 0, (SIZE_T)actual_sz);
            if (!p_views[i]) fail_json("RELEASE_FILE_CHANGED", "Cannot view mapped distribution file.");
            if (!verify_mapped_chunks((const uint8_t *)p_views[i], &specs[i], fn_mb8)) {
                fail_json("RELEASE_FILE_CHANGED", "Distribution file chunk failed SHA-256 verification.");
            }
        } else {
            uint8_t *buf = (uint8_t *)malloc((size_t)actual_sz);
            if (!buf) fail_json("NOT_VERIFIED", "Out of memory.");
            DWORD got = 0;
            if (!ReadFile(h_files[i], buf, (DWORD)actual_sz, &got, NULL) || (uint64_t)got != actual_sz) {
                free(buf); fail_json("RELEASE_FILE_CHANGED", "Short read on locked distribution file.");
            }
            ++read_calls;
            uint8_t dig[32];
            sha256_bytes(buf, (size_t)actual_sz, dig);
            free(buf);
            if (memcmp(dig, specs[i].sha256, 32U) != 0 || memcmp(dig, specs[i].chunks[0].sha256, 32U) != 0) {
                fail_json("RELEASE_FILE_CHANGED", "Distribution file SHA-256 differs from signed manifest.");
            }
        }
        if (!GetFileInformationByHandle(h_files[i], &fi_after) ||
            fi_after.nFileSizeHigh != fi_before.nFileSizeHigh ||
            fi_after.nFileSizeLow != fi_before.nFileSizeLow ||
            fi_after.nFileIndexHigh != fi_before.nFileIndexHigh ||
            fi_after.nFileIndexLow != fi_before.nFileIndexLow ||
            fi_after.ftLastWriteTime.dwLowDateTime != fi_before.ftLastWriteTime.dwLowDateTime ||
            fi_after.ftLastWriteTime.dwHighDateTime != fi_before.ftLastWriteTime.dwHighDateTime) {
            fail_json("RELEASE_FILE_CHANGED", "Distribution file modified during verification.");
        }
        total_hashed += actual_sz;
    }

    /* Persist durable runtime-gate.json BEFORE creating game process */
    if (!create_dirs_recursive(s_ev)) fail_json("NOT_VERIFIED", "Cannot create evidence directory.");
    char verified_utc[64]; utc_iso_now(verified_utc);
    char gate_json[8192];
    safe_sfmt(gate_json, sizeof(gate_json), "NOT_VERIFIED", "runtime-gate.json buffer overflow.",
        "{\n"
        "  \"status\": \"VERIFIED\",\n"
        "  \"domain\": \"GRGRelease-v1\",\n"
        "  \"algorithm\": \"Ed25519\",\n"
        "  \"libsodium\": \"%s\",\n"
        "  \"build_id\": \"%s\",\n"
        "  \"plan_sha256\": \"%s\",\n"
        "  \"release_utc\": \"%s\",\n"
        "  \"verified_utc\": \"%s\",\n"
        "  \"manifest_sha256\": \"%s\",\n"
        "  \"signature_sha256\": \"%s\",\n"
        "  \"integrity_io\": {\n"
        "    \"method\": \"signed-sha256-chunks-v1\",\n"
        "    \"file_streams\": 4,\n"
        "    \"read_calls\": %d,\n"
        "    \"bytes_hashed\": %llu,\n"
        "    \"files\": [\n"
        "      {\"path\": \"%s\", \"bytes_hashed\": %llu, \"chunks\": %zu},\n"
        "      {\"path\": \"%s\", \"bytes_hashed\": %llu, \"chunks\": %zu},\n"
        "      {\"path\": \"%s\", \"bytes_hashed\": %llu, \"chunks\": %zu},\n"
        "      {\"path\": \"%s\", \"bytes_hashed\": %llu, \"chunks\": %zu}\n"
        "    ]\n"
        "  },\n"
        "  \"files\": [\n"
        "    {\"path\": \"%s\", \"bytes\": %llu, \"sha256\": \"%s\"},\n"
        "    {\"path\": \"%s\", \"bytes\": %llu, \"sha256\": \"%s\"},\n"
        "    {\"path\": \"%s\", \"bytes\": %llu, \"sha256\": \"%s\"},\n"
        "    {\"path\": \"%s\", \"bytes\": %llu, \"sha256\": \"%s\"}\n"
        "  ]\n"
        "}\n",
        SODIUM_VER_STR, build_id, plan_sha, m_created, verified_utc, man_hex, sig_hex,
        read_calls, (unsigned long long)total_hashed,
        specs[0].path, (unsigned long long)specs[0].bytes, specs[0].chunk_count,
        specs[1].path, (unsigned long long)specs[1].bytes, specs[1].chunk_count,
        specs[2].path, (unsigned long long)specs[2].bytes, specs[2].chunk_count,
        specs[3].path, (unsigned long long)specs[3].bytes, specs[3].chunk_count,
        specs[0].path, (unsigned long long)specs[0].bytes, specs[0].sha256_hex,
        specs[1].path, (unsigned long long)specs[1].bytes, specs[1].sha256_hex,
        specs[2].path, (unsigned long long)specs[2].bytes, specs[2].sha256_hex,
        specs[3].path, (unsigned long long)specs[3].bytes, specs[3].sha256_hex
    );

    char gate_sha[65];
    if (!atomic_write_text(gate_path, gate_json, gate_sha)) fail_json("NOT_VERIFIED", "Failed writing runtime-gate.json.");
    if (!check_dist_dir_exact(s_dist, &dir_err)) fail_json(dir_err, "Distribution directory changed before spawn.");

    /* Create profile directories after gate passes */
    if (isolated_profile) {
        if (!CreateDirectoryW(prof_use, NULL)) fail_json("NOT_VERIFIED", "Cannot create runtime-profile.");
    } else {
        if (!create_dirs_recursive(prof_use)) fail_json("NOT_VERIFIED", "Cannot create player-profile.");
        if (!create_dirs_recursive(tmp_use)) fail_json("NOT_VERIFIED", "Cannot create player-profile tmp.");
    }

    wchar_t *child_env = build_child_env(prof_use, tmp_use);
    if (!child_env) fail_json("NOT_VERIFIED", "Failed building child environment.");

    SECURITY_ATTRIBUTES sa = { sizeof(sa), NULL, TRUE };
    HANDLE h_log = CreateFileW(log_path, GENERIC_WRITE, FILE_SHARE_READ, &sa, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h_log == INVALID_HANDLE_VALUE) fail_json("NOT_VERIFIED", "Cannot create runtime.log.");

    STARTUPINFOW si; memset(&si, 0, sizeof(si));
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = NULL;
    si.hStdOutput = h_log;
    si.hStdError = h_log;

    PROCESS_INFORMATION pi; memset(&pi, 0, sizeof(pi));
    LARGE_INTEGER t_spawn; QueryPerformanceCounter(&t_spawn);
    double verify_ms = qpc_ms(t_start, t_spawn, freq);

    BOOL spawned = CreateProcessW(exe_trial, cmdline, NULL, NULL, TRUE, CREATE_UNICODE_ENVIRONMENT, child_env, s_dist, &si, &pi);
    free(child_env);
    CloseHandle(h_log);
    if (!spawned) fail_json("WINDOW_POST_SPAWN_FAILED", "CreateProcessW failed for trial.exe.");

    char started_utc[64]; utc_iso_now(started_utc);
    char ev_u8[PATH_CAP * 3U], ev_esc[PATH_CAP * 6U];
    char prof_u8[PATH_CAP * 3U], prof_esc[PATH_CAP * 6U];
    char dist_u8[PATH_CAP * 3U], dist_esc[PATH_CAP * 6U];
    if (!wide_to_utf8(s_ev, ev_u8, (int)sizeof(ev_u8)) || !json_escape(ev_u8, ev_esc, sizeof(ev_esc)) ||
        !wide_to_utf8(prof_use, prof_u8, (int)sizeof(prof_u8)) || !json_escape(prof_u8, prof_esc, sizeof(prof_esc)) ||
        !wide_to_utf8(s_dist, dist_u8, (int)sizeof(dist_u8)) || !json_escape(dist_u8, dist_esc, sizeof(dist_esc))) {
        fail_json("NOT_VERIFIED", "UTF-8/JSON encoding overflow for launch receipt paths.");
    }

    char spawn_json[16384];
    safe_sfmt(spawn_json, sizeof(spawn_json), "NOT_VERIFIED", "runtime-spawn.json buffer overflow.",
        "{\n"
        "  \"mode\": \"windowed\",\n"
        "  \"profile_mode\": \"%s\",\n"
        "  \"profile_dir\": \"%s\",\n"
        "  \"start_count\": 1,\n"
        "  \"process_id\": %lu,\n"
        "  \"started_utc\": \"%s\",\n"
        "  \"cwd\": \"%s\",\n"
        "  \"verified_manifest_sha256\": \"%s\",\n"
        "  \"plan_sha256\": \"%s\",\n"
        "  \"gate_receipt_sha256\": \"%s\",\n"
        "  \"verification_ms\": %.3f\n"
        "}\n",
        prof_mode, prof_esc, (unsigned long)pi.dwProcessId, started_utc, dist_esc, man_hex, plan_sha, gate_sha, verify_ms
    );
    atomic_write_text(spawn_path, spawn_json, NULL);

    int timed_out = 0;
    if (timeout_sec > 0.0) {
        DWORD wait_ms = (DWORD)(timeout_sec * 1000.0);
        if (WaitForSingleObject(pi.hProcess, wait_ms) == WAIT_TIMEOUT) {
            timed_out = 1;
            EnumWindows(enum_close_cb, (LPARAM)pi.dwProcessId);
            if (WaitForSingleObject(pi.hProcess, 3000) == WAIT_TIMEOUT) {
                TerminateProcess(pi.hProcess, 0);
                WaitForSingleObject(pi.hProcess, 5000);
            }
        }
    } else {
        WaitForSingleObject(pi.hProcess, INFINITE);
    }

    DWORD exit_code = 1;
    GetExitCodeProcess(pi.hProcess, &exit_code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);

    LARGE_INTEGER t_end; QueryPerformanceCounter(&t_end);
    double elapsed_ms = qpc_ms(t_spawn, t_end, freq);
    char ended_utc[64]; utc_iso_now(ended_utc);

    char log_sha[65] = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";
    HANDLE h_log_r = open_locked(log_path, 0);
    if (h_log_r != INVALID_HANDLE_VALUE) {
        uint8_t ldig[32];
        if (hash_handle_sha256(h_log_r, (uint64_t)-1, ldig)) hex_encode(ldig, 32, log_sha);
        CloseHandle(h_log_r);
    }

    char runtime_json[16384];
    safe_sfmt(runtime_json, sizeof(runtime_json), "NOT_VERIFIED", "runtime.json buffer overflow.",
        "{\n"
        "  \"mode\": \"windowed\",\n"
        "  \"profile_mode\": \"%s\",\n"
        "  \"profile_dir\": \"%s\",\n"
        "  \"start_count\": 1,\n"
        "  \"process_id\": %lu,\n"
        "  \"started_utc\": \"%s\",\n"
        "  \"ended_utc\": \"%s\",\n"
        "  \"exit_code\": %lu,\n"
        "  \"timed_out\": %s,\n"
        "  \"verification_ms\": %.3f,\n"
        "  \"elapsed_ms\": %.3f,\n"
        "  \"verified_manifest_sha256\": \"%s\",\n"
        "  \"plan_sha256\": \"%s\",\n"
        "  \"gate_receipt_sha256\": \"%s\",\n"
        "  \"log\": {\"path\": \"runtime.log\", \"sha256\": \"%s\"}\n"
        "}\n",
        prof_mode, prof_esc, (unsigned long)pi.dwProcessId, started_utc, ended_utc,
        (unsigned long)exit_code, timed_out ? "true" : "false", verify_ms, elapsed_ms,
        man_hex, plan_sha, gate_sha, log_sha
    );
    atomic_write_text(runtime_path, runtime_json, NULL);

    /* Strict LIFO release of mapped views, mappings, file handles, dir handle */
    for (int i = 3; i >= 0; --i) {
        if (p_views[i]) UnmapViewOfFile(p_views[i]);
        if (h_maps[i]) CloseHandle(h_maps[i]);
        if (h_files[i] != INVALID_HANDLE_VALUE) CloseHandle(h_files[i]);
        free(specs[i].chunks);
    }
    CloseHandle(h_dir);
    free(man_raw);
    free(sig_raw);

    if (!check_dist_dir_exact(s_dist, &dir_err)) fail_json(dir_err, "Distribution directory changed after exit.");
    if (exit_code != 0) fail_json("WINDOW_EXIT_FAILED", "Verified windowed game exited with non-zero code.");

    printf(
        "{\n"
        "  \"status\": \"VERIFIED_AND_EXITED\",\n"
        "  \"launcher\": \"native-win64\",\n"
        "  \"profile_mode\": \"%s\",\n"
        "  \"libsodium\": \"%s\",\n"
        "  \"verification_ms\": %.3f,\n"
        "  \"elapsed_ms\": %.3f,\n"
        "  \"exit_code\": %lu,\n"
        "  \"timed_out\": %s,\n"
        "  \"evidence\": \"%s\"\n"
        "}\n",
        prof_mode, SODIUM_VER_STR, verify_ms, elapsed_ms, (unsigned long)exit_code,
        timed_out ? "true" : "false", ev_esc
    );
    return 0;
}
