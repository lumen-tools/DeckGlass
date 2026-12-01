#version 450

// Motion Blur (slang port of CShade's cMotionBlur.fx by papadanku, BSD-3-Clause).
// License and credits: mb-common.inc. Finest Lucas-Kanade level (1/4) with optional temporal smoothing.

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
    float MB_BLEND;
} params;

#pragma parameter MB_BLEND "Flow Temporal Smoothing" 0.0 0.0 0.9 0.01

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
layout(set = 0, binding = 2) uniform sampler2D MBLK2;
layout(set = 0, binding = 3) uniform sampler2D MBPyr2;
layout(set = 0, binding = 4) uniform sampler2D MBPyr2Feedback;
layout(set = 0, binding = 5) uniform sampler2D MBLK1Feedback;

#include "mb-common.inc"

void main()
{
    vec2 px = params.OutputSize.zw;

    vec2 v = mb_sparse_upsample(vTexCoord, px, MBLK2);
    v = mb_lucas_kanade(vTexCoord, px, v, MBPyr2Feedback, MBPyr2);
    // the original blends with the previous result: src * (1 - a) + dst * a
    vec4 previous = textureLod(MBLK1Feedback, vTexCoord, 0.0);
    v = mix(v, previous.xy, params.MB_BLEND);
    // Port addition: a capture can deliver the same game frame twice (game at 30 fps,
    // screen at 60 Hz). Then there is no motion to measure; keep the last vectors for
    // one repeated frame instead of switching the blur off and on every other frame.
    vec3 cur = textureLod(MBPyr2, vTexCoord, 0.0).xyz;
    vec3 prv = textureLod(MBPyr2Feedback, vTexCoord, 0.0).xyz;
    vec3 d = abs(cur - prv);
    bool repeated = max(d.x, max(d.y, d.z)) < 1e-5;
    if (repeated && previous.z < 0.5)
        FragColor = vec4(previous.xy, 1.0, 1.0);
    else
        FragColor = vec4(v, 0.0, 1.0);
}
