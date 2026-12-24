// The inner pixel loops of pkg/film. All other code is in Blood. The functions keep no state.
// Each function returns 1, or 0 and no output if a length does not fit.
// The vector types are extensions of Clang and GCC. They work on each processor.
#include <stddef.h>
#include <stdint.h>
#include <string.h>

typedef uint8_t u8x4 __attribute__((vector_size(4)));
typedef uint16_t u16x4 __attribute__((vector_size(8)));
typedef uint32_t u32x4 __attribute__((vector_size(16)));

// out[i] = the sum of weights[k] * src[k * stride + i]. The weights add up to 256.
int32_t bloodshot_film_mix_rows(const uint8_t *restrict src, size_t src_len, uint64_t stride, const uint16_t *weights, size_t count,
                                uint16_t *restrict out, size_t n) {
    if (count == 0 || n > stride || src_len < n || (src_len - n) / stride < count - 1) return 0;
    const uint8_t *b = src + stride;
    const uint16_t w0 = weights[0];
    size_t done = 1;
    if (count == 1) {
        for (size_t i = 0; i < n; i++) out[i] = (uint16_t)(src[i] * w0);
    } else if (count == 2) {
        const uint16_t w1 = weights[1];
        for (size_t i = 0; i < n; i++) out[i] = (uint16_t)(src[i] * w0 + b[i] * w1);
        done = 2;
    } else {
        const uint8_t *c = b + stride;
        const uint16_t w1 = weights[1], w2 = weights[2];
        for (size_t i = 0; i < n; i++) out[i] = (uint16_t)(src[i] * w0 + b[i] * w1 + c[i] * w2);
        done = 3;
    }
    for (; done < count; done++) {
        const uint8_t *row = src + done * stride;
        const uint16_t w = weights[done];
        for (size_t i = 0; i < n; i++) out[i] = (uint16_t)(out[i] + row[i] * w);
    }
    return 1;
}

static inline u32x4 load(const uint16_t *p) {
    u16x4 v;
    memcpy(&v, p, 8);
    return __builtin_convertvector(v, u32x4);
}

static inline void store(uint8_t *p, u32x4 sum) {
    u8x4 v = __builtin_convertvector((sum + (1u << 22)) >> 23, u8x4);
    memcpy(p, &v, 4);
}

// Pixel i of `out` is the sum of `taps` pixels of `row`, from pixel first[i]. The weights of one pixel add up to 32768.
// `first` never goes down, so a check of its last value is enough.
int32_t bloodshot_film_mix_columns(const uint16_t *restrict row, size_t row_len, const uint32_t *restrict first, size_t n,
                                   const uint16_t *restrict weights, size_t weights_len, uint8_t *restrict out, size_t out_len) {
    if (n == 0 || out_len != n * 4 || weights_len % n != 0) return 0;
    const size_t taps = weights_len / n;
    if (taps == 0 || ((size_t)first[n - 1] + taps) * 4 > row_len) return 0;
    if (taps == 1) {
        for (size_t i = 0; i < n; i++) store(out + i * 4, load(row + first[i] * 4) * weights[i]);
    } else if (taps == 2) {
        for (size_t i = 0; i < n; i++) {
            const uint16_t *p = row + first[i] * 4, *w = weights + i * 2;
            store(out + i * 4, load(p) * w[0] + load(p + 4) * w[1]);
        }
    } else if (taps == 3) {
        for (size_t i = 0; i < n; i++) {
            const uint16_t *p = row + first[i] * 4, *w = weights + i * 3;
            store(out + i * 4, load(p) * w[0] + load(p + 4) * w[1] + load(p + 8) * w[2]);
        }
    } else {
        for (size_t i = 0; i < n; i++) {
            const uint16_t *p = row + first[i] * 4, *w = weights + i * taps;
            u32x4 sum = {0};
            for (size_t k = 0; k < taps; k++) sum += load(p + k * 4) * w[k];
            store(out + i * 4, sum);
        }
    }
    return 1;
}

// Add one row to the sums. 256 rows fit.
int32_t bloodshot_film_add_row(const uint8_t *restrict row, size_t n, uint16_t *restrict sums, size_t sums_len) {
    if (n != sums_len) return 0;
    for (size_t i = 0; i < n; i++) sums[i] = (uint16_t)(sums[i] + row[i]);
    return 1;
}

// out[i] = sums[i] / count. `factor` is 65536 / count + 1, which gives the exact quotient for 32 rows or less.
int32_t bloodshot_film_end_row(const uint16_t *restrict sums, size_t sums_len, uint32_t factor, uint8_t *restrict out, size_t n) {
    if (n != sums_len) return 0;
    for (size_t i = 0; i < n; i++) {
        const uint32_t v = (sums[i] * factor) >> 16;
        out[i] = (uint8_t)(v > 255 ? 255 : v);
    }
    return 1;
}
