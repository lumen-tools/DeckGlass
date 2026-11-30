#version 450
// Copyright (c) 2026 lumen-tools, MIT License (see licenses/LICENSE-CRT-Vibe-own.txt).
// CRT Vibe - copies the image unchanged (gives the input of an effect a name).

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
    FragColor = vec4(textureLod(Source, vTexCoord, 0.0).rgb, 1.0);
}
