# CRT Vibe (slang port)

A CRT look for **modern, high-resolution games**: phosphor mask, glow and a gently curved screen,
without blurring the game or changing its colors. These are the **CRT Vibe** presets by
**Vilithos** ([video](https://www.youtube.com/watch?v=ImigqkNQC98)), made for ReShade, ported to
RetroArch's slang format so they run in Decky Glass, WinGlass and MacGlass.

**Use Pixel Size 1.** The presets work on the full-resolution picture: the mask is drawn
on the screen's own pixels (2.5 to 5 pixels per color triad), so the game stays sharp.

## Presets

| Preset | For |
|---|---|
| `grille-*` | Aperture grille (vertical stripes, Trinitron) |
| `slots-*` | Slot mask |
| `shadow-*` | Shadow mask (dots) |
| `*-3d-modern` | high-fidelity 3D games |
| `*-3d-retro` | 3D games that already look retro |
| `*-2d-modern` | 2D games without pixel art |
| `*-pixelart` | pixel-art games |
| `notexture-any-game` | any game; a fine shadow mask and a soft, wide bloom |

## What is in a preset

Each preset runs the effects of the ReShade preset in the same order, with Vilithos' values:

| ReShade effect | Here | |
|---|---|---|
| crt-royale (crt-royale-reshade 2.1.0 by Alex Gunter) | `cv-royale-*` | port of the parts the presets use: digital beam, procedural phosphor mask, halation, diffusion, phosphor bloom, spherical curvature, border (GPL-2.0-or-later) |
| LumaSharpen (SweetFX, CeeJay.dk) | `cv-lumasharpen` | port (MIT) |
| Dither (FXShaders, Lucas Melo) | `cv-dither` | port (MIT) |
| NeoBloom (FXShaders, Lucas Melo) | `cv-neobloom-*` | port (MIT); the mip chain is built with explicit passes |
| Deband (haasn, JPulowski) | `cv-deband` | port (MIT); no depth buffer, so it works on the whole picture |
| Bessel_Bloom (Insane-Shaders, Lord of Lunacy) | `cv-bessel-*` | port (CC0, prefilter from Kino/Bloom, MIT); the IIR filter runs as a convolution at 1/4 size |
| AmbientLight | `cv-ambient-*` | **own replacement**: its license does not allow shipping it. Same behavior (scene adaptation, wide faint glow, red and blue light leaks), own code and procedural light leaks instead of its textures |
| dh_undither | `cv-undither` | **own replacement** (its GPL-2.0 license is not compatible with the apps' GPL-3.0) |
| KNN Denoise | `cv-denoise` | **own replacement** (its NVIDIA license is not compatible with the GPL) |
| qUINT Lightroom, Gravity | left out | at the presets' values they do not change the picture |

## How close it is

Every preset was rendered with the original ReShade effects (ReShade's own FX compiler, run on
Mesa) and with this port (RetroArch, glcore), on a modern test frame and a pixel-art frame at
1280x800, and compared pixel by pixel:

- crt-royale alone: within 1/255 everywhere (PSNR 57 dB).
- The ports of LumaSharpen, Dither, NeoBloom and Deband: PSNR 53 to 58 dB.
- The own replacements against the originals: Ambient glow 57 dB, Undither 61 dB, Denoise 66 dB,
  Bessel bloom 57 dB.
- Whole presets: PSNR 50 to 52 dB, on average less than half a step of 255 per color. Single
  pixels differ more where the random patterns of Deband and the dither thresholds land
  differently.

## Performance

About 30 passes, most of them at the screen's resolution, like the ReShade original. On weak
GPUs (Steam Deck) the frame rate of demanding games can drop; the `*-2d-modern` and `*-pixelart`
presets are a little lighter than `*-3d-modern` (no Undither).

## Files

- `*.slangp`: the presets, generated from Vilithos' .ini files by `tools/make_presets.py`.
- `shaders/`: the passes. `cv-params.inc` lists every parameter.
- `licenses/`: the licenses of the ported effects and of the own code.

## Credits and licenses

- **CRT Vibe** presets (the effect selection, order and values) by **Vilithos**,
  <https://www.youtube.com/watch?v=ImigqkNQC98>. This port is unofficial and not affiliated with him.
- **crt-royale-reshade** by Alex Gunter, based on **crt-royale** by TroggleMonkey: GPL-2.0-or-later
  (`licenses/LICENSE-crt-royale.txt`).
- **LumaSharpen** from SweetFX by Christian Cann Schuldt Jensen ~ CeeJay.dk: MIT (`licenses/LICENSE-SweetFX.txt`).
- **Dither** and **NeoBloom** from FXShaders by Lucas Melo: MIT (`licenses/LICENSE-FXShaders.txt`).
- **Deband** by Niklas Haas (haasn), ReShade version by JPulowski: MIT (`licenses/LICENSE-Deband.txt`).
- **Bessel_Bloom** from Insane-Shaders by Lord of Lunacy: CC0 (`licenses/LICENSE-InsaneShaders.txt`),
  with the prefilter and blending of **Kino/Bloom** by Keijiro Takahashi: MIT (`licenses/LICENSE-KinoBloom.txt`).
- Own code (replacements, helpers, generator) by lumen-tools: MIT (`licenses/LICENSE-CRT-Vibe-own.txt`).
