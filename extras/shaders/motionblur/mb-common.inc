/*
   Motion Blur - slang port of "CShade | Motion Blur" (cMotionBlur.fx)

   Original: CShade by papadanku
   https://github.com/papadanku/cshade

   Estimates the motion between the previous and the current frame with a
   pyramidal Lucas-Kanade optical flow, smooths the motion vectors with a
   side-window bilateral upsampling and blurs every pixel along its motion.
   Needs no depth buffer and no game motion vectors.

   Port notes: the ReShade passes are kept; the "previous frame" textures of
   the original are slang PassFeedback textures, the temporal smoothing of the
   flow uses the feedback of its own pass instead of a blend state, colours are
   decoded from sRGB like the original's SRGBTexture sampler. The optional frame
   rate scaling (needs ReShade's frametime) and the debug quadrant view are
   left out.

   BSD 3-Clause License

   Copyright (c) 2026, papadanku
   All rights reserved.

   Redistribution and use in source and binary forms, with or without
   modification, are permitted provided that the following conditions are met:

   1. Redistributions of source code must retain the above copyright notice, this
      list of conditions and the following disclaimer.

   2. Redistributions in binary form must reproduce the above copyright notice,
      this list of conditions and the following disclaimer in the documentation
      and/or other materials provided with the distribution.

   3. Neither the name of the copyright holder nor the names of its
      contributors may be used to endorse or promote products derived from
      this software without specific prior written permission.

   THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
   AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
   IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
   DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
   FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
   DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
   SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
   CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
   OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
   OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

   ---------------------------------------------------------------------------
   mb_downsample_box3x3() (CBlur_DownsampleBox3x3 in CShade):

   The MIT License (MIT) Copyright (c) Imagination Technologies Ltd.

   Permission is hereby granted, free of charge, to any person obtaining a copy
   of this software and associated documentation files (the "Software"), to deal
   in the Software without restriction, including without limitation the rights
   to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
   copies of the Software, and to permit persons to whom the Software is
   furnished to do so, subject to the following conditions:

   The above copyright notice and this permission notice shall be included in
   all copies or substantial portions of the Software.

   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
   IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
   FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
   AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
   LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
   OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
   SOFTWARE.
*/

// largest finite half float: motion vectors are stored scaled to the FP16 range
#define MB_FP16_MAX 65504.0

float mb_maxdiff(vec3 a, vec3 b)
{
    vec3 d = abs(a - b);
    return max(d.x, max(d.y, d.z));
}

vec2 mb_snorm_to_fp16(vec2 x) { return x * MB_FP16_MAX; }
vec2 mb_fp16_to_snorm(vec2 x) { return x / MB_FP16_MAX; }

vec3 mb_srgb_to_linear(vec3 c)
{
    c = max(c, vec3(0.0));
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), greaterThan(c, vec3(0.04045)));
}

vec3 mb_linear_to_srgb(vec3 c)
{
    c = max(c, vec3(0.0));
    return mix(12.92 * c, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, greaterThan(c, vec3(0.0031308)));
}

// ARRI LogC4 encoding (CColor_EncodeLogC)
vec3 mb_encode_logc(vec3 x)
{
    const float A = (262144.0 - 16.0) / 117.45;
    const float B = (1023.0 - 95.0) / 1023.0;
    const float C = 95.0 / 1023.0;
    float S = (7.0 * log(2.0) * pow(2.0, 7.0 - 14.0 * C / B)) / (A * B);
    float T = (pow(2.0, 14.0 * (-C / B) + 6.0) - 64.0) / A;
    vec3 out1 = (x - T) / S;
    vec3 out2 = (log2(A * x + 64.0) - 6.0) / 14.0 * B + C;
    return mix(out2, out1, lessThan(x, vec3(T)));
}

// CMotion_GetPyramids: chromaticity + brightness features of a linear colour
vec3 mb_pyramid_features(vec3 colorL)
{
    vec3 colorP = mb_encode_logc(colorL) / mb_encode_logc(vec3(1.0));
    float sumP = dot(colorP, vec3(1.0));
    vec3 ratioP = abs(sumP) > 0.0 ? colorP / sumP : vec3(1.0 / 3.0);
    float maxRatioP = max(ratioP.r, max(ratioP.g, ratioP.b));
    float maxP = max(colorP.r, max(colorP.g, colorP.b));
    vec3 o;
    o.xy = (sumP > 0.0) ? ratioP.xy / maxRatioP : vec2(1.0);
    o.z = maxP;
    return o;
}

vec4 mb_downsample_box3x3(sampler2D image, vec2 tex, vec2 px)
{
    vec4 s = vec4(0.0);
    for (int x = -1; x <= 1; x++)
        for (int y = -1; y <= 1; y++)
            s += textureLod(image, tex + vec2(x, y) * px, 0.0);
    return s / 9.0;
}

// CMotion_GetSparsePyramidUpsample: dilated 3x3 average of the coarser level
vec2 mb_sparse_upsample(vec2 tex, vec2 px, sampler2D src)
{
    const float dilate = 8.0;
    vec2 sum = vec2(0.0);
    for (int x = -1; x <= 1; x++)
        for (int y = -1; y <= 1; y++)
            sum += textureLod(src, tex + vec2(x, y) * dilate * px, 0.0).xy;
    return sum / 9.0;
}

float mb_dice_index(float E, vec3 T_r, vec3 T_s, vec3 I_r, vec3 I_s)
{
    float N = dot(T_r, T_s) + dot(I_r, I_s);
    float D = dot(T_s, T_s) + dot(I_s, I_s) + E;
    return (abs(D) > 0.0) ? clamp((N / D) + 0.5, 0.0, 1.0) : 1.0;
}

/*
   CMotion_GetLucasKanade: one Lucas-Kanade step with bilateral weights.
   T = previous frame (template), I = current frame, vectors in FP16 scale.
*/
vec2 mb_lucas_kanade(vec2 mainTex, vec2 px, vec2 vectors, sampler2D sampleT, sampler2D sampleI)
{
    vectors = clamp(mb_fp16_to_snorm(vectors), -1.0, 1.0);

    vec2 warpTex = mainTex - 0.5;
    warpTex -= vectors;
    warpTex = clamp(warpTex + 0.5, 0.0, 1.0);

    // 5x5 template without its corners
    vec3 cache[25];
    for (int i = 0; i < 25; i++)
        cache[i] = vec3(0.0);
    for (int y = -2; y <= 2; y++)
        for (int x = -2; x <= 2; x++)
            if (abs(x) != 2 || abs(y) != 2)
                cache[(x + 2) + (y + 2) * 5] = textureLod(sampleT, mainTex + vec2(x, y) * px, 0.0).xyz;

    // .xy = template grid position, .zw = fetch position in the cache
    const ivec4 P[9] = ivec4[9](
        ivec4(-1, -1, 1, 1), ivec4(1, -1, 3, 1), ivec4(-1, 1, 1, 3), ivec4(1, 1, 3, 3),
        ivec4(0, -1, 2, 1), ivec4(-1, 0, 1, 2), ivec4(1, 0, 3, 2), ivec4(0, 1, 2, 3),
        ivec4(0, 0, 2, 2));

    vec3 A = vec3(0.0);
    vec2 B = vec2(0.0);
    float wSum = 0.0;

    vec3 T_C = cache[2 + 2 * 5];
    vec3 I_C = textureLod(sampleI, warpTex, 0.0).xyz;
    float TT_II = dot(T_C, T_C) + dot(I_C, I_C);

    for (int i = 0; i < 9; i++)
    {
        ivec2 c = P[i].zw;
        vec3 T_N = cache[c.x + (c.y - 1) * 5];
        vec3 T_S = cache[c.x + (c.y + 1) * 5];
        vec3 T_E = cache[(c.x + 1) + c.y * 5];
        vec3 T_W = cache[(c.x - 1) + c.y * 5];
        vec3 T = cache[c.x + c.y * 5];

        bool centerFetch = (P[i].x == 0) && (P[i].y == 0);
        vec3 I = centerFetch ? I_C : textureLod(sampleI, warpTex + vec2(P[i].xy) * px, 0.0).xyz;
        float weight = centerFetch ? 1.0 : mb_dice_index(TT_II, T_C, T, I_C, I);
        wSum += weight;

        vec3 Ix = (T_W - T_E) * 0.5;
        vec3 Iy = (T_N - T_S) * 0.5;
        A.x += dot(Ix, Ix) * weight;
        A.y += dot(Iy, Iy) * weight;
        A.z += dot(Ix, Iy) * weight;

        vec3 It = I - T;
        B.x += dot(Ix, It) * weight;
        B.y += dot(Iy, It) * weight;
    }

    A /= wSum;
    B /= wSum;

    // trace-scaled anisotropic regularisation of the structure tensor
    float Tr = A.x + A.y;
    float XY = A.z * A.z;
    float Dt = (A.x * A.y) - XY;
    float lambda = (Tr != 0.0) ? max(0.0, Tr - (4.0 * Dt) / Tr) : 0.0;

    float A00 = A.x + lambda;
    float A11 = A.y + lambda;
    float det = (A00 * A11) - XY;

    vec2 flow = vec2(( A11 * -B.x) + (-A.z * -B.y),
                     (-A.z * -B.x) + ( A00 * -B.y));
    flow = (det != 0.0) ? flow / det : vec2(0.0);

    vectors += flow * px;
    vectors = clamp(vectors, -1.0, 1.0);
    return mb_snorm_to_fp16(vectors);
}

/*
   CBlur_GetSideWindowBilateralUpsample_FLT2: upsample low-res motion vectors
   (image) guided by a high-res vector field (guide). Of eight half windows the
   one with the lowest coefficient of variation wins (side window filtering).
*/
float mb_similarity_jaccard(float dotAB, float dotAA, float dotBB)
{
    float D = (dotAA + dotBB) - dotAB;
    if (D == 0.0)
        return 1.0;
    return clamp((dotAB / D) * 0.5 + 0.5, 0.0, 1.0);
}

float mb_coefficient_variation(vec2 mean, vec2 trace)
{
    float N = trace.x + trace.y;
    float D = dot(mean, mean);
    if (!(abs(N) > 0.0))
        return 0.0;
    return (D > 0.0) ? inversesqrt(D / N) : 3.0e38;
}

vec2 mb_side_window_upsample(sampler2D image, sampler2D guide, vec2 tex, vec2 px)
{
    // samples:  0 3 6 / 1 4 7 / 2 5 8
    vec2 guides[9];
    vec2 images[9];
    float weights[9];
    int k = 0;
    for (int x = -1; x <= 1; x++)
    {
        for (int y = -1; y <= 1; y++)
        {
            vec2 t = tex + vec2(x, y) * 2.0 * px;
            vec2 g = textureLod(guide, t, 0.0).xy;
            vec2 m = textureLod(image, t, 0.0).xy;
            float s = mb_similarity_jaccard(dot(g, m), dot(m, m), dot(g, g));
            guides[k] = g;
            images[k] = m * s;
            weights[k] = s;
            k++;
        }
    }

    // the six samples of each side window: NW, NE, SW, SE, N, S, W, E
    const int win[48] = int[48](
        0, 1, 3, 4, 6, 2,
        3, 4, 6, 7, 8, 0,
        1, 2, 4, 5, 0, 8,
        4, 5, 7, 8, 2, 6,
        0, 1, 3, 4, 6, 7,
        4, 5, 7, 8, 2, 1,
        1, 2, 4, 5, 0, 3,
        3, 4, 6, 7, 8, 5);

    bool found = false;
    float minVariance = 0.0;
    vec2 nearest = vec2(0.0);

    for (int w = 0; w < 8; w++)
    {
        vec2 meanGuide = vec2(0.0);
        vec2 sumImage = vec2(0.0);
        float sumWeight = 0.0;
        for (int j = 0; j < 6; j++)
        {
            int i = win[w * 6 + j];
            meanGuide += guides[i];
            sumImage += images[i];
            sumWeight += weights[i];
        }
        meanGuide /= 6.0;

        vec2 moments = vec2(0.0);
        for (int j = 0; j < 6; j++)
        {
            vec2 e = guides[win[w * 6 + j]] - meanGuide;
            moments += e * e;
        }
        float variance = mb_coefficient_variation(meanGuide, moments * (1.0 / 5.0));

        if (sumWeight > 0.0 && (!found || variance < minVariance))
        {
            found = true;
            minVariance = variance;
            nearest = sumImage / sumWeight;
        }
    }
    return nearest;
}
