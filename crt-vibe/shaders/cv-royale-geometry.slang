#version 450
// CRT Vibe - crt-royale: 9/9, screen curvature and border.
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
    float mode = floor(global.CV_GEOM_MODE + 0.5);
    vec2 geom_aspect = royale_geom_aspect(params.OutputSize.xy);
    vec2 overscan = vec2(global.CV_OVERSCAN_X, global.CV_OVERSCAN_Y);
    vec2 video_uv_no_overscan = vTexCoord;
    if (mode > 0.5)
    {
        vec3 eye_pos = get_ideal_global_eye_pos(geom_aspect, mode);
        video_uv_no_overscan = royale_curved_uv(vTexCoord, eye_pos, geom_aspect, mode);
    }
    vec2 video_uv = (video_uv_no_overscan - 0.5) / overscan + 0.5;
    vec3 raw_color = textureLod(Source, royale_clamp(video_uv, params.SourceSize.xy), 0.0).rgb;
    float border = royale_border_dim_factor(video_uv, geom_aspect);
    // Outside the picture stays black. The original leaves this to the border, so with a
    // border size of 0 it repeats the edge pixels there (colored stripes at the sides).
    float inside = (all(greaterThanEqual(video_uv, vec2(0.0))) && all(lessThanEqual(video_uv, vec2(1.0)))) ? 1.0 : 0.0;
    FragColor = vec4(raw_color * border * inside, 1.0);
}
