#version 450
// Copyright (c) 2026 lumen-tools, MIT License (see licenses/LICENSE-CRT-Vibe-own.txt).
// CRT Vibe - Ambient glow 4/6: very wide blur (h). A Gaussian of 12 texels with a gain of 0.2386
// per direction; taps more than 5% outside the picture are left out, taps between the
// edge and 5% outside repeat the edge.
// Own replacement for AmbientLight.fx (whose license does not allow it to be shipped),
// written for CRT Vibe and modelled on how that effect behaves: a scene-brightness adaptation that
// deepens dark areas of bright scenes, and a wide, faint glow of the brightest colors that is
// screen-blended over the image, tinted by soft red and blue light leaks.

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
    const float sigma = 12.0;
    const float gain = 0.2386;
    vec2 d = vec2(params.SourceSize.z, 0.0);
    vec3 sum = vec3(0.0);
    float wsum = 0.0;
    for (int i = -40; i <= 40; i++)
    {
        float w = exp(-float(i * i) / (2.0 * sigma * sigma));
        wsum += w;
        vec2 uv = vTexCoord + float(i) * d;
        if (uv.x < -0.05 || uv.x > 1.05)
            continue;
        sum += w * textureLod(Source, clamp(uv, 0.5 * params.SourceSize.zw, 1.0 - 0.5 * params.SourceSize.zw), 0.0).rgb;
    }
    FragColor = vec4(sum / wsum * gain, 1.0);
}
