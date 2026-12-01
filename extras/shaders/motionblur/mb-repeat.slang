#version 450

// Motion Blur (slang port of CShade's cMotionBlur.fx by papadanku, BSD-3-Clause).
// License and credits: mb-common.inc. Port addition: 1x1 flag, 1 = this frame repeats the previous one (capture faster than the game).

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
layout(set = 0, binding = 2) uniform sampler2D MBPyr4;
layout(set = 0, binding = 3) uniform sampler2D MBPyr4Feedback;

#include "mb-common.inc"

void main()
{
    vec2 px = params.OutputSize.zw;

    float d = 0.0;
    for (int y = 0; y < 14; y++)
        for (int x = 0; x < 24; x++)
        {
            vec2 t = (vec2(x, y) + 0.5) / vec2(24.0, 14.0);
            vec3 e = abs(textureLod(MBPyr4, t, 0.0).xyz - textureLod(MBPyr4Feedback, t, 0.0).xyz);
            d = max(d, max(e.x, max(e.y, e.z)));
        }
    FragColor = vec4(d < 1e-5 ? 1.0 : 0.0, 0.0, 0.0, 1.0);
}
