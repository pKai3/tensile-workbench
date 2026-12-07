"""Considère diagnostic of the measured pre-peak landmark mean."""
from collections import Counter
from textwrap import fill

import numpy as np

from tensile_order import ordered_groups
from tensile_selection import record_mode
from tensile_properties import specimen_uts
from tensile_uts import evaluate_uts_fit

FAMILY = 'work_hardening_considere'
SPECIMEN_FAMILY = 'work_hardening_considere_specimen'
REPRESENTATIVE_FAMILY = 'work_hardening_considere_representative'
OVERLAY_FAMILY = 'work_hardening_considere_overlay'
SPECIMEN_LABEL = 'Specimens by group'
OVERLAY_LABEL = 'All specimens overlaid'
FAMILIES = (FAMILY, SPECIMEN_FAMILY, REPRESENTATIVE_FAMILY, OVERLAY_FAMILY)
LAYOUTS = (('Full range', 'full'), ('Necking region only', 'necking'), ('Full range with necking inset', 'inset'),
           ('Full range + near UTS (side by side)', 'side_by_side'))
LAYOUT_LABELS = {key: label for label, key in LAYOUTS}
NECKING_DEFAULTS = {
    'considere_necking_auto': True, 'considere_necking_min': 4.0, 'considere_necking_max': 8.0,
}
DETAIL_INK = '#566473'
METRICS = (
    ('group', 'Group'), ('modulus_gpa', 'E (GPa)'), ('uts_strain', 'True strain at UTS (%)'),
    ('uts_stress', 'True stress at UTS (MPa)'), ('uts_rate', 'Hardening at UTS (MPa)'),
    ('uts_residual', 'Residual at UTS (MPa)'), ('intersection', 'Predicted necking strain (%)'),
    ('derivative_mae', 'Median derivative difference (MPa)'), ('status', 'Status'),
)


def selected_layouts(state):
    """Preserve the earlier single layout when reading a saved analysis."""
    saved = state.get('considere_layouts', (state.get('considere_layout', 'full'),))
    if not isinstance(saved, (list, tuple)) or not saved or any(
            not isinstance(key, str) or key not in LAYOUT_LABELS for key in saved):
        raise ValueError('Choose at least one valid Considère layout.')
    return tuple(key for key in LAYOUT_LABELS if key in saved)


def first_necking_crossing(x, residual):
    """First observed loss of stability; never bridge a gap or infer a crossing."""
    for left, right, a, b in zip(x[:-1], x[1:], residual[:-1], residual[1:]):
        if np.isfinite(a) and np.isfinite(b) and a > 0 >= b:
            return float(left + (right - left) * a / (a - b))
    return None


def matched_fit_result(fit, end, modulus, *, loading, points=800, min_plastic=0.):
    """Use the specimen's preprocessing fit for both traces without shifting it."""
    start = max(0., float(fit['curve'][0][0]))
    if not start < end:
        return None
    eng = np.linspace(start, end, max(int(points), 2))
    # Include a sample inside the local peak segment so the display resolves the crossing.
    before = (max(start, fit['peak_polynomial'][0]) + end) / 2
    eng = np.unique(np.append(eng, before))
    engineering, slope = evaluate_uts_fit(fit, eng)
    factor = 1 + eng / 100
    strain = np.log1p(eng / 100)
    stress = factor * engineering
    residual = factor**2 * (100*slope)
    rate = stress + residual
    if residual[-1] != 0.:
        raise ValueError('The preprocessing fit is not stationary at Calc UTS.')
    if min_plastic:
        rate[:-1] = np.where((strain-stress/modulus)[:-1]*100 >= min_plastic, rate[:-1], np.nan)
    numeric = np.gradient(stress, strain)
    delta = np.abs(rate[1:-1] - numeric[1:-1])
    derivative_mae = float(np.median(delta[np.isfinite(delta)])) if np.isfinite(delta).any() else None
    x = strain*100
    loading_x, loading_y = map(np.asarray, loading)
    early = np.isfinite(loading_x) & np.isfinite(loading_y) & (loading_x > -100) & (loading_x < start)
    prefix, indices = np.unique(loading_x[early], return_index=True)
    prefix_true = 100 * np.log1p(prefix/100)
    keep = prefix_true < x[0]
    x = np.r_[prefix_true[keep], x]
    stress = np.r_[(loading_y[early][indices] * (1 + prefix/100))[keep], stress]
    rate = np.r_[np.full(np.count_nonzero(keep), np.nan), rate]
    return {'strain': x, 'stress': stress, 'rate': rate, 'modulus_gpa': modulus / 1000,
            'uts_strain': float(x[-1]), 'uts_stress': float(stress[-1]), 'uts_rate': float(rate[-1]),
            'uts_residual': float(residual[-1]), 'intersection': float(x[-1]), 'derivative_mae': derivative_mae,
            'status': 'Calc UTS crossing'}


def compute_considere(engine, landmark, *, youngs_modulus_mpa, **settings):
    """Combine the unsmoothed landmark stress with its smoothed plastic derivative.

    Evaluate both on one total-strain grid. The corresponding plastic query is
    based on the original stress curve, not the filtered stress used to obtain
    its derivative. Keep the stress curve even where hardening is unavailable.
    """
    if landmark is None:
        return None
    E = youngs_modulus_mpa
    end = float(landmark['knots'][2])
    peak = float(landmark['mean_uts'])
    if not np.isfinite(E) or E <= 0:
        raise ValueError('The work-hardening elastic modulus must be positive and finite.')
    if not np.isfinite(end) or not np.isfinite(peak) or end <= -100:
        return None
    if 'uts_fit' in landmark:
        return matched_fit_result(landmark['uts_fit'], end, E, loading=(landmark['x'], landmark['y']),
            points=settings.get('num_points', 800), min_plastic=settings.get('min_plastic_strain_percent', 0.))
    eng, stress_eng = np.asarray(landmark['x']), np.asarray(landmark['y'])
    valid = np.isfinite(eng) & np.isfinite(stress_eng) & (eng > -100) & (eng < end)
    eng, indices = np.unique(eng[valid], return_index=True)
    strain = np.log1p(np.append(eng, end) / 100)
    stress = np.append(stress_eng[valid][indices], peak) * (1 + np.append(eng, end) / 100)
    if len(strain) < 2:
        return None

    wh = engine.compute_landmark_work_hardening_curve(landmark, youngs_modulus_mpa=E, **settings)
    plastic = strain - stress / E
    # Add the hardening grid knots on every overlapping segment. On each
    # segment plastic strain and true stress are linear in total true strain.
    # This makes crossings of the interpolated curves resolvable without
    # depending on the landmark grid density or extrapolating at UTS.
    knots = [strain]
    if wh is not None:
        wh_p, theta_p, _ = wh
        wh_p = np.asarray(wh_p) / 100
        theta_p = np.asarray(theta_p)
        denominator = 1 + theta_p / E
        theta = np.divide(theta_p, denominator, out=np.full_like(theta_p, np.nan, dtype=float),
                          where=np.isfinite(theta_p) & (denominator > 0))
        for j, (p0, p1) in enumerate(zip(plastic[:-1], plastic[1:])):
            if p0 == p1:
                continue
            low, high = sorted((p0, p1))
            inner = wh_p[wh_p.searchsorted(low, 'right'):wh_p.searchsorted(high, 'left')]
            if len(inner):
                f = (inner - p0) / (p1 - p0)
                knots.append(strain[j] + f * (strain[j + 1] - strain[j]))
    x = np.unique(np.concatenate(knots))
    sigma = np.interp(x, strain, stress)
    rate = np.full_like(x, np.nan)
    derivative_mae = None
    if wh is not None:
        # Both transforms are dimensionless; the only percent conversion is
        # the supplied WH grid above and the display grid at the end.
        p = x - sigma / E
        # Ignore only floating-point roundoff at exact endpoints.
        tol = 8 * np.finfo(float).eps
        p = np.where(np.abs(p - wh_p[0]) <= tol, wh_p[0], p)
        p = np.where(np.abs(p - wh_p[-1]) <= tol, wh_p[-1], p)
        rate = np.interp(p, wh_p, theta, left=np.nan, right=np.nan)
        # Match the WH peak guard, which stops at the first maximum engineering
        # stress (in sorted loading order), even if alignment overshoots UTS.
        prepeak_eng = stress_eng[valid][indices]
        i_peak = np.argmax(np.append(prepeak_eng, peak))
        if not landmark.get('calc_uts_endpoint'):
            rate[x > strain[i_peak]] = np.nan
        # Numerical check on the original total true stress curve, excluding
        # endpoints; this is a diagnostic, not a replacement for smoothing.
        rate_at_input = rate[np.searchsorted(x, strain)]
        numeric = np.gradient(stress, strain)
        overlap = np.isfinite(rate_at_input[1:-1]) & np.isfinite(numeric[1:-1])
        if overlap.any():
            derivative_mae = float(np.median(np.abs(rate_at_input[1:-1][overlap] - numeric[1:-1][overlap])))
    residual = rate - sigma
    x *= 100
    intersection = first_necking_crossing(x, residual)
    have_rate = bool(np.isfinite(rate).any())
    at_uts = bool(np.isfinite(rate[-1]))
    status = ('Hardening unavailable' if not have_rate else
              'Hardening does not reach UTS' if not at_uts else
              'No descending crossing in overlap' if intersection is None else 'Crossing observed')
    return {'strain': x, 'stress': sigma, 'rate': rate,
            'modulus_gpa': E / 1000, 'uts_strain': float(x[-1]), 'uts_stress': float(sigma[-1]),
            'uts_rate': float(rate[-1]) if at_uts else None,
            'uts_residual': float(residual[-1]) if at_uts else None,
            'intersection': intersection, 'derivative_mae': derivative_mae, 'status': status}


def prepeak_specimen_curve(engine, record, *, include_fit=False):
    x, y = engine.uniform_curve(record)
    if len(x) > 1:
        i = len(x) - 1
        result = {'x': x, 'y': y, 'knots': (None, None, x[i]), 'mean_uts': y[i],
                  'calc_uts_endpoint': True}
        if include_fit:
            result['uts_fit'] = specimen_uts(record, include_curve=True)
            return result
        acquisition = record.get('_measured_record', record).get('_acquisition', {})
        if record_mode(record) != 'after_uts' and 'strain' in acquisition and 'stress' in acquisition:
            first = specimen_uts(record)['bracket'][1]
            tail_x = np.asarray(acquisition['strain'])[first:]
            tail_y = np.asarray(acquisition['stress'])[first:]
            # A clear load drop is not useful derivative support. Nor is
            # post-peak data marked unusable by the specimen selection.
            drop = np.flatnonzero(np.isfinite(tail_y) & (tail_y < .90 * y[i]))
            stop = int(drop[0]) if len(drop) else len(tail_y)
            endpoint = engine.fracture_endpoint(record)
            if np.isfinite(endpoint.get('row_before', np.nan)):
                stop = min(stop, max(0, int(endpoint['row_before']) - first))
            if stop:
                result['derivative_support'] = tail_x[:stop], tail_y[:stop]
        return result
    return None


def specimen_models(engine, records, group_label, swatches):
    """Prepare each included specimen's original loading branch, not its aligned shape."""
    models, colors = {}, {}
    for index, (record, label) in enumerate(zip(records, engine.scatter_specimen_labels(records))):
        key = record['specimen_id']
        models[key] = {'label': label, 'sample_group': group_label,
                       'landmark': prepeak_specimen_curve(engine, record, include_fit=True)}
        colors[key] = swatches[index % len(swatches)]
    return models, colors


def uts_marker(ax, x, y, color, *, size=6, alpha=1, zorder=3, samples=()):
    """Landmark marker with optional sample SD, not uncertainty on the mean."""
    if len(samples) >= 2:
        x_sd, y_sd = np.std(samples, axis=0, ddof=1)
        yerr = y_sd if ax.get_yscale() != 'log' or y-y_sd > 0 else [[0.], [y_sd]]
        return ax.errorbar([x], [y], xerr=x_sd, yerr=yerr, fmt='^', color=color, ms=size,
                           alpha=alpha, zorder=zorder, capsize=3, elinewidth=1).lines[0]
    marker, = ax.plot(x, y, '^', color=color, ms=size, alpha=alpha, zorder=zorder)
    return marker


def plot_response(ax, group, label, result, color, *, overlay=False, legend=None, uts_samples=()):
    solid, = ax.plot(result['strain'], result['stress'], color=color, lw=.95 if overlay else 1.8,
                     alpha=.72 if overlay else 1, label=label if legend is None else legend,
                     zorder=3 if overlay else 2)
    dashed, = ax.plot(result['strain'], result['rate'], color=color, lw=.85 if overlay else 1.6,
                      alpha=.50 if overlay else 1, ls='--')
    peak_marker = uts_marker(ax, result['uts_strain'], result['uts_stress'], color,
                             size=3.3 if overlay else 6, zorder=4 if overlay else 2, samples=uts_samples)
    for artist, quantity in ((solid, 'True stress'), (dashed, 'Hardening rate'), (peak_marker, 'Calc UTS landmark')):
        artist._tensile_group = group
        artist._tensile_series_key = group
        artist._tensile_hover_label = f'{label} · {quantity}'


def automatic_necking_window(data):
    """Frame all measured UTS strains, with room for the approach to necking."""
    peaks = [float(curve['uts_strain']) for curve in data.values()]
    earliest, latest = min(peaks), max(peaks)
    centre = float(np.median(peaks))
    data_start = min(float(curve['strain'][0]) for curve in data.values())
    before = max(.5, centre * .28)
    after = max(.25, centre * .08)
    return (max(data_start, earliest - before), latest + after)


def window_y_limits(data, window, *, log_y=False):
    left, right = window
    visible = []
    for curve in data.values():
        x = curve['strain']
        inside = (x >= left) & (x <= right)
        for series in (curve['stress'], curve['rate']):
            # Include the line at the window edges for y-autoscaling,
            # without changing the plotted or exported arrays.
            visible.extend(series[inside & np.isfinite(series)])
            edges = np.interp(window, x, series, left=np.nan, right=np.nan)
            visible.extend(edges[np.isfinite(edges)])
    if log_y:
        visible = [value for value in visible if value > 0]
    if visible:
        lo, hi = min(visible), max(visible)
        if log_y:
            lo, hi = np.log10([lo, hi])
            pad = max(.025, (hi - lo) * .08)
            return 10**(lo-pad), 10**(hi+pad)
        pad = max(25, (hi - lo) * .08)
        return lo - pad, hi + pad
    return None


def fit_window(ax, data, window):
    ax.set_xlim(window)
    if (limits := window_y_limits(data, window, log_y=ax.get_yscale() == 'log')) is not None:
        ax.set_ylim(limits)
    else:
        ax.text(.5, .5, 'No data in the displayed strain window', transform=ax.transAxes, ha='center')


def detail_bounds(inset_x, inset_y, overview_x, overview_y):
    """Match the inset strain bounds, with padding only in stress."""
    left, right = inset_x
    bottom, top = max(inset_y[0], overview_y[0]), min(inset_y[1], overview_y[1])
    if max(left, overview_x[0]) >= min(right, overview_x[1]) or bottom >= top:
        return None
    dy = (overview_y[1] - overview_y[0]) * .055
    return left, max(bottom - dy, overview_y[0]), right, min(top + dy, overview_y[1])


def inset_geometry(curves, overview_x, overview_y, aspect, *, log_y=False):
    """Anchor the frame with an equal physical gap; fit it around visible curves."""
    gap_y = .105
    gap_x = gap_y / aspect
    right, top = 1 - gap_x, 1 - gap_y
    # Test actual segments (including those crossing the frame between samples).
    left_x, left_y, right_x, right_y = [], [], [], []
    for x, y in curves:
        x = (np.asarray(x, dtype=float) - overview_x[0]) / (overview_x[1] - overview_x[0])
        y = np.asarray(y, dtype=float)
        if log_y:
            with np.errstate(invalid='ignore', divide='ignore'):
                y = np.log10(y)
        y = (y - overview_y[0]) / (overview_y[1] - overview_y[0])
        if len(x) == 1:
            x, y = np.repeat(x, 2), np.repeat(y, 2)  # UTS marker.
        left_x.extend(x[:-1])
        left_y.extend(y[:-1])
        right_x.extend(x[1:])
        right_y.extend(y[1:])
    x0, y0, x1, y1 = map(np.asarray, (left_x, left_y, right_x, right_y))
    finite = np.isfinite(x0) & np.isfinite(y0) & np.isfinite(x1) & np.isfinite(y1)
    dx = x1 - x0

    def overlap(width, height):
        left, bottom = right - width - .012, top - height - .025
        stop = right + .012
        with np.errstate(divide='ignore', invalid='ignore'):
            t0, t1 = (left-x0)/dx, (stop-x0)/dx
        low, high = np.maximum(0, np.minimum(t0, t1)), np.minimum(1, np.maximum(t0, t1))
        vertical = dx == 0
        low, high = np.where(vertical, 0, low), np.where(vertical, 1, high)
        ya, yb = y0 + (y1-y0)*low, y0 + (y1-y0)*high
        collision = (finite & (low <= high) & (~vertical | ((x0 >= left) & (x0 <= stop)))
                     & (np.maximum(ya, yb) >= bottom) & (np.minimum(ya, yb) <= top+.025))
        return np.count_nonzero(collision)

    candidates = [(w, h) for w in (.58, .53, .49, .45, .40, .35, .31) for h in (.54, .49, .44, .39, .34, .29, .24)]
    candidates.sort(key=lambda size: -size[0]*size[1])
    best = candidates[0]
    count = float('inf')
    for candidate in candidates:
        occupied = overlap(*candidate)
        if occupied < count:
            best, count = candidate, occupied
        if not count:
            break
    fw, fh = best
    fx, fy = right - fw, top - fh
    # Tick labels sit inside the outer perimeter, but outside the inner axes.
    inner = (fx + .075, fy + .065, fw - .09, fh - .085)
    return (fx, fy, fw, fh), inner


def draw_detail_callout(ax, inset, frame):
    from matplotlib.patches import ConnectionPatch, Rectangle

    fx, fy, fw, fh = frame
    ax.add_artist(Rectangle((fx, fy), fw, fh, transform=ax.transAxes, facecolor='white',
                            edgecolor=DETAIL_INK, linewidth=1, zorder=5.5))
    log_y = ax.get_yscale() == 'log'
    scale = np.log10 if log_y else lambda limits: limits
    bounds = detail_bounds(inset.get_xlim(), scale(inset.get_ylim()), ax.get_xlim(), scale(ax.get_ylim()))
    if bounds is None:
        return
    left, bottom, right, top = bounds
    if log_y:
        bottom, top = 10**bottom, 10**top
    ax.add_artist(Rectangle((left, bottom), right-left, top-bottom, fill=False, edgecolor=DETAIL_INK,
                           linewidth=.8, linestyle=(0, (4, 3)), zorder=2.3))
    for x, frame_x in ((left, fx), (right, fx+fw)):
        ax.add_artist(ConnectionPatch((x, top), (frame_x, fy), 'data', 'axes fraction', axesA=ax, axesB=ax,
                                      color=DETAIL_INK, linewidth=.65, linestyle=(0, (4, 3)), zorder=1.8))


def render_considere(engine, models, *, title, region, color_map, name_overrides=None, group_order=(),
                     specimen_group=None, overlay=False, display_min=0.0, display_max=0.0, necking_window=None,
                     overview_ylim=None, necking_ylim=None, overview_min_auto=None,
                     youngs_modulus_mpa, youngs_modulus_overrides=None, min_plastic_strain_percent,
                     num_points, wh_filter_settings, specimen_overlay=None, show_specimens=False,
                     show_specimen_stress=False, log_y=False, uts_error_bars=False, wh_filter_overrides=None):
    side_by_side = region == 'side_by_side'
    if side_by_side:
        fig, (ax, detail) = engine.plt.subplots(ncols=2, figsize=(12, 6.8),
            gridspec_kw={'width_ratios': (1.55, 1)})
    else:
        fig, ax = engine.plt.subplots(figsize=engine.PLOT_FIGSIZE)
    rows, data, faint, samples_by_group = [], {}, {}, {}
    if log_y:
        ax.set_yscale('log', nonpositive='mask')
    is_specimen = specimen_group is not None or overlay
    for group in ordered_groups(sorted(models), group_order):
        model = models[group]
        label = model.get('label') or engine.get_display_name(group, name_overrides or {})
        identity = {'group': model.get('sample_group', label)}
        if is_specimen:
            identity['specimen'] = label
        elif model.get('representative') is not None:
            identity['specimen'] = model['representative']
        source_group = model.get('overlay_group') or specimen_group or group
        E = (youngs_modulus_overrides or {}).get(source_group, youngs_modulus_mpa)
        filters = (wh_filter_overrides or {}).get(source_group, wh_filter_settings)
        result = compute_considere(engine, model.get('landmark'), youngs_modulus_mpa=E,
            min_plastic_strain_percent=min_plastic_strain_percent, num_points=num_points,
            **filters)
        if result is None:
            rows.append({**identity, 'modulus_gpa': E / 1000, 'status':
                         model.get('landmark_diagnostic') or 'Pre-UTS curve unavailable'})
            continue
        specimen = identity.get('specimen')
        data[group] = {**result, 'export_label': f"{identity['group'] if is_specimen else group} · {specimen}" if specimen else group,
                       'specimen_id': model.get('representative_id', group if is_specimen else None)}
        rows.append({**{key: result[key] for key, _ in METRICS if key != 'group'}, **identity})
    if not data:
        engine.plt.close(fig)
        detail = '; '.join(f"{row.get('specimen', row['group'])}: {row['status']}" for row in rows)
        raise ValueError('No usable pre-UTS curves.' + (' ' + detail if detail else ''))
    for key, item in (specimen_overlay or {}).items():
        group = item['overlay_group']
        if group not in data:
            continue
        filters = (wh_filter_overrides or {}).get(group, wh_filter_settings)
        result = compute_considere(engine, item['landmark'], youngs_modulus_mpa=1000*data[group]['modulus_gpa'],
            min_plastic_strain_percent=min_plastic_strain_percent, num_points=num_points, **filters)
        if result is not None and uts_error_bars:
            samples_by_group.setdefault(group, []).append((result['uts_strain'], result['uts_stress']))
        if result is not None and show_specimens:
            faint[key] = {**result, 'export_label': f"{item['sample_group']} · {item['label']}", 'specimen_id': key}
    axis_data = {**data, **{key: {**item, 'stress': item['stress'] if show_specimen_stress else
                                 np.full_like(item['stress'], np.nan)} for key, item in faint.items()}}
    def visible_rate(values):
        return np.where(values > 0, values, np.nan) if log_y else values

    counts = Counter(models[key]['overlay_group'] for key in data) if overlay else {}
    def draw_curves(axis):
        for key, result in faint.items():
            item = specimen_overlay[key]
            group, label = item['overlay_group'], result['export_label']
            color = color_map[group]
            rates, = axis.plot(result['strain'], visible_rate(result['rate']), '--', color=color,
                               lw=.7, alpha=.20, zorder=1.5)
            artists = [(rates, 'Hardening rate')]
            if show_specimen_stress:
                stress, = axis.plot(result['strain'], visible_rate(result['stress']), color=color,
                                    lw=.7, alpha=.20, zorder=1.5)
                artists.append((stress, 'True stress'))
            marker, = axis.plot(result['uts_strain'], result['uts_stress'], '^', color=color,
                                ms=3.7, alpha=.40, zorder=1.7)
            artists.append((marker, 'Calc UTS'))
            for line, kind in artists:
                line._tensile_series_key = group
                line._tensile_hover_label = f'{label} · {kind}'
        seen = set()
        for key, result in data.items():
            model = models[key]
            if log_y:
                result = {**result, 'stress': visible_rate(result['stress']), 'rate': visible_rate(result['rate'])}
            label = model.get('label') or engine.get_display_name(key, name_overrides or {})
            if overlay:
                group = model['overlay_group']
                display_group = model['sample_group']
                legend = f'{display_group} (n={counts[group]})' if group not in seen else '_nolegend_'
                seen.add(group)
                plot_response(axis, group, f'{display_group} · {label}', result,
                              color_map[key], overlay=True, legend=legend)
            else:
                plot_response(axis, key, label, result, color_map[key], uts_samples=samples_by_group.get(key, ()))
    draw_curves(ax)
    fig._considere_auto_base = (ax.get_xlim(), ax.get_ylim())
    detail_window = (necking_window if necking_window is not None else automatic_necking_window(axis_data)) if region != 'full' else None
    if side_by_side and necking_window is None:
        peaks = [curve['uts_strain'] for curve in axis_data.values()]
        detail_window = (max(min(c['strain'][0] for c in axis_data.values()),
                             min(peaks) - max(.4, .062 * float(np.median(peaks)))), max(peaks) + .1)
    window = detail_window if region == 'necking' else None
    if region != 'necking':
        left, right = ax.get_xlim()
        min_is_auto = display_min <= 0 if overview_min_auto is None else overview_min_auto
        if not min_is_auto:
            left = display_min
        if display_max > 0:
            right = display_max
        if not min_is_auto or display_max > 0:
            window = (left, right if right > left else left + 1)
    if window is not None:
        fit_window(ax, axis_data, window)
    def apply_y_limits(axis, limits):
        if limits is None:
            return
        if log_y:
            lo, hi = limits
            if hi <= 0:
                raise ValueError('Set a positive Y-axis maximum for log scale.')
            if lo <= 0:
                lo = min(axis.get_ylim()[0], hi/10)
            limits = lo, hi
        axis.set_ylim(limits)
    apply_y_limits(ax, necking_ylim if region == 'necking' else overview_ylim)
    ax.set(xlabel='Total true strain (%)', ylabel='Stress and hardening rate (MPa)')
    if side_by_side:
        fig._tensile_plot_title = title
        fig.suptitle(title, y=.975)
        ax.set_title('A   Full strain range', pad=10)
    else:
        ax.set_title(title, pad=32 if (faint or any(len(points) >= 2 for points in samples_by_group.values())) else 22)
    caption = 'Solid: true stress   ·   Dashed: hardening   ·   ▲: Calc UTS'
    extra_caption = []
    if faint:
        extra_caption.append('Faint: individual specimens')
    if any(len(points) >= 2 for points in samples_by_group.values()):
        extra_caption.append('UTS bars: ±1 specimen SD')
    if extra_caption:
        caption += '\n' + '   ·   '.join(extra_caption)
    if side_by_side:
        fig.text(.085, .90, caption.replace('\n', '   ·   '), fontsize=9, va='bottom')
        if not is_specimen and not any(m.get('representative') for m in models.values()):
            fig.text(.085, .865, 'Stage-aligned group curves · group intersections are not forced to Calc UTS',
                     fontsize=9, va='bottom')
    else:
        ax.text(0, 1.015, caption, transform=ax.transAxes, fontsize=9, va='bottom')
    handles, labels = ax.get_legend_handles_labels()
    if side_by_side:
        fig.legend(handles, [' '.join(label.splitlines()) for label in labels],
                   loc='lower center', bbox_to_anchor=(.5, .02), ncol=2, frameon=False)
    elif specimen_group is None:
        from matplotlib import rcParams
        from matplotlib.font_manager import FontProperties
        from matplotlib.textpath import TextPath
        labels = [' '.join(label.splitlines()) for label in labels]
        columns = max(1, (len(labels) + 1) // 2)
        font = FontProperties(size=rcParams['legend.fontsize'])
        size = font.get_size_in_points()
        widths = [TextPath((0, 0), label, prop=font).get_extents().width for label in labels]
        point_width = fig.get_figwidth() * 72 * .86
        widths_by_column = [max(chunk) for chunk in np.array_split(widths, columns)]
        if sum(widths_by_column) + size * (3.8 * columns - 1) > point_width:
            # Keep the standard font readable even for unusually long labels.
            available = (point_width / columns) - size * 3.8
            labels = [fill(label, width=max(12, int(available / max(size*.35, width/max(len(label), 1)))))
                      if width > available else label for label, width in zip(labels, widths)]
        ax.legend(handles, labels, loc='upper left', bbox_to_anchor=(0, -.15, 1, 0),
                  mode='expand', ncol=columns, columnspacing=1, borderaxespad=.25)
    else:
        ax.legend(handles, [fill(label, width=39) for label in labels],
                  loc='upper center', bbox_to_anchor=(.5, -.15),
                  ncol=min(2, len(labels)))
    ax.grid(True, linestyle='--', alpha=.4)
    if side_by_side:
        if log_y:
            detail.set_yscale('log', nonpositive='mask')
        draw_curves(detail)
        fit_window(detail, axis_data, detail_window)
        apply_y_limits(detail, necking_ylim)
        detail.set(xlabel='Total true strain (%)')
        detail.set_title('B   Near UTS', pad=10)
        detail.grid(True, linestyle='--', alpha=.4)
        fig.subplots_adjust(left=.085, right=.98, bottom=.19, top=.80, wspace=.24)
        fig._considere_side_by_side = True
    else:
        fig.tight_layout()
    if region == 'inset':
        box = ax.get_position()
        aspect = box.width * fig.get_figwidth() / (box.height * fig.get_figheight())
        caps = {id(line) for container in ax.containers for line in container.lines[1]}
        curves = ((line.get_xdata(), line.get_ydata()) for line in ax.lines if id(line) not in caps)
        overview_bounds = np.log10(ax.get_ylim()) if log_y else ax.get_ylim()
        frame, positions = inset_geometry(curves, ax.get_xlim(), overview_bounds, aspect, log_y=log_y)
        inset = ax.inset_axes(positions, zorder=6, facecolor='white')
        if log_y:
            inset.set_yscale('log', nonpositive='mask')
        draw_curves(inset)
        fit_window(inset, axis_data, detail_window)
        apply_y_limits(inset, necking_ylim)
        inset.set(xlabel='Total true strain (%)', ylabel='Stress and hardening rate (MPa)')
        inset.xaxis.label.set_visible(False)
        inset.yaxis.label.set_visible(False)
        for spine in inset.spines.values():
            spine.set(color=DETAIL_INK, linewidth=.8)
        draw_detail_callout(ax, inset, frame)
        inset.locator_params(axis='x', nbins=5)
        inset.tick_params(labelsize=7, length=2)
        if not log_y:
            inset.locator_params(axis='y', nbins=4)
        inset.grid(True, linestyle='--', alpha=.4)
        fig._considere_inset = inset
    fig._considere_rows, fig._considere_data = rows, data
    fig._considere_specimen_context = faint
    fig._considere_specimen_stress = show_specimen_stress
    fig._considere_axis_data = axis_data
    fig._considere_is_specimen = is_specimen
    fig._considere_is_overlay = overlay
    fig._considere_window = detail_window
    return fig


def metric_columns(by_specimen=False):
    return (METRICS[0], ('specimen', 'Specimen'), *METRICS[1:]) if by_specimen else METRICS
