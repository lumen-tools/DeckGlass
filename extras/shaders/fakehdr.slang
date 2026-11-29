#version 450

/*
   FakeHDR - slang port

   Original: "HDR" (FakeHDR.fx) from SweetFX
   by Christian Cann Schuldt Jensen ~ CeeJay.dk
   https://github.com/CeeJayDK/SweetFX

   Not actual HDR - it mimics an HDR look by adding the difference of two
   small sample rings around each pixel and applying a power curve.
   Needs no depth buffer, single pass.

   The MIT License (MIT)

   Copyright (c) 2014 CeeJayDK

   Permission is hereby granted, free of charge, to any person obtaining a copy
   of this software and associated documentation files (the "Software"), to deal
   in the Software without restriction, including without limitation the rights
   to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
   copies of the Software, and to permit persons to whom the Software is
   furnished to do so, subject to the following conditions:

   The above copyright notice and this permission notice shall be included in all
   copies or substantial portions of the Software.

   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
   IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
   FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
   AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
   LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
   OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
   SOFTWARE.
*/

layout(push_constant) uniform Push
{
    vec4 SourceSize;
    vec4 OriginalSize;
    vec4 OutputSize;
    uint FrameCount;
    float FAKEHDR_POWER;
    float FAKEHDR_RADIUS1;
    float FAKEHDR_RADIUS2;
} params;

#pragma parameter FAKEHDR_POWER   "FakeHDR Power"    1.30  0.0 8.0 0.01
#pragma parameter FAKEHDR_RADIUS1 "FakeHDR Radius 1" 0.793 0.0 8.0 0.001
#pragma parameter FAKEHDR_RADIUS2 "FakeHDR Radius 2 (stronger + brighter)" 0.87 0.0 8.0 0.001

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
layout(set = 0, binding = 2) uniform sampler2D Source;

vec3 ring(vec2 uv, vec2 px)
{
    vec3 s = texture(Source, uv + vec2( 1.5, -1.5) * px).rgb;
    s += texture(Source, uv + vec2(-1.5, -1.5) * px).rgb;
    s += texture(Source, uv + vec2( 1.5,  1.5) * px).rgb;
    s += texture(Source, uv + vec2(-1.5,  1.5) * px).rgb;
    s += texture(Source, uv + vec2( 0.0, -2.5) * px).rgb;
    s += texture(Source, uv + vec2( 0.0,  2.5) * px).rgb;
    s += texture(Source, uv + vec2(-2.5,  0.0) * px).rgb;
    s += texture(Source, uv + vec2( 2.5,  0.0) * px).rgb;
    return s;
}

void main()
{
    vec2 pixel = params.SourceSize.zw;
    vec3 color = texture(Source, vTexCoord).rgb;

    vec3 bloom_sum1 = ring(vTexCoord, params.FAKEHDR_RADIUS1 * pixel) * 0.005;
    vec3 bloom_sum2 = ring(vTexCoord, params.FAKEHDR_RADIUS2 * pixel) * 0.010;

    float dist = params.FAKEHDR_RADIUS2 - params.FAKEHDR_RADIUS1;
    vec3 HDR = (color + (bloom_sum2 - bloom_sum1)) * dist;
    vec3 blend = HDR + color;
    color = pow(abs(blend), vec3(abs(params.FAKEHDR_POWER))) + HDR;

    FragColor = vec4(clamp(color, 0.0, 1.0), 1.0);
}
