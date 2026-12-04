/*
 * Self-contained FIPS 180-4 8-way AVX2 multi-buffer SHA-256 helper for
 * game-release-guard Godot release verification.
 *
 * - Pure standard SHA-256 (FIPS 180-4), computing 8 independent equal-length
 *   messages simultaneously across 8 x 32-bit AVX2 lanes.
 * - Zero global mutable state; fully reentrant and thread-safe.
 * - Runtime CPUID + OSXSAVE/XGETBV feature check before AVX2 execution.
 * - Cooperative cancellation via volatile stop_flag checked every 16 KiB.
 * - Zero external CRT/DLL imports when linked with -nostdlib on Win64.
 */
#include <immintrin.h>
#include <stddef.h>
#include <stdint.h>

#if defined(_WIN32)
#define GRG_EXPORT __declspec(dllexport)
#else
#define GRG_EXPORT __attribute__((visibility("default")))
#endif

static const uint32_t SHA256_K[64] = {
    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u,
    0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
    0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u,
    0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
    0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu,
    0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
    0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u,
    0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
    0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u,
    0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
    0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u,
    0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
    0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u,
    0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
    0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u,
    0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u
};

#if defined(_WIN32) && defined(__clang__)
int __stdcall DllMainCRTStartup(void *instance, unsigned long reason, void *reserved) {
    (void)instance;
    (void)reason;
    (void)reserved;
    return 1;
}
#endif

static void cpuid_query(uint32_t leaf, uint32_t subleaf, uint32_t regs[4]) {
#if defined(__x86_64__) || defined(_M_X64)
    uint32_t eax, ebx, ecx, edx;
    __asm__ __volatile__(
        "cpuid"
        : "=a"(eax), "=b"(ebx), "=c"(ecx), "=d"(edx)
        : "a"(leaf), "c"(subleaf)
    );
    regs[0] = eax;
    regs[1] = ebx;
    regs[2] = ecx;
    regs[3] = edx;
#else
    (void)leaf;
    (void)subleaf;
    regs[0] = regs[1] = regs[2] = regs[3] = 0;
#endif
}

static uint64_t xgetbv_0(void) {
#if defined(__x86_64__) || defined(_M_X64)
    uint32_t eax, edx;
    __asm__ __volatile__(
        "xgetbv"
        : "=a"(eax), "=d"(edx)
        : "c"(0)
    );
    return ((uint64_t)edx << 32) | eax;
#else
    return 0;
#endif
}

/* Compiled without AVX2 instructions so it is safe to call on any x86-64 CPU. */
GRG_EXPORT
int grg_sha256_mb8_supported(void) {
    uint32_t regs[4];
    cpuid_query(0, 0, regs);
    if (regs[0] < 7u) {
        return 0;
    }
    cpuid_query(1, 0, regs);
    /* Bit 27 = OSXSAVE, Bit 28 = AVX */
    if ((regs[2] & ((1u << 27) | (1u << 28))) != ((1u << 27) | (1u << 28))) {
        return 0;
    }
    /* OS must save XMM (bit 1) and YMM (bit 2) state */
    if ((xgetbv_0() & 0x6u) != 0x6u) {
        return 0;
    }
    cpuid_query(7, 0, regs);
    /* Bit 5 of EBX = AVX2 */
    return (regs[1] & (1u << 5)) != 0 ? 1 : 0;
}

static inline void store_be32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v >> 24);
    p[1] = (uint8_t)(v >> 16);
    p[2] = (uint8_t)(v >> 8);
    p[3] = (uint8_t)v;
}

static inline void zero_bytes(uint8_t *dst, size_t n) {
    for (size_t i = 0; i < n; ++i) {
        dst[i] = 0;
    }
}

static inline void copy_bytes(uint8_t *dst, const uint8_t *src, size_t n) {
    for (size_t i = 0; i < n; ++i) {
        dst[i] = src[i];
    }
}

__attribute__((target("avx2")))
static inline __m256i rotr_epi32(__m256i x, int n) {
    return _mm256_or_si256(_mm256_srli_epi32(x, n), _mm256_slli_epi32(x, 32 - n));
}

__attribute__((target("avx2")))
static inline void load_8x16_be(const uint8_t *const ptrs[8], size_t off, __m256i W[16]) {
    const __m256i bswap = _mm256_setr_epi8(
        3, 2, 1, 0, 7, 6, 5, 4, 11, 10, 9, 8, 15, 14, 13, 12,
        3, 2, 1, 0, 7, 6, 5, 4, 11, 10, 9, 8, 15, 14, 13, 12);
    for (int half = 0; half < 2; ++half) {
        size_t o = off + (size_t)half * 32u;
        __m256i r0 = _mm256_shuffle_epi8(_mm256_loadu_si256((const __m256i *)(ptrs[0] + o)), bswap);
        __m256i r1 = _mm256_shuffle_epi8(_mm256_loadu_si256((const __m256i *)(ptrs[1] + o)), bswap);
        __m256i r2 = _mm256_shuffle_epi8(_mm256_loadu_si256((const __m256i *)(ptrs[2] + o)), bswap);
        __m256i r3 = _mm256_shuffle_epi8(_mm256_loadu_si256((const __m256i *)(ptrs[3] + o)), bswap);
        __m256i r4 = _mm256_shuffle_epi8(_mm256_loadu_si256((const __m256i *)(ptrs[4] + o)), bswap);
        __m256i r5 = _mm256_shuffle_epi8(_mm256_loadu_si256((const __m256i *)(ptrs[5] + o)), bswap);
        __m256i r6 = _mm256_shuffle_epi8(_mm256_loadu_si256((const __m256i *)(ptrs[6] + o)), bswap);
        __m256i r7 = _mm256_shuffle_epi8(_mm256_loadu_si256((const __m256i *)(ptrs[7] + o)), bswap);

        __m256i t0 = _mm256_unpacklo_epi32(r0, r1);
        __m256i t1 = _mm256_unpackhi_epi32(r0, r1);
        __m256i t2 = _mm256_unpacklo_epi32(r2, r3);
        __m256i t3 = _mm256_unpackhi_epi32(r2, r3);
        __m256i t4 = _mm256_unpacklo_epi32(r4, r5);
        __m256i t5 = _mm256_unpackhi_epi32(r4, r5);
        __m256i t6 = _mm256_unpacklo_epi32(r6, r7);
        __m256i t7 = _mm256_unpackhi_epi32(r6, r7);

        __m256i s0 = _mm256_unpacklo_epi64(t0, t2);
        __m256i s1 = _mm256_unpackhi_epi64(t0, t2);
        __m256i s2 = _mm256_unpacklo_epi64(t1, t3);
        __m256i s3 = _mm256_unpackhi_epi64(t1, t3);
        __m256i s4 = _mm256_unpacklo_epi64(t4, t6);
        __m256i s5 = _mm256_unpackhi_epi64(t4, t6);
        __m256i s6 = _mm256_unpacklo_epi64(t5, t7);
        __m256i s7 = _mm256_unpackhi_epi64(t5, t7);

        int base = half * 8;
        W[base + 0] = _mm256_permute2x128_si256(s0, s4, 0x20);
        W[base + 1] = _mm256_permute2x128_si256(s1, s5, 0x20);
        W[base + 2] = _mm256_permute2x128_si256(s2, s6, 0x20);
        W[base + 3] = _mm256_permute2x128_si256(s3, s7, 0x20);
        W[base + 4] = _mm256_permute2x128_si256(s0, s4, 0x31);
        W[base + 5] = _mm256_permute2x128_si256(s1, s5, 0x31);
        W[base + 6] = _mm256_permute2x128_si256(s2, s6, 0x31);
        W[base + 7] = _mm256_permute2x128_si256(s3, s7, 0x31);
    }
}

#define GRG_RND(a, b, c, d, e, f, g, h, k_idx, wt) do { \
    __m256i S1 = _mm256_xor_si256(rotr_epi32(e, 6), _mm256_xor_si256(rotr_epi32(e, 11), rotr_epi32(e, 25))); \
    __m256i ch = _mm256_xor_si256(_mm256_and_si256(e, f), _mm256_andnot_si256(e, g)); \
    __m256i t1 = _mm256_add_epi32(_mm256_add_epi32(h, S1), _mm256_add_epi32(ch, _mm256_add_epi32(_mm256_set1_epi32((int)SHA256_K[k_idx]), (wt)))); \
    __m256i S0 = _mm256_xor_si256(rotr_epi32(a, 2), _mm256_xor_si256(rotr_epi32(a, 13), rotr_epi32(a, 22))); \
    __m256i maj = _mm256_or_si256(_mm256_and_si256(a, b), _mm256_and_si256(c, _mm256_or_si256(a, b))); \
    d = _mm256_add_epi32(d, t1); \
    h = _mm256_add_epi32(t1, _mm256_add_epi32(S0, maj)); \
} while (0)

#define GRG_WEXP(i) do { \
    __m256i w15 = W[((i) - 15) & 15]; \
    __m256i w2  = W[((i) - 2) & 15]; \
    __m256i s0 = _mm256_xor_si256(rotr_epi32(w15, 7), _mm256_xor_si256(rotr_epi32(w15, 18), _mm256_srli_epi32(w15, 3))); \
    __m256i s1 = _mm256_xor_si256(rotr_epi32(w2, 17), _mm256_xor_si256(rotr_epi32(w2, 19), _mm256_srli_epi32(w2, 10))); \
    W[(i) & 15] = _mm256_add_epi32(_mm256_add_epi32(W[(i) & 15], s0), _mm256_add_epi32(W[((i) - 7) & 15], s1)); \
} while (0)

#define GRG_RND8_INIT(base) \
    GRG_RND(a, b, c, d, e, f, g, h, (base) + 0, W[(base) + 0]); \
    GRG_RND(h, a, b, c, d, e, f, g, (base) + 1, W[(base) + 1]); \
    GRG_RND(g, h, a, b, c, d, e, f, (base) + 2, W[(base) + 2]); \
    GRG_RND(f, g, h, a, b, c, d, e, (base) + 3, W[(base) + 3]); \
    GRG_RND(e, f, g, h, a, b, c, d, (base) + 4, W[(base) + 4]); \
    GRG_RND(d, e, f, g, h, a, b, c, (base) + 5, W[(base) + 5]); \
    GRG_RND(c, d, e, f, g, h, a, b, (base) + 6, W[(base) + 6]); \
    GRG_RND(b, c, d, e, f, g, h, a, (base) + 7, W[(base) + 7])

#define GRG_RND8_EXP(base) \
    GRG_WEXP((base) + 0); GRG_RND(a, b, c, d, e, f, g, h, (base) + 0, W[((base) + 0) & 15]); \
    GRG_WEXP((base) + 1); GRG_RND(h, a, b, c, d, e, f, g, (base) + 1, W[((base) + 1) & 15]); \
    GRG_WEXP((base) + 2); GRG_RND(g, h, a, b, c, d, e, f, (base) + 2, W[((base) + 2) & 15]); \
    GRG_WEXP((base) + 3); GRG_RND(f, g, h, a, b, c, d, e, (base) + 3, W[((base) + 3) & 15]); \
    GRG_WEXP((base) + 4); GRG_RND(e, f, g, h, a, b, c, d, (base) + 4, W[((base) + 4) & 15]); \
    GRG_WEXP((base) + 5); GRG_RND(d, e, f, g, h, a, b, c, (base) + 5, W[((base) + 5) & 15]); \
    GRG_WEXP((base) + 6); GRG_RND(c, d, e, f, g, h, a, b, (base) + 6, W[((base) + 6) & 15]); \
    GRG_WEXP((base) + 7); GRG_RND(b, c, d, e, f, g, h, a, (base) + 7, W[((base) + 7) & 15])

__attribute__((target("avx2")))
static inline void compress_8x(__m256i H[8], __m256i W[16]) {
    __m256i a = H[0], b = H[1], c = H[2], d = H[3];
    __m256i e = H[4], f = H[5], g = H[6], h = H[7];

    GRG_RND8_INIT(0);
    GRG_RND8_INIT(8);
    GRG_RND8_EXP(16);
    GRG_RND8_EXP(24);
    GRG_RND8_EXP(32);
    GRG_RND8_EXP(40);
    GRG_RND8_EXP(48);
    GRG_RND8_EXP(56);

    H[0] = _mm256_add_epi32(H[0], a);
    H[1] = _mm256_add_epi32(H[1], b);
    H[2] = _mm256_add_epi32(H[2], c);
    H[3] = _mm256_add_epi32(H[3], d);
    H[4] = _mm256_add_epi32(H[4], e);
    H[5] = _mm256_add_epi32(H[5], f);
    H[6] = _mm256_add_epi32(H[6], g);
    H[7] = _mm256_add_epi32(H[7], h);
}

/*
 * Return codes:
 *   0 = completed all 8 SHA-256 digests
 *   1 = aborted early because *stop_flag became non-zero
 *  -1 = invalid arguments
 */
GRG_EXPORT
__attribute__((target("avx2")))
int grg_sha256_mb8_equal(const uint8_t *const ptrs[8], size_t length, uint8_t out[256], volatile const int *stop_flag) {
    if (!ptrs || !out) {
        return -1;
    }
    const uint8_t *p[8];
    for (int i = 0; i < 8; ++i) {
        if (!ptrs[i] && length > 0) {
            return -1;
        }
        p[i] = ptrs[i];
    }

    __m256i H[8] = {
        _mm256_set1_epi32((int)0x6a09e667u), _mm256_set1_epi32((int)0xbb67ae85u),
        _mm256_set1_epi32((int)0x3c6ef372u), _mm256_set1_epi32((int)0xa54ff53au),
        _mm256_set1_epi32((int)0x510e527fu), _mm256_set1_epi32((int)0x9b05688cu),
        _mm256_set1_epi32((int)0x1f83d9abu), _mm256_set1_epi32((int)0x5be0cd19u)
    };
    __m256i W[16];

    size_t full = length & ~(size_t)63u;
    for (size_t off = 0; off < full; off += 64u) {
        if (stop_flag && (off & 16383u) == 0u && *stop_flag) {
            return 1;
        }
        load_8x16_be(p, off, W);
        compress_8x(H, W);
    }
    if (stop_flag && *stop_flag) {
        return 1;
    }

    uint8_t pad[8][128];
    size_t rem = length - full;
    uint64_t bitlen = (uint64_t)length * 8u;
    size_t pad_blocks = (rem + 9u <= 64u) ? 1u : 2u;
    for (int i = 0; i < 8; ++i) {
        zero_bytes(pad[i], pad_blocks * 64u);
        if (rem) {
            copy_bytes(pad[i], p[i] + full, rem);
        }
        pad[i][rem] = 0x80u;
        size_t pos = pad_blocks * 64u - 8u;
        store_be32(pad[i] + pos, (uint32_t)(bitlen >> 32));
        store_be32(pad[i] + pos + 4u, (uint32_t)bitlen);
    }
    const uint8_t *pp[8] = {pad[0], pad[1], pad[2], pad[3], pad[4], pad[5], pad[6], pad[7]};
    for (size_t b = 0; b < pad_blocks; ++b) {
        load_8x16_be(pp, b * 64u, W);
        compress_8x(H, W);
    }

    uint32_t lane[8][8];
    for (int i = 0; i < 8; ++i) {
        _mm256_storeu_si256((__m256i *)lane[i], H[i]);
    }
    for (int l = 0; l < 8; ++l) {
        for (int w = 0; w < 8; ++w) {
            store_be32(out + (size_t)l * 32u + (size_t)w * 4u, lane[w][l]);
        }
    }
    return 0;
}
