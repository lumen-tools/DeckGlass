#version 450
// CRT Vibe - NeoBloom 9/9: joins the five blurred levels and blends them over the image.
// slang port of NeoBloom.fx from FXShaders (https://github.com/luluco250/FXShaders)
// Copyright (c) 2017 Lucas Melo, MIT License (see licenses/LICENSE-FXShaders.txt).

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
    vec4 NB_INSize;
} params;

#include "cv-params.inc"
#include "cv-common.inc"
#include "cv-vertex.inc"

#pragma stage fragment
layout(location = 0) in vec2 vTexCoord;
layout(location = 0) out vec4 FragColor;
layout(set = 0, binding = 2) uniform sampler2D Source;
layout(set = 0, binding = 3) uniform sampler2D NB_IN;

const vec4 levels[5] = vec4[5](
    vec4(0.0, 0.5, 0.5, 1.0),
    vec4(0.5, 0.0, 0.25, 2.0),
    vec4(0.75, 0.875, 0.125, 3.0),
    vec4(0.875, 0.0, 0.0625, 5.0),
    vec4(0.0, 0.0, 0.03, 7.0));

void main()
{
    vec3 color = cv_srgb_to_linear(textureLod(NB_IN, vTexCoord, 0.0).rgb);
    color = color / max(1.0 - color, vec3(1.0 / global.CV_NB_MAX_BRIGHTNESS));
    vec4 bloom = vec4(0.0);
    float accum = 0.0;
    float o2 = global.CV_NB_VARIANCE * global.CV_NB_VARIANCE;
    for (int i = 0; i < 5; ++i)
    {
        vec4 rect = levels[i];
        vec2 rect_uv = (vTexCoord - 0.5) / (1.0 + global.CV_NB_PADDING * float(i + 1)) + 0.5;
        rect_uv = (rect_uv + rect.xy / rect.z) * rect.z;
        float b = float(i) - global.CV_NB_MEAN;
        float weight = exp(-(b * b) / (2.0 * o2)) / sqrt(2.0 * 3.14159265358979 * o2);
        bloom += textureLod(Source, rect_uv, 0.0) * weight;
        accum += weight;
    }
    bloom /= accum;
    float w = global.CV_NB_INTENSITY;
    int mode = int(global.CV_NB_MODE + 0.5);
    if (mode == 0)
        color = mix(color, bloom.rgb, log2(w + 1.0));
    else if (mode == 1)
        color = color + bloom.rgb * w * 3.0;
    else
        color = 1.0 - (1.0 - color) * (1.0 - bloom.rgb * w);
    color = color / (1.0 + color);
    FragColor = vec4(cv_linear_to_srgb(color), 1.0);
}
