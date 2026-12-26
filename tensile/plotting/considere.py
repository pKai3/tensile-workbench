"""Considère diagnostics from shared specimen and chosen-mean engineering fits."""
from collections import Counter
from textwrap import fill

import numpy as np

from tensile.storage.order import ordered_groups
from tensile.analysis.properties import specimen_uts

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
    ('uts_residual', 'Residual at UTS (MPa)'), ('intersection', 'Considère crossing true strain (%)'),
    ('derivative_mae', 'Slope vs display finite difference (MPa)'), ('status', 'Status'),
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


def matched_fit_result(fit, end, modulus, *, loading=None, points=800, min_plastic=0., engine=None):
    """Use one engineering fit for both true stress and total-strain hardening."""
    if engine is None:
        import tensile.analysis.core as engine
    response = engine.fitted_true_response(fit, youngs_modulus_mpa=modulus,
        num_points=points, min_plastic_strain_percent=min_plastic, end=end)
    if response is None:
        return None
    x, stress = response['strain'], response['stress']
    rate = np.where(response['plastic_strain_unmasked'] >= min_plastic, response['rate'], np.nan)
    numeric = np.gradient(stress, x / 100)
    delta = np.abs(rate[1:-1] - numeric[1:-1])
    derivative_mae = float(np.median(delta[np.isfinite(delta)])) if np.isfinite(delta).any() else None
    resolved = response['resolved_uts']
    at_uts = bool(resolved and np.isfinite(rate[-1]))
    residual = float(rate[-1] - stress[-1]) if at_uts else None
    smooth = fit.get('settings', {}).get('smooth', True)
    # The shared slope crossing defines the selected point; evaluate its actual residual
    # without setting a derivative to zero to make the traces meet.
    fallback = resolved and not fit.get('crossing_resolved', True) and smooth
    crossing = float(x[-1]) if resolved and smooth and at_uts and not fallback else None
    status = ('Shared selected stress-slope crossing' if crossing is not None else
              'Maximum-stress fallback; no confirmed Considère crossing' if fallback else
              'Raw engineering maximum; derivative undefined at a corner' if resolved and not smooth else
              'Fitted maximum lies outside the displayed hardening support' if resolved else
              'No resolved fitted UTS: ' + fit.get('reason', 'no supported descending crossing'))
    return {'strain': x, 'stress': stress, 'rate': rate, 'modulus_gpa': modulus / 1000,
            'uts_strain': float(x[-1]) if resolved else np.nan,
            'uts_engineering_stress': float(fit['stress_mpa']) if resolved else np.nan,
            'uts_stress': float(stress[-1]) if resolved else np.nan,
            'uts_rate': float(rate[-1]) if at_uts else None, 'uts_residual': residual,
            'intersection': crossing, 'derivative_mae': derivative_mae, 'status': status}


def compute_considere(engine, landmark, *, youngs_modulus_mpa, **settings):
    """Transform the same specimen or chosen-mean fit used for work hardening.

    Total true-strain hardening is evaluated directly by the chain rule. It
    is not obtained by filtering a plastic derivative and interpolating it
    against a different stress curve. Post-UTS samples support the fit only.
    """
    if landmark is None:
        return None
    policy = engine.shared_curve_processing(settings.get('processing'), settings)
    fit = engine.shared_landmark_fit(landmark, policy)
    end = float(landmark['knots'][2]) if len(landmark.get('knots', ())) > 2 else None
    result = matched_fit_result(fit, end, youngs_modulus_mpa, engine=engine,
        points=settings.get('num_points', 800), min_plastic=settings.get('min_plastic_strain_percent', 0.))
    if result is not None:
        # The plastic-only fitting boundary must not truncate the stress plot.
        # Retain measured/aligned elastic stress, with no derivative assigned
        # outside fitted support and no spline extrapolation into that region.
        x, y = np.asarray(landmark['x'], float), np.asarray(landmark['y'], float)
        start = 100*np.expm1(result['strain'][0]/100)
        before = np.isfinite(x) & np.isfinite(y) & (x > -100) & (x < start-1e-10)
        result['strain'] = np.r_[100*np.log1p(x[before]/100), result['strain']]
        result['stress'] = np.r_[y[before]*(1+x[before]/100), result['stress']]
        result['rate'] = np.r_[np.full(np.count_nonzero(before), np.nan), result['rate']]
    return result


def prepeak_specimen_curve(engine, record, *, include_fit=False):
    """Carry the specimen's full shared fit into every WH/Considere view."""
    fit = specimen_uts(record, include_curve=True)
    if fit.get('engineering_fit') is None:
        return None
    curve = fit.get('curve')
    if curve is None or len(curve[0]) < 2:
        return None
    end = fit.get('loading_end_pct', fit['strain_pct'])
    if not np.isfinite(end):
        return None
    x, y = engine.uniform_curve(record)
    if not len(x):
        source_x, source_y = np.asarray(curve[0]), np.asarray(curve[1])
        keep = np.isfinite(source_x) & (source_x <= end)
        x, y = source_x[keep], source_y[keep]
    if len(x) < 2:
        return None
    return {'x': x, 'y': y, 'knots': (None, None, end),
            'mean_uts': fit['stress_mpa'], 'calc_uts_endpoint': np.isfinite(fit['strain_pct']),
            'uts_fit': fit}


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
    marker_label = ('True stress at Calc UTS · Engineering Calc UTS: '
                    f"{result['uts_engineering_stress']:.2f} MPa")
    for artist, quantity in ((solid, 'True stress'), (dashed, 'Hardening rate'), (peak_marker, marker_label)):
        artist._tensile_group = group
        artist._tensile_series_key = group
        artist._tensile_hover_label = f'{label} · {quantity}'


def automatic_necking_window(data):
    """Frame all measured UTS strains, with room for the approach to necking."""
    peaks = [float(curve['uts_strain']) for curve in data.values() if np.isfinite(curve['uts_strain'])]
    if not peaks:
        # An unresolved maximum has no necking location. Frame available
        # supported response without displaying a fabricated UTS marker.
        return (min(float(curve['strain'][0]) for curve in data.values()),
                max(float(curve['strain'][-1]) for curve in data.values()))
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
        if result is not None and uts_error_bars and np.isfinite(result['uts_strain']) and np.isfinite(result['uts_stress']):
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
            artists.append((marker, 'True stress at Calc UTS · Engineering Calc UTS: '
                            f"{result['uts_engineering_stress']:.2f} MPa"))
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
        peaks = [curve['uts_strain'] for curve in axis_data.values() if np.isfinite(curve['uts_strain'])]
        if peaks:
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
    ax.set(xlabel='Total true strain (%)', ylabel='True stress and work-hardening rate (MPa)')
    if side_by_side:
        fig._tensile_plot_title = title
        fig.suptitle(title, y=.975)
        ax.set_title('A   Full strain range', pad=10)
    else:
        ax.set_title(title, pad=32 if (faint or any(len(points) >= 2 for points in samples_by_group.values())) else 22)
    marker_label = ('True stress at Calc UTS' if is_specimen or any(m.get('representative') for m in models.values())
                    else 'True stress at mean Calc UTS')
    caption = 'Solid: true stress   ·   Dashed: hardening   ·   ▲: ' + marker_label
    extra_caption = []
    if faint:
        extra_caption.append('Faint: individual specimens')
    if any(len(points) >= 2 for points in samples_by_group.values()):
        extra_caption.append('Bars: specimen UTS SD about the fitted-curve marker')
    if extra_caption:
        caption += '\n' + '   ·   '.join(extra_caption)
    if side_by_side:
        fig.text(.085, .90, caption.replace('\n', '   ·   '), fontsize=9, va='bottom')
        if not is_specimen and not any(m.get('representative') for m in models.values()):
            fig.text(.085, .865, 'Landmark-aligned mean of specimen fits · shared stress and derivative',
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
        inset.set(xlabel='Total true strain (%)', ylabel='True stress and work-hardening rate (MPa)')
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
