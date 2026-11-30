#version 450
// CRT Vibe - LumaSharpen
// slang port of LumaSharpen.fx from SweetFX (https://github.com/CeeJayDK/SweetFX)
// by Christian Cann Schuldt Jensen ~ CeeJay.dk, MIT License (see licenses/LICENSE-SweetFX.txt).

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
layout(set = 0, binding = 2) uniform sampler2D Source;

void main()
{
    vec2 px = params.SourceSize.zw;
    vec2 tex = vTexCoord;
    float bias = global.CV_SHARP_BIAS;
    vec3 ori = textureLod(Source, tex, 0.0).rgb;
    vec3 sharp_strength_luma = vec3(0.2126, 0.7152, 0.0722) * global.CV_SHARP_STRENGTH;
    vec3 blur_ori;
    int pattern = int(global.CV_SHARP_PATTERN + 0.5);
    if (pattern == 0)
    {
        blur_ori  = textureLod(Source, tex + (px / 3.0) * bias, 0.0).rgb;
        blur_ori += textureLod(Source, tex + (-px / 3.0) * bias, 0.0).rgb;
        blur_ori /= 2.0;
        sharp_strength_luma *= 1.5;
    }
    else if (pattern == 1)
    {
        blur_ori  = textureLod(Source, tex + vec2(px.x, -px.y) * 0.5 * bias, 0.0).rgb;
        blur_ori += textureLod(Source, tex - px * 0.5 * bias, 0.0).rgb;
        blur_ori += textureLod(Source, tex + px * 0.5 * bias, 0.0).rgb;
        blur_ori += textureLod(Source, tex - vec2(px.x, -px.y) * 0.5 * bias, 0.0).rgb;
        blur_ori *= 0.25;
    }
    else if (pattern == 2)
    {
        blur_ori  = textureLod(Source, tex + px * vec2(0.4, -1.2) * bias, 0.0).rgb;
        blur_ori += textureLod(Source, tex - px * vec2(1.2, 0.4) * bias, 0.0).rgb;
        blur_ori += textureLod(Source, tex + px * vec2(1.2, 0.4) * bias, 0.0).rgb;
        blur_ori += textureLod(Source, tex - px * vec2(0.4, -1.2) * bias, 0.0).rgb;
        blur_ori *= 0.25;
        sharp_strength_luma *= 0.51;
    }
    else
    {
        blur_ori  = textureLod(Source, tex + vec2(0.5 * px.x, -px.y * bias), 0.0).rgb;
        blur_ori += textureLod(Source, tex + vec2(bias * -px.x, 0.5 * -px.y), 0.0).rgb;
        blur_ori += textureLod(Source, tex + vec2(bias * px.x, 0.5 * px.y), 0.0).rgb;
        blur_ori += textureLod(Source, tex + vec2(0.5 * -px.x, px.y * bias), 0.0).rgb;
        blur_ori /= 4.0;
        sharp_strength_luma *= 0.666;
    }
    vec3 sharp = ori - blur_ori;
    vec4 sharp_strength_luma_clamp = vec4(sharp_strength_luma * (0.5 / global.CV_SHARP_CLAMP), 0.5);
    float sharp_luma = clamp(dot(vec4(sharp, 1.0), sharp_strength_luma_clamp), 0.0, 1.0);
    sharp_luma = (global.CV_SHARP_CLAMP * 2.0) * sharp_luma - global.CV_SHARP_CLAMP;
    FragColor = vec4(clamp(ori + sharp_luma, 0.0, 1.0), 1.0);
}
