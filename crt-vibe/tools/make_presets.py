#!/usr/bin/env python3
"""Builds the CRT Vibe .slangp presets from Vilithos' ReShade presets (.ini).

usage: make_presets.py INI_DIR OUT_DIR [--abs SHADER_DIR] [--only Technique,...]

Every ReShade effect becomes a block of slang passes, in the order the .ini runs them.
The values of the .ini become the preset's parameters."""
import argparse, configparser, glob, os, re

BLOCKS = {}


def block(name):
    def deco(f):
        BLOCKS[name] = f
        return f
    return deco


def P(shader, **kw):
    d = {'shader': shader, 'filter_linear': 'true', 'scale_type': 'viewport', 'scale': '1.0'}
    d.update(kw)
    if 'scale_x' in kw:
        d.pop('scale', None)
    return d


@block('Dither')
def b_dither():
    return [P('cv-dither')], None


@block('LumaSharpen')
def b_luma():
    return [P('cv-lumasharpen')], None


@block('DH_undither')
def b_undither():
    return [P('cv-undither')], None


@block('KNearestNeighbors')
def b_denoise():
    return [P('cv-denoise')], None


@block('NeoBloom')
def b_neobloom():
    passes = [P('cv-neobloom-down', scale_type='absolute', scale_x='1024', scale_y='1024', float_framebuffer='true')]
    size = 1024
    aliases = {1: 'NB_MIP1', 2: 'NB_MIP2', 3: 'NB_MIP3', 5: 'NB_MIP5', 7: 'NB_MIP7'}
    for lod in range(1, 8):
        size //= 2
        p = P('cv-mip', scale_type='absolute', scale_x=str(size), scale_y=str(size), float_framebuffer='true')
        if lod in aliases:
            p['alias'] = aliases[lod]
        passes.append(p)
    passes.append(P('cv-neobloom-split', scale='0.5', float_framebuffer='true'))
    passes.append(P('cv-neobloom-blurx', scale_type='source', scale='1.0', float_framebuffer='true'))
    passes.append(P('cv-neobloom-blury', scale_type='source', scale='1.0', float_framebuffer='true'))
    passes.append(P('cv-neobloom-blend'))
    return passes, 'NB_IN'


@block('AmbientLight')
def b_ambient():
    passes = [
        P('cv-ambient-scene', scale_type='absolute', scale_x='32', scale_y='32', float_framebuffer='true'),
        P('cv-ambient-average', scale_type='absolute', scale_x='2', scale_y='2', alias='AG_SCENE', float_framebuffer='true'),
        P('cv-ambient-bright', scale='0.0625', float_framebuffer='true'),
        P('cv-ambient-blur-h', scale_type='source', scale='1.0', float_framebuffer='true'),
        P('cv-ambient-blur-v', scale_type='source', scale='1.0', float_framebuffer='true'),
        P('cv-ambient-blend'),
    ]
    return passes, 'AG_IN'


@block('CRT_Royale')
def b_royale():
    ff = {'float_framebuffer': 'true'}
    passes = [
        P('cv-royale-approx-v', scale_type_x='viewport', scale_x='1.0', scale_type_y='viewport', scale_y='0.25', scale_type=None, scale=None, **ff),
        P('cv-royale-approx-h', scale='0.25', alias='CV_APPROX', **ff),
        P('cv-royale-blur-v', scale_type='source', scale='1.0', **ff),
        P('cv-royale-blur-h', scale_type='source', scale='1.0', alias='CV_HALATION', **ff),
        P('cv-royale-mask', alias='CV_MASKED', **ff),
        P('cv-royale-brightpass', alias='CV_BRIGHT', **ff),
        P('cv-royale-bloom-v', **ff),
        P('cv-royale-bloom-h', **ff),
        P('cv-royale-geometry'),
    ]
    return passes, 'CV_ROYALE_IN'


@block('Bessel_Bloom')
def b_bessel():
    passes = [
        P('cv-bessel-prefilter', scale='0.25', float_framebuffer='true'),
        P('cv-bessel-h', scale_type='source', scale='1.0', float_framebuffer='true'),
        P('cv-bessel-v', scale_type='source', scale='1.0', float_framebuffer='true'),
        P('cv-bessel-blend'),
    ]
    return passes, 'BB_IN'


@block('Deband')
def b_deband():
    return [P('cv-deband', filter_linear='true')], None


SKIP = {'Lightroom', 'TECH_PreGravity'}  # neutral settings / no visible effect

# ReShade setting -> slang parameter (value index for vectors)
PARAMS = {
    'Dither.fx': {'fDithering': 'CV_DITHER', 'fQuantization': 'CV_DITHER_QUANT', 'iDitherMode': 'CV_DITHER_MODE'},
    'LumaSharpen.fx': {'sharp_strength': 'CV_SHARP_STRENGTH', 'sharp_clamp': 'CV_SHARP_CLAMP', 'pattern': 'CV_SHARP_PATTERN',
                       'offset_bias': 'CV_SHARP_BIAS'},
    'dh_undither.fx': {'iRadius': 'CV_UNDITHER_RADIUS', 'bKeepHue': 'CV_UNDITHER_KEEP_HUE', 'fHueMaxDistance': 'CV_UNDITHER_HUE',
                       'fLumMaxDistance': 'CV_UNDITHER_LUM', 'fSatMaxDistance': 'CV_UNDITHER_SAT'},
    'Denoise.fx': {'NoiseLevel': 'CV_DENOISE_NOISE', 'LerpCoefficeint': 'CV_DENOISE_LERP', 'WeightThreshold': 'CV_DENOISE_WEIGHT',
                   'CounterThreshold': 'CV_DENOISE_COUNTER', 'GaussianSigma': 'CV_DENOISE_SIGMA'},
    'NeoBloom.fx': {'Intensity': 'CV_NB_INTENSITY', 'Saturation': 'CV_NB_SATURATION', 'BloomBlendMode': 'CV_NB_MODE',
                    'Mean': 'CV_NB_MEAN', 'Variance': 'CV_NB_VARIANCE', 'MaxBrightness': 'CV_NB_MAX_BRIGHTNESS',
                    'Sigma': 'CV_NB_SIGMA', 'Padding': 'CV_NB_PADDING'},
    'AmbientLight.fx': {'alInt': 'CV_AG_INTENSITY', 'alAdapt': 'CV_AG_ADAPT', 'alAdaptBaseBlackLvL': 'CV_AG_BLACK_LEVEL',
                        'alDirtOVInt': 'CV_AG_TINT', 'alDirtInt': 'CV_AG_DIRT'},
    'crt-royale.fx': {'mask_type': 'CV_MASK_TYPE', 'mask_triad_width': 'CV_TRIAD_WIDTH', 'scale_triad_height': 'CV_TRIAD_HEIGHT',
                      'phosphor_thickness': ('CV_PHOS_THICK_X', 'CV_PHOS_THICK_Y'),
                      'phosphor_sharpness': ('CV_PHOS_SHARP_X', 'CV_PHOS_SHARP_Y'),
                      'phosphor_offset_x': ('CV_PHOS_OFFSET_R', 'CV_PHOS_OFFSET_G', 'CV_PHOS_OFFSET_B'),
                      'halation_weight': 'CV_HALATION', 'diffusion_weight': 'CV_DIFFUSION',
                      'bloom_underestimate_levels': 'CV_BLOOM_UNDER', 'bloom_excess': 'CV_BLOOM_EXCESS',
                      'levels_contrast': 'CV_CONTRAST', 'geom_mode_runtime': 'CV_GEOM_MODE', 'geom_radius': 'CV_GEOM_RADIUS',
                      'geom_view_dist': 'CV_GEOM_VIEW_DIST', 'geom_overscan': ('CV_OVERSCAN_X', 'CV_OVERSCAN_Y'),
                      'border_size': 'CV_BORDER_SIZE', 'border_darkness': 'CV_BORDER_DARK',
                      'border_compress': 'CV_BORDER_COMPRESS'},
    'Bessel_Bloom.fx': {'Threshold': 'CV_BB_THRESHOLD', 'SoftKnee': 'CV_BB_KNEE', 'Intensity': 'CV_BB_INTENSITY',
                        'Saturation': 'CV_BB_SATURATION', 'Gamma': 'CV_BB_GAMMA'},
    'Deband.fx': {'range': 'CV_DEBAND_RANGE', 't1': 'CV_DEBAND_T1', 't2': 'CV_DEBAND_T2'},
}


def read_ini(path):
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    cp.read_string('[__top]\n' + open(path, encoding='utf-8', errors='replace').read())
    return cp


def ordered_techniques(cp):
    enabled = [t for t in cp['__top'].get('Techniques', '').split(',') if t]
    order = [t for t in cp['__top'].get('TechniqueSorting', '').split(',') if t]
    out = [t for t in order if t in enabled]
    return out + [t for t in enabled if t not in out]


def fmt(v):
    v = float(v)
    s = ('%.6f' % v).rstrip('0').rstrip('.')
    return s if s not in ('', '-0') else '0'


def build(ini, shader_dir, only=None):
    cp = read_ini(ini)
    techs = []
    for t in ordered_techniques(cp):
        name, fx = t.split('@')
        if name in SKIP or (only and name not in only):
            continue
        techs.append((name, fx))
    passes = []
    params = {}
    for name, fx in techs:
        blk, input_alias = BLOCKS[name]()
        if input_alias:
            if passes:
                passes[-1]['alias'] = input_alias
            else:
                passes.append(P('cv-stock', filter_linear='false', alias=input_alias))
        passes += blk
        mapping = PARAMS.get(fx, {})
        if cp.has_section(fx):
            for key, target in mapping.items():
                if key not in cp[fx]:
                    continue
                vals = cp[fx][key].split(',')
                if isinstance(target, tuple):
                    for t, v in zip(target, vals):
                        params[t] = fmt(v)
                else:
                    params[target] = fmt(vals[0])
    # The last pass draws to the screen.
    last = passes[-1]
    for k in ('float_framebuffer', 'srgb_framebuffer'):
        last.pop(k, None)
    lines = ['shaders = %d' % len(passes), '']
    for i, p in enumerate(passes):
        lines.append('shader%d = %s/%s.slang' % (i, shader_dir, p['shader']))
        for k in ('alias', 'filter_linear', 'scale_type', 'scale', 'scale_type_x', 'scale_x', 'scale_type_y', 'scale_y',
                  'float_framebuffer', 'srgb_framebuffer', 'wrap_mode'):
            if p.get(k) is not None:
                key = k
                if k == 'scale_x' and p.get('scale_type') and not p.get('scale_type_x'):
                    key = 'scale_x'
                lines.append('%s%d = %s' % (key, i, p[k]))
        lines.append('')
    for k in sorted(params):
        lines.append('%s = "%s"' % (k, params[k]))
    return '\n'.join(lines) + '\n', [n for n, _ in techs]


def preset_name(ini):
    base = os.path.basename(ini)[:-4]
    m = re.match(r'CRT Vibe (\w+) for (.+)', base)
    name = '%s-%s' % (m.group(1).lower(), m.group(2).lower().replace(' ', '-'))
    return name.replace('notexture-any-game', 'notexture-any-game')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('ini_dir')
    ap.add_argument('out_dir')
    ap.add_argument('--shader-dir', default='shaders')
    ap.add_argument('--only', default=None)
    ap.add_argument('--ini', default=None, help='build only this .ini')
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    only = a.only.split(',') if a.only else None
    inis = [a.ini] if a.ini else sorted(glob.glob(os.path.join(a.ini_dir, 'CRT Vibe*.ini')))
    for ini in inis:
        text, techs = build(ini, a.shader_dir, only)
        out = os.path.join(a.out_dir, preset_name(ini) + '.slangp')
        open(out, 'w').write(text)
        print(out, techs)
