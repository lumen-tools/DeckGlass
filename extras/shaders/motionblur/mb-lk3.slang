#version 450

// Motion Blur (slang port of CShade's cMotionBlur.fx by papadanku, BSD-3-Clause).
// License and credits: mb-common.inc. Lucas-Kanade refinement on pyramid level 4.

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
} params;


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
layout(set = 0, binding = 2) uniform sampler2D MBLK4;
layout(set = 0, binding = 3) uniform sampler2D MBPyr4;
layout(set = 0, binding = 4) uniform sampler2D MBPyr4Feedback;

#include "mb-common.inc"

void main()
{
    vec2 px = params.OutputSize.zw;

    vec2 v = mb_sparse_upsample(vTexCoord, px, MBLK4);
    v = mb_lucas_kanade(vTexCoord, px, v, MBPyr4Feedback, MBPyr4);
    FragColor = vec4(v, 0.0, 1.0);
}
