# Decky Glass

Decky Glass (formerly *DeckGlass*) is a Decky plugin that puts **RetroArch shaders (slang presets)** on top of the whole game image on SteamOS devices (Steam Deck, Legion Go S, Steam Machine …) – for every game and emulator, not just inside RetroArch. Inspired by [ShaderGlass](https://github.com/mausimus/ShaderGlass), built on [Reshadeck](https://github.com/safijari/Reshadeck).

**Comes with [Lola Retro](https://github.com/zoran123456/lola-retro)** – a CRT shader that simulates the whole analog chain (console video encoder → cable → TV decoder → electron beam → phosphor mask → glass), with ready-made presets for every classic system and TV. Built in and ready to use, next to Retro Crisis and the full RetroArch library.

**Also comes with CRT Vibe** – a CRT look for modern, high-resolution games (phosphor mask, glow and a gently curved screen that keep the game sharp), from the ReShade presets by Vilithos, ported to slang. Use it at pixel size 1.

## How it works

gamescope can apply ReShade effects (`.fx`) to the image of the running game. Decky Glass converts RetroArch presets (`.slangp`) into such an effect, right on the device:

```
.slangp/.slang ─► glslang ─► SPIR-V ─► SPIRV-Cross (HLSL) ─► slangfx ─► one ReShade .fx
```

- Multiple passes, aliases, feedback, `OriginalHistory`, LUT textures and parameters are supported.
- **Source resolution:** the first pass scales the game image down to the source resolution the shader works with. Choose **240p** (NES, SNES, Mega Drive, PS1, N64, Saturn, Arcade), **480i/p** (PS2, GameCube, Wii, Dreamcast) or a handheld, then **720p** or **800p** values (240p: 3× / 3.3×, 480i/p: 1.5× / 1.7×). Try both and see what looks better for each game and shader – 720p values usually give the most even scanlines. A manual pixel size is available too.
- **Bilinear filtering** (on by default): when the game image is scaled down to the source resolution, Decky Glass averages the whole area of each original pixel. On a picture the emulator scaled up without filtering, this gives the same result as "bilinear filtering in the emulator" – the trick that brings ShaderGlass closest to RetroArch – and removes the mosaic pattern. At pixel size 1 the picture is passed through unchanged. Can be turned off, also per game.
- A new preset, source resolution or filter setting writes a new `.fx` that gamescope loads. **Parameters** are passed to gamescope as live values (gamescope's `gamescope_reshade` protocol): changing a slider updates the picture without rebuilding the effect. On a gamescope without that protocol, parameters are compiled into the `.fx` as before.
- Effect changes that come in quick succession are merged: gamescope gets at most one new effect every 2.5 seconds, the latest choice wins.

## Shaders

Presets are picked in a file browser, like in RetroArch, with six top folders – **RetroArch**, **Retro_Crisis**, **Lola_Retro**, **CRT_Vibe**, **Extras** and **Custom_Shaders**:

- **RetroArch:** the [libretro slang-shaders](https://github.com/libretro/slang-shaders). Mega Bezel, HDR shaders, test patterns and source-only folders are hidden.
- **Retro_Crisis:** the [Retro Crisis GDV-NTSC](https://github.com/RetroCrisis/Retro-Crisis-GDV-NTSC) presets (GPL-3), including the "720p Steam Deck" folder.
- **Lola_Retro:** the [Lola Retro](https://github.com/zoran123456/lola-retro) presets by Zoki (MIT). Composite rainbow, dither blending, beam and phosphor mask – the whole CRT chain, not just scanlines.
  - **systems/curved** and **systems/flat:** one preset per system (NES, SNES, Mega Drive, PlayStation, N64, Saturn, Dreamcast, PS2, GameCube, Amiga, DOS PC, Arcade …) with the TV most people had for it. Start here.
  - **curved** and **flat:** the same by device (consumer TV on composite or SCART RGB, Trinitron, studio monitor, PC monitor, Amiga 1084S …).
  - **lite** and **super-lite:** the same presets, about two and three times as fast. On handhelds these are the best choice if a full preset stutters.
  - The HDR presets of Lola Retro are not included: they write HDR10 themselves, and the picture Decky Glass passes to gamescope is SDR, so they would look grey and flat.
- **CRT_Vibe:** the **CRT Vibe** presets by [Vilithos](https://www.youtube.com/watch?v=ImigqkNQC98), made for ReShade and ported to slang for Decky Glass, WinGlass and MacGlass (repo folder `crt-vibe/`). A CRT look for **modern games**: crt-royale's phosphor mask, halation and bloom, a gently curved screen, sharpening and soft glow – the game stays sharp and keeps its colors.
  - Set **Manual** pixel size **1**: the presets work on the full picture, the mask is drawn on the screen's own pixels.
  - **grille**, **slots** and **shadow** are the three mask types (aperture grille, slot mask, shadow mask); **3d-modern**, **3d-retro**, **2d-modern** and **pixelart** say which kind of game a preset is tuned for; **notexture-any-game** fits any game.
  - About 30 passes, like the ReShade original: in demanding games the frame rate can drop.
  - Three effects of the originals could not be shipped because of their licenses (AmbientLight, dh_undither, KNN Denoise); CRT Vibe uses own replacements that were matched to them. Compared pixel by pixel with the original ReShade presets, the port differs on average by less than half a step of 255. Details in `crt-vibe/README.md`.
- **Extras:** presets that come with Decky Glass:
  - **FakeHDR:** a slang port of FakeHDR from [SweetFX](https://github.com/CeeJayDK/SweetFX) by CeeJay.dk (MIT). It mimics an HDR look – more depth and local contrast – without a depth buffer, for any game. It works at full resolution: set **Manual** pixel size **1**. Sliders: Power, Radius 1, Radius 2 (stronger and brighter).
  - **MotionBlur:** a slang port of Motion Blur from [CShade](https://github.com/papadanku/cshade) by papadanku (BSD-3-Clause). It makes 30 or 60 fps look smoother without adding frames: it estimates the motion between two frames (optical flow) and blurs moving parts along their motion, like the exposure of a film camera. Best for camera pans in 3D games; use **Manual** pixel size **1**. Sliders: intensity (0.5 = film camera), direction, optical flow level (higher = smoother), temporal smoothing, keep static areas sharp, and debug views of the motion.
    - Added for Decky Glass, MacGlass and WinGlass: HUD and text that do not move stay sharp, and a frame that arrives twice keeps the blur instead of flickering. Small HUD boxes can still show slight ghosting at their edges.
- **Custom_Shaders:** your own presets. Copy them – with their folders – to `~/DeckGlass/Custom_Shaders` (e.g. in desktop mode), then reopen the browser. Presets that point to RetroArch's shader folder (`shaders_slang/...`), such as presets saved in RetroArch or a newer Retro Crisis release, find those files in the bundled libretro shaders automatically.

## Usage

- **Enable shader / Also on Steam's interface (experimental, off by default):** shades the Steam menus too; this can freeze Steam's interface for a few minutes. If it is on, the shader starts disabled after a restart.
- **Pause:** while Steam's interface is on screen (Steam button, "…" button, library over a running game, Decky Glass' dialogs) the shader is switched off and comes back about a second after you return to the game. With "Also on Steam's interface" on there is no pause.
- **Freeze watch:** if Steam's interface hangs (Decky Glass' frontend silent for 3 s and Steam's interface not answering a direct question for 3 s), Decky Glass first reloads only the hung part of Steam's interface, so the game can stay in front; only if Steam still does not answer, it restarts Steam's whole interface. Afterwards it returns to the running game if needed. The game keeps running either way. Logged as "freeze watch".
- **Per-game settings:** while a game is running, this switch stores all settings for that game only. When the game quits, the global settings apply again.
- **Parameters:** a separate dialog with all sliders of the preset; changes are applied when you press Apply or close it. Changes stay as long as you keep the shader – also across restarts – and reset when you choose another shader or save state.
- **Save states:** store the shader, source resolution and all parameters under a name (e.g. `retro-crisis-ps2-dirty-1.5x`), load them from a dropdown, replace or delete them. Per-game settings remember the loaded save state. Each save state is a file in `~/Decky Glass/Save_States` – copy it to back it up or to use it on another Deck.
- **OLED defringe (Deck OLED only):** the subpixel layout of some Deck OLED screens (Samsung panel) causes slight colour fringing that a small number of people notice. This switch adds a small correction pass – taken from Reshadeck's `DefringSamsungOLEDeck.fx` – on top of any shader, or on its own. It is hidden on the LCD model and off by default.
- **Crash guard:** if gamescope crashes right after a shader is applied, the shader is turned off and a warning is shown. A normal restart of the device is not treated as a crash.

## Limitations

- Whenever the active shader changes in a game (turned on, another preset, another source resolution …), gamescope compiles it and the whole picture pauses until it is done – a moment for small shaders, longer for big ones like Retro Crisis or Lola Retro. The plugin shows a short hint about this below Enable shader. Best set the shader up before starting the game.
- CRT masks (aperture grille, slot mask) are designed for RGB-stripe LCDs and can look tinted on the Deck OLED, just like in RetroArch. Pick a different mask type in the preset parameters if that happens.
- Screenshots do not include the shader.
- Heavy presets (e.g. crt-royale) cost a lot of GPU time.
- A few presets cannot be converted (e.g. matrix ternaries); the error is shown in the plugin.
- gamescope does not support mipmaps; Decky Glass emulates the mip levels that shaders read explicitly (e.g. crt-geom-deluxe's average brightness).

## Releases

Raising `version` in `package.json` on `main` (together with `release-notes/<version>.md`) makes GitHub Actions build the zip and create "Version <version>" as a draft release. Versions with a suffix (e.g. `0.3.0-beta`) are marked as pre-releases.

## Building

```bash
pnpm install
./package.sh /path/to/slang-shaders [/path/to/unpacked/retro-crisis-release]
```

Result: `out/Decky-Glass-<version>.zip`, installable via Decky (developer mode → "Install Plugin from ZIP").

The folder inside the zip and the folder in your home directory (`~/DeckGlass`) keep the old name *DeckGlass*: Decky keeps the plugin's settings by that folder, so updating from DeckGlass keeps everything.

## Credits

- **[Reshadeck](https://github.com/safijari/Reshadeck)** by safijari and contributors (GPL-3.0): Decky Glass is built on it. The **OLED defringe** pass follows Reshadeck's `DefringSamsungOLEDeck.fx` by safijari.
- **[libretro slang-shaders](https://github.com/libretro/slang-shaders):** the bundled RetroArch shaders, licensed by their respective authors (see each file).
- **[Retro Crisis GDV-NTSC](https://github.com/RetroCrisis/Retro-Crisis-GDV-NTSC)** (GPL-3.0): the bundled Retro Crisis presets; its license is included in the plugin (`shaders/rc/LICENSE`).
- **[Lola Retro](https://github.com/zoran123456/lola-retro)** by Zoki (MIT): the bundled Lola Retro presets (without the HDR presets); its license is included in the plugin (`shaders/lola-retro/LICENSE`).
- **CRT Vibe** presets by **Vilithos** (<https://www.youtube.com/watch?v=ImigqkNQC98>), ported to slang (unofficial, not affiliated with him). The port contains crt-royale-reshade by Alex Gunter / crt-royale by TroggleMonkey (GPL-2.0-or-later), LumaSharpen from SweetFX by CeeJay.dk (MIT), Dither and NeoBloom from FXShaders by Lucas Melo (MIT), Deband by Niklas Haas / JPulowski (MIT), Bessel_Bloom from Insane-Shaders by Lord of Lunacy (CC0) with parts of Kino/Bloom by Keijiro Takahashi (MIT), and own code (MIT). The licenses are included in the plugin (`shaders/crt-vibe/licenses/`).
- **MotionBlur** (Extras): from [CShade](https://github.com/papadanku/cshade) by papadanku, BSD-3-Clause, with a box downsample by Imagination Technologies (MIT) (`extras/LICENSE-CShade.txt`, full text also in `extras/shaders/motionblur/mb-common.inc`). Ported to slang for Decky Glass, MacGlass and WinGlass.
- **FakeHDR** (Extras): from [SweetFX](https://github.com/CeeJayDK/SweetFX) by Christian Cann Schuldt Jensen ~ CeeJay.dk, MIT license (`extras/LICENSE-SweetFX.txt`, full text also in `extras/shaders/fakehdr.slang`). Ported to slang for Decky Glass.
- **[glslang](https://github.com/KhronosGroup/glslang)** and **[SPIRV-Cross](https://github.com/KhronosGroup/SPIRV-Cross)** (Khronos Group): bundled shader compilers, licenses in `slangfx/bin/licenses/`.
- **[Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader)** and its plugin libraries `@decky/ui` / `@decky/api` (LGPL-2.1).
- **[react-icons](https://github.com/react-icons/react-icons)** (MIT), with an icon from Google's Material Design Icons (Apache-2.0).
- **[ShaderGlass](https://github.com/mausimus/ShaderGlass)** by mausimus: the inspiration for Decky Glass. Decky Glass contains no ShaderGlass code.

## Disclaimer

Not affiliated with ShaderGlass (mausimus), Valve, libretro, Retro Crisis, Lola Retro, Vilithos (CRT Vibe), SweetFX, CShade or Reshadeck; Decky Glass is an independent project and contains no ShaderGlass code. Developed with the help of Claude (AI). "Steam" and "Steam Deck" are trademarks of Valve Corporation.

## License

GPL-3.0 (see `LICENSE`), like Reshadeck. Bundled tools: glslang and SPIRV-Cross (licenses in `slangfx/bin/licenses/`). The shaders are licensed by their respective authors; Lola Retro and FakeHDR are MIT, Motion Blur is BSD-3-Clause (with an MIT part), CRT Vibe is a mix of GPL-2.0-or-later, MIT and CC0 (see Credits).
