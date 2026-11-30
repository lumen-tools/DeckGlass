#version 450
// CRT Vibe - crt-royale: 8/9, phosphor bloom (horizontal), halation and diffusion.
// slang port of crt-royale-reshade by Alex Gunter, GPL-2.0-or-later (see cv-royale.inc).

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
    vec4 CV_MASKEDSize;
    vec4 CV_BRIGHTSize;
    vec4 CV_HALATIONSize;
} params;

#include "cv-params.inc"
#include "cv-royale.inc"
#include "cv-vertex.inc"

#pragma stage fragment
layout(location = 0) in vec2 vTexCoord;
layout(location = 0) out vec4 FragColor;
layout(set = 0, binding = 2) uniform sampler2D Source;
layout(set = 0, binding = 3) uniform sampler2D CV_MASKED;
layout(set = 0, binding = 4) uniform sampler2D CV_BRIGHT;
layout(set = 0, binding = 5) uniform sampler2D CV_HALATION;
void main()
{
    vec3 blurred_brightpass = royale_blur9fast(Source, vTexCoord, vec2(params.SourceSize.z, 0.0), royale_bloom_sigma(), params.SourceSize.xy);
    vec3 intensity_dim = textureLod(CV_MASKED, vTexCoord, 0.0).rgb;
    float contrast = global.CV_CONTRAST;
    vec3 brightpass = textureLod(CV_BRIGHT, vTexCoord, 0.0).rgb;
    vec3 dimpass = intensity_dim - brightpass;
    vec3 phosphor_bloom = (dimpass + blurred_brightpass) * royale_mask_amplify() / levels_autodim_temp * contrast;
    vec3 raw_diffusion_color = textureLod(CV_HALATION, royale_clamp(vTexCoord, params.CV_HALATIONSize.xy), 0.0).rgb;
    vec3 raw_halation_color = vec3(dot(raw_diffusion_color, vec3(1.0)) / 3.0);
    vec3 diffusion_color = contrast * mix(raw_diffusion_color, raw_halation_color, global.CV_HALATION);
    vec3 final_bloom = mix(phosphor_bloom, diffusion_color, global.CV_DIFFUSION);
    FragColor = vec4(clamp(final_bloom, 0.0, 1.0), 1.0);
}
