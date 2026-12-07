"""Chart-independent tensile preprocessing for the Considère UTS landmark."""
import numpy as np

UTS_METHOD = 'Considère crossing of the preprocessed stress curve (v3)'
from tensile_settings import uts_processing
UTS_GRID_STEP_PCT = .01
MAX_STRAIN_RECOIL_PCT = .10
MIN_FIT_PLASTIC_STRAIN_PCT = .20


def true_plastic_strain_pct(engineering_pct, engineering_stress, modulus_mpa):
    return 100 * (np.log1p(engineering_pct / 100)
                  - engineering_stress * (1 + engineering_pct / 100) / modulus_mpa)


def uts_post_peak_span(settings):
    """Post-peak diagnostic span in true plastic-strain percentage points."""
    return max(1.5, 1.5 * settings['window_pct'])


def engineering_derivative_display_end(fit):
    """Locate the original method’s diagnostic tail limit without refitting."""
    x, y, _ = fit['curve']
    peak_x, peak_y = fit['strain_pct'], fit['stress_mpa']
    E = 1000 * fit['settings']['modulus_gpa']
    target = true_plastic_strain_pct(peak_x, peak_y, E) + uts_post_peak_span(fit['settings'])
    later = x > peak_x
    post_x = np.r_[peak_x, x[later]]
    plastic = true_plastic_strain_pct(post_x, np.r_[peak_y, y[later]], E)
    hits = np.flatnonzero(plastic >= target)
    if not hits.size:
        return x[-1]
    # Use the first approach even if the measured post-peak strain reverses.
    i = int(hits[0])
    return np.interp(target, plastic[i-1:i+1], post_x[i-1:i+1])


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
    if settings['domain'] == 'engineering':
        # Fit in engineering coordinates, but on the plastic segment only.
        # Trim source knots before any interpolation or filtering, so elastic
        # samples cannot leak into the derivative through the smoothing window.
        E = 1000 * settings['modulus_gpa']
        plastic = true_plastic_strain_pct(knots, sample, E)
        peak_knot = np.searchsorted(knots, x[peak])
        below = np.flatnonzero(plastic[:peak_knot + 1] < MIN_FIT_PLASTIC_STRAIN_PCT)
        start = int(below[-1]) + 1 if below.size else 0
        if peak_knot - start < 2 or len(knots) - start < 7:
            return {**result, 'reason': 'Insufficient plastic-strain support before the measured peak'}
        knots, sample, starts = knots[start:], sample[start:], starts[start:]
    # Bound the grid for very long curves but do not invent new measurement
    # support: require original readings on both sides of the chosen crossing.
    size = min(20001, max(7, 1 + int(np.ceil((knots[-1] - knots[0]) / UTS_GRID_STEP_PCT))))
    grid = np.linspace(knots[0], knots[-1], size)
    step = (grid[-1] - grid[0]) / (size - 1)
    if step <= 0:
        return {**result, 'reason': 'No advancing strain in the tensile segment'}
    if settings['domain'] == 'plastic':
        fitted = legacy_plastic_fit(knots, sample, float(x[peak]), float(y[peak]), settings)
        if fitted is None:
            return {**result, 'reason': 'No supported descending Considère crossing in the true-plastic-strain fit'}
        grid, smoothed, slopes, strain, stress, peak_segment, replaced = fitted
    else:
        smoothed, replaced = smooth_samples(np.interp(grid, knots, sample), grid, settings)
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
        slopes = np.gradient(smoothed, grid)
        slopes[j-1:j+2] = (b + 2*a*np.arange(-1, 2)) / step
        peak_segment = (grid[j-1], grid[j+1], a/step**2)
    result['despiked_points'] = replaced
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
        result['curve'] = (grid, smoothed, slopes)
        result['peak_polynomial'] = peak_segment
        result['plastic_fit'] = settings['domain'] == 'plastic'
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
    if not settings['smooth']:
        return sampled, replaced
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
    peak_region = (query >= left) & (query <= right) & (not fit.get('plastic_fit', False))
    delta = query - fit['strain_pct']
    # Evaluate in vertex form near the peak; the analytic slope is exactly
    # zero there without replacing a numerically differentiated endpoint.
    value = np.where(peak_region, fit['stress_mpa'] + curvature*delta**2, value)
    derivative = np.where(peak_region, 2*curvature*delta, derivative)
    valid = (query >= x[0]) & (query <= x[-1])
    return np.where(valid, value, np.nan), np.where(valid, derivative, np.nan)

def legacy_plastic_fit(knots, sample, raw_x, raw_y, settings):
    """Integrate the original local-polynomial hardening rate in plastic strain.

    Anchor the integral at the measured stress peak. Stress and slope then
    describe one curve, rather than two independently filtered curves.
    """
    from tensile_filters import (hampel_filter, rolling_median_filter,
                                 uniform_polynomial_derivative, strain_window_to_points)
    E = 1000 * settings['modulus_gpa']
    true = sample * (1 + knots / 100)
    plastic = true_plastic_strain_pct(knots, sample, E)
    raw_true = raw_y * (1 + raw_x / 100)
    peak_p = 100 * (np.log1p(raw_x / 100) - raw_true / E)
    keep = (plastic >= MIN_FIT_PLASTIC_STRAIN_PCT) & np.r_[True, plastic[1:] > np.maximum.accumulate(plastic[:-1])]
    if np.count_nonzero(keep) < 7:
        return None
    p, true = plastic[keep], true[keep]
    if not p[0] < peak_p < p[-1]:
        return None
    # Match the standalone hardening grid up to the measured peak, then
    # extend its spacing over measured post-peak derivative support.
    grid = np.linspace(p[0], peak_p, 800)
    h = grid[1] - grid[0]
    last = min(p[-1], peak_p + uts_post_peak_span(settings))
    grid = np.r_[grid, peak_p + h*np.arange(1, min(20000, int((last-peak_p)/h))+1)]
    if len(grid) <= 800:
        return None
    sampled = np.interp(grid, p, true)
    replaced = 0
    if settings['despike']:
        sampled, replaced = hampel_filter(sampled, strain_window_to_points(grid, settings['despike_window']),
                                           settings['despike_sigma'])
    if settings['median']:
        sampled = rolling_median_filter(sampled, strain_window_to_points(grid, settings['median_window']))
    n = settings['poly_order']
    slope = (uniform_polynomial_derivative(grid, sampled,
        strain_window_to_points(grid, settings['window_pct'], n+3), n)
        if settings['smooth'] else np.gradient(sampled, grid))
    integrated = np.r_[0., np.cumsum(np.diff(grid)*(slope[1:]+slope[:-1])/2)]
    sigma = integrated - integrated[799] + raw_true
    factor = np.exp(grid/100 + sigma/E)
    eng = 100*(factor-1)
    eng_stress = sigma/factor
    theta = 100*slope
    denom = 1+theta/E
    turning = theta - sigma*denom
    supported = np.isfinite(eng) & (denom > 0) & (eng >= knots[0]) & (eng <= knots[-1])
    candidates = np.flatnonzero(supported[:-1] & supported[1:] & (turning[:-1] > 0) & (turning[1:] <= 0))
    if not len(candidates):
        return None

    def at(i, t):
        dp = grid[i+1]-grid[i]
        pp = grid[i] + dp*t
        change = slope[i+1]-slope[i]
        ss = sigma[i] + dp*t*(slope[i]+.5*change*t)
        th = 100*(slope[i]+change*t)
        return pp, ss, th-ss*(1+th/E)

    roots = []
    for i in candidates:
        l, r = 0., 1.
        for _ in range(45):
            t = (l+r)/2
            if at(i,t)[2] > 0:
                l = t
            else:
                r = t
        pp, ss, _ = at(i,(l+r)/2)
        stretch = np.exp(pp/100+ss/E)
        roots.append((ss/stretch, 100*(stretch-1), int(i)))
    stress, strain, i = max(roots)
    # Retain only the contiguous advancing fitted segment containing the
    # crossing. This also omits the terminal load collapse from diagnostics.
    support = supported.copy()
    support[1:] &= np.diff(eng) > 0
    before = np.flatnonzero(~support[:i])
    after = np.flatnonzero(~support[i+1:])
    lo = int(before[-1]+1) if len(before) else 0
    hi = int(i+1+after[0]) if len(after) else len(eng)
    if not lo <= i < hi-1:
        return None
    with np.errstate(divide='ignore', invalid='ignore'):
        derivatives = turning / (denom*100*factor**2)
    left, right = float(eng[i]), float(eng[i+1])
    xx, yy, dy = eng[lo:hi], eng_stress[lo:hi], derivatives[lo:hi]
    keep = np.abs(xx-strain) > 1e-12
    # The root is evaluated analytically within the integrated curve:
    # its engineering derivative is zero by definition of this solved root.
    sort = np.argsort(np.r_[xx[keep], strain])
    return (np.r_[xx[keep], strain][sort], np.r_[yy[keep], stress][sort],
            np.r_[dy[keep], 0.][sort], float(strain), float(stress), (left, right, 0.), replaced)
