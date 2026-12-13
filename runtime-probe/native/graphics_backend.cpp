// Per-driver FNA3D setup, moved out of main.cpp. See graphics_backend.h and
// docs/graphics.md.
//
// Everything that depends on the driver lives here: the driver name, the GLES
// hints, the window depth/stencil format and the render scale. The rest of the
// host only asks which backend is in use.

// newlib only declares POSIX functions such as setenv() when a feature level is
// requested; the pinned mono-nx Makefile compiles C++ in strict -std=c++17 mode.
#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif

#include "graphics_backend.h"

#include <cstddef>
#include <cstdio>
#include <cstdlib>

namespace {

bool equals_ignore_case(const char* left, const char* right, std::size_t length) {
    for (std::size_t index = 0; index < length; ++index) {
        char a = left[index];
        if (a >= 'A' && a <= 'Z') {
            a = static_cast<char>(a - 'A' + 'a');
        }
        if (a != right[index]) {
            return false;
        }
    }
    return true;
}

// Gameplay is GPU-bound on hardware: the driver renders at a percentage of the
// window and scales the image up to 1280x720, which cuts fragment work without
// changing the display mode. FNA reads this value in the GraphicsDevice
// constructor, so it has to be set before managed code runs.
void set_render_scale(int render_scale) {
    char text[8];
    std::snprintf(text, sizeof(text), "%d", render_scale);
    setenv("CMZ_RENDER_SCALE", text, 1);
}

void apply_opengl(int render_scale) {
    setenv("FNA3D_FORCE_DRIVER", "OpenGL", 1);
    setenv("FNA3D_OPENGL_FORCE_ES3", "1", 1);
    setenv("FNA3D_OPENGL_WINDOW_DEPTHSTENCILFORMAT", "Depth24Stencil8", 1);
    set_render_scale(render_scale);
}

#ifdef CMZ_DEKO3D
// The name the FNA3D deko3d driver registers under. It must match the driver's
// name string in the patched FNA3D, and the driver honours CMZ_RENDER_SCALE the
// same way the OpenGL one does.
void apply_deko3d(int render_scale) {
    setenv("FNA3D_FORCE_DRIVER", "Deko3D", 1);
    set_render_scale(render_scale);
}
#endif

} // namespace

CmzGraphicsBackend cmz_graphics_backend_parse(const char* value) {
    if (value == nullptr) {
        return CmzGraphicsBackend::OpenGL;
    }

    while (*value == ' ' || *value == '\t') {
        ++value;
    }
    // The value ends at a blank, a comment or the line ending, like the other
    // config.ini keys.
    const char* end = value;
    while (*end != '\0' && *end != ' ' && *end != '\t' && *end != '\r' &&
           *end != '\n' && *end != ';') {
        ++end;
    }

    const std::size_t length = static_cast<std::size_t>(end - value);
    if (length == 6 && equals_ignore_case(value, "deko3d", length)) {
        return CmzGraphicsBackend::Deko3D;
    }
    return CmzGraphicsBackend::OpenGL;
}

const char* cmz_graphics_backend_name(CmzGraphicsBackend backend) {
    return backend == CmzGraphicsBackend::Deko3D ? "deko3d" : "opengl";
}

CmzGraphicsBackend cmz_graphics_backend_configure(CmzGraphicsBackend requested,
                                                  int render_scale) {
#ifdef CMZ_DEKO3D
    if (requested == CmzGraphicsBackend::Deko3D) {
        apply_deko3d(render_scale);
        return CmzGraphicsBackend::Deko3D;
    }
#else
    // Only the OpenGL driver is linked in this build.
    (void)requested;
#endif
    apply_opengl(render_scale);
    return CmzGraphicsBackend::OpenGL;
}
