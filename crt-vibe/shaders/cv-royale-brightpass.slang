#version 450
// CRT Vibe - crt-royale: 6/9, brightpass for the phosphor bloom.
// slang port of crt-royale-reshade by Alex Gunter, GPL-2.0-or-later (see cv-royale.inc).

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
    vec4 CV_APPROXSize;
} params;

#include "cv-params.inc"
#include "cv-royale.inc"
#include "cv-vertex.inc"

#pragma stage fragment
layout(location = 0) in vec2 vTexCoord;
layout(location = 0) out vec4 FragColor;
layout(set = 0, binding = 2) uniform sampler2D Source;
layout(set = 0, binding = 3) uniform sampler2D CV_APPROX;
void main()
{
    vec3 intensity_dim = textureLod(Source, vTexCoord, 0.0).rgb;
    float contrast = global.CV_CONTRAST;
    vec3 intensity = intensity_dim / levels_autodim_temp * royale_mask_amplify() * contrast;
    vec3 phosphor_blur_approx = contrast * textureLod(CV_APPROX, royale_clamp(vTexCoord, params.CV_APPROXSize.xy), 0.0).rgb;
    float center_weight = get_fast_gaussian_weight_sum_inv(royale_bloom_sigma());
    vec3 max_area_contribution_approx = max(vec3(0.0), phosphor_blur_approx - center_weight * intensity);
    vec3 area_contrib_underestimate = global.CV_BLOOM_UNDER * max_area_contribution_approx;
    vec3 intensity_underestimate = global.CV_BLOOM_UNDER * intensity;
    vec3 blur_ratio_temp = ((vec3(1.0) - area_contrib_underestimate) / intensity_underestimate - vec3(1.0)) / (center_weight - 1.0);
    vec3 blur_ratio = clamp(blur_ratio_temp, 0.0, 1.0);
    vec3 brightpass = intensity_dim * mix(blur_ratio, vec3(1.0), global.CV_BLOOM_EXCESS);
    FragColor = vec4(clamp(brightpass, 0.0, 1.0), 1.0);
}
