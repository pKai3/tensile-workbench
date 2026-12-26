"""One engineering-stress curve supplies tensile landmarks and derivatives."""
import numpy as np

from tensile.storage.settings import uts_processing
from tensile.analysis.curve_fit import (fit_engineering_curve, evaluate_engineering_fit,
                               engineering_fit_roots)

UTS_METHOD = 'Highest supported crossing with explicit maximum-stress fallback (v7)'
UTS_GRID_STEP_PCT = .01
MAX_STRAIN_RECOIL_PCT = .10
MIN_FIT_PLASTIC_STRAIN_PCT = .20


def true_plastic_strain_pct(engineering_pct, engineering_stress, modulus_mpa):
    return 100 * (np.log1p(np.asarray(engineering_pct) / 100)
                  - np.asarray(engineering_stress) * (1 + np.asarray(engineering_pct) / 100) / modulus_mpa)


def uts_post_peak_span(settings):
    """Display-only diagnostic extension; never a fitting/smoothing window."""
    return 1.5


def engineering_derivative_display_end(fit):
    x, y, _ = fit['curve']
    peak_x, peak_y = fit['strain_pct'], fit['stress_mpa']
    if not np.isfinite(peak_x):
        return x[-1]
    E = 1000 * fit['settings']['modulus_gpa']
    target = true_plastic_strain_pct(peak_x, peak_y, E) + uts_post_peak_span(fit['settings'])
    later = x > peak_x
    post_x = np.r_[peak_x, x[later]]
    plastic = true_plastic_strain_pct(post_x, np.r_[peak_y, y[later]], E)
    hits = np.flatnonzero(plastic >= target)
    if not hits.size:
        return x[-1]
    i = int(hits[0])
    return np.interp(target, plastic[i-1:i+1], post_x[i-1:i+1])


def _stress_filters(x, y, settings):
    """Optional filters act on measured engineering stress before fitting.

    Windows use actual engineering-strain spans, including nonuniform samples.
    The Hampel scale is the normal-consistent median absolute deviation.
    """
    values = y.copy()
    replaced = 0
    for flag, width in (('despike', 'despike_window'), ('median', 'median_window')):
        if not settings[flag]:
            continue
        half = settings[width] / 2
        left, right = np.searchsorted(x, x-half), np.searchsorted(x, x+half, side='right')
        original = values.copy()
        for i, (lo, hi) in enumerate(zip(left, right)):
            if hi-lo < 3:
                continue
            local = original[lo:hi]
            centre = np.median(local)
            if flag == 'median':
                values[i] = centre
            else:
                scale = 1.482602218505602 * np.median(np.abs(local-centre))
                if abs(original[i]-centre) > settings['despike_sigma'] * scale:
                    values[i] = centre
                    replaced += 1
    return values, replaced


def fit_uts(strain_pct, stress_mpa, *, last_row=None, include_curve=False, **processing):
    """Keep a usable maximum when necking is not resolved by a slope crossing."""
    result = _fit_uts(strain_pct, stress_mpa, last_row=last_row,
                      include_curve=include_curve, **processing)
    resolved = bool(np.isfinite(result['stress_mpa']))
    result['selection_kind'] = ('crossing' if result['settings']['smooth'] else 'raw_maximum') if resolved else 'unresolved'
    result['crossing_resolved'] = resolved and result['settings']['smooth']
    if resolved:
        return result
    x, y = np.asarray(strain_pct, float), np.asarray(stress_mpa, float)
    if x.ndim != 1 or x.shape != y.shape:
        return result
    stop = len(x) if last_row is None else min(len(x), max(0, int(last_row)+1))
    valid = np.flatnonzero(np.isfinite(x[:stop]) & (x[:stop] >= 0) & np.isfinite(y[:stop]) & (y[:stop] > 0))
    if not len(valid):
        return result
    stress_rows = np.flatnonzero(np.isfinite(y[:stop]) & (y[:stop] > 0))
    peak = int(stress_rows[np.argmax(y[stress_rows])])
    if not np.isfinite(x[peak]) or x[peak] < 0:
        # A missing coordinate at the actual maximum cannot be replaced with
        # a neighbouring, lower stress and called the specimen maximum.
        return result
    strain, stress = float(x[peak]), float(y[peak])
    kind = 'recorded_maximum_fallback'
    # Use the maximum of the retained stress curve on the measured-peak branch.
    # SG's connected stress estimates are piecewise linear: this locates their
    # maximum, never substitutes their derivative for SG's own slope estimates.
    pieces = result.get('engineering_fit', {}).get('segments', ())
    piece = next((p for p in pieces if p['domain'][0] <= strain <= p['domain'][1]), None)
    if piece is not None:
        lo, hi = piece['domain']
        poly = piece['spline']
        roots = poly.derivative().roots(discontinuity=False, extrapolate=False)
        queries = np.unique(np.r_[lo, hi, poly.x, roots])
        queries = queries[np.isfinite(queries) & (queries >= lo) & (queries <= hi)]
        values = poly(queries)
        good = np.flatnonzero(np.isfinite(values) & (values > 0))
        if len(good):
            chosen = max(good, key=lambda i: (values[i], queries[i]))
            strain, stress = float(queries[chosen]), float(values[chosen])
            kind = 'fitted_maximum_fallback'
    nearest = int(valid[np.argmin(abs(x[valid]-strain))])
    result['review_reasons'].append('Maximum-stress fallback: ' + result['reason'] +
        '. Strain at maximum is an elongation estimate; necking is not confirmed.')
    result.update(strain_pct=strain, stress_mpa=stress, loading_end_pct=strain,
                  bracket=(nearest, min(nearest+1, stop-1)), reason='',
                  selection_kind=kind, crossing_resolved=False)
    return result


def _fit_uts(strain_pct, stress_mpa, *, last_row=None, include_curve=False, **processing):
    """Fit stress and slope together, then select a supported descending crossing.

    The fit starts at 0.2% true plastic strain, before stress filtering.
    Elastic fitting and offset yield use raw data separately. Missing observations and substantial strain
    recoil bound the acquisition segment; no fit is made across those gaps.
    True-coordinate hardening is obtained later by the chain rule, not refitting.
    """
    settings = uts_processing({'uts_processing': processing})
    x, y = np.asarray(strain_pct, float), np.asarray(stress_mpa, float)
    result = {'strain_pct': np.nan, 'stress_mpa': np.nan, 'raw_row': None,
              'raw_strain_pct': np.nan, 'raw_stress_mpa': np.nan, 'reason': '',
              'fit_rows': (), 'bracket': None, 'settings': settings,
              'loading_end_pct': np.nan, 'despiked_points': 0,
              'method': settings['smoothing_method'] if settings['smooth'] else 'piecewise_linear',
              'review_reasons': [], 'downward_crossing_count': 0, 'reversal_count': 0,
              'highest_crossing_stress_mpa': np.nan, 'highest_crossing_strain_pct': np.nan,
              'crossings': []}
    if x.ndim != 1 or x.shape != y.shape or not len(x):
        return {**result, 'reason': 'No matching one-dimensional stress and strain measurements'}
    candidates = np.flatnonzero(np.isfinite(y) & (y > 0))
    if not len(candidates):
        return {**result, 'reason': 'No recorded positive engineering stress'}
    peak = int(candidates[np.argmax(y[candidates])])
    result.update(raw_row=peak, raw_strain_pct=float(x[peak]), raw_stress_mpa=float(y[peak]),
                  loading_end_pct=float(x[peak]))
    stop = len(x) if last_row is None else min(len(x), max(0, int(last_row)+1))
    good = np.isfinite(x[:stop]) & (x[:stop] >= 0) & np.isfinite(y[:stop]) & (y[:stop] >= 0)
    prepeak = np.flatnonzero(good & (np.arange(stop) <= peak))
    if len(prepeak) and not np.isfinite(result['loading_end_pct']):
        result['loading_end_pct'] = float(np.max(x[prepeak]))
    # Missing readings and substantial recoil split plastic-region support;
    # sorting small tracking jitter happens only within one section.
    runs, first, high_water, high_row = [], None, -np.inf, None
    for row in range(stop):
        if not good[row]:
            if first is not None:
                runs.append((first, row))
            first, high_water, high_row = None, -np.inf, None
            continue
        if first is None:
            first = row
        elif x[row] < high_water-MAX_STRAIN_RECOIL_PCT:
            # Once recoil is confirmed, remove the entire returning branch
            # from the previous fit, not just readings beyond the threshold.
            runs.append((first, high_row + 1))
            result['reversal_count'] += 1
            first, high_water, high_row = row, -np.inf, None
        if x[row] >= high_water:
            high_water, high_row = x[row], row
    if first is not None:
        runs.append((first, stop))
    prepared = []
    for lo, hi in runs:
        order = np.argsort(x[lo:hi], kind='stable')+lo
        knots, starts, counts = np.unique(x[order], return_index=True, return_counts=True)
        if len(knots) < (5 if settings['smooth'] else 2):
            continue
        sample = np.add.reduceat(y[order], starts)/counts
        plastic = true_plastic_strain_pct(knots, sample, 1000 * settings['modulus_gpa'])
        below = np.flatnonzero((knots <= x[peak]) & (plastic < MIN_FIT_PLASTIC_STRAIN_PCT))
        start = int(below[-1]) + 1 if len(below) else 0
        knots, sample, starts, counts = knots[start:], sample[start:], starts[start:], counts[start:]
        if len(knots) < (5 if settings['smooth'] else 2):
            continue
        filtered, replaced = _stress_filters(knots, sample, settings)
        prepared.append(dict(lo=lo, hi=hi, fit_lo=int(np.min(order[starts[0]:])), order=order, starts=starts, knots=knots,
                             counts=counts, filtered=filtered, replaced=replaced))
    if not prepared:
        return {**result, 'reason': 'Insufficient continuous measurements to fit stress'}
    primary = next((part for part in prepared if part['lo'] <= peak < part['hi']), None)
    # Overlapping strain domains after a recoil are ambiguous. Prefer the
    # measured-peak branch, and retain other sections only when disjoint.
    accepted = [primary] if primary is not None else []
    for part in prepared:
        if part is primary:
            continue
        a, b = part['knots'][[0, -1]]
        if all(b < other['knots'][0] or a > other['knots'][-1] for other in accepted):
            accepted.append(part)
    accepted.sort(key=lambda part: part['knots'][0])
    packed_x, packed_y, packed_w, cursor = [], [], [], 0
    for part in accepted:
        n = len(part['knots'])
        part['source_slice'] = (cursor, cursor+n)
        cursor += n+1
        packed_x.extend([*part['knots'], np.nan])
        packed_y.extend([*part['filtered'], np.nan])
        packed_w.extend([*part['counts'], 1])
    result.update(fit_rows=(min(part['fit_lo'] for part in accepted), max(part['hi'] for part in accepted)-1),
                  despiked_points=sum(part['replaced'] for part in accepted))
    try:
        fitted = fit_engineering_curve(packed_x[:-1], packed_y[:-1], smooth=settings['smooth'],
            smoothing_strength=settings['smoothing_strength'], weights=packed_w[:-1],
            smoothing_method=settings['smoothing_method'], sg_window_pct=settings['sg_window_pct'],
            sg_poly_order=settings['sg_poly_order'], spline_scale_pct=settings['spline_scale_pct'],
            spline_adaptive=settings['spline_adaptive'])
    except (ValueError, np.linalg.LinAlgError) as error:
        return {**result, 'reason': 'Stress fit unavailable: '+str(error)}
    result['engineering_fit'] = fitted
    for piece in fitted.get('segments', ()):
        if piece.get('spline_adaptive') and not piece.get('spline_peak_guard_satisfied', True):
            result['review_reasons'].append('Spline sharp-peak protection reached its minimum scale; local fitted overshoot remains')
    if not len(fitted.get('x', ())):
        return {**result, 'reason': fitted.get('reason') or 'No supported engineering-stress fit'}
    # Sampling is only for display/compatibility; roots and derivatives use the
    # shared slope evaluator and do not depend on a plotting grid.
    # SG uses local-polynomial slopes, not slopes of connected stress values.
    all_roots = engineering_fit_roots(fitted, derivative=True) if settings['smooth'] else np.empty(0)
    if include_curve:
        grids = []
        for piece in fitted['segments']:
            xx = piece['x']
            if settings['smooth']:
                size = min(20001, max(401, 1+int(np.ceil((xx[-1]-xx[0])/UTS_GRID_STEP_PCT))))
                grid = np.r_[np.linspace(xx[0], xx[-1], size),
                             all_roots[(all_roots >= xx[0]) & (all_roots <= xx[-1])]]
            else:
                # Raw corners do not have a unique derivative. Midpoints
                # display interval slopes without manufacturing zero slopes.
                grid = np.r_[xx, (xx[:-1]+xx[1:])/2]
            grids.append(np.r_[np.unique(grid), np.nan])
        grid = np.concatenate(grids)[:-1]
        result['curve'] = (grid, *evaluate_engineering_fit(fitted, grid))
    peak_piece = next((piece for piece in fitted['segments']
                       if primary is not None and piece['source_slice'] == primary['source_slice']), None)
    if peak_piece is None:
        return {**result, 'reason': 'Missing valid peak-region support; earlier shared-curve sections remain available'}
    lo, hi, order, starts, knots = (primary[key] for key in ('lo', 'hi', 'order', 'starts', 'knots'))
    roots = all_roots[(all_roots > knots[0]) & (all_roots < knots[-1])]
    maxima = []
    if settings['smooth']:
        all_roots = np.unique(np.r_[knots[0], roots, knots[-1]])
        for j, root in enumerate(all_roots[1:-1], 1):
            if not knots[0] < root < knots[-1]:
                continue
            probe = min(root-all_roots[j-1], all_roots[j+1]-root) / 4
            slopes = evaluate_engineering_fit(fitted, np.array([root-probe, root+probe]))[1]
            if slopes[0] > 0 and slopes[1] < 0:
                maxima.append(float(root))
    else:
        # A measured corner has no unique derivative. Report its stress maximum
        # honestly without manufacturing a zero slope for the Considère plot.
        yy = evaluate_engineering_fit(fitted, knots)[0]
        top = np.flatnonzero(yy == np.max(yy))
        # The last reading on a supported maximum plateau implements the
        # exact-tie rule. Raw-corner derivatives remain undefined.
        for plateau in np.split(top, np.flatnonzero(np.diff(top) > 1)+1):
            first, last = int(plateau[0]), int(plateau[-1])
            if 0 < first and last < len(knots)-1 and yy[first-1] < yy[first] and yy[last+1] < yy[last]:
                maxima.append(float(knots[last]))
    result['downward_crossing_count'] = len(maxima)
    if result['reversal_count']:
        result['review_reasons'].append('Strain reversal: returning measurements omitted from the fitted branch')
    if len(maxima) > 1:
        result['review_reasons'].append(f'{len(maxima)} descending crossings; the highest-stress crossing is selected')
    if not maxima:
        return {**result, 'reason': 'No supported descending slope crossing; the shared response remains available'}
    heights = evaluate_engineering_fit(fitted, np.asarray(maxima))[0]
    # Only exactly equal stresses tie. A nearby lower maximum must never
    # displace the highest crossing merely because it occurs later.
    highest = max(range(len(maxima)), key=lambda j: (heights[j], maxima[j]))
    highest_stress = float(heights[highest])
    chosen = highest
    strain, stress = maxima[chosen], float(heights[chosen])
    result.update(highest_crossing_stress_mpa=highest_stress, highest_crossing_strain_pct=maxima[highest],
                  crossings=[{'strain_pct': q, 'stress_mpa': float(h), 'selected': j == chosen}
                             for j, (q, h) in enumerate(zip(maxima, heights))])
    result['peak_overshoot_mpa'] = stress - float(np.max(y[lo:hi]))
    if result['peak_overshoot_mpa'] > max(1., .001*float(np.max(y[lo:hi]))):
        result['review_reasons'].append('Fitted peak exceeds the measured maximum by more than 1 MPa or 0.1% (whichever is larger)')
    if settings['smooth'] and settings['smoothing_method'] == 'savgol':
        half_window = peak_piece['sg_effective_window_pct']/2
        if min(strain-knots[0], knots[-1]-strain) < half_window:
            result['review_reasons'].append('UTS lies within an SG end window; the shifted boundary fit influences this crossing')
    fitted_peak = float(np.max(peak_piece['y']))
    result['fit_overshoot_mpa'] = fitted_peak - float(np.max(y[lo:hi]))
    if result['fit_overshoot_mpa'] > max(1., .001*float(np.max(y[lo:hi]))):
        result['review_reasons'].append('Fitted stress overshoots the measured maximum; review the window near sharp changes')
    boundaries = evaluate_engineering_fit(fitted, knots[[0, -1]])[0]
    if not np.isfinite(stress) or stress <= 0 or np.any(boundaries >= highest_stress):
        return {**result, 'reason': 'Boundary stress reaches or exceeds the highest crossing; no resolved interior UTS'}
    left, right = np.flatnonzero(knots < strain), np.flatnonzero(knots > strain)
    if len(left) < 2 or len(right) < 2 or np.count_nonzero(knots > x[peak]) < 2:
        return {**result, 'reason': 'Insufficient measured support on both sides of the fitted and recorded maxima'}
    crossing = np.flatnonzero((x[lo:hi-1] <= strain) & (x[lo+1:hi] >= strain)
                             & (x[lo+1:hi] > x[lo:hi-1]))+lo
    before, after = (int(k) for k in order[starts[[left[-1], right[0]]]])
    if len(crossing):
        before = int(crossing[np.argmin(abs(crossing-peak))])
        after = before+1
    result.update(strain_pct=strain, stress_mpa=stress, bracket=(before, after), loading_end_pct=strain)
    return result


def evaluate_uts_fit(fit, strain_pct):
    """Evaluate shared stress and slope estimates, in MPa and MPa per percentage point."""
    shared = fit.get('engineering_fit')
    if shared is None:
        empty = np.full_like(np.asarray(strain_pct, float), np.nan)
        return empty, empty.copy()
    return evaluate_engineering_fit(shared, strain_pct)
