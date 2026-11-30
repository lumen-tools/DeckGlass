#version 450
// CRT Vibe - Dither
// slang port of Dither.fx from FXShaders (https://github.com/luluco250/FXShaders)
// Copyright (c) 2017 Lucas Melo, MIT License (see licenses/LICENSE-FXShaders.txt).
// Ordered dithering that brightens a pixel by a share of itself where its luma
// passes the 8x8 Bayer threshold. Works in linear light, like the original.

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
} params;

#include "cv-params.inc"
#include "cv-common.inc"
#include "cv-vertex.inc"

#pragma stage fragment
layout(location = 0) in vec2 vTexCoord;
layout(location = 0) out vec4 FragColor;
layout(set = 0, binding = 2) uniform sampler2D Source;

const int bayer[64] = int[64](
     0, 48, 12, 60,  3, 51, 15, 63,
    32, 16, 44, 28, 35, 19, 47, 31,
     8, 56,  4, 52, 11, 59,  7, 55,
    40, 24, 36, 20, 43, 27, 39, 23,
     2, 50, 14, 62,  1, 49, 13, 61,
    34, 18, 46, 30, 33, 17, 45, 29,
    10, 58,  6, 54,  9, 57,  5, 53,
    42, 26, 38, 22, 41, 25, 37, 21);

void main()
{
    vec4 color = textureLod(Source, vTexCoord, 0.0);
    color.rgb = cv_srgb_to_linear(color.rgb);
    if (global.CV_DITHER_QUANT > 0.0)
        color = round(color * global.CV_DITHER_QUANT) / global.CV_DITHER_QUANT;
    float luma = dot(color.rgb, vec3(0.2126, 0.7152, 0.0722));
    ivec2 index = ivec2(vTexCoord * params.OutputSize.xy) % 8;
    float limit = float(bayer[index.x + 8 * index.y] + 1) / 64.0;
    float pattern = step(limit, luma);
    if (global.CV_DITHER_MODE < 0.5)
        color.rgb += color.rgb * pattern * global.CV_DITHER;
    else
        color.rgb *= mix(1.0, pattern, global.CV_DITHER);
    FragColor = vec4(cv_linear_to_srgb(color.rgb), 1.0);
}
