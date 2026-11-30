#version 450
// Copyright (c) 2026 lumen-tools, MIT License (see licenses/LICENSE-CRT-Vibe-own.txt).
// CRT Vibe - Denoise (own, written for CRT Vibe as a stand-in for the KNN denoiser).
// A 7x7 bilateral filter: neighbours count by color similarity and distance. Where enough
// neighbours are similar, mostly the filtered color is kept, otherwise mostly the original.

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

void main()
{
    vec3 center = textureLod(Source, vTexCoord, 0.0).rgb;
    vec3 sum = vec3(0.0);
    float wsum = 0.0;
    float similar = 0.0;
    for (int y = -3; y <= 3; y++)
    {
        for (int x = -3; x <= 3; x++)
        {
            vec3 c = textureLod(Source, vTexCoord + vec2(x, y) * params.SourceSize.zw, 0.0).rgb;
            vec3 d = center - c;
            float w = exp(-(dot(d, d) / global.CV_DENOISE_NOISE + float(x * x + y * y) / global.CV_DENOISE_SIGMA));
            similar += w > global.CV_DENOISE_WEIGHT ? 1.0 : 0.0;
            wsum += w;
            sum += c * w;
        }
    }
    vec3 filtered = sum / wsum;
    float keep = similar > global.CV_DENOISE_COUNTER * 49.0 ? 1.0 - global.CV_DENOISE_LERP : global.CV_DENOISE_LERP;
    FragColor = vec4(mix(filtered, center, keep), 1.0);
}
