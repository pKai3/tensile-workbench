"""Exact landmark alignment and averaging of existing stress/slope pairs.

No noise is estimated on the synthetic mean and no second smoother is used.
The slope includes the strain/stress scaling of each landmark stage.
SG local slopes are carried separately; never differentiate its display line.
Every interval requires support from every shape contributor.
"""
from math import comb

import numpy as np
from scipy.interpolate import PPoly

from tensile.analysis.curve_fit import evaluate_engineering_fit, piece_slope_polynomial


def compose_landmark_fit(landmark, settings):
    components = landmark['fit_components']
    target = np.asarray(landmark['knots'][:3], float)
    transforms = landmark['fit_stage_transforms']
    smooth = all(item['fit'].get('settings', {}).get('smooth', True) for item in components)
    result = dict(strain_pct=np.nan, stress_mpa=np.nan, loading_end_pct=float(target[2]),
                  settings={**settings, 'smooth': smooth}, method='landmark_composition', reason='')
    result['crossing_resolved'] = all(item['fit'].get('crossing_resolved', True) for item in components)
    result['selection_kind'] = ('aligned_crossings' if result['crossing_resolved'] else 'aligned_maxima_with_fallback')
    shared = dict(method='Exact mean of landmark-aligned specimen fits', smooth=smooth,
                  segments=[], support=[], derivative_breaks=[], available=False)
    for stage in range(2):
        lo, hi = target[stage:stage+2]
        scale_y, offset_y = transforms[stage]
        mapped, boundaries = [], [lo, hi]
        for item in components:
            a, b = np.asarray(item['knots'][stage:stage+2], float)
            scale_x = (b-a)/(hi-lo)
            pieces = item['fit'].get('engineering_fit', {}).get('segments', ())
            mapped.append((a, scale_x, pieces))
            for piece in pieces:
                # Polynomial knots as well as support boundaries are required:
                # composing coefficients on their union is exact, not a fit.
                source = np.r_[piece['spline'].x, piece_slope_polynomial(piece).x, piece['domain']]
                points = lo + (source-a)/scale_x
                boundaries.extend(points[(points > lo) & (points < hi)])
        grid = np.unique(boundaries)
        midpoint = (grid[:-1]+grid[1:])/2
        coefficients = np.zeros((4, len(midpoint)))
        slope_coefficients = np.zeros((3, len(midpoint)))
        supported = np.ones(len(midpoint), dtype=bool)
        for origin, scale_x, pieces in mapped:
            at_midpoint = origin + scale_x*(midpoint-lo)
            at_left = origin + scale_x*(grid[:-1]-lo)
            present = np.zeros(len(midpoint), dtype=bool)
            for piece in pieces:
                mask = (at_midpoint >= piece['domain'][0]) & (at_midpoint <= piece['domain'][1])
                present |= mask
                for poly, destination, extra_scale in (
                        (piece['spline'], coefficients, 1.),
                        (piece_slope_polynomial(piece), slope_coefficients, scale_x)):
                    index = np.clip(np.searchsorted(poly.x, at_midpoint[mask], side='right')-1, 0, len(poly.x)-2)
                    delta = at_left[mask]-poly.x[index]
                    degree = len(poly.c)-1
                    for power in range(degree+1):
                        coefficient = sum(poly.c[degree-j, index]*comb(j, power)*delta**(j-power)
                                          for j in range(power, degree+1))
                        destination[-1-power, mask] += coefficient*scale_x**power*extra_scale
            supported &= present
        coefficients *= scale_y/len(components)
        slope_coefficients *= scale_y/len(components)
        coefficients[-1] += offset_y
        indices = np.flatnonzero(supported)
        for run in np.split(indices, np.flatnonzero(np.diff(indices) > 1)+1):
            if not len(run):
                continue
            first, stop = run[0], run[-1]+1
            xx = grid[first:stop+1]
            spline = PPoly(coefficients[:, first:stop], xx, extrapolate=False)
            shared['segments'].append(dict(x=xx, spline=spline,
                                           slope_curve=PPoly(slope_coefficients[:, first:stop], xx, extrapolate=False),
                                           domain=(xx[0], xx[-1]),
                                           measured_y=spline(xx)))
            shared['support'].append((xx[0], xx[-1]))

    if not shared['segments']:
        return {**result, 'reason': 'No common fitted support from every landmark contributor'}
    # Stage alignment guarantees coincident landmarks, not coincident slopes.
    # Preserve an actual stage corner instead of drawing a false smooth join.
    for left, right in zip(shared['segments'][:-1], shared['segments'][1:]):
        boundary = left['domain'][1]
        if boundary == right['domain'][0]:
            if (not np.isclose(left['spline'](boundary), right['spline'](boundary), rtol=1e-8, atol=1e-8)
                    or not np.isclose(piece_slope_polynomial(left)(boundary),
                                      piece_slope_polynomial(right)(boundary), rtol=1e-8, atol=1e-8)):
                shared['derivative_breaks'].append(boundary)
    if any(not np.isfinite(evaluate_engineering_fit(item['fit']['engineering_fit'],
                         np.array([item['fit']['strain_pct']]))[1][0]) for item in components):
        shared['derivative_breaks'].append(float(target[2]))
    shared['available'] = True
    shared['x'] = np.unique(np.concatenate([p['x'] for p in shared['segments']]))
    shared['y'], shared['slopes'] = evaluate_engineering_fit(shared, shared['x'])
    result['engineering_fit'] = shared
    # All specimen maxima map to the mean UTS strain. Their polynomial values
    # and slopes, rather than a forced crossing or a new root fit, define it.
    height, _ = evaluate_engineering_fit(shared, np.array([target[2]]))
    if np.isfinite(height[0]) and all(np.isfinite(item['fit']['strain_pct']) for item in components):
        result.update(strain_pct=float(target[2]), stress_mpa=float(height[0]))
    else:
        result['reason'] = 'The aligned UTS lacks fitted support from every specimen'
    grids = [np.r_[np.unique(np.r_[np.linspace(a, b, 401), shared['x'][(shared['x'] >= a) &
                         (shared['x'] <= b)]]), np.nan] for a, b in shared['support']]
    display = np.concatenate(grids)[:-1]
    result['curve'] = (display, *evaluate_engineering_fit(shared, display))
    return result
