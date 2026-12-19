#pragma once

// Hooks eglSwapBuffers / eglSwapBuffersWithDamageKHR (GOT slots of loaded
// libraries) and draws the menu overlay with GLES before the frame is swapped.
void overlay_install();
