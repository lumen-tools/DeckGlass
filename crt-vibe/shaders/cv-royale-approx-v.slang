#version 450
// CRT Vibe - crt-royale: 1/9, bloom approximation: 4x vertical downsample of the beam.
// slang port of crt-royale-reshade by Alex Gunter, GPL-2.0-or-later (see cv-royale.inc).

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
} params;

#include "cv-params.inc"
#include "cv-royale.inc"
#include "cv-vertex.inc"

#pragma stage fragment
layout(location = 0) in vec2 vTexCoord;
layout(location = 0) out vec4 FragColor;
layout(set = 0, binding = 2) uniform sampler2D Source;
void main()
{
    // 3 taps one full-resolution row apart, as opaque_linear_downsample(.., 1, ..).
    vec2 size = params.SourceSize.xy;
    vec2 d = vec2(0.0, params.SourceSize.w);
    vec3 acc = vec3(0.0);
    for (int i = -1; i <= 1; i++)
        acc += royale_beam(textureLod(Source, royale_clamp(vTexCoord + float(i) * d, size), 0.0).rgb);
    FragColor = vec4(acc / 3.0, 1.0);
}
