// Copyright (c) 2026 lumen-tools, MIT License (see licenses/LICENSE-CRT-Vibe-own.txt).
// CRT Vibe - small helpers shared by the passes.

float cv_srgb_to_linear(float c)
{
    return c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4);
}
vec3 cv_srgb_to_linear(vec3 c)
{
    return vec3(cv_srgb_to_linear(c.r), cv_srgb_to_linear(c.g), cv_srgb_to_linear(c.b));
}
float cv_linear_to_srgb(float c)
{
    c = clamp(c, 0.0, 1.0);
    return c <= 0.0031308 ? c * 12.92 : 1.055 * pow(c, 1.0 / 2.4) - 0.055;
}
vec3 cv_linear_to_srgb(vec3 c)
{
    return vec3(cv_linear_to_srgb(c.r), cv_linear_to_srgb(c.g), cv_linear_to_srgb(c.b));
}

// Bilinear lookup that filters in linear light, like a texture with an sRGB view.
vec3 cv_tex_srgb_bilinear(sampler2D tex, vec2 uv, vec2 size)
{
    vec2 p = uv * size - 0.5;
    vec2 f = fract(p);
    vec2 base = (floor(p) + 0.5) / size;
    vec2 d = 1.0 / size;
    vec3 a = cv_srgb_to_linear(textureLod(tex, base, 0.0).rgb);
    vec3 b = cv_srgb_to_linear(textureLod(tex, base + vec2(d.x, 0.0), 0.0).rgb);
    vec3 c = cv_srgb_to_linear(textureLod(tex, base + vec2(0.0, d.y), 0.0).rgb);
    vec3 e = cv_srgb_to_linear(textureLod(tex, base + d, 0.0).rgb);
    return mix(mix(a, b, f.x), mix(c, e, f.x), f.y);
}
