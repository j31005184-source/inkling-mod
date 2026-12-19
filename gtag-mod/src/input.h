#pragma once

// Hooks AInputQueue_getEvent / AInputQueue_preDispatchEvent so the mod sees
// controller events (left Y, left stick, left trigger) before the game.
void input_install_hooks();
