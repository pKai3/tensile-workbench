"""Specimen properties, independent of every plot and averaging method."""
import numpy as np
import json
from tensile_selection import analysis_properties
from tensile_uts import fit_uts, UTS_METHOD
from tensile_settings import UTS_DEFAULTS, uts_processing
from tensile_fit import validate_override, validate_threshold
from tensile_fracture import FRACTURE_METHOD, prepared_points, loading_curve, automatic_fracture_endpoint, fracture_endpoint, fracture_curve, fracture_audit, endpoint_available

DEFAULT_FIT_FRACTIONS = (.20, .50)
USE_RECORD = object()
ELASTIC_METHOD = 'Context-supported elastic-window search, acquisition loading phase (v6)'
ELASTIC_REVIEW_METHOD = 'Supported overlapping-window sensitivity (v1)'
AUTOMATIC_FIT_MIN_UTS_FRACTION = .10
ELASTIC_SENSITIVITY_LIMIT = .10
ELASTIC_SENSITIVITY_DEFAULTS = {
    'Automatic fit sensitivity method': ELASTIC_REVIEW_METHOD,
    'Automatic fit sensitivity threshold (%)': 100 * ELASTIC_SENSITIVITY_LIMIT,
    'Automatic fit sensitivity (%)': np.nan,
    'Automatic fit sensitivity alternative E (GPa)': np.nan,
    'Automatic fit sensitivity alternative lower (% UTS)': np.nan,
    'Automatic fit sensitivity alternative upper (% UTS)': np.nan,
    'Automatic fit sensitivity alternative R2': np.nan,
    'Automatic fit sensitivity warning': '',
}

EL_SOURCE_FIELDS = (
    ('Instron', 'Instron summary EL (%)'),
    ('Calc', 'CSV-derived fracture EL (%)'),
    ('Reconstruct', 'Reconstructed EL (%)'),
)


def elongation_report(record, reference, measured_properties):
    """Report distinct endpoint sources without substituting one for another.

    Analysis uses the selected endpoint; reconstruction is reported separately.
    """
    measured = record.get('_measured_record', record)
    meta = measured.get('_acquisition', {})
    strain = np.asarray(meta.get('strain', []), dtype=float)
    finite = np.flatnonzero(np.isfinite(strain))
    last = int(finite[-1]) if len(finite) else None
    times = np.asarray(meta.get('time', []), dtype=float)
    gauge = record.get('_gauge', {})
    enabled = gauge.get('Elongation basis') == 'Estimated standard gauge'
    reconstructed = (gauge.get('Estimated failure elongation (%)', np.nan)
                     if enabled and gauge.get('Gauge correction status') == 'Applied' else np.nan)
    prepared_x, _ = prepared_curve(measured)
    end = fracture_endpoint(measured)
    return {
        'Instron summary EL (%)': reference.get('values', {}).get('el', np.nan),
        'Last valid CSV strain (%)': float(strain[last]) if last is not None else np.nan,
        'CSV endpoint EL (%)': float(prepared_x[-1]) if len(prepared_x) else np.nan,
        'Reconstructed EL (%)': reconstructed,
        'EL plot source': 'Reconstruct' if enabled else 'Calc',
        'EL analysis source': ('Reconstructed CSV-derived EL · ' if enabled else 'CSV-derived EL · ')
                               + end.get('endpoint_kind', end['status']),
        'Reconstructed EL endpoint source': end.get('endpoint_kind', end['status']) if enabled else '',
        'Last valid strain measurement row (1-based)': last + 1 if last is not None else np.nan,
        'Last valid strain time (s)': float(times[last]) if last is not None and last < len(times) else np.nan,
        'CSV-derived fracture EL (%)': end['strain_pct'],
        **fracture_audit(measured),
    }


def prepared_curve(record):
    x, y, _ = prepared_points(record)
    return x, y


def specimen_properties(record, fit_fractions=DEFAULT_FIT_FRACTIONS, r2_warning=.98, *, apply_policy=True):
    properties = _specimen_properties(record, fit_fractions, r2_warning)
    return analysis_properties(record, properties) if apply_policy else properties


def _specimen_properties(record, fit_fractions=DEFAULT_FIT_FRACTIONS, r2_warning=.98):
    """Cache by specimen and elastic-fit settings; WH modulus is not used.

    A failed yield fit does not discard Calc UTS/elongation/toughness.
    The elastic fit still uses only the original loading phase.
    """
    if '_measured_record' in record:
        p = _specimen_properties(record['_measured_record'], fit_fractions, r2_warning)
        audit = record['_gauge']
        p['Measured failure elongation (%)'] = p['Failure elongation (%)']
        p['Measured toughness (MJ/m^3)'] = p['Toughness (MJ/m^3)']
        p.update(audit)
        if audit['Elongation basis'] == 'Estimated standard gauge':
            p['Failure elongation (%)'] = audit['Estimated failure elongation (%)']
            p['Toughness (MJ/m^3)'] = audit['Estimated toughness (MJ/m^3)']
        return p
    low, high = map(float, fit_fractions)
    if not 0 < low < high < 1:
        raise ValueError('yield fit fractions must satisfy 0 < low < high < 1')
    r2_warning = validate_threshold(record.get('_fit_r2_threshold', r2_warning))
    key = (low, high, r2_warning, json.dumps(record.get('_fit_override'), sort_keys=True),
           json.dumps(record.get('_failure_override'), sort_keys=True),
           record.get('source_sha256'), FRACTURE_METHOD, ELASTIC_METHOD, ELASTIC_REVIEW_METHOD, UTS_METHOD,
           tuple(sorted(record.get('_uts_processing', UTS_DEFAULTS).items())))
    cache = record.setdefault('_property_cache', {})
    if key in cache:
        return dict(cache[key])
    p = specimen_calculation(record, (low, high), r2_warning)['properties']
    cache[key] = dict(p)
    return p


def _elastic_fit_sensitivity(chosen, supported, loading_y, uts, yield_stress):
    """Review ambiguity without changing fit selection or withholding results.

    Compare the chosen fit with sustained alternatives that survive the same
    contextual selection checks. Require substantial overlap and breadth, and
    keep comparison intervals below the selected fit's resolved offset yield.
    This is a range-sensitivity diagnostic, not a confidence interval for E.
    """
    result = dict(ELASTIC_SENSITIVITY_DEFAULTS)
    if chosen is None or not np.isfinite(yield_stress):
        return result
    comparisons = []
    for candidate in supported:
        if (candidate is chosen or not candidate['strict']
                or candidate['width'] < max(.30, .75 * chosen['width']) - 1e-12
                or candidate['upper'] * uts >= yield_stress):
            continue
        lower = max(candidate['lower'], chosen['lower'])
        upper = min(candidate['upper'], chosen['upper'])
        if upper - lower < .25 * chosen['width'] - 1e-12:
            continue
        if np.count_nonzero((loading_y >= lower * uts) & (loading_y <= upper * uts)) < 12:
            continue
        comparisons.append(candidate)
    if not comparisons:
        return result
    alternative = max(comparisons, key=lambda c: abs(c['slope'] / chosen['slope'] - 1))
    difference = abs(alternative['slope'] / chosen['slope'] - 1)
    # Search slopes use MPa per percentage point; divide by ten for GPa.
    selected_e, alternative_e = chosen['slope'] / 10, alternative['slope'] / 10
    result.update({
        'Automatic fit sensitivity (%)': 100 * difference,
        'Automatic fit sensitivity alternative E (GPa)': alternative_e,
        'Automatic fit sensitivity alternative lower (% UTS)': 100 * alternative['lower'],
        'Automatic fit sensitivity alternative upper (% UTS)': 100 * alternative['upper'],
        'Automatic fit sensitivity alternative R2': alternative['r2'],
    })
    if difference > ELASTIC_SENSITIVITY_LIMIT:
        result['Automatic fit sensitivity warning'] = (
            f'Elastic fit sensitive to selected range: E {selected_e:.2f} vs {alternative_e:.2f} GPa '
            f'({100 * difference:.2f}% difference). Review fit.')
    return result


def automatic_elastic_mask(x, y, peak, uts, low, high, *, details=None, review_context=None):
    """Find a supported loading window without assuming seating ends at zero.

    Try the requested range, translations above it (ending by 80% UTS), and
    progressively lower ranges, plus wider regions of the loading curve. All
    automatic candidates exclude readings below 10% UTS to avoid initial seating.
    This exclusion applies to the fit only, not the recorded curve. A local
    patch must not supersede a wider linear region that also explains that patch.
    Distinct, stiffer elastic regions can still supersede seating or plastic flow
    when those lower-stiffness lines cannot explain the elastic readings.
    The numerical thresholds are application safeguards, not material constants.
    """
    loading_x, loading_y = x[:peak], y[:peak]
    windows = [(low, high)]
    if high < .8:
        windows.extend((low + shift, high + shift) for shift in np.linspace(0, .8 - high, 7)[1:])
    windows.extend((low * scale, high * scale) for scale in .7 ** np.arange(1, 15))
    # Prefer whole windows, but also look for a shorter resolved region between
    # seating and yielding; translating the whole width can miss that region.
    inset = (high - low) / 4
    lower, upper = low + inset, high - inset
    shifts = np.linspace(0, max(0., .8 - upper), 7) if upper < .8 else [0.]
    windows.extend((lower + shift, upper + shift) for shift in shifts)
    # Refine gaps between the coarse lower-load windows. A 0.7 step can jump
    # from a range crossing yield to one too short to resolve AVE noise.
    windows.extend((low * scale, high * scale) for scale in .7 ** (np.arange(14) + .5))
    # Correlated tracking variation can make a short interval look steeper than
    # the sustained elastic trend. Search wider contexts, not just more patches.
    windows.extend((lower / 20, upper / 20)
                   for upper in range(6, 17) for lower in range(upper - 3))
    candidates, below_cutoff = [], []
    seen = set()
    for lower, upper in windows:
        # Excluded early windows are diagnostic only: if their stiffness is
        # much higher, the usable elastic region may already be below the floor.
        early = upper <= AUTOMATIC_FIT_MIN_UTS_FRACTION
        if early and upper - lower < AUTOMATIC_FIT_MIN_UTS_FRACTION / 10:
            continue
        if not early:
            lower = max(AUTOMATIC_FIT_MIN_UTS_FRACTION, lower)
        if upper <= lower:
            continue
        key = (round(lower, 12), round(upper, 12))
        if key in seen:
            continue
        seen.add(key)
        ids = np.flatnonzero((loading_y >= lower * uts) & (loading_y <= upper * uts))
        if len(ids) < 12 or np.ptp(loading_x[ids]) <= 0:
            continue
        halves = np.array_split(ids, 2)
        if any(np.ptp(loading_x[part]) <= 0 for part in halves):
            continue
        slope, intercept = np.polyfit(loading_x[ids], loading_y[ids], 1)
        slopes = [np.polyfit(loading_x[part], loading_y[part], 1)[0] for part in halves]
        residual = loading_y[ids] - (slope * loading_x[ids] + intercept)
        total = np.sum((loading_y[ids] - np.mean(loading_y[ids])) ** 2)
        r2 = 1 - np.sum(residual ** 2) / total if total else 0.
        difference = abs(slopes[0] - slopes[1]) / slope if slope > 0 else np.inf
        # Broad windows can average out correlated tracking drift even when
        # their half-slopes differ. Bound that allowance by the actual residual
        # scatter, and restrict it to broad, high-R² regions. Short windows
        # still need the original half-slope agreement.
        scatter_allowance = (10 * np.sqrt(np.mean(residual ** 2)) / np.ptp(loading_y[ids])
                             if not early and upper - lower >= .4 and r2 >= .995 else 0.)
        if np.isfinite(slope) and slope > 0 and r2 >= .98 and difference <= max(.05, scatter_allowance):
            (below_cutoff if early else candidates).append(dict(lower=lower, upper=upper, slope=slope, intercept=intercept,
                                   r2=r2, difference=difference,
                                   strict=r2 >= .995 and difference <= max(.025, scatter_allowance),
                                   width=upper - lower, mean_x=np.mean(loading_x[ids]),
                                   mean_y=np.mean(loading_y[ids]), variance_x=np.var(loading_x[ids]),
                                   mse=np.mean(residual ** 2), stress_span=np.ptp(loading_y[ids])))

    def explained_by_wider_window(local):
        for context in candidates:
            if (context['width'] < 1.5 * local['width']
                    or (local['strict'] and not context['strict'])):
                continue
            lower = max(local['lower'], context['lower'])
            upper = min(local['upper'], context['upper'])
            if upper - lower < .5 * local['width'] - 1e-12:
                continue
            if (context['lower'] <= local['lower'] + 1e-12
                    and context['upper'] >= local['upper'] - 1e-12):
                # OLS residuals are orthogonal to x and the intercept. For full
                # containment these moments give the wider line's local error.
                bias = context['slope'] * local['mean_x'] + context['intercept'] - local['mean_y']
                mse = (local['mse'] + bias ** 2
                       + (context['slope'] - local['slope']) ** 2 * local['variance_x'])
                local_mse, span = local['mse'], local['stress_span']
            else:
                # A short patch may straddle the edge of a much broader fit.
                # Compare BOTH lines on the same overlapping readings rather
                # than extrapolating the wider line into a discarded boundary.
                shared = (loading_y >= lower * uts) & (loading_y <= upper * uts)
                if np.count_nonzero(shared) < 12:
                    continue
                xx, yy = loading_x[shared], loading_y[shared]
                mse = np.mean((yy - (context['slope'] * xx + context['intercept'])) ** 2)
                local_mse = np.mean((yy - (local['slope'] * xx + local['intercept'])) ** 2)
                span = np.ptp(yy)
            tolerance = max(2 * np.sqrt(local_mse), 2 * np.sqrt(context['mse']), .05 * span)
            if mse <= tolerance ** 2:
                return True
        return False

    supported = sorted((candidate for candidate in candidates if not explained_by_wider_window(candidate)),
                       key=lambda candidate: (-candidate['width'], -candidate['r2'], candidate['lower']))
    preferred = [candidate for candidate in supported if candidate['strict']] or supported
    chosen = preferred[0] if preferred else None
    warning = ''
    if chosen:
        # Only an independently supported region may supersede the wider fit.
        # A smooth plastic segment must still not hide a shorter elastic region.
        for candidate in supported:
            if candidate['slope'] > 1.1 * chosen['slope']:
                chosen = candidate
        # Trim a small boundary contamination (e.g. the last part of seating)
        # only when most of the supported region remains and residual scatter
        # is halved. Do this once: repeated trimming would recreate a tiny patch.
        refinements = [candidate for candidate in candidates
                       if candidate['lower'] >= chosen['lower'] - 1e-12
                       and candidate['upper'] <= chosen['upper'] + 1e-12
                       and candidate['width'] >= .75 * chosen['width']
                       and abs(candidate['slope'] / chosen['slope'] - 1) <= .1
                       and candidate['mse'] < .25 * chosen['mse']]
        if refinements:
            chosen = max(refinements, key=lambda candidate: (candidate['width'], -candidate['mse']))
        if any(candidate['slope'] > 2 * chosen['slope'] for candidate in below_cutoff):
            chosen = None
            warning = ('A substantially stiffer region lies below the 10% UTS automatic cutoff. '
                       'The later line may represent plastic deformation; use a manual elastic fit.')
        else:
            low, high = chosen['lower'], chosen['upper']
    if review_context is not None:
        # Retain candidate metadata only for this calculation. The review is
        # evaluated after offset yield is known, never used to select the fit.
        review_context.update(chosen=chosen, supported=supported)
    if details is not None:
        details.update({
            'Automatic fit support': ('Stricter window' if chosen['strict'] else 'Measurement-noise tolerance')
                                     if chosen else 'No supported window',
            'Automatic fit half-slope difference (%)': 100 * chosen['difference'] if chosen else np.nan,
        })
    mask = np.zeros(len(x), dtype=bool)
    mask[:peak] = (loading_y >= max(low, AUTOMATIC_FIT_MIN_UTS_FRACTION) * uts) & (loading_y <= high * uts)
    return mask, '' if chosen else warning or (
        'No supported automatic elastic region was found at or above 10% UTS. '
        'Review the fit range before using YS or elastic modulus.')


def uts_measurements(record):
    measured = record.get('_measured_record', record)
    acquisition = measured.get('_acquisition', {})
    return (np.asarray(acquisition.get('strain', measured.get('raw_strain_pct', measured['strain_pct'])), float),
            np.asarray(acquisition.get('stress', measured.get('raw_stress_mpa', measured['stress_mpa'])), float))


def specimen_uts(record, *, include_curve=False):
    """Reuse one full stress fit across property and inspection consumers."""
    # A manual fracture-elongation override must not change Calc UTS.
    measured = record.get('_measured_record', record)
    endpoint = automatic_fracture_endpoint(measured)
    last = endpoint.get('row_before', np.nan)
    last_row = int(last) - 1 if np.isfinite(last) else endpoint.get('supplied_index')
    settings = uts_processing({'uts_processing': record.get('_uts_processing', UTS_DEFAULTS)})
    source = measured.get('source_sha256')
    key = (source, json.dumps(settings, sort_keys=True), UTS_METHOD, FRACTURE_METHOD, last_row)
    cached = measured.get('_shared_stress_fit') if source else None
    if cached is not None and cached[0] == key:
        result = cached[1]
    else:
        result = fit_uts(*uts_measurements(record), last_row=last_row, include_curve=True, **settings)
        # Hashless synthetic records can be modified in place by callers.
        if source:
            measured['_shared_stress_fit'] = (key, result)
    return result if include_curve else {k: v for k, v in result.items()
                                         if k not in ('curve', 'engineering_fit')}



def stress_fit_diagnostics(fit):
    """Summarize independent fit pieces without inventing one global scale."""
    pieces = fit.get('engineering_fit', {}).get('segments', ())
    names = ('noise_model', 'noise_status', 'noise_sigma_mpa', 'noise_global_sigma_mpa',
             'noise_sigma_min_mpa', 'noise_sigma_median_mpa', 'noise_sigma_max_mpa',
             'noise_window_points', 'noise_global_fallback_points', 'residual_rms',
             'residual_unweighted_rms', 'residual_sum_squares', 'residual_budget', 'knot_count',
             'sg_grid_points', 'sg_grid_spacing_pct', 'sg_window_points',
             'sg_effective_window_pct', 'sg_requested_window_pct', 'sg_poly_order',
             'spline_requested_scale_pct', 'spline_effective_scale_pct',
             'spline_scale_reductions', 'spline_adaptive', 'spline_penalty_normalized',
             'spline_local_peak_overshoot_mpa', 'spline_peak_guard_limit_mpa',
             'spline_peak_guard_satisfied')
    audit = []
    for piece in pieces:
        item = {'strain_bounds_pct': list(map(float, piece['domain'])), 'points': len(piece['x'])}
        for name in names:
            value = piece.get(name)
            item[name] = (value if isinstance(value, str) else
                          float(value) if value is not None and np.isfinite(value) else None)
        audit.append(item)
    result = {name: pieces[0].get(name, 'Not estimated' if name in ('noise_model', 'noise_status') else np.nan)
              for name in names} if len(pieces) == 1 else {}
    if len(pieces) > 1:
        counts = np.array([len(piece['x']) for piece in pieces], float)
        local = []
        for piece, count in zip(pieces, counts):
            sigma = piece.get('noise_sigma_mpa', np.nan)
            precision = np.asarray(piece.get('precision_weights', np.ones(int(count))), float)
            if np.isfinite(sigma) and precision.shape == (int(count),) and np.all(precision > 0):
                local.append(sigma / np.sqrt(precision))
        noise = np.concatenate(local) if local else np.array([])
        windows = {piece.get('noise_window_points', 0) for piece in pieces}
        weighted = np.array([piece.get('residual_sum_squares', np.nan) for piece in pieces])
        unweighted = np.array([piece.get('residual_unweighted_rms', np.nan) for piece in pieces])
        result.update(noise_model='; '.join(dict.fromkeys(piece.get('noise_model', 'Not estimated') for piece in pieces)),
                      noise_status='; '.join(dict.fromkeys(piece.get('noise_status', 'Not estimated') for piece in pieces)),
                      noise_sigma_mpa=np.nan, noise_global_sigma_mpa=np.nan,
                      noise_sigma_min_mpa=float(noise.min()) if len(noise) else np.nan,
                      noise_sigma_median_mpa=float(np.median(noise)) if len(noise) else np.nan,
                      noise_sigma_max_mpa=float(noise.max()) if len(noise) else np.nan,
                      noise_window_points=next(iter(windows)) if len(windows) == 1 else np.nan,
                      noise_global_fallback_points=sum(piece.get('noise_global_fallback_points', 0) for piece in pieces),
                      residual_rms=float(np.sqrt(weighted.sum()/counts.sum())),
                      residual_unweighted_rms=float(np.sqrt(np.sum(counts*unweighted**2)/counts.sum())))
    result['segment_count'] = len(pieces)
    result['segment_diagnostics'] = json.dumps(audit, allow_nan=False)
    return result


def uniform_curve(record):
    """Measured loading prefix through the calculated UTS landmark."""
    x, y, _ = loading_curve(record)
    uts = specimen_uts(record)
    end, height = uts['strain_pct'], uts['stress_mpa']
    if not np.isfinite(end):
        return x[:0], y[:0]
    raw_x, raw_y = uts_measurements(record)
    raw_peak = uts['raw_row']
    extra = slice(raw_peak + 1, uts['bracket'][1])
    xx, yy = np.r_[x, raw_x[extra]], np.r_[y, raw_y[extra]]
    keep = np.isfinite(xx) & np.isfinite(yy) & (xx < end)
    xx, yy, _ = prepared_points({'strain_pct': xx[keep], 'stress_mpa': yy[keep]})
    return np.r_[xx, end], np.r_[yy, height]


def specimen_calculation(record, fit_fractions=DEFAULT_FIT_FRACTIONS, r2_warning=.98, *, override=USE_RECORD):
    """Return the same properties plus the exact points/indices used to fit them.

    This is the single calculation path for tables, landmarks and inspection.
    Diagnostic arrays are built only on demand; the properties cache stays small.
    Fit arrays contain only the original loading phase. Full prepared arrays
    are separate so inspection bounds and endpoint markers retain the tail.
    Specimen overrides take precedence over analysis-level automatic fit fractions.
    A preview override can be passed explicitly without changing the record.
    """
    low, high = map(float, fit_fractions)
    if not 0 < low < high < 1:
        raise ValueError('yield fit fractions must satisfy 0 < low < high < 1')
    r2_warning = validate_threshold(record.get('_fit_r2_threshold', r2_warning))
    saved = record.get('_fit_override') if override is USE_RECORD else override
    stale = bool(saved and saved.get('source_sha256') != record.get('source_sha256'))
    active = saved if saved and not stale else None
    if active:
        validate_override(active)
    p = {'Sample': record['sample'], 'Raw source': record['source_file'],
         'Yield method': '0.2% offset, specimen-specific linear elastic fit',
         'Yield status': 'unresolved', 'Notes': '',
         'Fit method': ('Manual range' if active['mode'] == 'range' else 'Manual line') if active else 'Automatic',
         'Override status': 'Stale source — not applied' if stale else ('Applied' if active else 'None'),
         'R2 warning threshold': r2_warning, 'Fit point count': 0,
         'Automatic fit warning': '', 'Automatic fit strategy': ELASTIC_METHOD,
         'Automatic fit support': 'Not evaluated', 'Automatic fit half-slope difference (%)': np.nan,
         **ELASTIC_SENSITIVITY_DEFAULTS,
         'Fit lower strain (%)': np.nan, 'Fit upper strain (%)': np.nan}
    for field in ('Yield (MPa)', 'Yield strain (%)', 'UTS (MPa)', 'Uniform elongation (%)',
                  'Failure elongation (%)', 'Toughness (MJ/m^3)', 'Fitted E (GPa)',
                  'Elastic intercept (MPa)', 'Elastic fit R2', 'Fit lower stress (MPa)',
                  'Fit upper stress (MPa)'):
        p[field] = np.nan
    full_x, full_y = prepared_curve(record)
    x, y, ids = loading_curve(record)
    calculation = {'properties': p, 'strain_pct': x, 'stress_mpa': y,
                   'measurement_indices': ids, 'full_strain_pct': full_x, 'full_stress_mpa': full_y,
                   'elastic_mask': np.zeros(len(x), dtype=bool),
                   'uts_index': None, 'yield_bracket': None,
                   'fit_fractions': (low, high), 'override': active, 'saved_override': saved,
                   'r2_threshold': r2_warning}
    review_context = {}
    endpoint = fracture_endpoint(record)
    calculation['fracture'] = endpoint
    p.update(fracture_audit(record))
    if len(x):
        peak = int(np.argmax(y))
        calculation['uts_index'] = peak
        p['Failure elongation (%)'] = endpoint['strain_pct']
        if endpoint_available(endpoint):
            end_x, end_y, _ = fracture_curve(record)
            p['Toughness (MJ/m^3)'] = float(np.trapezoid(end_y, end_x / 100))
    uts_result = specimen_uts(record, include_curve=True)
    calculation['uts'] = uts_result
    fit_diagnostics = stress_fit_diagnostics(uts_result)
    p.update({'UTS (MPa)': uts_result['stress_mpa'], 'Uniform elongation (%)': uts_result['strain_pct'],
              'Calc UTS method': UTS_METHOD, 'Calc UTS status': uts_result['reason'] or 'Resolved',
              'Calc UTS smoother': uts_result['method'],
              'Calc UTS review': '; '.join(uts_result.get('review_reasons', [])),
              'Calc UTS descending crossings': uts_result.get('downward_crossing_count', 0),
              'Calc UTS SG window (pp)': uts_result['settings']['sg_window_pct'],
              'Calc UTS SG order': uts_result['settings']['sg_poly_order'],
              'Calc UTS peak tolerance (%)': uts_result['settings']['peak_tolerance_pct'],
              'Highest crossing stress (MPa)': uts_result.get('highest_crossing_stress_mpa', np.nan),
              'Highest crossing strain (%)': uts_result.get('highest_crossing_strain_pct', np.nan),
              'Selected UTS stress difference (%)': uts_result.get('selected_peak_loss_pct', np.nan),
              'Eligible UTS crossing span (pp)': uts_result.get('near_peak_span_pct', np.nan),
              'Calc UTS spline smoothing': uts_result['settings']['smooth'] and uts_result['settings']['smoothing_method'] == 'spline',
              'Calc UTS spline requested scale (pp)': uts_result['settings']['spline_scale_pct'],
              'Calc UTS spline effective scale (pp)': fit_diagnostics.get('spline_effective_scale_pct', np.nan),
              'Calc UTS spline sharp-peak protection': uts_result['settings']['spline_adaptive'],
              'Calc UTS stress fit segment count': fit_diagnostics['segment_count'],
              'Calc UTS stress fit segment diagnostics': fit_diagnostics['segment_diagnostics'],
              'Calc UTS stress noise model': fit_diagnostics.get('noise_model', 'Not estimated'),
              'Calc UTS standardized stress noise scale (MPa)': fit_diagnostics.get('noise_sigma_mpa', np.nan),
              'Calc UTS global stress noise estimate (MPa)': fit_diagnostics.get('noise_global_sigma_mpa', np.nan),
              'Calc UTS local stress noise minimum (MPa)': fit_diagnostics.get('noise_sigma_min_mpa', np.nan),
              'Calc UTS local stress noise median (MPa)': fit_diagnostics.get('noise_sigma_median_mpa', np.nan),
              'Calc UTS local stress noise maximum (MPa)': fit_diagnostics.get('noise_sigma_max_mpa', np.nan),
              'Calc UTS stress noise window (points)': fit_diagnostics.get('noise_window_points', np.nan),
              'Calc UTS stress noise global fallback points': fit_diagnostics.get('noise_global_fallback_points', np.nan),
              'Calc UTS stress noise status': fit_diagnostics.get('noise_status', 'Not estimated'),
              'Calc UTS weighted stress fit RMS (MPa)': fit_diagnostics.get('residual_rms', np.nan),
              'Calc UTS unweighted stress fit RMS (MPa)': fit_diagnostics.get('residual_unweighted_rms', np.nan),
              'Calc UTS Hampel despiking': uts_result['settings']['despike'],
              'Calc UTS rolling median': uts_result['settings']['median'],
              'Recorded peak stress (MPa)': uts_result['raw_stress_mpa'],
              'Recorded peak strain (%)': uts_result['raw_strain_pct']})
    raw_strain, raw_stress = uts_measurements(record)
    raw_peak = uts_result['raw_row']
    if raw_peak is not None and raw_strain.shape == raw_stress.shape:
        strains = raw_strain[(raw_stress == raw_stress[raw_peak]) & np.isfinite(raw_strain)]
        p['Uniform elongation peak span (%)'] = float(np.ptp(strains)) if len(strains) else np.nan
        if len(strains) > 1 and np.ptp(strains) > .1:
            p['Uniform elongation warning'] = (f'Uniform EL: recorded maximum-stress plateau spans '
                f'{strains.min():.2f}–{strains.max():.2f}%; review the calculated crossing.')
    try:
        if len(x) < 20:
            raise ValueError('fewer than 20 valid strain points')
        uts = uts_result['raw_stress_mpa']
        if not np.isfinite(uts) or uts <= 0 or peak < 3:
            raise ValueError('missing resolved loading segment')
        if active:
            left, right = active['strain_bounds']
            if left < x[0] or right >= x[peak]:
                raise ValueError('Fit bounds must lie on the measured loading curve strictly before UTS.')
            elastic = (np.arange(len(x)) < peak) & (x >= left) & (x <= right)
            p['Yield method'] = '0.2% offset, ' + p['Fit method'].lower()
        else:
            elastic, p['Automatic fit warning'] = automatic_elastic_mask(
                x, y, peak, uts, low, high, details=p, review_context=review_context)
        calculation['elastic_mask'] = elastic
        p.update({'Fit lower stress (MPa)': low * uts, 'Fit upper stress (MPa)': high * uts})
        p['Fit point count'] = int(elastic.sum())
        if elastic.any():
            p.update({'Fit lower strain (%)': float(x[elastic][0]), 'Fit upper strain (%)': float(x[elastic][-1])})
            p.update({'Fit lower stress (MPa)': float(y[elastic].min()), 'Fit upper stress (MPa)': float(y[elastic].max())})
        if p['Automatic fit warning']:
            raise ValueError(p['Automatic fit warning'])
        if elastic.sum() < 5 or np.ptp(x[elastic]) <= 0:
            raise ValueError('insufficient elastic data for offset yield')
        if active and active['mode'] == 'line':
            (x0, y0), (x1, y1) = active['endpoints']
            modulus = (y1 - y0) / ((x1 - x0) / 100)
            intercept = y0 - modulus * x0 / 100
        else:
            modulus, intercept = np.polyfit(x[elastic] / 100, y[elastic], 1)
        if not np.isfinite(modulus) or modulus <= 0:
            raise ValueError('elastic fit has non-positive or invalid modulus')
        residual = y[elastic] - (modulus * x[elastic] / 100 + intercept)
        total = np.sum((y[elastic] - np.mean(y[elastic])) ** 2)
        r2 = 1 - float(np.sum(residual ** 2) / total) if total > 0 else 0.0
        p.update({'Fitted E (GPa)': float(modulus / 1000), 'Elastic intercept (MPa)': float(intercept),
                  'Elastic fit R2': r2})
        distance = y - (modulus * (x / 100 - .002) + intercept)
        last_elastic = np.flatnonzero(elastic)[-1]
        crosses = np.flatnonzero((distance[:-1] >= 0) & (distance[1:] < 0))
        crosses = crosses[(crosses >= last_elastic) & (crosses < peak)]
        if not len(crosses):
            raise ValueError('no valid 0.2% offset yield crossing')
        i = int(crosses[0])
        calculation['yield_bracket'] = (i, i + 1)
        fraction = distance[i] / (distance[i] - distance[i + 1])
        p.update({'Yield (MPa)': float(y[i] + fraction * (y[i + 1] - y[i])),
                  'Yield strain (%)': float(x[i] + fraction * (x[i + 1] - x[i])),
                  'Yield status': 'resolved',
                  'Notes': 'Review elastic fit: low R2' if r2 < r2_warning else ''})
    except ValueError as error:
        p['Notes'] = str(error)
    if not active:
        p.update(_elastic_fit_sensitivity(review_context.get('chosen'), review_context.get('supported', []),
                                         y[:calculation['uts_index']], uts_result['raw_stress_mpa'], p['Yield (MPa)']))
    if stale:
        p['Notes'] = ('Saved override does not match the current source; automatic fit used. ' + p['Notes']).strip()
    p['Fit review required'] = bool(stale or p['Automatic fit warning'] or p['Yield status'] != 'resolved' or
                                   (not active and p['Automatic fit sensitivity warning']) or
                                   not np.isfinite(p['Elastic fit R2']) or p['Elastic fit R2'] < r2_warning)
    automatic = specimen_calculation(record, (low, high), r2_warning, override=None) if active else None
    baseline = automatic['properties'] if automatic else p
    for field in ('Yield (MPa)', 'Yield strain (%)', 'Fitted E (GPa)', 'Elastic fit R2', 'Elastic intercept (MPa)'):
        p['Automatic ' + field] = baseline[field]
    for field in ('Automatic fit support', 'Automatic fit half-slope difference (%)', *ELASTIC_SENSITIVITY_DEFAULTS):
        p[field] = baseline[field]
    calculation['automatic_calculation'] = automatic
    return calculation
