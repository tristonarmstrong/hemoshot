#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <xcb/xcb.h>

static xcb_connection_t *x11_open(xcb_screen_t **screen) {
    int number = 0;
    xcb_connection_t *c = xcb_connect(NULL, &number);
    if (!c || xcb_connection_has_error(c)) {
        if (c) xcb_disconnect(c);
        return NULL;
    }
    const xcb_setup_t *setup = xcb_get_setup(c);
    if (!setup) {
        xcb_disconnect(c);
        return NULL;
    }
    xcb_screen_iterator_t it = xcb_setup_roots_iterator(setup);
    for (int i = 0; i < number && it.rem; i++) xcb_screen_next(&it);
    if (!it.rem) {
        xcb_disconnect(c);
        return NULL;
    }
    *screen = it.data;
    return c;
}

int32_t hemoshot_x11_screen(uint32_t *out, size_t n) {
    if (!out || n < 2) return 0;
    xcb_screen_t *screen = NULL;
    xcb_connection_t *c = x11_open(&screen);
    if (!c) return 0;
    out[0] = screen->width_in_pixels;
    out[1] = screen->height_in_pixels;
    xcb_disconnect(c);
    return 1;
}

static bool x11_visual(const xcb_screen_t *screen, uint8_t depth, xcb_visualid_t id, xcb_visualtype_t **out) {
    xcb_depth_iterator_t di = xcb_screen_allowed_depths_iterator(screen);
    for (; di.rem; xcb_depth_next(&di)) {
        if (di.data->depth != depth) continue;
        xcb_visualtype_iterator_t vi = xcb_depth_visuals_iterator(di.data);
        for (; vi.rem; xcb_visualtype_next(&vi)) {
            if (vi.data->visual_id == id) {
                *out = vi.data;
                return true;
            }
        }
    }
    return false;
}

static bool x11_format(const xcb_setup_t *setup, uint8_t depth, uint8_t *bpp, uint8_t *pad) {
    xcb_format_iterator_t it = xcb_setup_pixmap_formats_iterator(setup);
    for (; it.rem; xcb_format_next(&it)) {
        if (it.data->depth == depth) {
            *bpp = it.data->bits_per_pixel;
            *pad = it.data->scanline_pad;
            return true;
        }
    }
    return false;
}

static uint32_t x11_load_pixel(const uint8_t *p, uint8_t bpp, bool lsb) {
    if (bpp == 32) {
        if (lsb) return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
        return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | (uint32_t)p[3];
    }
    if (bpp == 24) {
        if (lsb) return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16);
        return ((uint32_t)p[0] << 16) | ((uint32_t)p[1] << 8) | (uint32_t)p[2];
    }
    if (bpp == 16) {
        if (lsb) return (uint32_t)p[0] | ((uint32_t)p[1] << 8);
        return ((uint32_t)p[0] << 8) | (uint32_t)p[1];
    }
    if (bpp == 8) return p[0];
    return 0;
}

static uint8_t x11_channel(uint32_t pixel, uint32_t mask) {
    if (!mask) return 0;
    unsigned shift = 0;
    uint32_t m = mask;
    while ((m & 1u) == 0u) {
        m >>= 1;
        shift++;
    }
    uint32_t value = (pixel >> shift) & m;
    return (uint8_t)((value * 255u + m / 2u) / m);
}

static uint8_t *x11_image(xcb_connection_t *c, const xcb_screen_t *screen, uint32_t w, uint32_t h, int32_t *error) {
    const xcb_setup_t *setup = xcb_get_setup(c);
    xcb_get_image_cookie_t cookie = xcb_get_image(c, XCB_IMAGE_FORMAT_Z_PIXMAP, screen->root, 0, 0, (uint16_t)w, (uint16_t)h, 0xffffffffu);
    xcb_generic_error_t *err = NULL;
    xcb_get_image_reply_t *reply = xcb_get_image_reply(c, cookie, &err);
    free(err);
    if (!reply) {
        *error = -4;
        return NULL;
    }
    xcb_visualtype_t *visual = NULL;
    uint8_t bpp = 0;
    uint8_t pad = 0;
    if ((reply->depth != 24 && reply->depth != 32 && reply->depth != 16 && reply->depth != 8)
        || !x11_format(setup, reply->depth, &bpp, &pad)
        || (bpp != 32 && bpp != 24 && bpp != 16 && bpp != 8)
        || !x11_visual(screen, reply->depth, screen->root_visual, &visual)) {
        free(reply);
        *error = -3;
        return NULL;
    }
    if (visual->_class != XCB_VISUAL_CLASS_TRUE_COLOR && visual->_class != XCB_VISUAL_CLASS_DIRECT_COLOR) {
        free(reply);
        *error = -3;
        return NULL;
    }
    uint64_t stride = ((uint64_t)w * bpp + pad - 1u) / pad * pad / 8u;
    if (w == 0 || h == 0 || stride * h > (uint64_t)xcb_get_image_data_length(reply)) {
        free(reply);
        *error = -4;
        return NULL;
    }
    uint8_t *out = (uint8_t *)malloc((size_t)w * (size_t)h * 4u);
    if (!out) {
        free(reply);
        *error = -5;
        return NULL;
    }
    const uint8_t *data = xcb_get_image_data(reply);
    bool lsb = setup->image_byte_order == XCB_IMAGE_ORDER_LSB_FIRST;
    size_t bytes = (size_t)((bpp + 7) / 8);
    for (uint32_t y = 0; y < h; y++) {
        const uint8_t *row = data + (size_t)y * (size_t)stride;
        uint8_t *dst = out + (size_t)y * (size_t)w * 4u;
        for (uint32_t x = 0; x < w; x++) {
            uint32_t pixel = x11_load_pixel(row + (size_t)x * bytes, bpp, lsb);
            dst[0] = x11_channel(pixel, visual->red_mask);
            dst[1] = x11_channel(pixel, visual->green_mask);
            dst[2] = x11_channel(pixel, visual->blue_mask);
            dst[3] = 255;
            dst += 4;
        }
    }
    free(reply);
    return out;
}

int32_t hemoshot_x11_screenshot(uint32_t width, uint32_t height, uint8_t *out, size_t cap) {
    if (!out || width == 0 || height == 0) return -1;
    xcb_screen_t *screen = NULL;
    xcb_connection_t *c = x11_open(&screen);
    if (!c) return -1;
    if (screen->width_in_pixels != width || screen->height_in_pixels != height) {
        xcb_disconnect(c);
        return -2;
    }
    if ((uint64_t)width * (uint64_t)height > cap / 4u) {
        xcb_disconnect(c);
        return -3;
    }
    int32_t error = 0;
    uint8_t *pixels = x11_image(c, screen, width, height, &error);
    xcb_disconnect(c);
    if (!pixels) return error;
    memcpy(out, pixels, (size_t)width * (size_t)height * 4u);
    free(pixels);
    return 0;
}

static xcb_atom_t x11_atom(xcb_connection_t *c, const char *name) {
    xcb_intern_atom_reply_t *reply = xcb_intern_atom_reply(c, xcb_intern_atom(c, 0, (uint16_t)strlen(name), name), NULL);
    xcb_atom_t atom = reply ? reply->atom : XCB_ATOM_NONE;
    free(reply);
    return atom;
}

static bool x11_own_window(xcb_connection_t *c, xcb_window_t window, xcb_atom_t pid_atom) {
    if (pid_atom == XCB_ATOM_NONE) return false;
    xcb_get_property_reply_t *reply = xcb_get_property_reply(
        c, xcb_get_property(c, 0, window, pid_atom, XCB_GET_PROPERTY_TYPE_ANY, 0, 1), NULL);
    if (!reply) return false;
    bool own = false;
    if (reply->format == 32 && xcb_get_property_value_length(reply) >= 4) {
        uint32_t pid = 0;
        memcpy(&pid, xcb_get_property_value(reply), sizeof pid);
        own = pid == (uint32_t)getpid();
    }
    free(reply);
    return own;
}

static bool x11_window_at(xcb_connection_t *c, const xcb_screen_t *screen, xcb_window_t window, xcb_atom_t pid_atom,
                          int32_t px, int32_t py, int32_t *out) {
    xcb_get_window_attributes_reply_t *attrs = xcb_get_window_attributes_reply(c, xcb_get_window_attributes(c, window), NULL);
    if (!attrs) return false;
    bool viewable = attrs->map_state == XCB_MAP_STATE_VIEWABLE
        && attrs->_class == XCB_WINDOW_CLASS_INPUT_OUTPUT
        && !attrs->override_redirect;
    free(attrs);
    if (!viewable || x11_own_window(c, window, pid_atom)) return false;
    xcb_get_geometry_reply_t *geometry = xcb_get_geometry_reply(c, xcb_get_geometry(c, window), NULL);
    if (!geometry) return false;
    int32_t gw = geometry->width;
    int32_t gh = geometry->height;
    free(geometry);
    if (gw <= 0 || gh <= 0) return false;
    xcb_translate_coordinates_reply_t *at = xcb_translate_coordinates_reply(
        c, xcb_translate_coordinates(c, window, screen->root, 0, 0), NULL);
    if (!at) return false;
    int32_t x = at->dst_x;
    int32_t y = at->dst_y;
    free(at);
    int32_t root_w = screen->width_in_pixels;
    int32_t root_h = screen->height_in_pixels;
    int32_t x2 = x + gw;
    int32_t y2 = y + gh;
    if (x2 > root_w) x2 = root_w;
    if (y2 > root_h) y2 = root_h;
    if (x < 0) x = 0;
    if (y < 0) y = 0;
    if (px < x || py < y || px >= x2 || py >= y2 || x2 <= x || y2 <= y) return false;
    out[0] = x;
    out[1] = y;
    out[2] = x2 - x;
    out[3] = y2 - y;
    return true;
}

int32_t hemoshot_x11_pick_window(int32_t *out, size_t n) {
    if (!out || n < 4) return -1;
    xcb_screen_t *screen = NULL;
    xcb_connection_t *c = x11_open(&screen);
    if (!c) return -1;
    xcb_font_t font = xcb_generate_id(c);
    xcb_open_font(c, font, 6, "cursor");
    xcb_cursor_t cursor = xcb_generate_id(c);
    xcb_create_glyph_cursor(c, cursor, font, font, 34, 34, 0, 0, 0, 0xffff, 0xffff, 0xffff);
    xcb_close_font(c, font);
    xcb_grab_pointer_reply_t *grab = xcb_grab_pointer_reply(
        c,
        xcb_grab_pointer(c, 0, screen->root, XCB_EVENT_MASK_BUTTON_PRESS,
                         XCB_GRAB_MODE_ASYNC, XCB_GRAB_MODE_ASYNC, XCB_WINDOW_NONE, cursor, XCB_CURRENT_TIME),
        NULL);
    if (!grab || grab->status != XCB_GRAB_STATUS_SUCCESS) {
        free(grab);
        xcb_free_cursor(c, cursor);
        xcb_disconnect(c);
        return -2;
    }
    free(grab);
    xcb_flush(c);
    int32_t px = 0;
    int32_t py = 0;
    int32_t chosen = 0;
    for (;;) {
        xcb_generic_event_t *event = xcb_wait_for_event(c);
        if (!event) break;
        uint8_t type = event->response_type & 0x7fu;
        if (type == XCB_BUTTON_PRESS) {
            xcb_button_press_event_t *press = (xcb_button_press_event_t *)event;
            if (press->detail == 1) {
                px = press->root_x;
                py = press->root_y;
                chosen = 1;
                free(event);
                break;
            }
            if (press->detail == 3) {
                free(event);
                break;
            }
        }
        free(event);
    }
    xcb_ungrab_pointer(c, XCB_CURRENT_TIME);
    xcb_free_cursor(c, cursor);
    xcb_flush(c);
    if (!chosen) {
        xcb_disconnect(c);
        return 0;
    }
    xcb_atom_t pid_atom = x11_atom(c, "_NET_WM_PID");
    xcb_atom_t stacking = x11_atom(c, "_NET_CLIENT_LIST_STACKING");
    bool found = false;
    if (stacking != XCB_ATOM_NONE) {
        xcb_get_property_reply_t *list = xcb_get_property_reply(
            c, xcb_get_property(c, 0, screen->root, stacking, XCB_GET_PROPERTY_TYPE_ANY, 0, 16384), NULL);
        if (list) {
            if (list->format == 32) {
                int count = xcb_get_property_value_length(list) / 4;
                const xcb_window_t *windows = (const xcb_window_t *)xcb_get_property_value(list);
                for (int i = count - 1; i >= 0; i--) {
                    if (x11_window_at(c, screen, windows[i], pid_atom, px, py, out)) {
                        found = true;
                        break;
                    }
                }
            }
            free(list);
        }
    }
    if (!found) {
        xcb_query_tree_reply_t *tree = xcb_query_tree_reply(c, xcb_query_tree(c, screen->root), NULL);
        if (tree) {
            int count = xcb_query_tree_children_length(tree);
            const xcb_window_t *children = xcb_query_tree_children(tree);
            for (int i = count - 1; i >= 0; i--) {
                if (x11_window_at(c, screen, children[i], pid_atom, px, py, out)) {
                    found = true;
                    break;
                }
            }
            free(tree);
        }
    }
    xcb_disconnect(c);
    return found ? 1 : 0;
}
