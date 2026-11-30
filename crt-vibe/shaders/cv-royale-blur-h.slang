#version 450
// CRT Vibe - crt-royale: 4/9, halation blur (horizontal, 9 taps).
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
    vec3 c = royale_blur9fast(Source, vTexCoord, vec2(params.OutputSize.z, 0.0), blur9_std_dev, params.SourceSize.xy);
    FragColor = vec4(clamp(c, 0.0, 1.0), 1.0);
}
