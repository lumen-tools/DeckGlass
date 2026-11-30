#version 450
// CRT Vibe - Deband
// slang port of Deband.fx (ReShade) by JPulowski, based on the deband shader by haasn.
// Copyright (c) 2015 Niklas Haas, MIT License (see licenses/LICENSE-Deband.txt).
// There is no depth buffer here, so it works like the original without one: on the whole picture.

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

float rand(float x)
{
    return fract(x / 41.0);
}

float permute(float x)
{
    return mod((34.0 * x + 1.0) * x, 289.0);
}

void main()
{
    vec2 texcoord = vTexCoord;
    vec3 ori = textureLod(Source, texcoord, 0.0).rgb;
    // ReShade's "random" uniform (0..32767), changing every frame.
    float drandom = float((params.FrameCount * 1103515245u + 12345u) >> 16u & 32767u);
    vec3 m = vec3(texcoord + 1.0, (drandom / 32767.0) + 1.0);
    float h = permute(permute(permute(m.x) + m.y) + m.z);
    float dir = rand(permute(h)) * 6.2831853;
    vec2 o = vec2(cos(dir), sin(dir));
    const float iterations = 1.0;
    float dist = rand(h) * global.CV_DEBAND_RANGE * iterations;
    vec2 pt = dist * params.SourceSize.zw;
    vec3 ref0 = textureLod(Source, pt * o + texcoord, 0.0).rgb;
    vec3 ref1 = textureLod(Source, pt * -o + texcoord, 0.0).rgb;
    vec3 ref2 = textureLod(Source, pt * vec2(-o.y, o.x) + texcoord, 0.0).rgb;
    vec3 ref3 = textureLod(Source, pt * vec2(o.y, -o.x) + texcoord, 0.0).rgb;
    vec3 mean = (ori + ref0 + ref1 + ref2 + ref3) * 0.2;
    vec3 k = abs(ori - mean) + abs(ref0 - mean) + abs(ref1 - mean) + abs(ref2 - mean) + abs(ref3 - mean);
    k = k * 0.2 / mean;
    vec3 sd = (ref0 - ori) * (ref0 - ori) + (ref1 - ori) * (ref1 - ori) + (ref2 - ori) * (ref2 - ori) + (ref3 - ori) * (ref3 - ori);
    sd = sqrt(sd * 0.25);
    vec3 outc = (ref0 + ref1 + ref2 + ref3) * 0.25;
    bvec3 banding_map = bvec3(
        k.r <= global.CV_DEBAND_T2 * iterations && sd.r <= global.CV_DEBAND_T1 * iterations,
        k.g <= global.CV_DEBAND_T2 * iterations && sd.g <= global.CV_DEBAND_T1 * iterations,
        k.b <= global.CV_DEBAND_T2 * iterations && sd.b <= global.CV_DEBAND_T1 * iterations);
    // ordered dithering for an 8-bit target
    float grid_position = fract(dot(texcoord, params.SourceSize.xy * vec2(1.0 / 16.0, 10.0 / 36.0)) + 0.25);
    float dither_shift = 0.25 * (1.0 / 255.0);
    vec3 dither_shift_RGB = vec3(dither_shift, -dither_shift, dither_shift);
    dither_shift_RGB = mix(2.0 * dither_shift_RGB, -2.0 * dither_shift_RGB, grid_position);
    vec3 result = mix(ori, outc + dither_shift_RGB, vec3(banding_map));
    FragColor = vec4(result, 1.0);
}
