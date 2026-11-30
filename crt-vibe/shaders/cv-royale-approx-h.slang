#version 450
// CRT Vibe - crt-royale: 2/9, bloom approximation: 4x horizontal downsample.
// slang port of crt-royale-reshade by Alex Gunter, GPL-2.0-or-later (see cv-royale.inc).

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
    vec4 CV_ROYALE_INSize;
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
    vec2 size = params.SourceSize.xy;
    // one full-resolution column apart
    vec2 d = vec2(params.CV_ROYALE_INSize.z, 0.0);
    vec3 acc = vec3(0.0);
    for (int i = -1; i <= 1; i++)
        acc += textureLod(Source, royale_clamp(vTexCoord + float(i) * d, size), 0.0).rgb;
    FragColor = vec4(acc / 3.0, 1.0);
}
