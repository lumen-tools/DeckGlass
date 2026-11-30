// CRT Vibe - crt-royale
// slang port of the parts of crt-royale-reshade 2.1.0 that the CRT Vibe presets use
// (digital beam, procedural phosphor mask, halation, diffusion, phosphor bloom,
// spherical curvature and border).
//
//  crt-royale-reshade: A port of TroggleMonkey's crt-royale from libretro to ReShade.
//  Copyright (C) 2020 Alex Gunter <akg7634@gmail.com>
//  crt-royale: A full-featured CRT shader, with cheese.
//  Copyright (C) 2014 TroggleMonkey <trogglemonkey@gmx.com>
//
//  This program is free software; you can redistribute it and/or modify it
//  under the terms of the GNU General Public License as published by the Free
//  Software Foundation; either version 2 of the License, or any later version.
//
//  This program is distributed in the hope that it will be useful, but WITHOUT
//  ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
//  FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
//  more details.
//
//  You should have received a copy of the GNU General Public License along with
//  this program; if not, write to the Free Software Foundation, Inc., 59 Temple
//  Place, Suite 330, Boston, MA 02111-1307 USA
//  (full text: licenses/LICENSE-crt-royale.txt)

// The beam is crt-royale's "Digital" beam: it passes the color through and halves it
// ("auto-dim"), read from a 1024-sample lookup table that is shifted by one sample.
const float levels_autodim_temp = 0.5;

vec3 royale_beam(vec3 c)
{
    return levels_autodim_temp * clamp(c - 1.0 / 1024.0, 0.0, 1022.5 / 1024.0);
}

// Clamp-to-edge addressing for a texture of the given size.
vec2 royale_clamp(vec2 uv, vec2 size)
{
    return clamp(uv, 0.5 / size, 1.0 - 0.5 / size);
}

// ---------------------------------------------------------------- blur and bloom

const float blur9_std_dev = 1.7533203125;

vec3 royale_blur9fast(sampler2D tex, vec2 uv, vec2 dxdy, float sigma, vec2 size)
{
    float denom_inv = 0.5 / (sigma * sigma);
    float w0 = 1.0;
    float w1 = exp(-1.0 * denom_inv);
    float w2 = exp(-4.0 * denom_inv);
    float w3 = exp(-9.0 * denom_inv);
    float w4 = exp(-16.0 * denom_inv);
    float weight_sum_inv = 1.0 / (w0 + 2.0 * (w1 + w2 + w3 + w4));
    float w12 = w1 + w2;
    float w34 = w3 + w4;
    float w12_ratio = w2 / w12;
    float w34_ratio = w4 / w34;
    vec3 sum = vec3(0.0);
    sum += w34 * textureLod(tex, royale_clamp(uv - (3.0 + w34_ratio) * dxdy, size), 0.0).rgb;
    sum += w12 * textureLod(tex, royale_clamp(uv - (1.0 + w12_ratio) * dxdy, size), 0.0).rgb;
    sum += w0 * textureLod(tex, royale_clamp(uv, size), 0.0).rgb;
    sum += w12 * textureLod(tex, royale_clamp(uv + (1.0 + w12_ratio) * dxdy, size), 0.0).rgb;
    sum += w34 * textureLod(tex, royale_clamp(uv + (3.0 + w34_ratio) * dxdy, size), 0.0).rgb;
    return sum * weight_sum_inv;
}

float get_min_sigma_to_blur_triad(float triad_size, float thresh)
{
    return -0.05168 + 0.6113 * triad_size - 1.122 * triad_size * sqrt(0.000416 + thresh);
}

float get_fast_gaussian_weight_sum_inv(float sigma)
{
    return min(exp(exp(0.348348412457428 / (sigma - 0.0860587260734721))), 0.399334576340352 / sigma);
}

float royale_bloom_sigma()
{
    return get_min_sigma_to_blur_triad(global.CV_TRIAD_WIDTH, 1.0 / 256.0);
}

float royale_mask_amplify()
{
    int t = int(global.CV_MASK_TYPE + 0.5);
    if (t == 0) return 255.0 / 53.0;
    if (t == 1) return 255.0 / 46.0;
    return 255.0 / 41.0;
}

// ---------------------------------------------------------------- phosphor mask

#define triangle_wave(t, f) abs(1.0 - 2.0 * fract((t) * (f)))
#define calculate_phosphor_p_value(t0_norm, y0, q) (log((y0) / (1.0 - (y0))) - (q) * (0.5 - 2.0 * (t0_norm)))
#define linearize_phosphor_thickness_param(p) (1.0 - exp(-(p)))

// Aperture grille
const float grille_raw_phosphor_width = 18.0;
const float grille_raw_phosphor_gap = 2.0;
const float grille_raw_triad_horiz_gap = 6.0;
const float grille_raw_triad_width = 3.0 * grille_raw_phosphor_width + 2.0 * grille_raw_phosphor_gap + grille_raw_triad_horiz_gap;
const float grille_raw_r_offset = (grille_raw_triad_horiz_gap + grille_raw_phosphor_width) / 2.0;
const float grille_raw_g_offset = grille_raw_r_offset + grille_raw_phosphor_width + grille_raw_phosphor_gap;
const float grille_raw_b_offset = grille_raw_g_offset + grille_raw_phosphor_width + grille_raw_phosphor_gap;
const vec3 grille_norm_center_offsets = vec3(grille_raw_r_offset, grille_raw_g_offset, grille_raw_b_offset) / grille_raw_triad_width;
const float grille_edge_norm_t = (grille_raw_phosphor_width / 2.0) / grille_raw_triad_width;

// Slot mask
const float slot_raw_phosphor_width = 18.0;
const float slot_raw_phosphor_gap = 2.0;
const float slot_raw_triad_horiz_gap = 6.0;
const float slot_raw_triad_width = 3.0 * slot_raw_phosphor_width + 2.0 * slot_raw_phosphor_gap + slot_raw_triad_horiz_gap;
const float slot_raw_phosphor_height = 66.0;
const float slot_raw_triad_vert_gap = 6.0;
const float slot_raw_triad_height = slot_raw_phosphor_height + slot_raw_triad_vert_gap;
const float slot_aspect_ratio = slot_raw_triad_height / slot_raw_triad_width;
const float slot_raw_r_offset_x = (slot_raw_triad_horiz_gap + slot_raw_phosphor_width) / 2.0;
const float slot_raw_g_offset_x = slot_raw_r_offset_x + slot_raw_phosphor_width + slot_raw_phosphor_gap;
const float slot_raw_b_offset_x = slot_raw_g_offset_x + slot_raw_phosphor_width + slot_raw_phosphor_gap;
const vec3 slot_norm_center_offsets_x = vec3(slot_raw_r_offset_x, slot_raw_g_offset_x, slot_raw_b_offset_x) / slot_raw_triad_width;
const vec3 slot_norm_center_offsets_y = vec3(0.5);
const float slot_edge_norm_tx = 0.5 * (slot_raw_phosphor_width / 2.0) / slot_raw_triad_width;
const float slot_edge_norm_ty = (slot_raw_phosphor_height / 2.0) / slot_raw_triad_height;

// Shadow mask
const float shadow_raw_phosphor_diam = 21.0;
const float shadow_raw_triad_width = 3.0 * shadow_raw_phosphor_diam;
const float shadow_raw_triad_height = shadow_raw_phosphor_diam;
const float shadow_aspect_ratio = shadow_raw_triad_height / shadow_raw_triad_width;
const float shadow_raw_g_offset_x = 0.0;
const float shadow_raw_b_offset_x = shadow_raw_g_offset_x + shadow_raw_phosphor_diam;
const float shadow_raw_r_offset_x = shadow_raw_b_offset_x + shadow_raw_phosphor_diam;
const vec3 shadow_norm_center_offsets_x = vec3(shadow_raw_r_offset_x, shadow_raw_g_offset_x, shadow_raw_b_offset_x) / shadow_raw_triad_width;
const vec3 shadow_norm_center_offsets_y = vec3(0.0);
const float shadow_edge_norm_tx = (shadow_raw_phosphor_diam / 2.0) / shadow_raw_triad_width;
const float shadow_edge_norm_ty = 0.5 * (shadow_raw_phosphor_diam / 2.0) / shadow_raw_triad_height;
const float shadow_norm_phosphor_rad = (shadow_raw_phosphor_diam / 2.0) / shadow_raw_triad_width;

vec3 royale_phosphor_offsets_x()
{
    return vec3(global.CV_PHOS_OFFSET_R, global.CV_PHOS_OFFSET_G, global.CV_PHOS_OFFSET_B);
}

float royale_mask_aspect_ratio()
{
    int t = int(global.CV_MASK_TYPE + 0.5);
    if (t == 0) return global.CV_TRIAD_HEIGHT;
    if (t == 1) return global.CV_TRIAD_HEIGHT * slot_aspect_ratio;
    return global.CV_TRIAD_HEIGHT * shadow_aspect_ratio;
}

// texcoord: 0..1 over the content; size: content size in pixels.
vec3 royale_phosphor_mask(vec2 texcoord, vec2 size)
{
    int t = int(global.CV_MASK_TYPE + 0.5);
    float aspect_ratio = royale_mask_aspect_ratio();
    vec2 freq = size / (global.CV_TRIAD_WIDTH * vec2(1.0, aspect_ratio));
    vec2 sharpness = vec2(global.CV_PHOS_SHARP_X, global.CV_PHOS_SHARP_Y);
    vec2 thickness_scaled = linearize_phosphor_thickness_param(vec2(global.CV_PHOS_THICK_X, global.CV_PHOS_THICK_Y));
    // crt-royale-reshade has phosphor_offset_y too; the presets leave it at 0.
    vec3 offset_x = royale_phosphor_offsets_x() * 0.5;

    if (t == 0)
    {
        float p = exp(-calculate_phosphor_p_value(grille_edge_norm_t, thickness_scaled.x, sharpness.x));
        vec3 center_offsets = grille_norm_center_offsets + offset_x;
        vec3 theta = triangle_wave(texcoord.x * freq.x - center_offsets, 1.0);
        vec3 alpha = exp((theta - 0.5) * sharpness.x);
        return alpha / (alpha + p);
    }
    else if (t == 1)
    {
        float px = exp(-calculate_phosphor_p_value(slot_edge_norm_tx, thickness_scaled.x, sharpness.x));
        float py = exp(-calculate_phosphor_p_value(slot_edge_norm_ty, thickness_scaled.y, sharpness.y));
        vec3 cx = slot_norm_center_offsets_x + offset_x;
        vec3 cy = slot_norm_center_offsets_y;
        vec3 theta_x1 = triangle_wave(texcoord.x * freq.x - cx, 0.5);
        vec3 alpha_x1 = exp((theta_x1 - 0.5) * sharpness.x);
        alpha_x1 /= (alpha_x1 + px);
        vec3 theta_x2 = triangle_wave(texcoord.x * freq.x - cx + 1.0, 0.5);
        vec3 alpha_x2 = exp((theta_x2 - 0.5) * sharpness.x);
        alpha_x2 /= (alpha_x2 + px);
        vec3 theta_y1 = triangle_wave(texcoord.y * freq.y - cy, 1.0);
        vec3 alpha_y1 = exp((theta_y1 - 0.5) * sharpness.y);
        alpha_y1 /= (alpha_y1 + py);
        vec3 theta_y2 = triangle_wave(texcoord.y * freq.y - cy + 0.5, 1.0);
        vec3 alpha_y2 = exp((theta_y2 - 0.5) * sharpness.y);
        alpha_y2 /= (alpha_y2 + py);
        return alpha_x1 * alpha_y1 + alpha_x2 * alpha_y2;
    }
    else
    {
        vec3 cx = shadow_norm_center_offsets_x + offset_x;
        vec3 cy = shadow_norm_center_offsets_y;
        vec3 x_adj = texcoord.x * freq.x - cx;
        vec3 y_adj = texcoord.y * freq.y - cy;
        vec3 tx1 = shadow_norm_phosphor_rad * triangle_wave(x_adj * 3.0 - 0.5, 1.0);
        vec3 tx2 = shadow_norm_phosphor_rad * triangle_wave(x_adj * 3.0, 1.0);
        vec3 ty1 = sqrt(max(shadow_norm_phosphor_rad * shadow_norm_phosphor_rad - tx1 * tx1, 0.0));
        vec3 ty2 = sqrt(max(shadow_norm_phosphor_rad * shadow_norm_phosphor_rad - tx2 * tx2, 0.0));
        float shadow_px = exp(-calculate_phosphor_p_value(shadow_edge_norm_tx, thickness_scaled.x, sharpness.x));
        vec3 shadow_py1 = exp(-calculate_phosphor_p_value(ty1 * 0.5 / shadow_aspect_ratio, thickness_scaled.y, sharpness.y));
        vec3 shadow_py2 = exp(-calculate_phosphor_p_value(ty2 * 0.5 / shadow_aspect_ratio, thickness_scaled.y, sharpness.y));
        vec3 theta_x1 = triangle_wave(x_adj, 1.0);
        vec3 alpha_x1 = exp((theta_x1 - 0.5) * sharpness.x);
        alpha_x1 /= (alpha_x1 + shadow_px);
        vec3 theta_x2 = triangle_wave(x_adj + 0.5, 1.0);
        vec3 alpha_x2 = exp((theta_x2 - 0.5) * sharpness.x);
        alpha_x2 /= (alpha_x2 + shadow_px);
        vec3 theta_y1 = triangle_wave(y_adj, 0.5);
        vec3 alpha_y1 = exp((theta_y1 - 0.5) * sharpness.y);
        alpha_y1 /= (alpha_y1 + shadow_py1);
        vec3 theta_y2 = triangle_wave(y_adj + 1.0, 0.5);
        vec3 alpha_y2 = exp((theta_y2 - 0.5) * sharpness.y);
        alpha_y2 /= (alpha_y2 + shadow_py2);
        return alpha_x1 * alpha_y1 + alpha_x2 * alpha_y2;
    }
}

// ---------------------------------------------------------------- geometry

const float geom_max_aspect_ratio = 4.0 / 3.0;

vec2 royale_geom_aspect(vec2 size)
{
    float ar = min(size.x / size.y, geom_max_aspect_ratio);
    return normalize(vec2(ar, 1.0));
}

vec2 quadratic_solve(float a, float b_over_2, float c)
{
    float discriminant = b_over_2 * b_over_2 - a * c;
    float solution0 = c / (-b_over_2 + sqrt(discriminant));
    return vec2(solution0, discriminant);
}

vec2 intersect_sphere(vec3 view_vec, vec3 eye_pos_vec)
{
    float r = global.CV_GEOM_RADIUS;
    float a = dot(view_vec, view_vec);
    float b_over_2 = dot(view_vec, eye_pos_vec);
    float c = dot(eye_pos_vec, eye_pos_vec) - r * r;
    return quadratic_solve(a, b_over_2, c);
}

vec2 intersect_cylinder(vec3 view_vec, vec3 eye_pos_vec)
{
    float r = global.CV_GEOM_RADIUS;
    vec3 cylinder_top_vec = vec3(0.0, r, 0.0);
    vec3 cylinder_axis_vec = vec3(0.0, 1.0, 0.0);
    vec3 top_to_eye_vec = eye_pos_vec - cylinder_top_vec;
    vec3 axis_x_view = cross(cylinder_axis_vec, view_vec);
    vec3 axis_x_top_to_eye = cross(cylinder_axis_vec, top_to_eye_vec);
    float a = dot(axis_x_view, axis_x_view);
    float b_over_2 = dot(axis_x_top_to_eye, axis_x_view);
    float c = dot(axis_x_top_to_eye, axis_x_top_to_eye) - r * r;
    return quadratic_solve(a, b_over_2, c);
}

vec2 cylinder_xyz_to_uv(vec3 pos, vec2 geom_aspect)
{
    float angle = atan(pos.x, pos.z);
    vec2 square_uv = vec2(angle * global.CV_GEOM_RADIUS, -pos.y);
    return square_uv / geom_aspect;
}

vec3 cylinder_uv_to_xyz(vec2 video_uv, vec2 geom_aspect)
{
    float r = global.CV_GEOM_RADIUS;
    vec2 square_uv = video_uv * geom_aspect;
    float angle = square_uv.x / r;
    return vec3(sin(angle) * r, -square_uv.y, cos(angle) * r);
}

vec2 sphere_xyz_to_uv(vec3 pos, vec2 geom_aspect)
{
    float r = global.CV_GEOM_RADIUS;
    vec3 image_center_pos_local = vec3(0.0, 0.0, r);
    float cp_len = length(cross(pos, image_center_pos_local));
    float dp = dot(pos, image_center_pos_local);
    float angle = atan(cp_len, dp);
    float arc_len = angle * r;
    vec2 square_uv_unit = normalize(vec2(pos.x, -pos.y));
    return arc_len * square_uv_unit / geom_aspect;
}

vec3 sphere_uv_to_xyz(vec2 video_uv, vec2 geom_aspect)
{
    float r = global.CV_GEOM_RADIUS;
    if (video_uv.x != 0.0 && video_uv.y != 0.0)
    {
        vec2 square_uv = video_uv * geom_aspect;
        vec2 square_uv_unit = normalize(square_uv);
        float arc_len = square_uv.y / square_uv_unit.y;
        float angle = arc_len / r;
        vec2 xy_pos = sin(angle) * r * square_uv_unit;
        return vec3(xy_pos.x, -xy_pos.y, cos(angle) * r);
    }
    else if (video_uv.x != 0.0)
    {
        // The original computes an angle of 0 here, which puts the point at the center.
        return vec3(0.0, 0.0, r);
    }
    return vec3(0.0, 0.0, r);
}

vec2 sphere_alt_xyz_to_uv(vec3 pos, vec2 geom_aspect)
{
    vec2 angle = vec2(atan(pos.x, pos.z), atan(-pos.y, pos.z));
    return angle * global.CV_GEOM_RADIUS / geom_aspect;
}

vec3 sphere_alt_uv_to_xyz(vec2 video_uv, vec2 geom_aspect)
{
    float r = global.CV_GEOM_RADIUS;
    vec2 angle = video_uv * geom_aspect / r;
    vec2 xy_pos = sin(angle) * r;
    float z_pos = sqrt(r * r - dot(xy_pos, xy_pos));
    return vec3(xy_pos.x, -xy_pos.y, z_pos);
}

vec2 geom_intersect(vec3 view_vec, vec3 eye_pos, float mode)
{
    return mode < 2.5 ? intersect_sphere(view_vec, eye_pos) : intersect_cylinder(view_vec, eye_pos);
}

vec2 xyz_to_uv(vec3 pos, vec2 geom_aspect, float mode)
{
    return mode < 1.5 ? sphere_xyz_to_uv(pos, geom_aspect) :
        mode < 2.5 ? sphere_alt_xyz_to_uv(pos, geom_aspect) : cylinder_xyz_to_uv(pos, geom_aspect);
}

vec3 uv_to_xyz(vec2 uv, vec2 geom_aspect, float mode)
{
    return mode < 1.5 ? sphere_uv_to_xyz(uv, geom_aspect) :
        mode < 2.5 ? sphere_alt_uv_to_xyz(uv, geom_aspect) : cylinder_uv_to_xyz(uv, geom_aspect);
}

vec3 get_ideal_global_eye_pos(vec2 geom_aspect, float mode)
{
    float r = global.CV_GEOM_RADIUS;
    float view_dist = global.CV_GEOM_VIEW_DIST;
    vec3 high_view = vec3(0.0, geom_aspect.y, -view_dist);
    vec3 low_view = high_view * vec3(1.0, -1.0, 1.0);
    float len_sq = dot(high_view, high_view);
    float fov = abs(acos(dot(high_view, low_view) / len_sq));
    float eye_z_spherical = r / sin(fov * 0.5);
    vec3 eye_pos = mode < 2.5 ? vec3(0.0, 0.0, eye_z_spherical) : vec3(0.0, 0.0, max(view_dist, eye_z_spherical));

    vec3 coords[9];
    coords[0] = uv_to_xyz(vec2(0.0, 0.0), geom_aspect, mode);
    coords[1] = uv_to_xyz(vec2(0.0, -0.5), geom_aspect, mode);
    coords[2] = uv_to_xyz(vec2(0.0, 0.5), geom_aspect, mode);
    coords[3] = uv_to_xyz(vec2(-0.5, 0.0), geom_aspect, mode);
    coords[4] = uv_to_xyz(vec2(0.5, 0.0), geom_aspect, mode);
    coords[5] = uv_to_xyz(vec2(-0.5, -0.5), geom_aspect, mode);
    coords[6] = uv_to_xyz(vec2(0.5, -0.5), geom_aspect, mode);
    coords[7] = uv_to_xyz(vec2(-0.5, 0.5), geom_aspect, mode);
    coords[8] = uv_to_xyz(vec2(0.5, 0.5), geom_aspect, mode);
    // The original counts coords[0] nine times here.
    if (coords[0].z < 0.0)
        return eye_pos;

    vec3 eyespace[9];
    for (int i = 0; i < 9; i++)
        eyespace[i] = coords[i] - eye_pos;
    float abs_radius = abs(r);
    vec2 offset_dr_min = vec2(10.0 * abs_radius);
    vec2 offset_ul_max = vec2(-10.0 * abs_radius);
    const vec2 flipy = vec2(1.0, -1.0);
    for (int i = 0; i < 9; i++)
    {
        vec3 e = eyespace[i];
        vec2 offset_dr = e.xy - vec2(-0.5) * (geom_aspect * -e.z) / (view_dist * flipy);
        vec2 offset_ul = e.xy - vec2(0.5) * (geom_aspect * -e.z) / (view_dist * flipy);
        offset_dr_min = min(offset_dr_min, offset_dr);
        offset_ul_max = max(offset_ul_max, offset_ul);
    }
    vec2 center_offset = 0.5 * (offset_ul_max + offset_dr_min);
    eye_pos.xy += center_offset;
    for (int i = 0; i < 9; i++)
        eyespace[i] = coords[i] - eye_pos;
    float offset_z_max = -10.0 * r * view_dist;
    for (int i = 0; i < 9; i++)
    {
        vec3 f = eyespace[i] * vec3(1.0, -1.0, 1.0);
        vec4 offset_zzzz = f.zzzz + (f.xyxy * view_dist) / (vec4(-0.5, -0.5, 0.5, 0.5) * vec4(geom_aspect, geom_aspect));
        offset_z_max = (f.x < 0.0) ? max(offset_z_max, offset_zzzz.x) : offset_z_max;
        offset_z_max = (f.y < 0.0) ? max(offset_z_max, offset_zzzz.y) : offset_z_max;
        offset_z_max = (f.x > 0.0) ? max(offset_z_max, offset_zzzz.z) : offset_z_max;
        offset_z_max = (f.y > 0.0) ? max(offset_z_max, offset_zzzz.w) : offset_z_max;
        offset_z_max = max(offset_z_max, f.z);
    }
    eye_pos.z += offset_z_max;
    return eye_pos;
}

vec2 royale_curved_uv(vec2 flat_uv, vec3 eye_pos, vec2 geom_aspect, float mode)
{
    vec2 view_uv = (flat_uv - 0.5) * geom_aspect;
    vec3 view_vec = vec3(view_uv.x, -view_uv.y, -global.CV_GEOM_VIEW_DIST);
    vec2 dist_and_disc = geom_intersect(view_vec, eye_pos, mode);
    vec3 pos = eye_pos + view_vec * dist_and_disc.x;
    vec2 centered_uv = dist_and_disc.y > 0.005 ? xyz_to_uv(pos, geom_aspect, mode) : vec2(1.0);
    return centered_uv + 0.5;
}

float royale_border_dim_factor(vec2 video_uv, vec2 geom_aspect)
{
    float border_size = global.CV_BORDER_SIZE;
    vec2 edge_dists = min(video_uv, vec2(1.0) - video_uv) * geom_aspect;
    vec2 border_penetration = max(vec2(border_size) - edge_dists, vec2(0.0));
    float penetration_ratio = border_size > 0.0 ? length(border_penetration) / border_size : 0.0;
    float border_escape_ratio = max(1.0 - penetration_ratio, 0.0);
    float border_dim_factor = pow(border_escape_ratio, global.CV_BORDER_DARK) * max(1.0, global.CV_BORDER_COMPRESS);
    return min(border_dim_factor, 1.0);
}
