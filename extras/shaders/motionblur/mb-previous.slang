#version 450

// Motion Blur (slang port of CShade's cMotionBlur.fx by papadanku, BSD-3-Clause).
// License and credits: mb-common.inc. Port addition: the previous *different* frame (skips repeated frames).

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
layout(set = 0, binding = 2) uniform sampler2D OriginalHistory1;
layout(set = 0, binding = 3) uniform sampler2D MBPrevFeedback;
layout(set = 0, binding = 4) uniform sampler2D MBRepeat;

#include "mb-common.inc"

void main()
{
    vec2 px = params.OutputSize.zw;

    bool repeated = textureLod(MBRepeat, vec2(0.5), 0.0).x > 0.5;
    FragColor = repeated ? textureLod(MBPrevFeedback, vTexCoord, 0.0)
                         : vec4(textureLod(OriginalHistory1, vTexCoord, 0.0).rgb, 1.0);
}
