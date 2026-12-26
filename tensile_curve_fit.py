"""One shared engineering-stress fit and its method's slope estimates.

SG fits a local polynomial at each evenly spaced strain-grid point and keeps
its central value and its own slope together. Off-grid queries linearly
interpolate these paired estimates; no extra cubic or derivative of a drawn
stress line is used.
The application spline uses a natural cubic smoothing spline with an explicit
engineering-strain scale and optional sharp-peak protection. The old
noise-budget spline is retained only for callers omitting spline_scale_pct,
so historical comparisons remain reproducible.
Raw mode is a piecewise-linear curve through duplicate-aggregated measurements.

Current spline: scipy.interpolate.make_smoothing_spline.
Historical noise-budget references: scipy.interpolate.splrep; Dierckx, Curve and surface fitting
with splines (1993); Czesla et al., A&A 609, A39 (2018),
doi:10.1051/0004-6361/201730618. The noise estimate assumes locally linear,
sufficiently sampled signal and independent Gaussian errors with locally
estimable variance. Correlation, curvature or quantization can invalidate
that estimate; neither it nor the residual budget certifies physical peaks.
"""

import warnings

import numpy as np
from math import comb
from scipy.interpolate import BSpline, PPoly, splrep, make_smoothing_spline
from scipy.signal import convolve
from scipy.special import ndtri
from scipy.stats import median_abs_deviation


CURVE_FIT_METHOD = 'Shared engineering-stress adaptive-knot smoothing spline (v1)'
SG_FIT_METHOD = 'Shared Savitzky–Golay local-polynomial stress and slope estimates (v2)'
SPLINE_SCALE_METHOD = 'Shared strain-scale cubic smoothing spline (v2)'


def _strain_scale_solution(x, y, scale_pct):
    """Natural cubic spline with a sampling-density-independent strain scale.

    Trapezoidal strain-cell weights approximate the stress-residual integral.
    On normalized strain u, lambda=(L/(2*pi*span))**4. L is the approximate
    interior half-amplitude wavelength, not a moving-window width. Boundary
    response differs. Knots use the actual prepared measured coordinates.
    """
    span = float(x[-1] - x[0])
    u = (x - x[0]) / span
    cells = np.r_[np.diff(u)[0]/2, (u[2:]-u[:-2])/2, np.diff(u)[-1]/2]
    # Equivalent floating-point coordinates can differ by a few ulps after
    # conversion/concatenation. Such intervals make the natural-spline system
    # ill-conditioned. Merge only numerical coincidences, not physical strain
    # increments; original readings remain available for residual diagnostics.
    tolerance = 64*np.finfo(float).eps*max(1., float(np.max(np.abs(x))))
    starts = np.r_[0, 1+np.flatnonzero(np.diff(x) > tolerance)]
    counts = np.diff(np.r_[starts, len(x)])
    nodes = np.add.reduceat(x, starts)/counts
    values = np.add.reduceat(y, starts)/counts
    if len(nodes) < 5:
        raise ValueError('Insufficient numerically distinct strain locations for a spline')
    nodes[0], nodes[-1] = x[0], x[-1]
    u_nodes = (nodes-x[0])/span
    node_cells = np.r_[np.diff(u_nodes)[0]/2, (u_nodes[2:]-u_nodes[:-2])/2,
                       np.diff(u_nodes)[-1]/2]
    center = float(np.average(values, weights=node_cells))
    penalty = (scale_pct / (2*np.pi*span))**4
    base = make_smoothing_spline(u_nodes, values-center, w=node_cells, lam=penalty)
    if not np.all(np.isfinite(base.c)):
        raise ValueError('Strain-scale spline returned nonfinite coefficients')
    pp = PPoly.from_spline(base, extrapolate=False)
    coefficients = pp.c.copy()
    coefficients *= span ** -np.arange(len(coefficients)-1, -1, -1)[:, None]
    coefficients[-1] += center
    knots = x[0] + pp.x*span
    knots[pp.x == 0.] = x[0]
    knots[pp.x == 1.] = x[-1]
    return PPoly(coefficients, knots, extrapolate=False), cells, penalty


def _spline_peak_overshoot(spline, x, y):
    """Detect a near-peak fitted maximum above its local measured envelope.

    This guard addresses smoothing across sharp stress falls. It does not
    score physical peaks, remove secondary maxima, or force one crossing.
    """
    roots = spline.derivative().roots(discontinuity=False, extrapolate=False)
    roots = roots[np.isfinite(roots) & (roots > x[0]) & (roots < x[-1])]
    roots = roots[spline(roots, nu=2) < 0.]
    if not len(roots):
        return 0.
    heights = spline(roots)
    near = heights >= .99*np.max(heights)
    half_width = max(.05, 2*float(np.median(np.diff(x))))
    excess = 0.
    for q, height in zip(roots[near], heights[near]):
        lo = np.searchsorted(x, q-half_width)
        hi = np.searchsorted(x, q+half_width, side='right')
        # Sparse support: include the nearest bracketing measurements.
        if hi <= lo:
            right = int(np.searchsorted(x, q))
            lo, hi = max(0, right-1), min(len(x), right+1)
        excess = max(excess, float(height-np.max(y[lo:hi])))
    return excess


def _strain_scale_piece(x, y, scale_pct, adaptive):
    """Fit once per candidate scale; retain only the selected stress spline.

    Start at the requested scale. If a near-peak maximum exceeds the local
    measured envelope by >0.02% of measured peak stress, reduce L by 20% and
    refit. Stop at 0.05 pp and report an unmet guard. This empirical guard was
    checked on real sharp-drop records; it is not a confidence interval.
    """
    scale = float(scale_pct)
    reductions = 0
    limit = .0002 * float(np.max(np.abs(y)))
    while True:
        spline, cells, penalty = _strain_scale_solution(x, y, scale)
        overshoot = _spline_peak_overshoot(spline, x, y)
        if not adaptive or overshoot <= limit or scale <= .05*(1+1e-12):
            break
        scale = max(.05, .8*scale)
        reductions += 1
    precision = len(x)*cells
    errors = spline(x)-y
    residual = float(np.sum(precision*errors**2))
    return spline, {
        'selection': 'Strain-scale natural cubic smoothing spline',
        'spline_requested_scale_pct': float(scale_pct),
        'spline_effective_scale_pct': scale,
        'spline_scale_reductions': reductions,
        'spline_adaptive': bool(adaptive),
        'spline_penalty_normalized': penalty,
        'spline_local_peak_overshoot_mpa': overshoot,
        'spline_peak_guard_limit_mpa': limit,
        'spline_peak_guard_satisfied': overshoot <= limit,
        'noise_sigma_mpa': np.nan, 'noise_status': 'Not used by strain-scale spline',
        'noise_model': 'Strain-cell weights; no noise estimate',
        'noise_window_points': 0, 'noise_global_fallback_points': 0,
        'noise_global_sigma_mpa': np.nan, 'noise_sigma_min_mpa': np.nan,
        'noise_sigma_median_mpa': np.nan, 'noise_sigma_max_mpa': np.nan,
        'precision_weights': precision, 'residual_budget': np.nan,
        'residual_sum_squares': residual,
        'residual_rms': float(np.sqrt(residual/len(x))),
        'residual_unweighted_rms': float(np.sqrt(np.mean(errors**2))),
        'knot_count': len(np.unique(spline.x))}


def _savgol_piece(x, y, weights, window_pct, order):
    """Keep SG polynomial values and their own derivatives at every centre.

    Windows advance one uniform-grid point. Full windows shift inward at the
    ends (SciPy's mode='interp'). Polynomial coordinates are normalized for
    numerical stability. Coefficients are retained in ascending physical powers
    of strain offset from each query centre, for inspection and validation.

    The two linear interpolators only query/display the sampled estimates and
    locate a crossing between neighbouring slope estimates. Their slope is
    never substituted for the SG derivative. They are not a second stress fit.
    """
    span = float(x[-1] - x[0])
    step = float(np.median(np.diff(x)))
    count = min(50001, max(order + 2, 1 + int(round(span / step))))
    grid = np.linspace(x[0], x[-1], count)
    step = span / (count - 1)
    minimum = order + 2 if (order + 2) % 2 else order + 3
    window = max(minimum, 2 * int(round(window_pct / (2 * step))) + 1)
    window = min(window, count if count % 2 else count - 1)
    if window <= order:
        raise ValueError('Insufficient measured span for the SG polynomial order')
    sampled = np.interp(grid, x, y)
    center = float(np.average(y, weights=weights))
    half = window // 2
    scale = half * step
    positions = np.arange(-half, half+1) / half
    basis = np.polynomial.polynomial.polyvander(positions, order)
    projection = np.linalg.pinv(basis)
    values = sampled - center
    coefficients = np.empty((order+1, count))
    for power in range(order+1):
        coefficients[power, half:-half] = convolve(
            values, projection[power, ::-1], mode='valid') / scale**power
    for sample, target, offset in ((values[:window], slice(None, half), positions[:half]),
                                   (values[-window:], slice(-half, None), positions[-half:])):
        polynomial = projection @ sample
        for power in range(order+1):
            coefficients[power, target] = sum(
                polynomial[j] * comb(j, power) * offset**(j-power)
                for j in range(power, order+1)) / scale**power
    coefficients[0] += center
    stress = _linear_piece(grid, coefficients[0])
    slope = _linear_piece(grid, coefficients[1])
    precision = weights / np.mean(weights)
    errors = stress(x) - y
    residual = float(np.sum(precision * errors**2))
    return stress, {'selection': 'SG local-polynomial stress and slope estimates',
        'slope_curve': slope, 'sg_centres': grid, 'sg_coefficients': coefficients,
        'derivative_kind': 'Local-polynomial estimates; not the slope of the display interpolator',
        'noise_sigma_mpa': np.nan, 'noise_status': 'Not used by Savitzky–Golay',
        'noise_model': 'Not used by Savitzky–Golay', 'noise_window_points': 0,
        'noise_global_fallback_points': 0, 'noise_global_sigma_mpa': np.nan,
        'noise_sigma_min_mpa': np.nan, 'noise_sigma_median_mpa': np.nan,
        'noise_sigma_max_mpa': np.nan, 'precision_weights': precision,
        'residual_budget': np.nan, 'residual_sum_squares': residual,
        'residual_rms': float(np.sqrt(residual / len(x))),
        'residual_unweighted_rms': float(np.sqrt(np.mean(errors**2))),
        'knot_count': count, 'sg_grid_points': count, 'sg_grid_spacing_pct': step,
        'sg_window_points': window, 'sg_effective_window_pct': (window-1)*step,
        'sg_requested_window_pct': window_pct, 'sg_poly_order': order}


def _affine(x, y, weights):
    center = np.average(x, weights=weights)
    mean = np.average(y, weights=weights)
    delta = x - center
    slope = np.sum(weights * delta * (y - mean)) / np.sum(weights * delta**2)
    return mean + slope * delta, float(slope), float(mean - slope * center)


def _noise_contrasts(x, y, weights):
    """N=1 adjacent-triple beta-sigma estimate on the measured coordinates.

    The middle reading minus the line through its neighbours cancels an
    affine signal. If relative precisions are w, its variance is sigma**2
    times (1/w_middle + a**2/w_left + b**2/w_right). Division by that
    factor's square root standardizes every contrast before taking the MAD.
    SciPy's scale='normal' divides MAD by Phi**-1(3/4), the Gaussian
    consistency factor; it is not an arbitrary safety multiplier. Adjacent
    contrasts overlap, so the count is not an independent-sample count.
    """
    a = (x[2:] - x[1:-1]) / (x[2:] - x[:-2])
    b = 1. - a
    contrast = y[1:-1] - a * y[:-2] - b * y[2:]
    denominator = np.sqrt(1. / weights[1:-1] + a*a / weights[:-2] + b*b / weights[2:])
    return contrast / denominator


def _noise_scale(x, y, weights):
    sigma = float(median_abs_deviation(_noise_contrasts(x, y, weights), scale='normal'))
    return 0. if sigma <= 64 * np.finfo(float).eps * max(1., np.max(np.abs(y))) else sigma


def _local_noise_precision(x, y, weights):
    """Estimate a slowly varying variance from standardized pseudo-residuals.

    A single stress-noise scale is unsuitable when strain noise maps through
    a strongly varying stress slope. A centered local MAD estimates contrast
    scale. There is no second variance smoother: averaging squared local
    scales spreads high elastic variance across a sharp plastic transition.
    The odd ceil(sqrt(m)) window is an empirical neighbourhood rule, with
    m the number of contrasts: its sample count grows while window/m
    shrinks. It is not a bandwidth prescribed by the cited literature.

    Full windows shift inward at the ends; end estimates extend to the two
    outer readings. No curve points or knots are resampled. Chunking bounds
    temporary storage independently of m*sqrt(m). An unresolved local scale
    uses the already resolved global estimate and reports that fallback;
    if the global scale is unresolved, interpolation remains explicit.
    """
    global_sigma = _noise_scale(x, y, weights)
    if global_sigma == 0.:
        return weights, 0., {'noise_model': 'Unresolved noise: interpolation limit',
                            'noise_window_points': 0, 'noise_global_fallback_points': 0,
                            'noise_global_sigma': 0.}
    contrasts = _noise_contrasts(x, y, weights)
    count = len(contrasts)
    width = min(count, max(3, int(np.ceil(np.sqrt(count))) | 1))
    windows = np.lib.stride_tricks.sliding_window_view(contrasts, width)
    starts = np.clip(np.arange(count)-width//2, 0, count-width)
    scales = np.empty(count)
    # At most about 8 MB per dense temporary; median also needs workspace.
    chunk = max(1, min(count, 1_000_000 // width))
    for first in range(0, count, chunk):
        sample = windows[starts[first:first+chunk]]
        center = np.median(sample, axis=1)
        scales[first:first+chunk] = np.median(abs(sample-center[:, None]), axis=1)/ndtri(.75)
    scales = np.r_[scales[0], scales, scales[-1]]
    unresolved = ~np.isfinite(scales) | (scales <= 64*np.finfo(float).eps*max(1., np.max(abs(y))))
    scales[unresolved] = global_sigma
    precision = weights/scales**2
    precision /= np.mean(precision)
    sigma = _noise_scale(x, y, precision)
    return precision, sigma, {'noise_model': 'Local MAD variance', 'noise_window_points': width,
                             'noise_global_fallback_points': int(np.sum(unresolved)),
                             'noise_global_sigma': global_sigma}


def _smooth_piece(x, y, weights, strength):
    span = float(x[-1] - x[0])
    u = (x - x[0]) / span
    weights = weights / np.mean(weights)
    center = float(np.average(y, weights=weights))
    y_scale = float(np.sqrt(np.average((y - center)**2, weights=weights)))
    linear, slope, intercept = _affine(x, y, weights)
    tolerance = 64 * np.finfo(float).eps * max(1., np.max(np.abs(y)))
    if np.max(np.abs(y - linear)) <= tolerance:
        coefficients = np.array([[0.], [0.], [slope], [slope * x[0] + intercept]])
        spline = PPoly(coefficients, [x[0], x[-1]], extrapolate=False)
        residual = float(np.sum(weights * (y - linear)**2))
        return spline, {'selection': 'Exactly affine response', 'noise_sigma_mpa': 0.,
                        'noise_status': 'Zero contrasts: no resolved noise allowance',
                        'noise_model': 'Exactly affine response', 'noise_window_points': 0,
                        'noise_global_fallback_points': 0, 'noise_global_sigma_mpa': 0.,
                        'noise_sigma_min_mpa': 0., 'noise_sigma_median_mpa': 0., 'noise_sigma_max_mpa': 0.,
                        'precision_weights': weights,
                        'residual_budget': 0., 'residual_sum_squares': residual,
                        'knot_count': 2, 'residual_rms': float(np.sqrt(residual / len(x))),
                        'residual_unweighted_rms': float(np.sqrt(np.mean((y-linear)**2)))}
    if not np.isfinite(y_scale) or y_scale <= 0:
        raise ValueError('Engineering stress has no finite normalization scale')
    normalized = (y - center) / y_scale
    weights, sigma, noise = _local_noise_precision(u, normalized, weights)
    budget = len(x) * (strength * sigma)**2
    # Unlike make_smoothing_spline, splrep squares its supplied weights.
    # A precision w therefore enters as sqrt(w). Fitting normalized measured
    # coordinates improves conditioning without changing sampling or units.
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', RuntimeWarning)
            representation, reported_residual, status, _ = splrep(
                u, normalized, w=np.sqrt(weights), k=3, s=budget, full_output=True)
    except RuntimeWarning as error:
        raise ValueError('Smoothing solver did not converge to the requested noise allowance') from error
    # FITPACK's public full_output status matters: some errors do not raise.
    # Its optimized knot search avoids the very high cost of the equivalent
    # Python make_splrep search on dense, nearly coincident strain readings.
    if status > 0 or not np.isfinite(reported_residual):
        raise ValueError('Smoothing solver did not converge to the requested noise allowance')
    base = BSpline(*representation, extrapolate=False)
    normalized_residual = float(np.sum(weights * (base(u) - normalized)**2))
    # SciPy's smoothing iteration targets the budget to relative tolerance
    # 0.001. Allow that numerical tolerance, but never accept a failed result
    # substantially outside the requested allowance as a successful fit.
    if (not np.isfinite(normalized_residual)
            or normalized_residual > 1.002 * budget + 1e-24 * len(x)):
        raise ValueError('Smoothing solver exceeded the requested noise allowance')
    piece = PPoly.from_spline(base, extrapolate=False)
    coefficients = piece.c.copy() * y_scale
    coefficients *= (1. / span) ** np.arange(len(coefficients) - 1, -1, -1)[:, None]
    coefficients[-1] += center
    physical_knots = x[0] + piece.x * span
    physical_knots[piece.x == 0.] = x[0]
    physical_knots[piece.x == 1.] = x[-1]
    physical = PPoly(coefficients, physical_knots, extrapolate=False)
    residual = float(np.sum(weights * (physical(x) - y)**2))
    local_noise = sigma*y_scale/np.sqrt(weights)
    status = ('Estimated locally' if sigma > 0. else
              'Zero contrasts: interpolating limit; noise unresolved')
    if noise['noise_global_fallback_points']:
        status += '; unresolved local estimates use the measured global scale'
    return physical, {'selection': 'Adaptive-knot noise-budget cubic spline',
                      'noise_sigma_mpa': sigma * y_scale,
                      'noise_status': status,
                      'noise_model': noise['noise_model'], 'noise_window_points': noise['noise_window_points'],
                      'noise_global_fallback_points': noise['noise_global_fallback_points'],
                      'noise_global_sigma_mpa': noise['noise_global_sigma']*y_scale,
                      'noise_sigma_min_mpa': float(np.min(local_noise)),
                      'noise_sigma_median_mpa': float(np.median(local_noise)),
                      'noise_sigma_max_mpa': float(np.max(local_noise)),
                      'precision_weights': weights,
                      'residual_budget': budget * y_scale**2,
                      'residual_sum_squares': residual,
                      'knot_count': len(np.unique(physical_knots)),
                      'residual_rms': float(np.sqrt(residual / len(x))),
                      'residual_unweighted_rms': float(np.sqrt(np.mean((physical(x)-y)**2)))}


def _linear_piece(x, y):
    slopes = np.diff(y) / np.diff(x)
    return PPoly(np.vstack((slopes, y[:-1])), x, extrapolate=False)


def _aggregate(x, y, weights):
    if np.any(np.diff(x) < 0):
        raise ValueError('Strain reverses within an acquisition segment; select its supported loading branch')
    unique, starts, counts = np.unique(x, return_index=True, return_counts=True)
    total = np.add.reduceat(weights, starts)
    mean = np.add.reduceat(weights * y, starts) / total
    return unique, mean, total, counts


def fit_engineering_curve(x_pct, y_mpa, *, smooth=True, smoothing_strength=1.1,
                          weights=None, segments=None, smoothing_method='spline',
                          sg_window_pct=.40, sg_poly_order=2,
                          spline_scale_pct=None, spline_adaptive=True):
    """Fit engineering stress with SG or a cubic smoothing spline.

    Application callers pass spline_scale_pct explicitly. It controls the
    physical strain scale, using strain-cell quadrature weights after duplicate
    aggregation. Duplicate means use baseline weights, but the smoother weights
    represented strain intervals, not acquisition density. Its analytic slope
    is reused unchanged. spline_adaptive enables the local overshoot guard.
    No noise estimate controls this path. Omitting spline_scale_pct retains
    the historical noise-budget API described below for reproducibility.


    x is engineering strain in percentage points; y is stress in MPa. weights
    are positive baseline relative precision (inverse variance), not inverse
    standard deviation; the historical noise-budget spline estimates local
    variance to adjust precision.
    SG instead uses equal weighting on its uniform strain grid.
    Duplicate x values in one segment use weighted mean stress and
    summed precision; raw arrays remain in the returned record unchanged.
    For the historical spline API, strength multiplies the estimated noise RMS: the residual budget is
    n*(strength*sigma)**2, with mean-one effective precision weights. Local
    contrast variance accounts for changes in noise along the curve. A zero
    estimated allowance gives an explicitly diagnosed cubic interpolation
    limit in smooth mode. It never substitutes a positive noise floor.

    ``segments`` optionally supplies one acquisition-segment label per reading.
    Label changes and nonfinite x/y readings break support. Each finite run
    must have nondecreasing x, and separate run domains must not overlap.
    The caller must identify acquisition gaps absent from the supplied arrays;
    a large strain spacing alone does not establish a missing acquisition.

    SG requires at least max(5, order+2) distinct measured locations; the
    spline requires five. Raw segments
    require two. Unsupported short segments remain in ``omitted_segments``.
    ``available``/``status`` describe mathematical support, independently of
    whether a supported tensile maximum or yield intersection exists.
    """
    x, y = np.array(x_pct, dtype=float, copy=True), np.array(y_mpa, dtype=float, copy=True)
    if x.ndim != 1 or y.ndim != 1 or x.shape != y.shape:
        raise ValueError('Engineering strain and stress must be aligned one-dimensional arrays')
    w = np.ones(len(x)) if weights is None else np.array(weights, dtype=float, copy=True)
    if w.shape != x.shape or not np.all(np.isfinite(w) & (w > 0)):
        raise ValueError('Fit weights must be finite, positive and aligned with the measurements')
    labels = np.zeros(len(x), dtype=int) if segments is None else np.asarray(segments)
    if labels.ndim != 1 or labels.shape != x.shape:
        raise ValueError('Acquisition-segment labels must align with the measurements')
    strength = float(smoothing_strength)
    if not np.isfinite(strength) or strength <= 0:
        raise ValueError('Smoothing strength must be finite and positive; use smooth=False for raw mode')
    if smoothing_method not in ('savgol', 'spline'):
        raise ValueError('Unknown stress smoothing method')
    if spline_scale_pct is not None and (not np.isfinite(spline_scale_pct) or spline_scale_pct < .05):
        raise ValueError('Spline strain scale must be at least 0.05 percentage points')
    if not isinstance(spline_adaptive, (bool, np.bool_)):
        raise ValueError('Spline sharp-peak protection must be true or false')
    if (not np.isfinite(sg_window_pct) or sg_window_pct <= 0 or isinstance(sg_poly_order, bool)
            or not isinstance(sg_poly_order, (int, np.integer)) or not 1 <= sg_poly_order <= 5):
        raise ValueError('SG needs a positive strain window and polynomial order 1–5')
    method = SG_FIT_METHOD if smoothing_method == 'savgol' else CURVE_FIT_METHOD
    if smoothing_method == 'spline' and spline_scale_pct is not None:
        method = SPLINE_SCALE_METHOD
    fit = {'method': method if smooth else 'Shared engineering-stress piecewise linear (v1)',
           'available': False, 'status': 'Unavailable', 'reason': '',
           'smooth': bool(smooth), 'smoothing_strength': strength,
           'smoothing_method': smoothing_method, 'sg_window_pct': sg_window_pct, 'sg_poly_order': sg_poly_order,
           'spline_scale_pct': spline_scale_pct, 'spline_adaptive': bool(spline_adaptive),
           'raw_x': x, 'raw_y': y, 'raw_weights': w, 'segments': [], 'support': [],
           'omitted_segments': [], 'duplicate_policy': 'Weighted mean within each acquisition segment',
           'x': np.array([]), 'y': np.array([]), 'slopes': np.array([]), 'spline': None,
           'noise_sigma_mpa': np.nan, 'residual_rms': np.nan}
    finite = np.isfinite(x) & np.isfinite(y)
    starts = []
    for index in np.flatnonzero(finite):
        if index == 0 or not finite[index - 1] or labels[index] != labels[index - 1]:
            starts.append([index, index + 1])
        else:
            starts[-1][1] = index + 1
    for first, stop in starts:
        try:
            xx, yy, ww, counts = _aggregate(x[first:stop], y[first:stop], w[first:stop])
            minimum = max(5, sg_poly_order+2) if smooth and smoothing_method == 'savgol' else (5 if smooth else 2)
            if len(xx) < minimum:
                raise ValueError(f'At least {minimum} distinct strain locations are required')
            if fit['support'] and xx[0] <= fit['support'][-1][1]:
                raise ValueError('Separate acquisition segments have overlapping strain domains')
            if smooth and smoothing_method == 'savgol':
                spline, diagnostics = _savgol_piece(xx, yy, ww, sg_window_pct, sg_poly_order)
            elif smooth and spline_scale_pct is not None:
                spline, diagnostics = _strain_scale_piece(xx, yy, spline_scale_pct, spline_adaptive)
            elif smooth:
                spline, diagnostics = _smooth_piece(xx, yy, ww, strength)
            else:
                spline, diagnostics = _linear_piece(xx, yy), {'selection': 'Raw piecewise linear',
                    'noise_sigma_mpa': np.nan, 'noise_status': 'Not estimated in raw mode',
                    'noise_model': 'Not estimated in raw mode', 'noise_window_points': 0,
                    'noise_global_fallback_points': 0, 'noise_global_sigma_mpa': np.nan,
                    'noise_sigma_min_mpa': np.nan, 'noise_sigma_median_mpa': np.nan, 'noise_sigma_max_mpa': np.nan,
                    'precision_weights': ww/np.mean(ww),
                    'residual_budget': 0., 'residual_sum_squares': 0.,
                    'knot_count': len(xx), 'residual_rms': 0., 'residual_unweighted_rms': 0.}
            piece = {'x': xx, 'measured_y': yy, 'weights': ww, 'counts': counts,
                     'spline': spline, 'domain': (float(xx[0]), float(xx[-1])),
                     'source_slice': (first, stop), **diagnostics}
            fit['segments'].append(piece)
            fit['support'].append(piece['domain'])
        except (ValueError, np.linalg.LinAlgError) as error:
            fit['omitted_segments'].append({'source_slice': (first, stop), 'reason': str(error)})
    if fit['segments']:
        fit['available'], fit['status'] = True, 'Available'
        fit['x'] = np.concatenate([piece['x'] for piece in fit['segments']])
        fit['y'], fit['slopes'] = evaluate_engineering_fit(fit, fit['x'])
        for piece in fit['segments']:
            piece['y'], piece['slopes'] = evaluate_engineering_fit(fit, piece['x'])
        if len(fit['segments']) == 1:
            fit['spline'] = fit['segments'][0]['spline']
            for name in ('noise_sigma_mpa', 'noise_status', 'residual_rms', 'residual_budget',
                         'residual_sum_squares', 'knot_count', 'selection', 'noise_model',
                         'noise_window_points', 'noise_global_fallback_points', 'noise_global_sigma_mpa',
                         'noise_sigma_min_mpa', 'noise_sigma_median_mpa', 'noise_sigma_max_mpa',
                         'residual_unweighted_rms'):
                fit[name] = fit['segments'][0][name]
        if fit['omitted_segments']:
            fit['reason'] = 'Some acquisition segments lack usable fit support'
    else:
        fit['reason'] = '; '.join(item['reason'] for item in fit['omitted_segments']) or 'No finite measured segment'
    return fit


def piece_slope_polynomial(piece):
    """The chosen method's slope: SG estimates or the spline's derivative."""
    return piece['slope_curve'] if 'slope_curve' in piece else piece['spline'].derivative()


def evaluate_engineering_fit(fit, x_pct):
    """Return (MPa, MPa/percentage-point), with NaN outside measured support.

    At a raw linear corner, stress remains defined but the derivative is NaN
    unless adjacent slopes agree to roundoff. Endpoints use inward one-sided
    slopes. No zero derivative is manufactured at a raw corner maximum.
    """
    x = np.asarray(x_pct, dtype=float)
    values, slopes = np.full(x.shape, np.nan), np.full(x.shape, np.nan)
    for piece in fit.get('segments', ()):
        lo, hi = piece['domain']
        mask = np.isfinite(x) & (x >= lo) & (x <= hi)
        values[mask] = piece['spline'](x[mask])
        slopes[mask] = piece_slope_polynomial(piece)(x[mask])
        if not fit.get('smooth', True):
            raw_slopes = np.diff(piece['measured_y']) / np.diff(piece['x'])
            corners = piece['x'][1:-1][~np.isclose(raw_slopes[:-1], raw_slopes[1:],
                                                  rtol=64 * np.finfo(float).eps, atol=0.)]
            slopes[np.isin(x, corners)] = np.nan
    slopes[np.isin(x, fit.get('derivative_breaks', ()))] = np.nan
    return values, slopes


def engineering_fit_roots(fit, offset_slope=0., offset_intercept=0., derivative=False):
    """Isolated roots of stress-minus-line, or the shared slope-minus-line.

    SG slope roots use linear interpolation between local-polynomial slope
    estimates. Spline slope roots use its analytic derivative.

    Only supported roots are returned. Zero intervals have no isolated root;
    raw derivative jumps at corners are not roots. The caller determines root
    direction and whether an interior maximum has the required support.
    """
    slope, intercept = float(offset_slope), float(offset_intercept)
    if not np.isfinite(slope) or not np.isfinite(intercept):
        raise ValueError('Root comparison line must have finite coefficients')
    roots = []
    for piece in fit.get('segments', ()):
        polynomial = piece_slope_polynomial(piece) if derivative else piece['spline']
        coefficients = np.zeros((max(2, len(polynomial.c)), polynomial.c.shape[1]))
        coefficients[-len(polynomial.c):] = polynomial.c
        coefficients[-2] -= slope
        coefficients[-1] -= slope * polynomial.x[:-1] + intercept
        difference = PPoly(coefficients, polynomial.x, extrapolate=False)
        candidates = difference.roots(discontinuity=False, extrapolate=False)
        lo, hi = piece['domain']
        candidates = candidates[np.isfinite(candidates) & (candidates >= lo) & (candidates <= hi)]
        flat = np.all(coefficients == 0., axis=0) & (np.diff(polynomial.x) > 0)
        for a, b in zip(polynomial.x[:-1][flat], polynomial.x[1:][flat]):
            candidates = candidates[(candidates < a) | (candidates > b)]
        if derivative and not fit.get('smooth', True):
            _, rates = evaluate_engineering_fit(fit, candidates)
            candidates = candidates[np.isfinite(rates)]
        roots.extend(candidates)
    roots = np.sort(np.asarray(roots, dtype=float))
    if len(roots) > 1:
        tolerance = 64 * np.finfo(float).eps * max(1., np.max(np.abs(roots)))
        roots = roots[np.r_[True, np.diff(roots) > tolerance]]
    return roots
