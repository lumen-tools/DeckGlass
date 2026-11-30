#version 450
// CRT Vibe - NeoBloom 2/9: the five bloom levels side by side in one atlas
// (mip levels 1, 2, 3, 5 and 7 of the DownSample texture).
// slang port of NeoBloom.fx from FXShaders (https://github.com/luluco250/FXShaders)
// Copyright (c) 2017 Lucas Melo, MIT License (see licenses/LICENSE-FXShaders.txt).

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
layout(set = 0, binding = 2) uniform sampler2D NB_MIP1;
layout(set = 0, binding = 3) uniform sampler2D NB_MIP2;
layout(set = 0, binding = 4) uniform sampler2D NB_MIP3;
layout(set = 0, binding = 5) uniform sampler2D NB_MIP5;
layout(set = 0, binding = 6) uniform sampler2D NB_MIP7;

const vec4 levels[5] = vec4[5](
    vec4(0.0, 0.5, 0.5, 1.0),
    vec4(0.5, 0.0, 0.25, 2.0),
    vec4(0.75, 0.875, 0.125, 3.0),
    vec4(0.875, 0.0, 0.0625, 5.0),
    vec4(0.0, 0.0, 0.03, 7.0));

vec2 edge_clamp(vec2 uv, vec2 size)
{
    // Clamp-to-edge addressing, as the original's DownSample sampler.
    return clamp(uv, 0.5 / size, 1.0 - 0.5 / size);
}

vec4 level_sample(int i, vec2 uv)
{
    if (i == 0) uv = edge_clamp(uv, vec2(textureSize(NB_MIP1, 0)));
    else if (i == 1) uv = edge_clamp(uv, vec2(textureSize(NB_MIP2, 0)));
    else if (i == 2) uv = edge_clamp(uv, vec2(textureSize(NB_MIP3, 0)));
    else if (i == 3) uv = edge_clamp(uv, vec2(textureSize(NB_MIP5, 0)));
    else uv = edge_clamp(uv, vec2(textureSize(NB_MIP7, 0)));
    if (i == 0) return textureLod(NB_MIP1, uv, 0.0);
    if (i == 1) return textureLod(NB_MIP2, uv, 0.0);
    if (i == 2) return textureLod(NB_MIP3, uv, 0.0);
    if (i == 3) return textureLod(NB_MIP5, uv, 0.0);
    return textureLod(NB_MIP7, uv, 0.0);
}

void main()
{
    vec4 color = vec4(0.0);
    for (int i = 0; i < 5; ++i)
    {
        vec4 rect = levels[i];
        vec2 rect_uv = (vTexCoord - rect.xy) / rect.z;
        float inbounds = step(0.0, rect_uv.x) * step(rect_uv.x, 1.0) * step(0.0, rect_uv.y) * step(rect_uv.y, 1.0);
        rect_uv = (rect_uv - 0.5) * (1.0 + global.CV_NB_PADDING * float(i + 1)) + 0.5;
        vec4 pixel = level_sample(i, rect_uv);
        pixel.rgb *= inbounds;
        pixel.a = inbounds;
        color += pixel;
    }
    FragColor = color;
}
