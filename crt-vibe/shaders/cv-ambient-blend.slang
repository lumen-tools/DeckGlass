#version 450
// Copyright (c) 2026 lumen-tools, MIT License (see licenses/LICENSE-CRT-Vibe-own.txt).
// CRT Vibe - Ambient glow 6/6: adaptation, light leaks and screen blend.
// Own replacement for AmbientLight.fx (whose license does not allow it to be shipped),
// written for CRT Vibe and modelled on how that effect behaves: a scene-brightness adaptation that
// deepens dark areas of bright scenes, and a wide, faint glow of the brightest colors that is
// screen-blended over the image, tinted by soft red and blue light leaks.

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
layout(set = 0, binding = 3) uniform sampler2D AG_IN;
layout(set = 0, binding = 4) uniform sampler2D AG_SCENE;

// Soft light leaks: bright on the left two thirds, fading out to the right,
// a little darker at the bottom. Piecewise-linear profiles across the width.
float leak_profile(float x)
{
    const float px[7] = float[7](0.0, 0.35, 0.40, 0.55, 0.85, 0.88, 1.0);
    const float py[7] = float[7](0.85, 0.88, 0.78, 0.55, 0.31, 0.15, 0.12);
    for (int i = 0; i < 6; i++)
        if (x <= px[i + 1])
            return mix(py[i], py[i + 1], (x - px[i]) / (px[i + 1] - px[i]));
    return py[6];
}

void main()
{
    vec4 base = vec4(textureLod(AG_IN, vTexCoord, 0.0).rgb, 1.0);
    vec4 high = vec4(textureLod(Source, vTexCoord, 0.0).rgb, 1.0);

    // scene brightness -> adaptation
    vec3 scene = textureLod(AG_SCENE, vec2(0.5), 0.0).rgb / 4.215;
    float low = sqrt(dot(vec3(0.241, 0.691, 0.068), scene * scene));
    low = pow(low * 1.25, 2.0);
    float adapt = low * (low + 1.0) * global.CV_AG_ADAPT * global.CV_AG_INTENSITY * 5.0;

    // faint glow, limited in strength
    high = min(vec4(0.0325), high) * 1.15;
    vec4 glow = high;
    float total = glow.r + glow.g + glow.b;
    vec3 share = glow.rgb / max(total, 1e-6);
    float yfade = mix(1.0, 0.70, smoothstep(0.35, 1.0, vTexCoord.y));
    float leak = leak_profile(vTexCoord.x) * yfade;
    vec4 red_leak = vec4(vec3(1.0, 0.31, 0.31) * leak, 1.0) * global.CV_AG_TINT;
    vec4 blue_leak = vec4(vec3(0.31, 0.42, 1.0) * leak, 1.0) * global.CV_AG_TINT;
    vec4 self_leak = glow * high * global.CV_AG_DIRT;
    vec4 glow2 = glow + self_leak;
    high = high + high * red_leak * share.g;
    high = high + self_leak;
    high = high + glow2 * blue_leak * share.b;
    high = high + glow2 * red_leak * share.r;

    if (all(equal(base.rgb, vec3(1.0))))
    {
        FragColor = vec4(1.0);
        return;
    }
    float darken = adapt * 0.75 * pow(abs(1.0 - (base.r + base.g + base.b) / 3.0), global.CV_AG_BLACK_LEVEL);
    base.rgb *= max(0.0, 1.0 - darken);
    vec4 screen = 1.0 - (1.0 - base) * (1.0 - high);
    float amount = max(0.0, global.CV_AG_INTENSITY - adapt);
    vec4 result = mix(base, screen, amount);
    float s = result.r + result.g + result.b;
    if (s <= 0.008)
        result = mix(base, screen, amount * 0.85 * s);
    FragColor = vec4(clamp(result.rgb, 0.0, 1.0), 1.0);
}
