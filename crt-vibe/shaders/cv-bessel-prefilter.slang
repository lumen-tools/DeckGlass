#version 450
// CRT Vibe - Bessel bloom 1/4: soft-threshold prefilter, averaged down to 1/4 size.
// slang port of Bessel_Bloom.fx from Insane-Shaders (https://github.com/LordOfLunacy/Insane-Shaders)
// by Lord of Lunacy, CC0 1.0. Prefilter and blending from Kino/Bloom v2,
// Copyright (C) 2015, 2016 Keijiro Takahashi, MIT License (see licenses/LICENSE-KinoBloom.txt).
// The original blurs with a 2nd order Bessel IIR filter run forward and backward in compute
// shaders (k = 128). slang has no compute shaders, so this port convolves at 1/4 size with the
// impulse response of that filter, tabulated below.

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

vec3 prefilter(vec3 color)
{
    color = pow(abs(color), vec3(global.CV_BB_GAMMA));
    float brightness = max(max(color.r, color.g), color.b);
    float threshold = global.CV_BB_THRESHOLD;
    float knee = threshold * global.CV_BB_KNEE + 1e-5;
    vec3 curve = vec3(threshold - knee, knee * 2.0, 0.25 / knee);
    float rq = clamp(brightness - curve.x, 0.0, curve.y);
    rq = curve.z * rq * rq;
    color *= max(rq, brightness - threshold) / max(brightness, 1e-5);
    color /= (1.0 - threshold);
    return clamp(color, 0.0, 1.0);
}

void main()
{
    // the 4x4 full-size pixels under this one
    vec3 sum = vec3(0.0);
    vec2 px = params.SourceSize.zw;
    vec2 corner = vTexCoord - 1.5 * px;
    for (int y = 0; y < 4; y++)
        for (int x = 0; x < 4; x++)
            sum += prefilter(textureLod(Source, corner + vec2(x, y) * px, 0.0).rgb);
    FragColor = vec4(sum / 16.0, 1.0);
}
