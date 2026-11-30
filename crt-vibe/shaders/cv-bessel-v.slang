#version 450
// CRT Vibe - Bessel bloom 3/4: blur along y.
// slang port of Bessel_Bloom.fx from Insane-Shaders (https://github.com/LordOfLunacy/Insane-Shaders)
// by Lord of Lunacy, CC0 1.0. Prefilter and blending from Kino/Bloom v2,
// Copyright (C) 2015, 2016 Keijiro Takahashi, MIT License (see licenses/LICENSE-KinoBloom.txt).
// The original blurs with a 2nd order Bessel IIR filter run forward and backward in compute
// shaders (k = 128). slang has no compute shaders, so this port convolves at 1/4 size with the
// impulse response of that filter, tabulated below.

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
} params;

#include "cv-params.inc"
#include "cv-vertex.inc"

#pragma stage fragment
layout(location = 0) in vec2 vTexCoord;
layout(location = 0) out vec4 FragColor;
layout(set = 0, binding = 2) uniform sampler2D Source;

const float taps[51] = float[51](
    0.030800731, 0.030675162, 0.030244702, 0.029564947, 0.028685779, 0.027650676,
    0.026497349, 0.025258325, 0.023961482, 0.022630551, 0.021285568, 0.019943296,
    0.018617601, 0.017319801, 0.016058982, 0.014842283, 0.013675149, 0.012561566,
    0.011504268, 0.010504918, 0.009564278, 0.008682353, 0.007858520, 0.007091641,
    0.006380166, 0.005722219, 0.005115672, 0.004558212, 0.004047399, 0.003580710,
    0.003155584, 0.002769454, 0.002419774, 0.002104046, 0.001819835, 0.001564788,
    0.001336641, 0.001133231, 0.000952500, 0.000792499, 0.000651394, 0.000527459,
    0.000419082, 0.000324761, 0.000243098, 0.000172802, 0.000112680, 0.000061634,
    0.000018658, -0.000017170, -0.000046689);

void main()
{
    vec2 d = vec2(0.0, params.SourceSize.w);
    vec2 lo = 0.5 * params.SourceSize.zw;
    vec2 hi = 1.0 - lo;
    vec3 sum = taps[0] * textureLod(Source, vTexCoord, 0.0).rgb;
    for (int i = 1; i <= 50; i++)
    {
        sum += taps[i] * textureLod(Source, clamp(vTexCoord + float(i) * d, lo, hi), 0.0).rgb;
        sum += taps[i] * textureLod(Source, clamp(vTexCoord - float(i) * d, lo, hi), 0.0).rgb;
    }
    FragColor = vec4(max(sum, 0.0), 1.0);
}
