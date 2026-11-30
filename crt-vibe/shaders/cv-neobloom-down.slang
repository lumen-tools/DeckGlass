#version 450
// CRT Vibe - NeoBloom 1/9: the image in linear light, saturated and inverse-tonemapped,
// at 1024x1024 (NeoBloom's DownSample texture, mip level 0).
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
#include "cv-common.inc"
#include "cv-vertex.inc"

#pragma stage fragment
layout(location = 0) in vec2 vTexCoord;
layout(location = 0) out vec4 FragColor;
layout(set = 0, binding = 2) uniform sampler2D Source;

void main()
{
    vec3 color = cv_tex_srgb_bilinear(Source, vTexCoord, params.SourceSize.xy);
    float gray = dot(color, vec3(0.2126, 0.7152, 0.0722));
    color = clamp(gray + (color - gray) * global.CV_NB_SATURATION, 0.0, 1.0);
    float lum = max(color.r, max(color.g, color.b));
    color *= lum / max(1.0 - lum, 1.0 / global.CV_NB_MAX_BRIGHTNESS);
    FragColor = vec4(color, 1.0);
}
