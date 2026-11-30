#version 450
// CRT Vibe - Bessel bloom 4/4: adds the bloom in linear light.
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
layout(set = 0, binding = 3) uniform sampler2D BB_IN;

void main()
{
    vec3 color = textureLod(BB_IN, vTexCoord, 0.0).rgb;
    vec3 bloom = textureLod(Source, vTexCoord, 0.0).rgb;
    float grey = dot(bloom, vec3(0.33333));
    bloom = mix(vec3(grey), bloom, global.CV_BB_SATURATION);
    float g = global.CV_BB_GAMMA;
    vec3 outc = pow(abs(pow(abs(color), vec3(g)) + bloom * global.CV_BB_INTENSITY * (1.0 - global.CV_BB_THRESHOLD)), vec3(1.0 / g));
    FragColor = vec4(clamp(outc, 0.0, 1.0), 1.0);
}
