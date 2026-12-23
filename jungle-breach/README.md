# Jungle Breach

A browser run-and-gun in the spirit of the 8-bit classics, with original characters, art, sound and stages.
Plain HTML, CSS and JavaScript: no build step, no dependencies, no image or audio files.

**Play:** open `index.html` in a browser.

| | Keyboard | Touch | Gamepad |
|---|---|---|---|
| Move and aim (8 ways) | Arrows / WASD | Left pad | Stick / d-pad |
| Jump | K / Z / Space | Jump | A |
| Fire (hold) | J / X | Fire, or auto-fire | X / right trigger |
| Stand still and aim | Shift / L | | Bumpers |
| Pause, mute | P / Esc, M | Pause button | Start |

Down lies flat. Down + jump drops through a ledge. Shoot the winged capsules for weapons:
**R**apid, **S**pread, **L**aser, **H**oming and **B**arrier.

## Code

- `js/levels.js`: stage layouts, enemy placement and waves. Start here to add or change a stage.
- `js/entities.js`: hero, weapons, enemies, bosses, particles.
- `js/art.js`: scenery, terrain and character drawing; colour palettes are in `THEMES` and `PAL`.
- `js/game.js`: main loop, collisions, camera, menus, HUD.
- `js/input.js`, `js/audio.js`: controls; synthesised effects and music.
