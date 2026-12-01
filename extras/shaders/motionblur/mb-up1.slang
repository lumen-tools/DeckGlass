#version 450

// Motion Blur (slang port of CShade's cMotionBlur.fx by papadanku, BSD-3-Clause).
// License and credits: mb-common.inc. Side-window bilateral upsampling of the motion vectors.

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
layout(set = 0, binding = 2) uniform sampler2D MBUp2;
layout(set = 0, binding = 3) uniform sampler2D MBLK1;

#include "mb-common.inc"

void main()
{
    vec2 px = params.OutputSize.zw;

    FragColor = vec4(mb_side_window_upsample(MBUp2, MBLK1, vTexCoord, px), 0.0, 1.0);
}
