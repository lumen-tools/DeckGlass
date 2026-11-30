// Copyright (c) 2026 lumen-tools, MIT License (see licenses/LICENSE-CRT-Vibe-own.txt).
// CRT Vibe - shared parameters of every pass.
// The presets (../*.slangp) set the values of Vilithos' CRT Vibe presets.

layout(std140, set = 0, binding = 0) uniform UBO
{
    mat4 MVP;
    // Dither (port of Dither.fx from FXShaders by Lucas Melo, MIT)
    float CV_DITHER;
    float CV_DITHER_QUANT;
    float CV_DITHER_MODE;
    // LumaSharpen (port of LumaSharpen.fx from SweetFX by CeeJay.dk, MIT)
    float CV_SHARP_STRENGTH;
    float CV_SHARP_CLAMP;
    float CV_SHARP_PATTERN;
    float CV_SHARP_BIAS;
    // Undither (own)
    float CV_UNDITHER_RADIUS;
    float CV_UNDITHER_KEEP_HUE;
    float CV_UNDITHER_HUE;
    float CV_UNDITHER_LUM;
    float CV_UNDITHER_SAT;
    // Denoise (own)
    float CV_DENOISE_NOISE;
    float CV_DENOISE_LERP;
    float CV_DENOISE_WEIGHT;
    float CV_DENOISE_COUNTER;
    float CV_DENOISE_SIGMA;
    // NeoBloom (port of NeoBloom.fx from FXShaders by Lucas Melo, MIT)
    float CV_NB_INTENSITY;
    float CV_NB_SATURATION;
    float CV_NB_MODE;
    float CV_NB_MEAN;
    float CV_NB_VARIANCE;
    float CV_NB_MAX_BRIGHTNESS;
    float CV_NB_SIGMA;
    float CV_NB_PADDING;
    // Ambient glow (own replacement for AmbientLight)
    float CV_AG_INTENSITY;
    float CV_AG_ADAPT;
    float CV_AG_BLACK_LEVEL;
    float CV_AG_DIRT;
    float CV_AG_TINT;
    // crt-royale (port of crt-royale-reshade by Alex Gunter, GPL-2.0-or-later)
    float CV_MASK_TYPE;
    float CV_TRIAD_WIDTH;
    float CV_TRIAD_HEIGHT;
    float CV_PHOS_THICK_X;
    float CV_PHOS_THICK_Y;
    float CV_PHOS_SHARP_X;
    float CV_PHOS_SHARP_Y;
    float CV_PHOS_OFFSET_R;
    float CV_PHOS_OFFSET_G;
    float CV_PHOS_OFFSET_B;
    float CV_HALATION;
    float CV_DIFFUSION;
    float CV_BLOOM_UNDER;
    float CV_BLOOM_EXCESS;
    float CV_CONTRAST;
    float CV_GEOM_MODE;
    float CV_GEOM_RADIUS;
    float CV_GEOM_VIEW_DIST;
    float CV_OVERSCAN_X;
    float CV_OVERSCAN_Y;
    float CV_BORDER_SIZE;
    float CV_BORDER_DARK;
    float CV_BORDER_COMPRESS;
    // Bessel bloom (port of Bessel_Bloom.fx from Insane-Shaders by Lord of Lunacy, CC0,
    // with prefiltering from Kino/Bloom by Keijiro Takahashi, MIT)
    float CV_BB_THRESHOLD;
    float CV_BB_KNEE;
    float CV_BB_INTENSITY;
    float CV_BB_SATURATION;
    float CV_BB_GAMMA;
    // Deband (port of Deband.fx by Niklas Haas / JPulowski, MIT)
    float CV_DEBAND_RANGE;
    float CV_DEBAND_T1;
    float CV_DEBAND_T2;
} global;

#pragma parameter CV_DITHER "Dither: amount" 0.3 0.0 1.0 0.001
#pragma parameter CV_DITHER_QUANT "Dither: quantization (0 off)" 0.0 0.0 255.0 1.0
#pragma parameter CV_DITHER_MODE "Dither: mode (0 add, 1 multiply)" 0.0 0.0 1.0 1.0
#pragma parameter CV_SHARP_STRENGTH "Sharpen: strength" 0.345 0.0 3.0 0.001
#pragma parameter CV_SHARP_CLAMP "Sharpen: limit" 0.035 0.0 1.0 0.001
#pragma parameter CV_SHARP_PATTERN "Sharpen: pattern (0 fast, 1 normal, 2 wider, 3 pyramid)" 0.0 0.0 3.0 1.0
#pragma parameter CV_SHARP_BIAS "Sharpen: offset bias" 1.0 0.0 6.0 0.001
#pragma parameter CV_UNDITHER_RADIUS "Undither: radius" 4.0 1.0 10.0 1.0
#pragma parameter CV_UNDITHER_KEEP_HUE "Undither: keep hue" 1.0 0.0 1.0 1.0
#pragma parameter CV_UNDITHER_HUE "Undither: hue distance" 0.2 0.0 1.0 0.01
#pragma parameter CV_UNDITHER_LUM "Undither: brightness distance" 0.05 0.0 1.0 0.01
#pragma parameter CV_UNDITHER_SAT "Undither: saturation distance" 0.35 0.0 1.0 0.01
#pragma parameter CV_DENOISE_NOISE "Denoise: noise level" 0.15 0.01 1.0 0.01
#pragma parameter CV_DENOISE_LERP "Denoise: blend" 0.3 0.0 1.0 0.01
#pragma parameter CV_DENOISE_WEIGHT "Denoise: weight threshold" 0.03 0.0 1.0 0.01
#pragma parameter CV_DENOISE_COUNTER "Denoise: counter threshold" 0.05 0.0 1.0 0.01
#pragma parameter CV_DENOISE_SIGMA "Denoise: distance falloff" 25.0 1.0 100.0 0.5
#pragma parameter CV_NB_INTENSITY "Bloom: intensity" 0.001 0.0 1.0 0.001
#pragma parameter CV_NB_SATURATION "Bloom: saturation" 2.5 0.0 10.0 0.01
#pragma parameter CV_NB_MODE "Bloom: blend (0 mix, 1 add, 2 screen)" 1.0 0.0 2.0 1.0
#pragma parameter CV_NB_MEAN "Bloom: mean" 0.326 0.0 5.0 0.001
#pragma parameter CV_NB_VARIANCE "Bloom: variance" 1.079 1.0 5.0 0.001
#pragma parameter CV_NB_MAX_BRIGHTNESS "Bloom: max brightness" 75.0 1.0 1000.0 1.0
#pragma parameter CV_NB_SIGMA "Bloom: sigma" 4.0 0.0 10.0 0.01
#pragma parameter CV_NB_PADDING "Bloom: padding" 0.029 0.0 10.0 0.001
#pragma parameter CV_AG_INTENSITY "Ambient glow: intensity" 1.0 0.0 3.0 0.01
#pragma parameter CV_AG_ADAPT "Ambient glow: adaptation" 0.7 0.0 4.0 0.01
#pragma parameter CV_AG_BLACK_LEVEL "Ambient glow: adaptation black level" 4.0 0.0 8.0 1.0
#pragma parameter CV_AG_DIRT "Ambient glow: light leaks" 1.0 0.0 2.0 0.01
#pragma parameter CV_AG_TINT "Ambient glow: light leak tint" 1.0 0.0 2.0 0.01
#pragma parameter CV_MASK_TYPE "CRT: mask (0 grille, 1 slot, 2 shadow)" 0.0 0.0 2.0 1.0
#pragma parameter CV_TRIAD_WIDTH "CRT: triad width (pixels)" 4.0 1.0 60.0 0.01
#pragma parameter CV_TRIAD_HEIGHT "CRT: triad height scale" 0.9 0.01 4.0 0.01
#pragma parameter CV_PHOS_THICK_X "CRT: phosphor thickness X" 0.32 0.01 0.99 0.01
#pragma parameter CV_PHOS_THICK_Y "CRT: phosphor thickness Y" 0.2 0.01 0.99 0.01
#pragma parameter CV_PHOS_SHARP_X "CRT: phosphor sharpness X" 1.0 0.0 100.0 0.1
#pragma parameter CV_PHOS_SHARP_Y "CRT: phosphor sharpness Y" 5.0 0.0 100.0 0.1
#pragma parameter CV_PHOS_OFFSET_R "CRT: phosphor offset red" 0.0 -1.0 1.0 0.01
#pragma parameter CV_PHOS_OFFSET_G "CRT: phosphor offset green" 0.0 -1.0 1.0 0.01
#pragma parameter CV_PHOS_OFFSET_B "CRT: phosphor offset blue" 0.0 -1.0 1.0 0.01
#pragma parameter CV_HALATION "CRT: halation" 0.01 0.0 1.0 0.005
#pragma parameter CV_DIFFUSION "CRT: diffusion" 0.03 0.0 1.0 0.005
#pragma parameter CV_BLOOM_UNDER "CRT: bloom underestimate" 0.4 0.0 5.0 0.01
#pragma parameter CV_BLOOM_EXCESS "CRT: bloom excess" 0.2 0.0 1.0 0.005
#pragma parameter CV_CONTRAST "CRT: contrast" 1.0 0.0 4.0 0.01
#pragma parameter CV_GEOM_MODE "CRT: curvature (0 flat, 1 sphere, 2 sphere alt, 3 cylinder)" 1.0 0.0 3.0 1.0
#pragma parameter CV_GEOM_RADIUS "CRT: curvature radius" 2.5 0.16 1024.0 0.1
#pragma parameter CV_GEOM_VIEW_DIST "CRT: viewing distance" 2.0 0.5 1024.0 0.25
#pragma parameter CV_OVERSCAN_X "CRT: overscan X" 1.0 0.5 2.0 0.005
#pragma parameter CV_OVERSCAN_Y "CRT: overscan Y" 1.0 0.5 2.0 0.005
#pragma parameter CV_BORDER_SIZE "CRT: border size" 0.03 0.0 0.5 0.005
#pragma parameter CV_BORDER_DARK "CRT: border darkness" 2.0 0.0 16.0 0.1
#pragma parameter CV_BORDER_COMPRESS "CRT: border compress" 4.5 1.0 64.0 0.1
#pragma parameter CV_BB_THRESHOLD "Bessel bloom: threshold" 0.7 0.0 1.0 0.01
#pragma parameter CV_BB_KNEE "Bessel bloom: soft knee" 0.5 0.0 1.0 0.01
#pragma parameter CV_BB_INTENSITY "Bessel bloom: intensity" 1.0 0.0 4.0 0.01
#pragma parameter CV_BB_SATURATION "Bessel bloom: saturation" 1.0 0.0 4.0 0.01
#pragma parameter CV_BB_GAMMA "Bessel bloom: gamma" 2.2 1.0 4.0 0.01
#pragma parameter CV_DEBAND_RANGE "Deband: range" 24.0 1.0 64.0 1.0
#pragma parameter CV_DEBAND_T1 "Deband: standard deviation threshold" 0.007 0.0 0.5 0.001
#pragma parameter CV_DEBAND_T2 "Deband: Weber ratio threshold" 0.04 0.0 0.5 0.001
