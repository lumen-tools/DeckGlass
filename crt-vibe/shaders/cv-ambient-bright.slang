#version 450
// Copyright (c) 2026 lumen-tools, MIT License (see licenses/LICENSE-CRT-Vibe-own.txt).
// CRT Vibe - Ambient glow 3/6: the bright, saturated parts of the image at 1/16 size.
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
layout(set = 0, binding = 2) uniform sampler2D AG_IN;

// Moves a channel's overflow (below 0 or above 1) onto the other two channels.
vec3 spill(vec3 c)
{
    // below zero: take the deficit from the others, in order r, g, b
    if (c.r < 0.0) { c.gb += c.r * 0.5; c.r = 0.0; }
    if (c.g < 0.0) { c.b += c.g * 0.5; c.r = (c.r > -c.g * 0.5) ? c.r + c.g * 0.5 : 0.0; c.g = 0.0; }
    if (c.b < 0.0) { c.r = (c.r > -c.b * 0.5) ? c.r + c.b * 0.5 : 0.0; c.g = (c.g > -c.b * 0.5) ? c.g + c.b * 0.5 : 0.0; c.b = 0.0; }
    // above one: hand the excess to the others
    if (c.r > 1.0) { c.gb += (c.r - 1.0) * 0.5; c.r = 1.0; }
    if (c.g > 1.0) { c.b += (c.g - 1.0) * 0.5; c.r = (c.r + (c.g - 1.0) < 1.0) ? c.r + (c.g - 1.0) * 0.5 : 1.0; c.g = 1.0; }
    if (c.b > 1.0) { c.r = (c.r + (c.b - 1.0) < 1.0) ? c.r + (c.b - 1.0) * 0.5 : 1.0; c.g = (c.g + (c.b - 1.0) < 1.0) ? c.g + (c.b - 1.0) * 0.5 : 1.0; c.b = 1.0; }
    return c;
}

void main()
{
    vec3 c = textureLod(AG_IN, vTexCoord, 0.0).rgb;
    float peak = max(c.r, max(c.g, c.b));
    c *= peak * peak;                       // keep only what is bright
    float mean = (c.r + c.g + c.b) / 3.0;
    FragColor = vec4(spill(2.0 * c - mean), 1.0);   // and make it more colorful
}
