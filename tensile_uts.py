"""Chart-independent tensile preprocessing for the Considère UTS landmark."""
import numpy as np

UTS_METHOD = 'Considère crossing of smoothed engineering stress (v1)'
from tensile_settings import uts_processing
UTS_GRID_STEP_PCT = .01
MAX_STRAIN_RECOIL_PCT = .10


def fit_uts(strain_pct, stress_mpa, *, last_row=None, include_curve=False,
            **processing):
    """Smooth the measured curve, then find its strongest descending crossing.

    For engineering stress S(e), with e dimensionless:
    sigma = (1+e) S and d(sigma)/d(log(1+e)) - sigma = (1+e)**2 dS/de.
    Find the interior maximum of the same fitted engineering curve, rather
    than differentiating a different (or already truncated) curve.
    """
    settings = uts_processing({'uts_processing': processing})
    x, y = np.asarray(strain_pct, float), np.asarray(stress_mpa, float)
    result = {'strain_pct': np.nan, 'stress_mpa': np.nan, 'raw_row': None,
              'raw_strain_pct': np.nan, 'raw_stress_mpa': np.nan, 'reason': '',
              'fit_rows': (), 'bracket': None, 'settings': settings}
    candidates = np.flatnonzero(np.isfinite(y) & (y > 0))
    if x.shape != y.shape or not len(candidates):
        return {**result, 'reason': 'No recorded positive engineering stress'}
    peak = int(candidates[np.argmax(y[candidates])])
    result.update(raw_row=peak, raw_strain_pct=float(x[peak]), raw_stress_mpa=float(y[peak]))
    stop = len(x) if last_row is None else min(len(x), last_row + 1)
    good = np.isfinite(x[:stop]) & (x[:stop] >= 0) & np.isfinite(y[:stop]) & (y[:stop] >= 0)
    if peak >= stop or not good[peak]:
        return {**result, 'reason': 'Missing valid peak-region strain before the fracture bound'}

    # Use the acquisition segment that contains the measured peak. Small
    # strain jitter is normal; a missing reading or substantial recoil breaks
    # support and must not introduce later unloading data into the fit.
    invalid = np.flatnonzero(~good)
    before = invalid[invalid < peak]
    after = invalid[invalid > peak]
    lo = int(before[-1]) + 1 if len(before) else 0
    hi = int(after[0]) if len(after) else stop
    spans = x[lo:hi]
    reversals = np.flatnonzero(spans < np.maximum.accumulate(spans) - MAX_STRAIN_RECOIL_PCT) + lo
    before = reversals[reversals < peak]
    after = reversals[reversals >= peak]
    lo = int(before[-1]) + 1 if len(before) else lo
    hi = int(after[0]) if len(after) else hi
    if hi - lo < 7 or not lo < peak < hi - 1:
        return {**result, 'reason': 'Insufficient continuous measurements around the peak'}
    if np.unique(x[lo:peak][x[lo:peak] < x[peak]]).size < 2 or np.unique(x[peak+1:hi][x[peak+1:hi] > x[peak]]).size < 2:
        return {**result, 'reason': 'Insufficient distinct measured strains on both sides of the recorded peak'}

    order = np.argsort(x[lo:hi], kind='stable') + lo
    knots, starts, counts = np.unique(x[order], return_index=True, return_counts=True)
    sample = np.add.reduceat(y[order], starts) / counts
    # Bound the grid for very long curves but do not invent new measurement
    # support: require original readings on both sides of the chosen crossing.
    size = min(20001, max(7, 1 + int(np.ceil((knots[-1] - knots[0]) / UTS_GRID_STEP_PCT))))
    grid = np.linspace(knots[0], knots[-1], size)
    step = (grid[-1] - grid[0]) / (size - 1)
    if step <= 0:
        return {**result, 'reason': 'No advancing strain in the tensile segment'}
    if settings['domain'] == 'plastic':
        # Fit in the same strain coordinate as work hardening. Convert that
        # stress fit back to engineering coordinates before solving Calc UTS.
        E = 1000 * settings['modulus_gpa']
        sigma = sample * (1 + knots / 100)
        plastic = 100 * (np.log1p(knots / 100) - sigma / E)
        # Discard repeated/decreasing plastic coordinates through the elastic
        # toe; stay on the advancing tensile branch.
        keep = (plastic >= 0) & np.r_[True, plastic[1:] > np.maximum.accumulate(plastic[:-1])]
        if np.count_nonzero(keep) < 7:
            return {**result, 'reason': 'Insufficient advancing true plastic strain for smoothing'}
        p = plastic[keep]
        p_grid = np.linspace(p[0], p[-1], size)
        sig_fit, replaced = smooth_samples(np.interp(p_grid, p, sigma[keep]), p_grid, settings)
        true_fit = p_grid / 100 + sig_fit / E
        xx = 100 * np.expm1(true_fit)
        yy = sig_fit * np.exp(-true_fit)
        monotone = np.r_[True, xx[1:] > np.maximum.accumulate(xx[:-1])]
        xx, yy = xx[monotone], yy[monotone]
        if len(xx) < 7:
            return {**result, 'reason': 'Plastic-strain fit cannot be mapped to advancing engineering strain'}
        start, finish = max(grid[0], xx[0]), min(grid[-1], xx[-1])
        if not start < finish:
            return {**result, 'reason': 'Plastic-strain fit does not overlap the measured curve'}
        grid = np.linspace(start, finish, size)
        step = (finish - start) / (size - 1)
        smoothed = np.interp(grid, xx, yy)
    else:
        smoothed, replaced = smooth_samples(np.interp(grid, knots, sample), grid, settings)
    result['despiked_points'] = replaced

    j = int(np.argmax(smoothed))
    if not 0 < j < size - 1:
        return {**result, 'reason': 'No interior descending Considère crossing in the smoothed curve'}
    l, m, r = smoothed[j-1:j+2]
    a, b = (l + r - 2 * m) / 2, (r - l) / 2
    if a >= -128 * np.finfo(float).eps * m:
        return {**result, 'reason': 'Smoothed peak is flat; no resolved descending crossing'}
    vertex = -b / (2 * a)
    strain = float(grid[j] + vertex * step)
    stress = float(m + vertex * (b + a * vertex))
    left = np.flatnonzero(knots < strain)
    right = np.flatnonzero(knots > strain)
    if len(left) < 2 or len(right) < 2 or not np.isfinite(stress) or stress <= 0:
        return {**result, 'reason': 'Insufficient measured support around the smoothed crossing'}
    # Interpolate time only where the acquisition actually advanced through
    # this strain near the fit, never across a backward strain excursion.
    crossing = np.flatnonzero((x[lo:hi-1] <= strain) & (x[lo+1:hi] >= strain)
                             & (x[lo+1:hi] > x[lo:hi-1])) + lo
    before, after = (int(k) for k in order[starts[[left[-1], right[0]]]])
    if len(crossing):
        before = int(crossing[np.argmin(abs(crossing - peak))])
        after = before + 1
    result.update(strain_pct=strain, stress_mpa=stress,
                  fit_rows=(lo, hi - 1), bracket=(before, after))
    if include_curve:
        slopes = np.gradient(smoothed, grid)
        # These are the same three grid samples and quadratic used above
        # to locate Calc UTS. The Hermite segments reproduce it exactly.
        slopes[j-1:j+2] = (b + 2*a*np.arange(-1, 2)) / step
        result['curve'] = (grid, smoothed, slopes)
        result['peak_polynomial'] = (grid[j-1], grid[j+1], a/step**2)
    return result


def smooth_samples(sampled, grid, settings):
    """Shared Workbench prefilters followed by a centered polynomial fit."""
    from tensile_filters import hampel_filter, rolling_median_filter
    size = len(grid)
    step = (grid[-1] - grid[0]) / (size - 1)
    if settings['despike']:
        sampled, replaced = hampel_filter(sampled, round(settings['despike_window']/step), settings['despike_sigma'])
    else:
        replaced = 0
    if settings['median']:
        sampled = rolling_median_filter(sampled, round(settings['median_window']/step))
    order = settings['poly_order']
    half = min((size - 1) // 2, max(2, (order + 2)//2, round(settings['window_pct'] / (2 * step))))
    offsets = np.arange(-half, half + 1) / half
    design = np.polynomial.polynomial.polyvander(offsets, order)
    projection = np.linalg.pinv(design)
    weights = projection[0]
    smoothed = np.empty_like(sampled)
    smoothed[half:-half] = np.convolve(sampled, weights[::-1], mode='valid')
    smoothed[:half] = design[:half] @ (projection @ sampled[:2 * half + 1])
    smoothed[-half:] = design[-half:] @ (projection @ sampled[-2 * half - 1:])
    return smoothed, replaced


def evaluate_uts_fit(fit, strain_pct):
    """Value and analytic slope (MPa per percentage point) of one smooth fit."""
    x, y, slope = fit['curve']
    query = np.asarray(strain_pct, float)
    i = np.clip(np.searchsorted(x, query, side='right') - 1, 0, len(x)-2)
    h = x[i+1] - x[i]
    t = (query - x[i]) / h
    d = y[i+1] - y[i]
    m0, m1 = h*slope[i], h*slope[i+1]
    a, b = m0 + m1 - 2*d, 3*d - 2*m0 - m1
    value = y[i] + t*(m0 + t*(b + t*a))
    derivative = (m0 + t*(2*b + t*3*a)) / h
    left, right, curvature = fit['peak_polynomial']
    peak_region = (query >= left) & (query <= right)
    delta = query - fit['strain_pct']
    # Evaluate in vertex form near the peak; the analytic slope is exactly
    # zero there without replacing a numerically differentiated endpoint.
    value = np.where(peak_region, fit['stress_mpa'] + curvature*delta**2, value)
    derivative = np.where(peak_region, 2*curvature*delta, derivative)
    valid = (query >= x[0]) & (query <= x[-1])
    return np.where(valid, value, np.nan), np.where(valid, derivative, np.nan)
