#version 450
// Copyright (c) 2026 lumen-tools, MIT License (see licenses/LICENSE-CRT-Vibe-own.txt).
// CRT Vibe - Ambient glow 2/6: average scene color (in all 2x2 pixels; a 1x1 target is not drawn everywhere).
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
    vec3 sum = vec3(0.0);
    // a 33x33 grid over the 32x32 image, edges included
    for (int j = 0; j <= 32; j++)
        for (int i = 0; i <= 32; i++)
            sum += textureLod(Source, clamp(vec2(i, j) / 32.0, 0.5 / 32.0, 1.0 - 0.5 / 32.0), 0.0).rgb;
    // normalized to 32x32 samples, which reads the scene a little brighter than its mean
    FragColor = vec4(sum / 1024.0, 1.0);
}
