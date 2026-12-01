#version 450

// Motion Blur (slang port of CShade's cMotionBlur.fx by papadanku, BSD-3-Clause).
// License and credits: mb-common.inc. Blurs the game picture along the motion vectors.

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
    float MB_SCALE;
    float MB_BIDIR;
    float MB_ACCUM;
    float MB_MIPBIAS;
    float MB_DISPLAY;
    float MB_STATIC;
} params;

#pragma parameter MB_SCALE "Motion Blur Intensity (0.5 = film camera)" 0.5 0.0 4.0 0.05
#pragma parameter MB_BIDIR "Motion Blur Direction (0 = one side, 1 = both sides)" 0.0 0.0 1.0 1.0
#pragma parameter MB_ACCUM "Blur Combination (0 = average, 1 = max)" 0.0 0.0 1.0 1.0
#pragma parameter MB_MIPBIAS "Optical Flow Level (higher = smoother)" 0.0 0.0 3.0 0.1
#pragma parameter MB_DISPLAY "Display (0 = output, 1 = motion direction, 2 = motion strength)" 0.0 0.0 2.0 1.0
#pragma parameter MB_STATIC "Keep Static Areas Sharp (HUD, text)" 1.0 0.0 1.0 1.0

layout(std140, set = 0, binding = 0) uniform UBO
{
    mat4 MVP;
} global;

#pragma stage vertex
layout(location = 0) in vec4 Position;
layout(location = 1) in vec2 TexCoord;
layout(location = 0) out vec2 vTexCoord;

void main()
{
    gl_Position = global.MVP * Position;
    vTexCoord = TexCoord;
}

#pragma stage fragment
layout(location = 0) in vec2 vTexCoord;
layout(location = 0) out vec4 FragColor;
layout(set = 0, binding = 2) uniform sampler2D Original;
layout(set = 0, binding = 3) uniform sampler2D MBUp1;
layout(set = 0, binding = 4) uniform sampler2D MBUp2;
layout(set = 0, binding = 5) uniform sampler2D MBUp3;
layout(set = 0, binding = 6) uniform sampler2D MBDS3;
layout(set = 0, binding = 7) uniform sampler2D MBPrev;

#include "mb-common.inc"

void main()
{
    vec2 px = params.OutputSize.zw;

    vec2 tex = vTexCoord;
    bool keepStatic = params.MB_STATIC > 0.5;
    vec3 base = textureLod(Original, tex, 0.0).rgb;

    // motion vectors: mix between the smoothed levels (CShade's "mip bias")
    vec2 lv0 = textureLod(MBUp1, tex, 0.0).xy;
    vec2 lv1 = textureLod(MBUp2, tex, 0.0).xy;
    vec2 lv2 = textureLod(MBUp3, tex, 0.0).xy;
    vec2 lv3 = textureLod(MBDS3, tex, 0.0).xy;
    float bias = clamp(params.MB_MIPBIAS, 0.0, 3.0);
    vec2 mv = (bias <= 1.0) ? mix(lv0, lv1, bias)
            : (bias <= 2.0) ? mix(lv1, lv2, bias - 1.0)
            : mix(lv2, lv3, bias - 2.0);
    mv = mb_fp16_to_snorm(mv);

    /*
       Port addition, "keep static areas sharp": the optical flow is smooth, so the
       motion of the scene also lands on small things that do not move (HUD, text).
       A pixel that matches the previous different frame at the same place, but not
       at the place the motion says it came from, did not move: leave it sharp.
       Flat areas match both and are blurred as usual (blur does not change them).
    */
    if (keepStatic && params.MB_DISPLAY < 0.5)
    {
        // the pixel and its 8 neighbours must be unchanged (single unchanged pixels
        // on moving edges do not count)
        float eStatic = 0.0;
        for (int y = -1; y <= 1; y++)
            for (int x = -1; x <= 1; x++)
            {
                vec2 o = vec2(x, y) * params.OriginalSize.zw;
                eStatic = max(eStatic, mb_maxdiff(textureLod(Original, tex + o, 0.0).rgb,
                                                  textureLod(MBPrev, tex + o, 0.0).rgb));
            }
        float eMoved = mb_maxdiff(base, textureLod(MBPrev, tex + mv, 0.0).rgb);
        if (eStatic < 0.01 && eMoved > 0.06)
        {
            FragColor = vec4(base, 1.0);
            return;
        }
    }

    if (params.MB_DISPLAY > 1.5)
    {
        FragColor = vec4(vec3(length(mv)), 1.0);
        return;
    }
    if (params.MB_DISPLAY > 0.5)
    {
        vec3 rgb = normalize(vec3(mv, 1e-3));
        rgb.xy = rgb.xy * 0.5 + 0.5;
        rgb.z = sqrt(1.0 - clamp(dot(rgb.xy, rgb.xy), 0.0, 1.0));
        FragColor = vec4(normalize(rgb), 1.0);
        return;
    }

    // golden ratio noise (plastic number), as CMath_GetGoldenRatioNoise
    const float P2 = 1.3247179572;
    float noise = fract(dot(gl_FragCoord.xy, 1.0 / vec2(P2, P2 * P2)));
    float r = (params.MB_BIDIR > 0.5) ? noise * 2.0 - 1.0 : noise;

    vec2 smv = mv * params.MB_SCALE;
    vec3 color = vec3(0.0);
    float weight = 0.0;
    const int samples = 8;
    for (int i = 0; i < samples; i++)
    {
        float m = (float(i) + r) / float(samples - 1);
        vec2 t = tex - smv * m;
        vec3 s = textureLod(Original, t, 0.0).rgb;
        // port addition: do not smear static pixels (HUD) into the moving picture
        if (keepStatic && mb_maxdiff(s, textureLod(MBPrev, t, 0.0).rgb) < 0.01
                       && mb_maxdiff(s, textureLod(MBPrev, t + mv, 0.0).rgb) > 0.06)
            continue;
        vec3 c = mb_srgb_to_linear(s);
        color = (params.MB_ACCUM > 0.5) ? max(color, c) : color + c;
        weight += 1.0;
    }
    if (weight == 0.0)
        color = mb_srgb_to_linear(base);
    else if (params.MB_ACCUM < 0.5)
        color /= weight;
    FragColor = vec4(mb_linear_to_srgb(color), 1.0);
}
