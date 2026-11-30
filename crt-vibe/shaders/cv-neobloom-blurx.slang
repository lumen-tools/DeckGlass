#version 450
// CRT Vibe - NeoBloom 3/9: 27-tap Gaussian blur of the atlas along X.
// slang port of NeoBloom.fx from FXShaders (https://github.com/luluco250/FXShaders)
// Copyright (c) 2017 Lucas Melo, MIT License (see licenses/LICENSE-FXShaders.txt).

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

void main()
{
    vec2 dir = vec2(params.SourceSize.z, 0.0);
    const float half_samples = 13.0;
    float sigma = global.CV_NB_SIGMA;
    vec2 uv = vTexCoord - half_samples * dir;
    vec4 color = vec4(0.0);
    float accum = 0.0;
    for (int i = 0; i < 27; ++i)
    {
        float x = float(i) - half_samples;
        float weight = exp(-(x * x) / (2.0 * sigma * sigma));
        color += textureLod(Source, uv, 0.0) * weight;
        accum += weight;
        uv += dir;
    }
    FragColor = color / accum;
}
