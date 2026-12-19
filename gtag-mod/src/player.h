#pragma once

// Applies the Gorilla Tag player fields for the menu toggles through the IL2CPP API.
// speed_on multiplies GorillaLocomotion.Player.maxJumpSpeed and jumpMultiplier.
// arms_on multiplies GorillaLocomotion.Player.maxArmLength.
// Turning a toggle off restores the values saved from the player instance.
// Call from the game's render thread only.
void player_tick(bool speed_on, bool arms_on);
