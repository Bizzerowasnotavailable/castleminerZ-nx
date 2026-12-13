// Graphics backend selection for the FNA3D device that the game creates.
//
// The host sets every FNA3D variable itself, so the backend is one decision in
// one place. Today only the OpenGL path exists (SDL2 -> EGL -> switch-mesa); a
// deko3d driver would be an FNA3D driver, not a second host, so this file is the
// only host code that has to know which one runs. See docs/graphics.md.

#pragma once

enum class CmzGraphicsBackend {
    // SDL2 -> EGL -> switch-mesa GLES 3. The shipped path.
    OpenGL,
    // The FNA3D deko3d driver. Not implemented yet: a build without
    // CMZ_DEKO3D falls back to OpenGL and logs why.
    Deko3D,
};

// Reads the config.ini value: "deko3d" in any case selects Deko3D. Anything
// else, including a missing key, keeps OpenGL. Leading spaces and a trailing
// comment or line ending are ignored.
CmzGraphicsBackend cmz_graphics_backend_parse(const char* value);

// "opengl" or "deko3d", for host.log.
const char* cmz_graphics_backend_name(CmzGraphicsBackend backend);

// Sets the FNA3D environment for the requested backend and returns the backend
// that this build can actually use. A deko3d request answers OpenGL when the
// driver is not compiled in, so the game still starts. The caller logs the
// difference.
CmzGraphicsBackend cmz_graphics_backend_configure(CmzGraphicsBackend requested,
                                                  int render_scale);
