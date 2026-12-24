// Glyph bitmaps for pkg/paint. All state is behind one lock, so any thread can call.
#include <fontconfig/fontconfig.h>
#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_ADVANCES_H
#include FT_MULTIPLE_MASTERS_H
#include FT_OUTLINE_H
#include <math.h>
#include <pthread.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum { MAX_FACES = 8, MAX_MISSES = 64, WEIGHT = 600 };

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static FT_Library library;
static FT_Face faces[MAX_FACES];
static int face_count;
static bool started;
static uint32_t misses[MAX_MISSES];
static unsigned miss_count;
// A test can hide the fonts from its own thread.
static _Thread_local bool hidden;

static void set_weight(FT_Face face) {
    if (!FT_HAS_MULTIPLE_MASTERS(face)) return;
    FT_MM_Var *axes = NULL;
    if (FT_Get_MM_Var(face, &axes)) return;
    FT_Fixed at[16];
    if (axes->num_axis <= 16) {
        for (FT_UInt i = 0; i < axes->num_axis; i++) {
            at[i] = axes->axis[i].def;
            if (axes->axis[i].tag != FT_MAKE_TAG('w', 'g', 'h', 't')) continue;
            FT_Fixed want = (FT_Fixed)WEIGHT << 16;
            if (want > axes->axis[i].maximum) want = axes->axis[i].maximum;
            if (want < axes->axis[i].minimum) want = axes->axis[i].minimum;
            at[i] = want;
        }
        FT_Set_Var_Design_Coordinates(face, axes->num_axis, at);
    }
    FT_Done_MM_Var(library, axes);
}

static bool open_face(const char *path, long index) {
    if (face_count >= MAX_FACES) return false;
    FT_Face face;
    if (FT_New_Face(library, path, index, &face)) return false;
    if (!FT_IS_SCALABLE(face)) {
        FT_Done_Face(face);
        return false;
    }
    set_weight(face);
    faces[face_count++] = face;
    return true;
}

// Ask fontconfig for a sans font. A codepoint above zero asks for a font that has it.
static bool match_face(uint32_t cp) {
    FcPattern *want = FcPatternCreate();
    if (!want) return false;
    FcPatternAddString(want, FC_FAMILY, (const FcChar8 *)"sans-serif");
    FcPatternAddInteger(want, FC_WEIGHT, FC_WEIGHT_DEMIBOLD);
    FcPatternAddBool(want, FC_SCALABLE, FcTrue);
    FcCharSet *set = NULL;
    if (cp && (set = FcCharSetCreate())) {
        FcCharSetAddChar(set, cp);
        FcPatternAddCharSet(want, FC_CHARSET, set);
        FcPatternAddBool(want, FC_COLOR, FcFalse);
    }
    FcConfigSubstitute(NULL, want, FcMatchPattern);
    FcDefaultSubstitute(want);
    FcResult result;
    FcPattern *got = FcFontMatch(NULL, want, &result);
    FcChar8 *path = NULL;
    int index = 0;
    bool ok = false;
    if (got && FcPatternGetString(got, FC_FILE, 0, &path) == FcResultMatch) {
        FcPatternGetInteger(got, FC_INDEX, 0, &index);
        FcCharSet *have = NULL;
        bool fits = !cp || (FcPatternGetCharSet(got, FC_CHARSET, 0, &have) == FcResultMatch && FcCharSetHasChar(have, cp));
        // The low half is the face; the high half is a named style of a variable font.
        if (fits) ok = open_face((const char *)path, index & 0xffff);
    }
    if (got) FcPatternDestroy(got);
    if (set) FcCharSetDestroy(set);
    FcPatternDestroy(want);
    return ok;
}

static bool ready(void) {
    if (hidden) return false;
    if (!started) {
        started = true;
        if (FT_Init_FreeType(&library)) {
            library = NULL;
            return false;
        }
        static const char *const known[] = {
            "/usr/share/fonts/google-noto-vf/NotoSans[wght].ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/liberation-sans/LiberationSans-Bold.ttf",
        };
        if (!match_face(0))
            for (size_t i = 0; i < sizeof known / sizeof *known && !face_count; i++) open_face(known[i], 0);
    }
    return face_count > 0;
}

// The face that has the codepoint, or the first face with its "missing" glyph.
static FT_Face find(uint32_t cp, FT_UInt *glyph) {
    for (int i = 0; i < face_count; i++)
        if ((*glyph = FT_Get_Char_Index(faces[i], cp))) return faces[i];
    *glyph = 0;
    unsigned kept = miss_count < MAX_MISSES ? miss_count : MAX_MISSES;
    for (unsigned i = 0; i < kept; i++)
        if (misses[i] == cp) return faces[0];
    if (match_face(cp) && (*glyph = FT_Get_Char_Index(faces[face_count - 1], cp))) return faces[face_count - 1];
    misses[miss_count++ % MAX_MISSES] = cp;
    *glyph = 0;
    return faces[0];
}

void bloodshot_glyph_hide(int32_t on) { hidden = on != 0; }

// The first face, for one em: ascent, descent (positive) and line step. Returns 0 without a font.
int32_t bloodshot_glyph_metrics(float *out, size_t n) {
    if (n < 3) return 0;
    pthread_mutex_lock(&lock);
    bool ok = ready();
    if (ok) {
        float em = faces[0]->units_per_EM;
        out[0] = faces[0]->ascender / em;
        out[1] = -faces[0]->descender / em;
        out[2] = faces[0]->height / em;
    }
    pthread_mutex_unlock(&lock);
    return ok;
}

// The advance for one em, without hinting. Returns 0 without a font.
float bloodshot_glyph_advance(uint32_t cp) {
    pthread_mutex_lock(&lock);
    float out = 0;
    if (ready()) {
        FT_UInt glyph;
        FT_Face face = find(cp, &glyph);
        FT_Fixed units = 0;
        if (!FT_Get_Advance(face, glyph, FT_LOAD_NO_SCALE, &units)) out = (float)units / face->units_per_EM;
    }
    pthread_mutex_unlock(&lock);
    return out;
}

// Coverage of one glyph at `size` pixels per em, moved right and down by `dx` and `dy` pixels (0 to 1).
// `box` gets left, top (y down, from the baseline), width and height.
// Returns the byte count. If `cap` is too small, `out` does not change.
uint64_t bloodshot_glyph_draw(uint32_t cp, float size, float dx, float dy, int32_t *box, size_t box_n, uint8_t *out, size_t cap) {
    if (box_n < 4) return 0;
    memset(box, 0, 4 * sizeof *box);
    if (!(size >= 0.5f && size <= 4000.0f)) return 0;
    pthread_mutex_lock(&lock);
    uint64_t need = 0;
    FT_UInt glyph;
    FT_Face face;
    if (!ready()) goto done;
    face = find(cp, &glyph);
    if (FT_Set_Char_Size(face, 0, (FT_F26Dot6)lrintf(size * 64), 72, 72)) goto done;
    if (FT_Load_Glyph(face, glyph, FT_LOAD_NO_HINTING | FT_LOAD_NO_BITMAP)) goto done;
    if (face->glyph->format != FT_GLYPH_FORMAT_OUTLINE) goto done;
    FT_Outline_Translate(&face->glyph->outline, lrintf(dx * 64), -lrintf(dy * 64));
    if (FT_Render_Glyph(face->glyph, FT_RENDER_MODE_NORMAL)) goto done;
    FT_Bitmap *map = &face->glyph->bitmap;
    if (!map->buffer || map->pixel_mode != FT_PIXEL_MODE_GRAY) goto done;
    box[0] = face->glyph->bitmap_left;
    box[1] = -face->glyph->bitmap_top;
    box[2] = (int32_t)map->width;
    box[3] = (int32_t)map->rows;
    need = (uint64_t)map->width * map->rows;
    if (need <= cap)
        for (unsigned y = 0; y < map->rows; y++) memcpy(out + (size_t)y * map->width, map->buffer + (ptrdiff_t)y * map->pitch, map->width);
done:
    pthread_mutex_unlock(&lock);
    return need;
}
