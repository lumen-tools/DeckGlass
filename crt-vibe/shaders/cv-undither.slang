#version 450
// Copyright (c) 2026 lumen-tools, MIT License (see licenses/LICENSE-CRT-Vibe-own.txt).
// CRT Vibe - Undither (own, written for CRT Vibe as a stand-in for dh_undither).
// Smooths dither patterns: averages the neighbours within a round window whose saturation,
// brightness and hue are close to the pixel's own, weighting closer and more similar ones
// higher, then puts the pixel's own hue back.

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

vec3 to_hsl(vec3 c)
{
    float hi = max(c.r, max(c.g, c.b));
    float lo = min(c.r, min(c.g, c.b));
    float l = (hi + lo) * 0.5;
    float chroma = hi - lo;
    if (chroma <= 0.0)
        return vec3(0.0, 0.0, l);
    float h;
    if (hi == c.r) h = mod((c.g - c.b) / chroma, 6.0);
    else if (hi == c.g) h = (c.b - c.r) / chroma + 2.0;
    else h = (c.r - c.g) / chroma + 4.0;
    float denom = 1.0 - abs(2.0 * l - 1.0);
    float s = denom > 1e-6 ? chroma / denom : 0.0;
    return vec3(h / 6.0, s, l);
}

vec3 to_rgb(vec3 hsl)
{
    vec3 k = clamp(vec3(abs(hsl.x * 6.0 - 3.0) - 1.0, 2.0 - abs(hsl.x * 6.0 - 2.0), 2.0 - abs(hsl.x * 6.0 - 4.0)), 0.0, 1.0);
    float chroma = (1.0 - abs(2.0 * hsl.z - 1.0)) * hsl.y;
    return (k - 0.5) * chroma + hsl.z;
}

void main()
{
    vec3 center = textureLod(Source, vTexCoord, 0.0).rgb;
    vec3 hc = to_hsl(center);
    int r = int(global.CV_UNDITHER_RADIUS + 0.5);
    float max_d2 = float(r * r);
    vec3 sum = vec3(0.0);
    float wsum = 0.0;
    for (int y = -10; y <= 10; y++)
    {
        if (abs(y) > r) continue;
        for (int x = -10; x <= 10; x++)
        {
            if (abs(x) > r) continue;
            float d2 = float(x * x + y * y);
            if (d2 > max_d2) continue;
            vec2 uv = vTexCoord + vec2(x, y) * params.SourceSize.zw;
            if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0) continue;
            vec3 c = textureLod(Source, uv, 0.0).rgb;
            vec3 hn = to_hsl(c);
            float ds = abs(hc.y - hn.y);
            float dl = abs(hc.z - hn.z);
            // hue difference as the original effect measures it: one way round the circle
            float dh = (hc.x == hn.x) ? 0.0 : 2.0 * min(hn.x - hc.x, 1.0 + hc.x - hn.x);
            if (ds > global.CV_UNDITHER_SAT || dl > global.CV_UNDITHER_LUM || dh > global.CV_UNDITHER_HUE)
                continue;
            float w = (1.0 - dh) + (1.0 - ds) + (1.0 - dl) + (1.0 + max_d2 - d2) / (max_d2 + 1.0);
            sum += w * c;
            wsum += w;
        }
    }
    vec3 result = sum / wsum;
    if (global.CV_UNDITHER_KEEP_HUE > 0.5)
    {
        vec3 h = to_hsl(result);
        h.x = hc.x;
        result = to_rgb(h);
    }
    FragColor = vec4(clamp(result, 0.0, 1.0), 1.0);
}
