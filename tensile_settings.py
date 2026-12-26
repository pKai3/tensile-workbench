"""Shared settings and validation without numerical, plotting or UI imports.

Startup and calculation code use the same validators. Checking a saved project
must not load the calculation stack or read specimen data.
"""
import math
import re

# Plastic-region default selected after instrument-data review; explicit saved
# legacy strength is retained for old-file compatibility, not applied by the
# strain-scale spline. Elastic and offset-yield fits use raw data.
UTS_DEFAULTS = {'smooth': True, 'smoothing_method': 'savgol',
                'sg_window_pct': .40, 'sg_poly_order': 2, 'smoothing_strength': 20.,
                'spline_scale_pct': .50, 'spline_adaptive': True,
                'peak_tolerance_pct': .1,
                'despike': False, 'despike_window': .30, 'despike_sigma': 4.,
                'median': False, 'median_window': .30, 'modulus_gpa': 115.}

# Older projects remain readable. These controls belonged to the two retired
# polynomial pipelines and are not reinterpreted as the engineering-strain SG controls.
LEGACY_UTS_KEYS = {'window_pct', 'poly_order', 'domain'}


UTS_GROUP_OVERRIDES = 'uts_processing_group_overrides'


def uts_processing_group_overrides(project):
    from tensile_selection import valid_specimen_id
    mapping = project.get(UTS_GROUP_OVERRIDES, {})
    if not isinstance(mapping, dict):
        raise ValueError('Smoothing overrides must be keyed by sample group.')
    for group, settings in mapping.items():
        if (not valid_specimen_id(group) or not isinstance(settings, dict)
                or set(settings) - set(UTS_DEFAULTS) - LEGACY_UTS_KEYS):
            raise ValueError('Invalid sample-group smoothing override.')
        uts_processing({'uts_processing': settings})
    return mapping


def uts_processing(project, group=None):
    """Read the shared engineering-stress processing policy, including old files."""
    saved = project.get('uts_processing', {})
    if not isinstance(saved, dict):
        raise ValueError('Calc UTS processing must be a settings object.')
    override = project.get(UTS_GROUP_OVERRIDES, {}).get(group, {}) if group is not None else {}
    values = {**UTS_DEFAULTS, **saved, **override}
    if values['smoothing_method'] not in ('savgol', 'spline'):
        raise ValueError('Choose Savitzky–Golay or smoothing spline.')
    order = values['sg_poly_order']
    if isinstance(order, bool) or not isinstance(order, int) or not 1 <= order <= 5:
        raise ValueError('SG polynomial order must be an integer from 1 to 5.')
    strength = values['smoothing_strength']
    if (isinstance(strength, bool) or not isinstance(strength, (int, float))
            or not math.isfinite(strength) or not .01 <= strength <= 100):
        raise ValueError('Spline smoothing strength must be 0.01–100 times the estimated noise allowance.')
    for name in ('smooth', 'despike', 'median', 'spline_adaptive'):
        if not isinstance(values[name], bool):
            raise ValueError('Smoothing filters must be on or off.')
    for name, low, high in (('despike_window', .05, 5), ('median_window', .05, 5),
                            ('despike_sigma', 1, 10), ('modulus_gpa', 1, 1000),
                            ('sg_window_pct', .05, 5), ('peak_tolerance_pct', 0., 5.),
                            ('spline_scale_pct', .05, 5.)):
        v = values[name]
        if (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not low <= v <= high):
            raise ValueError(f'{name}: use a value between {low:g} and {high:g}.')
    return {key: values[key] for key in UTS_DEFAULTS}


GROUP_FAMILY = 'properties_by_group'
SPECIMEN_TREND_KEY = 'properties_by_specimen_trend'
SPECIMEN_GROUPS_KEY = 'properties_by_specimen_groups'
GROUP_LINE_STYLES = {'solid': '-', 'dash': '--', 'dot': ':', 'none': 'None'}
GROUP_DEFAULTS = {
    'properties_by_group_level': 'group',
    'properties_by_group_planned_positions': '',
    'properties_by_group_trend': 'none',
    'properties_by_group_x_variable': '',
    'properties_by_group_xlim': None,
    'properties_by_group_show_ys': True,
    'properties_by_group_show_uts': True,
    'properties_by_group_show_el': True,
    'properties_by_group_show_ra': False,
    'properties_by_group_line_style': 'solid',
    'properties_by_group_labels': {},
    'properties_by_group_ylim': None,
    'properties_by_group_el_ylim': None,
    'properties_by_group_error_bars': True,
    'properties_by_group_ys_color': '#1f77b4',
    'properties_by_group_uts_color': '#d95f02',
    'properties_by_group_el_color': '#2ca02c',
    'properties_by_group_ra_color': '#9467bd',
}


def planned_positions(text):
    """An explicit plotting domain, never additional observations."""
    if not isinstance(text, str):
        raise ValueError('Planned locations must be comma-separated numbers or an inclusive integer range such as 1:10.')
    if not text.strip():
        return []
    values = []
    try:
        for part in text.split(','):
            if ':' in part:
                start, end = map(int, part.split(':'))
                if end < start or end - start > 500:
                    raise ValueError()
                values.extend(range(start, end + 1))
            else:
                values.append(float(part))
        if len(values) > 501 or not all(math.isfinite(v) for v in values):
            raise ValueError()
    except ValueError as error:
        raise ValueError('Use planned locations such as 1:10 or 0, 5, 10, 15 (at most 501 positions).') from error
    return sorted(set(values))


def validate_group_display(settings):
    if settings.get('properties_by_group_level', 'group') not in ('group', 'specimen'):
        raise ValueError('Property plots must show group means or individual specimens.')
    planned_positions(settings.get('properties_by_group_planned_positions', ''))
    if settings.get('properties_by_group_trend', 'none') not in ('none', 'linear', 'quadratic'):
        raise ValueError('Choose no trendline, linear or quadratic.')
    if settings.get(SPECIMEN_TREND_KEY, 'quadratic') not in ('none', 'linear', 'quadratic'):
        raise ValueError('Choose no trendline, linear or quadratic.')
    groups = settings.get(SPECIMEN_GROUPS_KEY)
    if groups is not None and (not isinstance(groups, list)
            or any(not isinstance(g, str) or not g for g in groups) or len(set(groups)) != len(groups)):
        raise ValueError('Specimen plot groups must be a list of unique sample-group identities or all groups.')
    for key in ('xlim', 'ylim', 'el_ylim'):
        limits = settings.get('properties_by_group_' + key)
        if limits is not None and (not isinstance(limits, (tuple, list)) or len(limits) != 2
                or any(isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v) for v in limits)
                or limits[0] >= limits[1]):
            raise ValueError('Property plot limits must be finite and increase from min to max.')
    for key in ('ys', 'uts', 'el', 'ra'):
        color = settings.get(f'properties_by_group_{key}_color', GROUP_DEFAULTS[f'properties_by_group_{key}_color'])
        if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            raise ValueError('Property-plot colours must be six-digit hex colours.')
    if not isinstance(settings.get('properties_by_group_x_variable', ''), str):
        raise ValueError('The property-plot x-variable must be a saved variable ID.')
    for key in ('ys', 'uts', 'el', 'ra'):
        if not isinstance(settings.get(f'properties_by_group_show_{key}', GROUP_DEFAULTS[f'properties_by_group_show_{key}']), bool):
            raise ValueError('Property visibility must be on or off.')
    style = settings.get('properties_by_group_line_style', 'solid')
    if not isinstance(style, str) or style not in GROUP_LINE_STYLES:
        raise ValueError('Property-plot connecting lines must be solid, dash, dot or none.')
    if not isinstance(settings.get('properties_by_group_error_bars', True), bool):
        raise ValueError('Property error bars must be on or off.')
    labels = settings.get('properties_by_group_labels', {})
    if not isinstance(labels, dict) or any(not isinstance(group, str) or not group
                                         or not isinstance(label, str) for group, label in labels.items()):
        raise ValueError('Property-plot labels must map group names to label text.')


def specimen_trend(settings):
    """New bar plots default to quadratic; retain explicit trial linear/quadratic fits.

    A separate saved key distinguishes a newly selected None from the trial's
    automatic no-trend default, without changing group-mean plot settings.
    """
    legacy = settings.get('properties_by_group_trend')
    return settings.get(SPECIMEN_TREND_KEY, legacy if legacy in ('linear', 'quadratic') else 'quadratic')


def validate_group_policy(policy):
    if not isinstance(policy, dict) or not isinstance(policy.get('enabled', False), bool):
        raise ValueError('Each group gauge setting needs an enabled on/off value.')
    target = policy.get('target_gauge_mm', 0)
    if (isinstance(target, bool) or not isinstance(target, (int, float)) or
            not math.isfinite(target) or target < 0 or (policy.get('enabled') and target <= 0)):
        raise ValueError('Enter a positive target gauge length before enabling a group.')
    return {'enabled': policy.get('enabled', False), 'target_gauge_mm': float(target)}


def validate_failure_override(override, *, saved=False):
    """A manual endpoint is an original measurement, never an invented stress."""
    if not isinstance(override, dict):
        raise ValueError('Failure EL override must specify a measurement row.')
    row = override.get('row')
    if isinstance(row, bool) or not isinstance(row, int) or row < 1:
        raise ValueError('Failure EL requires a positive original measurement row number.')
    if saved:
        if not isinstance(override.get('source_sha256'), str) or not re.fullmatch('[0-9a-f]{64}', override['source_sha256']):
            raise ValueError('Saved failure EL override requires a source fingerprint.')
        if not isinstance(override.get('reason'), str) or not override['reason'].strip() or len(override['reason']) > 2000:
            raise ValueError('Enter a short reason for the EL override (up to 2000 characters).')
        if not isinstance(override.get('saved_at'), str) or not override['saved_at']:
            raise ValueError('Saved failure EL override requires a timestamp.')
        if not isinstance(override.get('automatic_snapshot'), dict):
            raise ValueError('Saved failure EL override requires its automatic-result snapshot.')
    return override
