#version 450
// CRT Vibe - crt-royale: 5/9, beam, halation and phosphor mask.
// slang port of crt-royale-reshade by Alex Gunter, GPL-2.0-or-later (see cv-royale.inc).

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
    vec4 CV_ROYALE_INSize;
    vec4 CV_HALATIONSize;
} params;

#include "cv-params.inc"
#include "cv-royale.inc"
#include "cv-vertex.inc"

#pragma stage fragment
layout(location = 0) in vec2 vTexCoord;
layout(location = 0) out vec4 FragColor;
layout(set = 0, binding = 2) uniform sampler2D CV_ROYALE_IN;
layout(set = 0, binding = 3) uniform sampler2D CV_HALATION;
void main()
{
    vec3 scanline_color_dim = royale_beam(textureLod(CV_ROYALE_IN, vTexCoord, 0.0).rgb);
    vec3 halation_color = textureLod(CV_HALATION, royale_clamp(vTexCoord, params.CV_HALATIONSize.xy), 0.0).rgb;
    float halation_intensity_dim = dot(halation_color, vec3(1.0)) / 3.0;
    vec3 electron_intensity_dim = mix(scanline_color_dim, vec3(halation_intensity_dim), global.CV_HALATION);
    vec3 phosphor_color = royale_phosphor_mask(vTexCoord, params.OutputSize.xy);
    FragColor = vec4(clamp(electron_intensity_dim * phosphor_color, 0.0, 1.0), 1.0);
}
