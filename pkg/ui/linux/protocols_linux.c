// Conditional wrapper around the generated wayland-scanner protocol sources so third_party/*.c
// stays verbatim and headless Linux hosts without libwayland-dev still compile cleanly.
#include "ui_linux.h"

#if UI_LINUX_HAS_WAYLAND_PROTO && UI_LINUX_HAS_SHELL
UI_LINUX_DEP_LIB("wayland-client");
#include "third_party/xdg-shell-protocol.c"
#undef WL_PRIVATE
#include "third_party/xdg-decoration-unstable-v1-protocol.c"
#undef WL_PRIVATE
#include "third_party/xdg-output-unstable-v1-protocol.c"
#undef WL_PRIVATE
// cursor-shape names the tablet tool of tablet-v2. We never send that request, so an empty interface is enough.
#define zwp_tablet_tool_v2_interface ui_linux_no_tablet_tool_interface
__attribute__((visibility("hidden"))) const struct wl_interface ui_linux_no_tablet_tool_interface = { "zwp_tablet_tool_v2", 1, 0, 0, 0, 0 };
#include "third_party/cursor-shape-v1-protocol.c"
#if UI_LINUX_HAS_TEXT_INPUT && __has_include("third_party/text-input-unstable-v3-protocol.c")
#undef WL_PRIVATE
#include "third_party/text-input-unstable-v3-protocol.c"
#endif
#else
typedef int ui_linux_protocols_stub_t;
#endif
