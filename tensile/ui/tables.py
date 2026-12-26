"""Shared numeric tables for the viewer and Excel export. No plot dependencies."""
from html import escape
from tensile.ui.help import help_html, help_widget, control_row, notice_widget
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import uuid
import json
import hashlib
from tensile.data.selection import specimen_id, selection_state, DATA_MODES, property_allowed, analysis_properties, curve_allowed
from tensile.data.specimens import SpecimenTable
from tensile.ui.summary_copy import SummaryCopyTable, summary_copy_rows
from tensile.analysis.properties import EL_SOURCE_FIELDS, elongation_report
from tensile.analysis.fit import fit_display_places
from tensile.storage.order import sort_group_frame
from tensile.plotting.colors import group_badge
from tensile.analysis.measured_properties import RA_FIELD, RA_METRIC, reduction_area_values

GROUP_COUNTS = (
    ('Tensile shape n', 'Tensile shape'),
    ('Pre-UTS shape n', 'Pre-UTS shape'),
)

PATH_COLUMNS = frozenset(('Source File', 'Instron Summary File', 'Instron Summary CSV'))


def _display_cell(value, places=2):
    """Escape ordinary cells before inserting our own path controls as HTML."""
    if pd.isna(value):
        return '—'
    if isinstance(value, (float, np.floating)):
        return f'{value:.{places}f}'
    return escape(str(value))


def _path_cell(value, column):
    """A width-limited path tail, expandable to the exact selectable full path."""
    if pd.isna(value) or not str(value).strip():
        return '—'
    path = escape(str(value))
    label = escape(f'Full {column} path')
    return ('<details class="tw-path">'
            '<summary title="Click to reveal the full path">'
            '<span class="tw-path-tail" dir="rtl"><bdi dir="ltr">' + path + '</bdi></span>'
            '</summary><div class="tw-path-expanded">'
            '<span class="tw-path-hint">Full path · select to copy</span>'
            '<textarea class="tw-path-full" readonly rows="4" wrap="soft" spellcheck="false" '
            'aria-label="' + label + '">' + path + '</textarea></div></details>')


def _override_cell(value):
    """Present the saved fit, not its machine-readable audit JSON, in the UI."""
    if pd.isna(value) or not str(value).strip():
        return '—'
    raw = str(value)
    try:
        saved = json.loads(raw)
        from tensile.analysis.fit import validate_override
        validate_override(saved)
    except (ValueError, TypeError):
        # Keep unexpected/legacy content inspectable, escaped and height-limited.
        return ('<details class="tw-fit"><summary>Unrecognised saved record</summary>'
                '<div class="tw-fit-body"><pre>' + escape(raw) + '</pre></div></details>')
    low, high = saved['strain_bounds']
    method = 'Manual range' if saved['mode'] == 'range' else 'Manual line'
    rows = [('Start strain (%)', f'{low:.5f}'), ('End strain (%)', f'{high:.5f}')]
    if saved['mode'] == 'line':
        rows.extend([('Start stress (MPa)', f'{saved["endpoints"][0][1]:.2f}'),
                     ('End stress (MPa)', f'{saved["endpoints"][1][1]:.2f}')])
    fractions = saved.get('automatic_fit_fractions')
    if (isinstance(fractions, list) and len(fractions) == 2 and
            all(isinstance(v, (int, float)) and np.isfinite(v) for v in fractions)):
        rows.append(('Automatic fit window', f'{fractions[0]*100:.2f}–{fractions[1]*100:.2f}% UTS'))
    original = saved.get('automatic_snapshot', {})
    if isinstance(original, dict):
        for key, label in [('Yield (MPa)', 'Original automatic YS (MPa)'),
                           ('Fitted E (GPa)', 'Original automatic E (GPa)'),
                           ('Elastic fit R2', 'Original automatic R²')]:
            value = original.get(key)
            if isinstance(value, (int, float)) and np.isfinite(value):
                rows.append((label, f'{value:.{fit_display_places(key)}f}'))
    return ('<details class="tw-fit"><summary title="Click to view the saved fit details">'
            + method + f'<span>{low:.5f}–{high:.5f}% strain</span></summary>'
            '<div class="tw-fit-body"><dl>' + ''.join('<dt>' + escape(label) + '</dt><dd>' +
                escape(text) + '</dd>' for label, text in rows) + '</dl></div></details>')


def _override_date_cell(value):
    """Short readable timestamp; preserve its exact value in the tooltip/export."""
    if pd.isna(value) or not str(value).strip():
        return '—'
    raw = str(value)
    try:
        date = datetime.fromisoformat(raw)
        text = date.strftime('%Y-%m-%d %H:%M')
    except ValueError:
        text = raw
    return '<span class="tw-fit-date" title="' + escape(raw, quote=True) + '">' + escape(text) + '</span>'

METRICS = [
    ('0.2% yield strength', 'MPa', 'Yield (MPa)', 'ys'),
    ('UTS', 'MPa', 'UTS (MPa)', 'uts'),
    ('Uniform elongation', '%', 'Uniform elongation (%)', 'uniform'),
    ('Failure elongation', '%', 'Failure elongation (%)', 'el'),
    ('Tensile toughness', 'MJ/m³', 'Toughness (MJ/m^3)', None),
    ('Fitted elastic modulus', 'GPa', 'Fitted E (GPa)', 'e'),
]

def table_metrics(frame=None, *, include_ra=False):
    """Insert measured RA after failure elongation only when this table has it."""
    if frame is not None:
        include_ra = (RA_FIELD in frame or
                      ('Property' in frame and frame['Property'].eq(RA_METRIC[0]).any()) or
                      any(str(column).startswith(RA_FIELD + ' ·') for column in frame.columns))
    return [*METRICS[:4], RA_METRIC, *METRICS[4:]] if include_ra else METRICS


# The specimen view shares the summary's property order, not the internal
# acquisition/audit dictionary. New diagnostic fields must not leak into it.
SPECIMEN_METRIC_FIELDS = {
    'Yield (MPa)': '0.2% Offset Yield Strength (MPa)',
    'Uniform elongation (%)': 'Uniform Elongation (%)',
    'Failure elongation (%)': 'Failure Elongation (%)',
}
SPECIMEN_DETAIL_FIELDS = [
    ('EL selection', 'EL selection'),
    ('Fit method', 'Fit method'), ('Elastic fit R²', 'Elastic Fit R2'),
    ('Width (mm)', 'Width (mm)'), ('Thickness (mm)', 'Thickness (mm)'),
    ('AVE gauge (mm)', 'AVE dot spacing (mm)'), ('Target gauge (mm)', 'Target gauge length (mm)'),
    ('EL source for plots', 'EL plot source'),
]


def property_table_sources(label):
    if label == RA_METRIC[0]:
        return (('Measured', 'Measured'),)
    if label == 'Failure elongation':
        return tuple((label, label) for label, _ in EL_SOURCE_FIELDS)
    return (('Calculated', 'Calc'), ('Instron', 'Instron'))


def property_title(label):
    return {'0.2% yield strength': '0.2% YS', 'Failure elongation': 'Elongation'}.get(label, label)


def property_column(label, unit, source):
    """Flat numeric export header matching the viewer's grouped headers."""
    return f'{property_title(label)} ({unit}) · {source}'


def specimen_label(row):
    label = row.get('Instron Specimen Label', '')
    return str(label) if pd.notna(label) and str(label).strip() else str(row['Sample'])


def specimen_display_frame(samples, comparisons):
    """One numeric column definition shared by the specimen UI and Excel."""
    columns = ['Checks']
    for label, unit, _, _ in table_metrics(samples):
        columns.extend(property_column(label, unit, short) for _, short in property_table_sources(label))
    columns.extend(label for label, _ in SPECIMEN_DETAIL_FIELDS)
    reported = {(row['Specimen ID'], row['Property']): row['Instron']
                for _, row in comparisons.iterrows()}
    rows = []
    for _, row in samples.iterrows():
        values = [row['Checks']]
        for label, _, field, _ in table_metrics(samples):
            if label == 'Failure elongation':
                values.extend(row.get(field, np.nan) for _, field in EL_SOURCE_FIELDS)
            else:
                calculated = row.get(SPECIMEN_METRIC_FIELDS.get(field, field), np.nan)
                instron = reported.get((row['Specimen ID'], label), np.nan)
                values.extend(calculated if source in ('Calculated', 'Measured') else instron
                              for source, _ in property_table_sources(label))
        values.extend(row.get(field, np.nan) for _, field in SPECIMEN_DETAIL_FIELDS)
        rows.append(values)
    return pd.DataFrame(rows, columns=columns, index=samples.index)


def specimen_export_frame(samples, comparisons, *, eligible=True):
    """Keep screen order and full numeric precision; append the stable audit key."""
    identity = pd.DataFrame([
        {'Include': bool(row['Included']), 'Group': row['Group'], 'Specimen': specimen_label(row),
         'CSV file': Path(str(row['Source File'])).name, 'Instron row': row.get('Instron Row', np.nan),
         'Applies to': 'This analysis only' if row['Inclusion Scope'] == 'graph' else 'Global default',
         'Exclusion reason': row['Exclusion Reason'], 'Data use': row.get('Data use', 'Use all data'),
         'Excluded properties': row.get('Excluded properties', '')}
        for _, row in samples.iterrows()
    ], columns=['Include', 'Group', 'Specimen', 'CSV file', 'Instron row', 'Applies to', 'Data use', 'Exclusion reason', 'Excluded properties'], index=samples.index)
    result = pd.concat([identity, specimen_display_frame(samples, comparisons)], axis=1)
    if eligible and not samples.empty:
        for label, unit, field, _ in table_metrics(samples):
            for source, short in property_table_sources(label):
                allowed = samples['Included'] & samples['Data use mode'].map(
                    lambda mode: property_allowed(mode, field, calculated=source != 'Instron'))
                column = property_column(label, unit, short)
                result[column] = result[column].where(allowed)
    result['Specimen ID'] = samples.get('Specimen ID', pd.Series(index=samples.index, dtype=object))
    return result


def specimen_table_data(samples, comparisons):
    """Shared property/source columns; reconstructed EL is blank unless available."""
    columns, groups = ['Checks'], [{'label': 'Checks', 'span': 1}]
    for label, unit, _, _ in table_metrics(samples):
        title = property_title(label)
        groups.append({'label': f'{title} ({unit})', 'span': len(property_table_sources(label))})
        columns.extend(short for _, short in property_table_sources(label))
    for label, _ in SPECIMEN_DETAIL_FIELDS:
        groups.append({'label': label, 'span': 1})
        columns.append(label)
    display = specimen_display_frame(samples, comparisons)

    def text_value(value, places=2):
        if pd.isna(value):
            return '—'
        return f'{value:.{places}f}' if isinstance(value, (float, np.floating)) else str(value)

    rows = []
    for position, (_, row) in enumerate(samples.iterrows()):
        mode = row.get('Data use mode', 'all')
        excluded_values, offset = [], 1
        for label, _, field, _ in table_metrics(samples):
            for source, _ in property_table_sources(label):
                if not property_allowed(mode, field, calculated=source != 'Instron'):
                    excluded_values.append(offset)
                offset += 1
        values = [('' if name in (property_column('Failure elongation', '%', 'Reconstruct'),
                                     property_column(*RA_METRIC[:2], 'Measured')) and pd.isna(value) else
                   text_value(value, fit_display_places(name)))
                  for name, value in display.iloc[position].items()]
        rows.append({'id': row['Specimen ID'], 'included': bool(row['Included']), 'group': str(row['Group']),
                     'withheld': bool(row.get('Duplicate review', '')),
                     'mode': mode, 'global_mode': row.get('Global data use mode', 'all'),
                     'excluded_values': excluded_values,
                     'sample': specimen_label(row), 'reason': row['Exclusion Reason'],
                     'csv_filename': Path(str(row['Source File'])).name, 'source_file': str(row['Source File']),
                     'instron_row': str(int(row['Instron Row'])) if pd.notna(row.get('Instron Row')) else '',
                     'scope': row['Inclusion Scope'], 'global_included': bool(row['Global Included']),
                     'fit_warning': bool(row.get('Needs review', row['Fit review required'])), 'check_warning': bool(row['Checks']),
                     'reviewed_checks': row.get('Reviewed checks', ''),
                     'values': values})
    return columns, groups, rows


def _stats(values):
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    return {'n': len(values), 'Mean': float(np.mean(values)) if len(values) else np.nan,
            'SD': float(np.std(values, ddof=1)) if len(values) > 1 else np.nan,
            'Min': float(np.min(values)) if len(values) else np.nan,
            'Max': float(np.max(values)) if len(values) else np.nan}


def specimen_review_mask(samples):
    """Same review population for the banner, filter and inspector navigation.

    Checks includes fracture/EL and enabled-reconstruction failures as well as
    fit and reference problems. This is a display filter, not an exclusion.
    """
    if 'Needs review' in samples:
        return samples['Needs review'].fillna(False).astype(bool)
    flagged = pd.Series(False, index=samples.index, dtype=bool)
    if 'Fit review required' in samples:
        flagged |= samples['Fit review required'].fillna(False).astype(bool)
    if 'Checks' in samples:
        flagged |= samples['Checks'].fillna('').astype(str).str.strip().ne('')
    return flagged


def review_fields(checks, record, properties, reference, project):
    """Acknowledgements apply only to the inspected data and calculation results."""
    token = hashlib.sha256(json.dumps({
        'source': record.get('source_sha256', ''), 'summary': reference.get('sha256', ''),
        'properties': properties, 'checks': checks,
    }, sort_keys=True, default=str).encode()).hexdigest()
    saved = (project or {}).get('specimen_review_acknowledgements', {}).get(specimen_id(record), {})
    accepted = bool(checks) and saved.get('fingerprint') == token
    return {'Checks': '' if accepted else checks,
            'Reviewed checks': checks if accepted else '',
            'Review fingerprint': token,
            'Needs review': bool(checks) and not accepted,
            'Review status': 'Reviewed' if accepted else 'Needs review' if checks else 'No checks'}


def specimen_check_failures(properties, reference, gauge=None, mode='all'):
    """One failure-only message column; retain numeric audit fields separately."""
    failures = list(reference.get('check_failures', []))
    if property_allowed(mode, 'uts', calculated=True) and properties.get('Calc UTS status') not in (None, 'Resolved'):
        failures.append('Calc UTS unavailable: ' + properties['Calc UTS status'])
    if property_allowed(mode, 'uts', calculated=True) and properties.get('Calc UTS review'):
        failures.append('Calc UTS review: ' + properties['Calc UTS review'])
    if property_allowed(mode, 'uniform') and properties.get('Uniform elongation warning'):
        failures.append(properties['Uniform elongation warning'])
    if property_allowed(mode, 'ys') and properties.get('Fit review required'):
        if properties.get('Automatic fit warning'):
            failures.append(properties['Automatic fit warning'])
        if properties.get('Fit method') == 'Automatic' and properties.get('Automatic fit sensitivity warning'):
            failures.append(properties['Automatic fit sensitivity warning'])
        if properties.get('Yield status') != 'resolved':
            failures.append('Yield fit: ' + (properties.get('Notes') or 'unresolved fit.'))
        r2 = properties.get('Elastic fit R2', np.nan)
        threshold = properties['R2 warning threshold']
        if not np.isfinite(r2):
            failures.append('Elastic fit: R² unavailable.')
        elif r2 < threshold:
            failures.append(f'Elastic fit: R² {r2:.5f} below threshold {threshold:.5f} (checked before rounding).')
        if str(properties.get('Override status', '')).startswith('Stale'):
            failures.append('Fit override: source changed; saved override was not applied.')
    gauge = gauge or {}
    if property_allowed(mode, 'el') and properties.get('Fracture detection status') == 'Not detected':
        failures.append('CSV fracture not detected: ' + properties.get('Fracture detection reason', '') +
                        '. Fracture EL/toughness unavailable; inspect the full curve.')
    if property_allowed(mode, 'el') and properties.get('Fracture review required'):
        failures.append(properties.get('Fracture review reason') or 'EL endpoint needs review.')
    if property_allowed(mode, 'el') and gauge.get('Elongation basis') == 'Estimated standard gauge':
        if gauge.get('Gauge correction status') != 'Applied':
            failures.append('Gauge reconstruction: ' + gauge.get('Gauge correction status', 'unavailable'))
        for key in ('Gauge reconstruction notes',):
            if gauge.get(key):
                failures.append('Gauge reconstruction: ' + gauge[key])
    return '\n'.join(dict.fromkeys(failures))


def property_tables(records, spec, engine, instron, project=None):
    samples, diagnostics, comparison, summaries, uniform = [], [], [], [], []
    fractions = spec.get('landmark_yield_fit_fractions', engine.LANDMARK_YIELD_FIT_FRACTIONS)
    ra = reduction_area_values(project)
    has_ra = any(specimen_id(row) in ra for rows in records.values() for row in rows)
    metrics = table_metrics(include_ra=has_ra)
    for group, rows in records.items():
        properties, references = [], []
        elongations = []
        group_counts = dict.fromkeys((key for key, _ in GROUP_COUNTS), 0)
        for row in rows:
            p = engine.specimen_properties(row, fractions, engine.LANDMARK_YIELD_R2_WARNING, apply_policy=False)
            if has_ra:
                p = {**p, RA_FIELD: ra.get(specimen_id(row), np.nan)}
            measured = engine.specimen_properties(row.get('_measured_record', row), fractions, engine.LANDMARK_YIELD_R2_WARNING, apply_policy=False)
            reference = instron.match(group, row)
            selection = selection_state(row, spec, project)
            included = selection['included']
            mode = selection['mode']
            if selection.get('identity_review'):
                p = analysis_properties({'_data_mode': 'exclude'}, p)
            el_report = elongation_report(row, reference, measured)
            if included:
                properties.append(analysis_properties({'_data_mode': mode}, p))
                references.append({**reference, 'values': {
                    key: value if property_allowed(mode, key) else np.nan
                    for key, value in reference['values'].items()}})
                elongations.append({key: value if property_allowed(mode, 'el') else np.nan
                                    for key, value in el_report.items()})
                group_counts['Tensile shape n'] += curve_allowed({'_data_mode': mode})
                group_counts['Pre-UTS shape n'] += curve_allowed({'_data_mode': mode}, prepeak=True)
            identity = {'Included': included, 'Group': group, 'Sample': row['sample'],
                        'Data use mode': mode, 'Data use': DATA_MODES[mode],
                        'Global data use mode': selection['global_mode'],
                        'Excluded properties': ', '.join(
                            label if not property_allowed(mode, field) else label + ' (Calc)'
                            for label, _, field, _ in metrics if not property_allowed(mode, field, calculated=True)),
                        'Specimen ID': specimen_id(row),
                        'Exclusion Reason': selection['reason'], 'Inclusion Scope': selection['scope'],
                        'Global Included': selection['global_included'], 'Global Exclusion Reason': selection['global_reason']}
            checks = specimen_check_failures(p, reference, row.get('_gauge'), mode)
            from tensile.storage.locations import location_details
            location = location_details(row, project or {}, group)
            checks = '\n'.join(filter(None, [checks, selection.get('duplicate_review'), selection.get('identity_review'),
                location['Location review'],
                *row.get('_measured_record', row).get('_acquisition', {}).get('import_warnings', [])]))
            review = review_fields(checks, row, p, reference, project)
            fit_fields = {key: p[key] for key in ('Fit method', 'Override status', 'Fit review required')}
            fit_fields['Fit review required'] &= property_allowed(mode, 'ys')
            saved_fit = row.get('_fit_override') or {}
            samples.append({**identity, **review, 'Instron Specimen Label': reference['label'],
                            'Duplicate review': selection.get('duplicate_review', ''),
                            'Identity review': selection.get('identity_review', ''),
                            'Instron Match': reference['status'],
                            'Instron availability': reference.get('availability', 'matched'),
                            'Instron Summary Format': reference.get('source_format', 'CSV'),
                            'Instron Row': reference['index'] if reference.get('source') else None,
                            **fit_fields, '0.2% Offset Yield Strength (MPa)': p['Yield (MPa)'],
                            'UTS (MPa)': p['UTS (MPa)'], 'Uniform Elongation (%)': p['Uniform elongation (%)'],
                            'Failure Elongation (%)': p['Failure elongation (%)'],
                            'Toughness (MJ/m^3)': p['Toughness (MJ/m^3)'], 'Fitted E (GPa)': p['Fitted E (GPa)'],
                            'Yield Strain (%)': p['Yield strain (%)'], 'Elastic Fit R2': p['Elastic fit R2'],
                            'Yield Status': p['Yield status'], 'Yield Notes': p['Notes'], 'Source File': row['source_file']})
            if has_ra:
                samples[-1][RA_FIELD] = p[RA_FIELD]
            samples[-1].update(row.get('_gauge', {}))
            samples[-1].pop('Estimated failure elongation (%)', None)
            samples[-1].update(el_report)
            if not property_allowed(mode, 'el'):
                samples[-1]['EL plot source'] = 'Excluded'
            samples[-1].update({'Measured failure elongation (%)': measured['Failure elongation (%)'],
                               'Measured toughness (MJ/m^3)': measured['Toughness (MJ/m^3)'],
                               'Width (mm)': reference['values'].get('width', np.nan),
                               'Thickness (mm)': reference['values'].get('thickness', np.nan)})
            diagnostics.append({**identity, **review, 'Checks': checks, **reference.get('check_values', {}),
                                **location,
                                'Acquisition units': json.dumps(row.get('_measured_record', row).get('_acquisition', {}).get('unit_declarations', {})),
                                'Strain reversal count': row.get('_measured_record', row).get('_acquisition', {}).get('strain_reversal_count', 0),
                                'Acquisition notes': '\n'.join(row.get('_measured_record', row).get('_acquisition', {}).get('import_notes', [])),
                                'Uniform elongation peak span (%)': p.get('Uniform elongation peak span (%)', np.nan),
                                **{k: p.get(k) for k in ('Calc UTS method', 'Calc UTS status', 'Calc UTS smoother',
                                    'Calc UTS review', 'Calc UTS selection', 'Calc UTS descending crossings',
                                    'Calc UTS SG window (pp)', 'Calc UTS SG order',
                                    'Highest crossing stress (MPa)', 'Highest crossing strain (%)',
                                    'Recorded peak stress (MPa)', 'Recorded peak strain (%)',
                                    'Calc UTS spline smoothing', 'Calc UTS spline requested scale (pp)',
                                    'Calc UTS spline effective scale (pp)', 'Calc UTS spline sharp-peak protection',
                                    'Calc UTS stress fit segment count', 'Calc UTS stress fit segment diagnostics',
                                    'Calc UTS stress noise model', 'Calc UTS stress noise status',
                                    'Calc UTS standardized stress noise scale (MPa)', 'Calc UTS global stress noise estimate (MPa)',
                                    'Calc UTS local stress noise minimum (MPa)', 'Calc UTS local stress noise median (MPa)',
                                    'Calc UTS local stress noise maximum (MPa)', 'Calc UTS stress noise window (points)',
                                    'Calc UTS stress noise global fallback points',
                                    'Calc UTS weighted stress fit RMS (MPa)', 'Calc UTS unweighted stress fit RMS (MPa)',
                                    'Calc UTS Hampel despiking', 'Calc UTS rolling median')},
                                'UTS-compatible rows (review only)': reference.get('identity_review_note', ''),
                                **fit_fields, 'Source File': row['source_file'], 'Source SHA256': row.get('source_sha256', ''),
                                'R2 warning threshold': p['R2 warning threshold'], 'Fit Point Count': p['Fit point count'],
                                'Fit Lower Strain (%)': p['Fit lower strain (%)'], 'Fit Upper Strain (%)': p['Fit upper strain (%)'],
                                'Automatic 0.2% YS (MPa)': p['Automatic Yield (MPa)'],
                                'Automatic E (GPa)': p['Automatic Fitted E (GPa)'],
                                'Automatic R2': p['Automatic Elastic fit R2'],
                                'Override Reason': saved_fit.get('reason', ''), 'Override Saved At': saved_fit.get('saved_at', ''),
                                'Override Definition': json.dumps(saved_fit, sort_keys=True) if saved_fit else '',
                                'Yield Method': p['Yield method'], 'Yield Status': p['Yield status'], 'Yield Notes': p['Notes'],
                                'Automatic fit strategy': p.get('Automatic fit strategy', ''),
                                'Automatic fit support': p.get('Automatic fit support', ''),
                                'Automatic fit half-slope difference (%)': p.get('Automatic fit half-slope difference (%)', np.nan),
                                'Automatic fit warning': p.get('Automatic fit warning', ''),
                                **{key: value for key, value in p.items() if key.startswith('Automatic fit sensitivity')},
                                'Fitted E (GPa)': p['Fitted E (GPa)'], 'Elastic Fit R2': p['Elastic fit R2'],
                                'Elastic Intercept (MPa)': p['Elastic intercept (MPa)'],
                                'Fit Lower Stress (MPa)': p['Fit lower stress (MPa)'], 'Fit Upper Stress (MPa)': p['Fit upper stress (MPa)'],
                                'Instron Match': reference['status'], 'Instron Row': reference['index'],
                                'Instron Specimen Label': reference['label'], 'Instron Excluded': reference['excluded'],
                                'Instron Notes': reference['notes'], 'Instron Summary File': reference['source'],
                                'Instron identity verified': reference.get('identity_verified', False),
                                'Instron candidate values (unverified inspection only)': json.dumps(reference.get('candidate_values', {})),
                                'Instron Summary Format': reference.get('source_format', 'CSV'),
                                'Instron PDF Pages': reference.get('source_pages', ''),
                                'Instron Summary SHA256': reference['sha256'],
                                'Instron Thickness (mm)': reference['values'].get('thickness', np.nan),
                                'Instron Width (mm)': reference['values'].get('width', np.nan),
                                'Instron Gauge Length (mm)': reference['values'].get('gauge', np.nan)})
            for label, unit, field, ref_key in metrics:
                if (ref_key is None or label == 'Failure elongation' or
                        not any(source == 'Instron' for source, _ in property_table_sources(label))):
                    continue
                calculated, reported = measured[field], reference['values'].get(ref_key, np.nan)
                eligible = included and property_allowed(mode, field, calculated=True)
                paired = bool(eligible and np.isfinite(calculated) and np.isfinite(reported))
                difference = calculated - reported if paired else np.nan
                comparison.append({**identity, 'Checks': checks, 'Property': label, 'Unit': unit, 'Calculated': calculated, 'Instron': reported,
                                   'Difference (calc - Instron)': difference,
                                   'Difference Unit': 'percentage points' if unit == '%' else unit,
                                   'Difference (%)': 100 * difference / reported if paired and reported != 0 else np.nan,
                                   'Paired': paired, 'Property included': eligible, 'Instron Match': reference['status'],
                                   'Instron Specimen Label': reference['label'], 'Instron Row': reference['index'],
                                   'Notes': ' '.join(filter(None, [p['Notes'] if ref_key in ('ys', 'e') else '', reference['notes']])),
                                   'Source File': row['source_file'], 'Instron Summary File': reference['source'],
                                   'Instron Summary Format': reference.get('source_format', 'CSV')})
        for label, unit, field, ref_key in metrics:
            sources = ([(source, [report[key] for report in elongations]) for source, key in EL_SOURCE_FIELDS]
                       if label == 'Failure elongation' else
                       [(source, [p[field] for p in properties] if source in ('Calculated', 'Measured') else
                         [r['values'].get(ref_key, np.nan) for r in references])
                        for source, _ in property_table_sources(label)])
            for source, values in sources:
                summaries.append({'Group': group, 'Property': label, 'Unit': unit, 'Source': source,
                                  'Selected Specimens': len(properties), 'Available Specimens': len(rows),
                                  **group_counts, **_stats(values)})
        stats = _stats([p['Uniform elongation (%)'] for p in properties])
        uniform.append({'Group': group, 'n': stats['n'], 'Uniform Elongation Mean (%)': stats['Mean'],
                        'Uniform Elongation SD (%)': stats['SD']})
    comparisons = pd.DataFrame(comparison)
    paired_stats = []
    if len(comparisons):
        for (group, metric, unit), frame in comparisons.groupby(['Group', 'Property', 'Difference Unit'], sort=False):
            pairs = frame[frame['Paired'] & frame['Included']]
            difference = pairs['Difference (calc - Instron)'].to_numpy(dtype=float)
            stats = _stats(difference)
            paired_stats.append({'Group': group, 'Property': metric, 'Unit': unit, 'n paired': stats['n'],
                                 'Mean Difference': stats['Mean'], 'SD Difference': stats['SD'],
                                 'Mean Absolute Difference': float(np.mean(np.abs(difference))) if len(difference) else np.nan,
                                 'Max Absolute Difference': float(np.max(np.abs(difference))) if len(difference) else np.nan})
    details = pd.DataFrame(summaries)
    summary = summary_wide(details)
    sample_frame = pd.DataFrame(samples)
    if not sample_frame.empty and 'Elongation basis' in sample_frame:
        for group, frame in sample_frame.groupby('Group', sort=False):
            mask = summary['Group'] == group
            eligible = frame.loc[frame['Included'] & frame['Data use mode'].map(lambda mode: property_allowed(mode, 'el'))]
            summary.loc[mask, 'Elongation basis'] = eligible['Elongation basis'].iloc[0] if len(eligible) else 'Excluded'
            summary.loc[mask, 'Target gauge length (mm)'] = eligible['Target gauge length (mm)'].iloc[0] if len(eligible) else np.nan
            for field in ('Measured toughness (MJ/m^3)', 'Estimated toughness (MJ/m^3)'):
                for stat, value in _stats(eligible[field]).items():
                    if stat in ('Mean', 'SD', 'n'):
                        summary.loc[mask, field + ' · ' + stat] = value
    return {'tensile_samples': sample_frame, 'tensile_summary': summary,
            'tensile_summary_details': details,
            'instron_comparison': comparisons, 'instron_comparison_summary': pd.DataFrame(paired_stats),
            'specimen_diagnostics': pd.DataFrame(diagnostics), 'uniform_elongation_summary': pd.DataFrame(uniform)}


def summary_wide(details):
    """One group per row; keep numeric means/SD/n for Excel, not formatted strings."""
    rows = []
    if details.empty:
        return pd.DataFrame()
    for group, data in details.groupby('Group', sort=False):
        row = {'Group': group, 'Included n': int(data.iloc[0]['Selected Specimens']),
               'Available n': int(data.iloc[0]['Available Specimens'])}
        row.update({key: int(data.iloc[0][key]) for key, _ in GROUP_COUNTS if key in data})
        for label, unit, _, _ in table_metrics(details):
            for source, short in property_table_sources(label):
                item = data[(data.Property == label) & (data.Source == source)].iloc[0]
                for statistic in ('Mean', 'SD', 'n'):
                    column = f'{property_column(label, unit, short)} · {statistic}'
                    row[column] = item[statistic]
        rows.append(row)
    return pd.DataFrame(rows)


def summary_copy_frame(summary, *, source='calc', statistics='mean', properties='core',
                       reconstruct=False, group_counts=False):
    """Select visible/copyable columns without changing Summary calculations."""
    if summary.empty:
        return summary
    sources = {'calc': ('Calc',), 'instron': ('Instron',),
               'both': ('Calc', 'Instron')}[source]
    stats = {'mean': ('Mean',), 'sd': ('Mean', 'SD'),
             'all': ('Mean', 'SD', 'n')}[statistics]
    core = {'0.2% yield strength', 'UTS', 'Failure elongation', RA_METRIC[0]}
    columns = ['Group']
    if group_counts:
        columns.extend(('Included n', 'Available n'))
        columns.extend(key for key, _ in GROUP_COUNTS if key in summary)
    for label, unit, _, _ in table_metrics(summary):
        if properties == 'core' and label not in core:
            continue
        available = {short for _, short in property_table_sources(label)}
        selected_sources = ('Reconstruct',) if reconstruct and label == 'Failure elongation' else sources
        if label == RA_METRIC[0]:
            selected_sources = ('Measured',)
        for short in selected_sources:
            if short not in available:
                continue
            columns.extend(f'{property_column(label, unit, short)} · {stat}' for stat in stats)
    return summary.loc[:, columns]


def summary_html(details, color_map=None, group_labels=None):
    if details.empty:
        return '<p>No matching groups.</p>'
    has_inclusion_details = all(key in details for key, _ in GROUP_COUNTS)
    # Size the three display tracks once per property/source column, not per
    # cell. Tabular digits and fixed decimal places then align both numbers
    # and every ± down the column, even when one SD has an extra digit.
    tracks = {}
    for key, data in details.groupby(['Property', 'Source'], sort=False):
        mean_width = max(2, max(len(_display_cell(value)) for value in data['Mean']))
        sd_values = [_display_cell(value) for value in data.loc[data['n'] > 1, 'SD']]
        sd_width = max(2, max(map(len, sd_values))) if sd_values else 0
        tracks[key] = (f'--tw-mean-width:{mean_width}ch;--tw-sd-width:{sd_width}ch;'
                       f'--tw-pm-width:{".8em" if sd_values else "0px"};'
                       f'--tw-stat-gap:{".3em" if sd_values else "0px"};')
    result = ['''<style>
      .tw18-table-panel {max-width:100%;box-sizing:border-box;}
      .tw18-table-panel .widget-html-content {width:100%;min-width:0;max-width:100%;flex:1 1 0%;box-sizing:border-box;white-space:normal;}
      .tw18-table-panel p {white-space:normal;line-height:1.4;}
      .tw-summary {overflow:auto;width:max-content;min-width:0;max-width:100%;max-height:510px;box-sizing:border-box;border:1px solid var(--tw-border, #cbd5e1);}
      .tw-summary:focus-visible {outline:2px solid var(--tw-accent, #1767a5);outline-offset:-2px;}
      .tw-summary table {border-collapse:separate;border-spacing:0;font:12px/1.4 Arial,sans-serif;width:max-content;}
      .tw-summary th,.tw-summary td {padding:8px 10px;border-bottom:1px solid var(--tw-border, #dce3e9);white-space:nowrap;text-align:right;}
      .tw-summary th {background:var(--tw-table-head-bg, #e8eef4);color:var(--tw-table-head-text, #152c3f);text-align:center;position:sticky;top:0;z-index:2;}
      .tw-summary thead tr:nth-child(2) th {top:33px;}
      .tw-summary td {background:var(--tw-panel-bg, #fff);font-variant-numeric:tabular-nums lining-nums;}
      .tw-summary tbody tr:nth-child(even) td {background:var(--tw-table-stripe-bg, #f6f8fa);}
      .tw-summary td:first-child {position:sticky;left:0;text-align:left;z-index:1;}
      .tw-summary th:first-child[rowspan] {left:0;z-index:3;}
      .tw-summary small {display:block;color:var(--tw-muted, #526170);}
      .tw-summary .tw-count-toggle {display:flex;justify-content:center;align-items:center;gap:.3em;
        margin-top:.15em;font-weight:normal;color:var(--tw-muted, #526170);cursor:pointer;}
      .tw-summary .tw-count-toggle input {margin:0;accent-color:var(--tw-accent, #1767a5);}
      .tw-summary .tw-count-detail {display:none;}
      .tw-summary:has(.tw-count-toggle input:checked) .tw-count-detail {display:block;}
      .tw-summary:has(.tw-count-toggle input:checked) .tw-count-compact {display:none;}
      .tw-summary .tw-counts {display:grid;grid-template-columns:auto auto;column-gap:1ch;row-gap:1px;}
      .tw-summary .tw-count-label {text-align:left;color:var(--tw-muted, #526170);}
      .tw-summary .tw-property-counts {width:100%;margin-top:.45em;font-size:.94em;}
      .tw-summary .tw-property-counts th,.tw-summary .tw-property-counts td {
        padding:0 .35em;position:static;background:none;border:0;text-align:right;}
      .tw-summary .tw-count-source {color:var(--tw-muted, #526170);}
      .tw-summary .tw-property-counts th:first-child {padding-left:0;text-align:left;}
      .tw-summary .property-start {border-left:1px solid var(--tw-border, #cbd5e1);}
      .tw-summary .tw-summary-stat {display:inline-grid;grid-template-columns:var(--tw-mean-width) var(--tw-pm-width) var(--tw-sd-width);column-gap:var(--tw-stat-gap);align-items:baseline;text-align:right;}
      .tw-summary .tw-summary-pm {text-align:center;}
      </style><div class="tw-summary" tabindex="0" role="region" aria-label="Summary properties; scroll horizontally for additional columns"><table><thead><tr>
      <th rowspan="2" scope="col">Group</th><th rowspan="2" scope="col">Included n''']
    if has_inclusion_details:
        result.append('<label class="tw-count-toggle" title="Show shape and per-property source counts">'
                      '<input type="checkbox" aria-label="Show detailed specimen inclusion counts" /> Details</label>')
    result.append('</th>')
    for label, unit, _, _ in table_metrics(details):
        result.append(f'<th colspan="{len(property_table_sources(label))}" scope="colgroup" class="property-start">{escape(property_title(label))} ({escape(unit)})</th>')
    result.append('</tr><tr>')
    for label, _, _, _ in table_metrics(details):
        for index, (_, short) in enumerate(property_table_sources(label)):
            css = ' class="property-start"' if index == 0 else ''
            result.append(f'<th{css} scope="col">{escape(short)}</th>')
    result.append('</tr></thead><tbody>')
    for group, data in details.groupby('Group', sort=False):
        included = int(data.iloc[0]['Selected Specimens'])
        available = int(data.iloc[0]['Available Specimens'])
        badge = group_badge(group, (color_map or {}).get(group), (group_labels or {}).get(group))
        count_lines = [(label, int(data.iloc[0][key])) for key, label in GROUP_COUNTS if key in data]
        if data.Property.eq(RA_METRIC[0]).any():
            count_lines.append(('Measured RA', int(data.loc[data.Property == RA_METRIC[0], 'n'].iloc[0])))
        compact = f'<div class="tw-count-compact">{included}<small>of {available}</small></div>'
        if has_inclusion_details:
            counts = ''.join(f'<span class="tw-count-label">{label}</span><span>{n} / {available}</span>'
                             for label, n in count_lines)
            property_counts = []
            for label, short_label in (('0.2% yield strength', 'YS'), ('UTS', 'UTS'),
                                       ('Failure elongation', 'EL')):
                by_source = data.loc[data.Property == label].set_index('Source')['n']
                calc = int(by_source.get('Calculated', by_source.get('Calc', 0)))
                instron = int(by_source.get('Instron', 0))
                reconstructed = int(by_source.get('Reconstruct', 0))
                property_counts.append(f'<tr><th scope="row">{short_label}</th><td>{calc}</td><td>{instron}</td>'
                                       + (f'<td>{reconstructed}</td>' if label == 'Failure elongation' and reconstructed
                                          else '<td></td>') + '</tr>')
            reconstructed_heading = ('<th scope="col" class="tw-count-source">Recon.</th>'
                                     if any(int(n) for n in data.loc[data.Source == 'Reconstruct', 'n'])
                                     else '<th scope="col"></th>')
            count_cell = (compact + f'<div class="tw-count-detail"><div class="tw-counts">{counts}</div>'
                          '<table class="tw-property-counts" aria-label="Valid specimens per property source">'
                          '<thead><tr><td></td><th scope="col" class="tw-count-source">Calc</th><th scope="col" class="tw-count-source">Instron</th>'
                          + reconstructed_heading + '</tr></thead><tbody>'
                          + ''.join(property_counts) + '</tbody></table></div>')
        else:
            count_cell = compact
        result.append(f'<tr><td>{badge}</td><td>{count_cell}</td>')
        for label, unit, _, _ in table_metrics(details):
            for index, (source, _) in enumerate(property_table_sources(label)):
                item = data[(data.Property == label) & (data.Source == source)].iloc[0]
                n = int(item['n'])
                css = ' class="property-start"' if index == 0 else ''
                if source in ('Reconstruct', 'Measured') and n == 0:
                    result.append(f'<td{css}></td>')
                    continue
                mean = _display_cell(item['Mean'])
                pm, sd = ('±', _display_cell(item['SD'])) if n > 1 else ('', '')
                value = (f'<span class="tw-summary-stat" style="{tracks[label, source]}">'
                         f'<span class="tw-summary-mean">{mean}</span> '
                         f'<span class="tw-summary-pm">{pm}</span> '
                         f'<span class="tw-summary-sd">{sd}</span></span>')
                if n != included or label == RA_METRIC[0]:
                    value += f'<small>n = {n}</small>'
                result.append(f'<td{css}>{value}</td>')
        result.append('</tr>')
    return ''.join(result) + '</tbody></table></div>'


def import_status_notice(frames):
    """Import failures stay visible even if no numerical specimen row exists."""
    summary = frames.get('import_summary', pd.DataFrame())
    issues = frames.get('import_diagnostics', pd.DataFrame())
    columns = ('Group', 'Tests found', 'Curves loaded', 'Duplicate candidates', 'Imports needing attention')
    counts = ''
    if not summary.empty:
        rows = ''.join('<tr>' + ''.join('<td style="padding:5px 12px;text-align:' +
                       ('left' if column == 'Group' else 'right') + '">' +
                       escape(str(row.get(column, 0))) + '</td>' for column in columns) + '</tr>'
                       for _, row in summary.iterrows())
        counts = ('<details style="margin:8px 0"><summary>Import summary</summary>'
                  '<div style="overflow-x:auto"><table><thead><tr>' +
                  ''.join('<th scope="col" style="padding:5px 12px">' + column + '</th>' for column in columns) +
                  '</tr></thead><tbody>' + rows + '</tbody></table></div></details>')
    messages = [escape(' · '.join(str(row.get(k, '')) for k in ('Group', 'File', 'Reason') if row.get(k)))
                for _, row in issues.iterrows()]
    return counts + (
        '<div style="background:var(--tw-warning-bg, #fff4dc);color:var(--tw-warning-text, inherit);border-left:3px solid var(--tw-warning-border, #c76b00);padding:10px"><b>Import review</b><br>' +
        '<br>'.join(messages) + '</div>' if messages else '')


def summary_source_notice(samples):
    """Availability is context, not an invented identity-check failure."""
    if samples.empty or 'Instron availability' not in samples:
        return ''
    messages = []
    for availability, source_format, title, explanation in (
            ('csv_only', None, 'No Instron summary CSV or PDF',
             'Raw curves and Calc values are available. Filenames identify specimens; Instron comparisons are unavailable.'),
            ('matched', 'PDF', 'PDF summary fallback',
             'Instron values use the report’s printed precision. Source files and pages are recorded in the inspector and Audit.')):
        selected = samples['Instron availability'].eq(availability)
        if source_format:
            selected &= samples['Instron Summary Format'].eq(source_format)
        groups = []
        for group, rows in samples.loc[selected].groupby('Group', sort=False):
            total = int(samples['Group'].eq(group).sum())
            label = str(group) + (f' ({len(rows)}/{total} specimens)' if len(rows) < total else '')
            groups.append(escape(label))
        if groups:
            messages.append('<p><b>' + title + ':</b> ' + '; '.join(groups) + '. ' + explanation + '</p>')
    return ''.join(messages)


class PropertyTablesView:
    """Filterable, sortable HTML tables inside the existing Jupyter workbench."""
    def __init__(self, widgets, on_selection=None, inspect_loader=None, on_fit_apply=None, on_threshold=None, on_failure_apply=None, group_loader=None, aligned_group_loader=None, on_review=None,
                 uts_group_loader=None, get_uts_settings=None, apply_uts_settings=None):
        from tensile.ui.inspector import SpecimenInspector
        from tensile.ui.comparison import ComparisonView
        from tensile.ui.group_review import GroupCurveReview
        from tensile.analysis.group_significance import GroupSignificanceView
        from tensile.ui.exclusion_impact import ExclusionImpactView
        from tensile.ui.yield_review import GroupYieldReview
        from tensile.ui.popup import SettingsPopup
        w = widgets
        self.frames = {}
        self.pending_groups = []
        self._pending_catalogue = []
        self._selected_groups = None
        self.color_map = {}
        self.group_labels = {}
        self.group_order = []
        self._threshold_sync = False
        self.on_threshold = on_threshold
        self.threshold = w.BoundedFloatText(value=.98, min=0, max=1, step=.001,
            description='R² warning threshold:', continuous_update=False, style={'description_width': 'initial'},
            tooltip='Flag fits below this R² for review in all analyses. Does not exclude specimens or change the fit.',
            layout=w.Layout(width='300px', max_width='100%'))
        self.threshold_status = notice_widget(w)
        self.threshold.observe(self._threshold_changed, names='value')
        self.review_popup = SettingsPopup(w, width='540px')
        self.summary_data_popup = SettingsPopup(w, width='1100px')
        self.summary_copy = SummaryCopyTable()
        self.summary_source = w.ToggleButtons(options=[('Calc', 'calc'), ('Instron', 'instron'), ('Both', 'both')],
            value='calc', tooltips=['Calculated values', 'Instron values', 'Calculated and Instron values'],
            layout=w.Layout(width='auto'))
        self.summary_statistics = w.ToggleButtons(options=[('Mean', 'mean'), ('+ SD', 'sd'), ('+ SD + n', 'all')],
            value='mean', tooltips=['Means only', 'Means and sample standard deviations',
                                     'Means, sample standard deviations and property-specific counts'],
            layout=w.Layout(width='auto'))
        self.summary_properties = w.ToggleButtons(options=[('Core properties', 'core'), ('All properties', 'all')],
            value='core', tooltips=['Yield strength, ultimate strength, failure elongation and measured RA when available',
                                    'All summary properties'],
            layout=w.Layout(width='auto'))
        self.summary_reconstruct = w.ToggleButton(description='Use reconstructed EL', value=False,
            tooltip='Replace the selected failure-elongation source columns with reconstructed EL.',
            layout=w.Layout(width='auto'))
        self.summary_group_counts = w.ToggleButton(description='Group counts', value=False,
            tooltip='Show included and available specimen counts for each group.',
            layout=w.Layout(width='auto'))
        for control in (self.summary_source, self.summary_statistics, self.summary_properties):
            control.add_class('tw-summary-segment')
        for control in (self.summary_reconstruct, self.summary_group_counts):
            control.add_class('tw-summary-extra')
        self.summary_copy_help = help_widget(w, 'Copying summary cells',
            'Drag column headers to reorder them, or drag across cells to select a rectangle. '
            'Ctrl/Cmd+C copies selected cells as TSV; the buttons copy '
            'the selection or all visible columns as CSV/TSV. Missing values stay blank and numbers retain full precision. '
            'Measured reduction in area is included with either source selection when available.')
        self.summary_copy_controls = w.VBox([
            control_row(w, [w.HTML('<b>Source</b>'), self.summary_source,
                            w.HTML('<b>Statistics</b>'), self.summary_statistics]),
            control_row(w, [w.HTML('<b>Properties</b>'), self.summary_properties,
                            self.summary_reconstruct, self.summary_group_counts, self.summary_copy_help])],
            layout=w.Layout(width='100%', min_width='0', grid_gap='6px'))
        self.summary_copy_controls.add_class('tw-summary-copy-controls')
        for control in (self.summary_source, self.summary_statistics, self.summary_properties,
                        self.summary_reconstruct, self.summary_group_counts):
            control.observe(self._summary_display_changed, names='value')
        self.summary_data_button = w.Button(description='Selectable summary table', icon='table',
            disabled=True, tooltip='Open a spreadsheet-style Summary with separate mean, SD and n cells and CSV/TSV copying.',
            layout=w.Layout(width='auto'))
        self.summary_data_button.on_click(self._open_summary_data)
        self.review_settings = w.Button(description='Review settings', icon='cog',
            tooltip='Set the elastic-fit R² warning threshold for all analyses. Does not change calculations or exclude data.',
            layout=w.Layout(width='auto'))
        self.review_settings.on_click(lambda _: self.review_popup.open('Specimen review settings', [
            self.threshold,
            w.HTML('<p class="tw-settings-hint">Fits below this R² are flagged for review in all analyses. '
                   'Calculations and specimen inclusion are unchanged.</p>'), self.threshold_status]))
        self.review_only = w.Checkbox(value=False, description='Only specimens needing review', indent=False,
                                     tooltip='Fit, fracture/EL, gauge reconstruction and Instron checks. Does not exclude specimens.',
                                     layout=w.Layout(width='auto'))
        self.filter = w.Text(description='Filter:', placeholder='Group, specimen or filename', continuous_update=False,
                             style={'description_width': 'initial'}, layout=w.Layout(width='320px', max_width='100%'))
        self.filter.tooltip = 'Filter the displayed rows by name or filename. This does not change specimen inclusion.'
        self.sort = w.Dropdown(description='Sort:', options=['Group', 'Sample', '0.2% Offset Yield Strength (MPa)',
                              'UTS (MPa)'], style={'description_width': 'initial'},
                              layout=w.Layout(width='290px', max_width='100%'))
        self.sort.tooltip = 'Group follows Sample group order, directly below the sample selector. Other sorts override it.'
        self.descending = w.Checkbox(description='Descending', indent=False, layout=w.Layout(width='auto'))
        self.descending.tooltip = 'Reverse the selected table sort order. Plot ordering is unchanged.'
        self.panels = [w.HTML(layout=w.Layout(width='100%', min_width='0', max_width='100%', overflow='hidden', margin='0')) for _ in range(2)]
        for panel in self.panels:
            panel.add_class('tw18-table-panel')
        self.inspector = SpecimenInspector(w, loader=inspect_loader, on_apply=on_fit_apply, on_failure_apply=on_failure_apply, on_review=on_review,
            on_uts_settings=self.show_group_uts)
        self.specimens = SpecimenTable(on_selection=on_selection, on_inspect=self.open_inspector,
                                      layout=w.Layout(width='100%', min_width='0', margin='0'))
        self.specimen_help = w.Accordion(children=[self.panels[1]], selected_index=None,
                                          layout=w.Layout(width='100%', min_width='0'))
        self.specimen_help.set_title(0, 'About the specimen table · inclusion, checks and data sources')
        self.show_fully_excluded = w.Checkbox(value=True, description='Show fully excluded specimens', indent=False,
            tooltip='Show or hide fully excluded rows in this list only. Statistics and exports are unchanged.',
            layout=w.Layout(width='auto'))
        self.show_fully_excluded.observe(lambda _: self._render_specimens(), names='value')
        specimen_panel = w.VBox([self.show_fully_excluded, self.specimen_help, self.specimens], layout=w.Layout(width='100%', min_width='0', overflow='hidden', margin='0'))
        self.comparison = ComparisonView(w)
        self.group_review = GroupCurveReview(w, loader=group_loader, aligned_loader=aligned_group_loader,
                                           on_selection=on_selection, on_inspect=self.open_inspector)
        self.yield_review = GroupYieldReview(w, loader=group_loader, on_inspect=self.open_inspector)
        from tensile.storage.settings import uts_processing
        self.uts_review = GroupYieldReview(w, loader=uts_group_loader, on_inspect=self.open_uts_inspector,
            get_uts_settings=get_uts_settings or (lambda group=None: uts_processing({}) if group is None else None), apply_uts_settings=apply_uts_settings)
        summary_panel = w.VBox([w.HBox([self.summary_data_button]), self.panels[0], self.comparison.ui],
                               layout=w.Layout(width='100%', min_width='0'))
        significance_sources = {'Calc': 'Calculated (selected fracture endpoint)',
                                'Reconstruct': 'Reconstructed (standard gauge)'}
        self.significance = GroupSignificanceView(w, {
            label: (unit, [(significance_sources.get(source, source), source)
                           for source, _ in property_table_sources(label)])
            for label, unit, _, _ in table_metrics(include_ra=True)})
        self.exclusion_impact = ExclusionImpactView(w, {
            label: (unit, [(significance_sources.get(source, source), source, short)
                           for source, short in property_table_sources(label)])
            for label, unit, _, _ in table_metrics(include_ra=True)}, self._html)
        self.tabs = w.Tab(children=[summary_panel, specimen_panel, self.group_review.ui,
                                   self.yield_review.ui, self.uts_review.ui, self.inspector.ui,
                                   self.exclusion_impact.ui, self.significance.ui],
                          layout=w.Layout(width='100%', min_width='0', margin='0'))
        for i, name in enumerate(['Summary', 'Specimens', 'Group curve review',
                                  'Group yield fits', 'Group UTS fits', 'Calculation inspector',
                                  'Exclusion impact', 'Group significance']):
            self.tabs.set_title(i, name)
        self.tabs.observe(lambda change: self.group_review.set_active(change['new'] == 2), names='selected_index')
        self.tabs.observe(lambda change: self.yield_review.set_active(change['new'] == 3), names='selected_index')
        self.tabs.observe(lambda change: self.uts_review.set_active(change['new'] == 4), names='selected_index')
        self.tabs.observe(lambda change: self.exclusion_impact.set_active(
            change['new'] == self.tabs.children.index(self.exclusion_impact.ui)), names='selected_index')
        self.tabs.observe(lambda change: self.significance.set_active(
            change['new'] == self.tabs.children.index(self.significance.ui)), names='selected_index')
        self.status = w.HTML('Select sample groups to load property tables.')
        self.source_status = notice_widget(w)
        table_help = help_widget(w, 'Tables and filters', 'Tables are independent of plot selection. Group statistics use sample SD and valid n. '
                                'Instron comparisons prefer CSV summaries, with PDF reports as a fallback. '
                                'Search and sort change the view only; Data use changes analysis contributions.')
        self.filter_bar = control_row(w, [self.filter, self.sort, self.descending, self.review_only, table_help])
        self.filter_bar.add_class('tw-table-filters')
        self.status.add_class('tw-table-status')
        self.ui = w.VBox([self.filter_bar, self.status, self.source_status, self.tabs,
                          self.review_popup.ui, self.summary_data_popup.ui],
                         layout=w.Layout(width='100%', min_width='0', overflow='hidden', grid_gap='10px'))
        for control in (self.filter, self.sort, self.descending, self.review_only):
            control.observe(lambda _: self.render(), names='value')

    def set_threshold(self, value):
        self._threshold_sync = True
        try:
            self.threshold.value = value
        finally:
            self._threshold_sync = False

    def _threshold_changed(self, change):
        if self._threshold_sync or self.on_threshold is None:
            return
        try:
            self.on_threshold(change['new'])
            self.threshold_status.value = 'Saved for all analyses; warning only.'
        except Exception as error:
            self.set_threshold(change['old'])
            self.threshold_status.value = '<b>Not saved:</b> ' + escape(str(error))

    def begin_update(self, groups, catalogue, selected_groups):
        """Replace only stale values with local progress; keep other rows usable."""
        self.pending_groups = list(groups)
        self._pending_catalogue = list(catalogue)
        self._selected_groups = list(selected_groups)
        for view in (self.yield_review, self.uts_review, self.group_review, self.inspector):
            view.mark_pending(groups)
        self.render()
        self._pending_rows()
        if not groups:
            from tensile.ui.activity import loading_html
            self.status.value = loading_html('Updating table presentation…')

    def end_update(self, message=None):
        self.pending_groups = []
        self._pending_catalogue = []
        self._selected_groups = None
        self.specimens.pending_groups = []
        self.specimens.rows = [row for row in self.specimens.rows if not row.get("placeholder")]
        for view in (self.yield_review, self.uts_review, self.group_review, self.inspector):
            view.mark_pending([])
            if getattr(view, 'active', False) and view.dirty:
                view._dispose()
                view.status.value = message or "Update cancelled."
        self.render()
        if not self.frames:
            self.panels[0].value = message or "Update cancelled."
        if message:
            self.status.value = message
            self.inspector.summary.value = '' if self.inspector._payload is None else self.inspector.summary.value
            if self.inspector._payload is None:
                self.inspector.uts_summary.value = ''

    def _pending_rows(self):
        if not self.pending_groups:
            return
        from tensile.ui.activity import loading_html
        if not self.specimens.columns:
            columns, groups, _ = specimen_table_data(pd.DataFrame(), pd.DataFrame())
            self.specimens.columns, self.specimens.column_groups = columns, groups
        rows = [r for r in self.specimens.rows if r['group'] in self._selected_groups]
        known = {r['id'] for r in rows}
        for entry in self._pending_catalogue:
            if entry['id'] in known or entry['group'] not in self.pending_groups:
                continue
            rows.append(dict(id=entry['id'], group=entry['group'],
                sample=entry['operator_label'] or entry['label'].split(' · ', 1)[-1],
                included=True, mode='all', global_mode='all', global_included=True,
                scope='global', reason='', values=[''] * len(self.specimens.columns),
                placeholder=True))
        with self.specimens.hold_sync():
            self.specimens.rows = rows
            self.specimens.pending_groups = self.pending_groups
        self.status.value = loading_html('Updating affected specimen values…')
        ready = self.frames.get('tensile_summary_details', pd.DataFrame())
        if 'Group' in ready:
            ready = ready.loc[ready.Group.isin(self._selected_groups) & ~ready.Group.isin(self.pending_groups)]
        self.panels[0].value = (summary_html(ready, self.color_map, self.group_labels)
            + '<table class="tw-pending-summary"><tbody>' + ''.join(
                '<tr><td>' + escape(self.group_labels.get(g, g)) + '</td><td>'
                + loading_html('Calculating summary…') + '</td></tr>' for g in self.pending_groups)
            + '</tbody></table>')

    def set_frames(self, frames, color_map=None, group_labels=None, group_order=None, *, group_nicknames=None):
        self.pending_groups = []
        self._pending_catalogue = []
        self._selected_groups = None
        self.specimens.pending_groups = []
        for view in (self.yield_review, self.uts_review, self.group_review, self.inspector):
            view.mark_pending([])
        self.frames = frames
        self.summary_data_button.disabled = frames['tensile_summary_details'].empty
        self.color_map = dict(color_map or {})
        self.group_labels = dict(group_labels or {})
        self.group_nicknames = dict(group_nicknames or {})
        self.group_order = list(group_order or [])
        self.significance.set_summary(frames['tensile_summary_details'], self.group_order,
                                      self.group_labels, self.color_map)
        self.exclusion_impact.set_frames(frames, self.group_order, self.group_labels, self.color_map)
        _, _, rows = specimen_table_data(frames['tensile_samples'], frames['instron_comparison'])
        self._present_rows(rows)
        self.group_review.set_rows(rows)
        self.yield_review.set_rows(rows)
        self.uts_review.set_rows(rows)
        self.render()

    def _populate_summary_data(self):
        summary = summary_wide(self._filtered(self.frames['tensile_summary_details']))
        summary = summary_copy_frame(summary, source=self.summary_source.value,
            statistics=self.summary_statistics.value, properties=self.summary_properties.value,
            reconstruct=self.summary_reconstruct.value, group_counts=self.summary_group_counts.value)
        columns, rows = summary_copy_rows(summary)
        self.summary_copy.set_data(columns, rows, color_map=self.color_map)

    def _present_rows(self, rows):
        for row in rows:
            row['group_color'] = self.color_map.get(row['group'], '')
            row['group_label'] = self.group_labels.get(row['group'], row['group'])
            row['group_nickname'] = self.group_nicknames.get(row['group'])

    def _summary_display_changed(self, _):
        if self.frames and self.summary_data_popup.overlay.layout.display != 'none':
            self._populate_summary_data()

    def _open_summary_data(self, _):
        if not self.frames:
            return
        self._populate_summary_data()
        self.summary_data_popup.open('Selectable Summary table', [
            self.summary_copy_controls,
            self.summary_copy])

    def open_inspector(self, ident):
        self.show_inspector()
        self.inspector.select(ident)

    def show_group_uts(self, ident=None):
        row = next((row for row in self.uts_review.rows if row['id'] == ident), None)
        if row is not None:
            self.uts_review.group.value = row['group']
        self.tabs.selected_index = self.tabs.children.index(self.uts_review.ui)

    def open_uts_inspector(self, ident):
        self.inspector.view.value = 'uts'
        self.open_inspector(ident)

    def show_inspector(self):
        self.tabs.selected_index = self.tabs.children.index(self.inspector.ui)

    def clear(self, message='Select sample groups to load property tables.'):
        self.frames = {}
        self.pending_groups = []
        self._pending_catalogue = []
        self._selected_groups = None
        self.specimens.pending_groups = []
        for view in (self.yield_review, self.uts_review, self.group_review, self.inspector):
            view.mark_pending([])
        self.summary_data_popup.close()
        self.summary_data_button.disabled = True
        self.summary_copy.set_data([], [])
        self.status.value = message
        for panel in self.panels:
            panel.value = ''
        self.specimens.rows = []
        self.specimens.context = uuid.uuid4().hex
        self.inspector.clear()
        self.comparison.clear()
        self.group_review.clear()
        self.yield_review.clear()
        self.uts_review.clear()
        self.significance.set_summary(None)
        self.exclusion_impact.set_frames(None)

    def _filtered(self, frame):
        if frame.empty:
            return frame
        if self.review_only.value and 'Specimen ID' in frame:
            samples = self.frames['tensile_samples']
            ids = set(samples.loc[specimen_review_mask(samples), 'Specimen ID'])
            frame = frame[frame['Specimen ID'].isin(ids)]
        text = self.filter.value.strip().casefold()
        if text:
            keys = [key for key in ('Group', 'Sample', 'Source File', 'Instron Specimen Label') if key in frame]
            mask = np.zeros(len(frame), dtype=bool)
            for key in keys:
                mask |= frame[key].astype(str).str.casefold().str.contains(text, regex=False, na=False).to_numpy()
            frame = frame.loc[mask]
        key = self.sort.value
        if key == 'Group':
            return sort_group_frame(frame, self.group_order, descending=self.descending.value)
        return frame.sort_values(key, ascending=not self.descending.value, kind='stable') if key in frame else frame

    @staticmethod
    def _html(frame):
        if frame.empty:
            return '<p>No matching rows.</p>'
        style = ('<style>.tw18-table-panel .widget-html-content{width:100%;min-width:0;box-sizing:border-box}'
                 '.tw18-table-panel p{white-space:normal;line-height:1.4}'
                 '.tw18-table{overflow:auto;max-height:510px;width:100%;border:1px solid var(--tw-border, #cbd5e1)}'
                 '.tw18-table table{border-collapse:collapse;width:100%;font-size:12px}'
                 '.tw18-table th{position:sticky;top:0;background:var(--tw-table-head-bg, #e8eef4);color:var(--tw-table-head-text, #152c3f);z-index:1;text-align:left}'
                 '.tw18-table th,.tw18-table td{padding:6px 9px;border-bottom:1px solid var(--tw-border, #dce3e9);min-width:70px;max-width:450px;overflow-wrap:anywhere}'
                 '.tw18-table tbody tr:nth-child(even){background:var(--tw-table-stripe-bg, #f6f8fa)}.tw18-table td{text-align:right}'
                 '.tw18-table .tw-fit{width:210px;text-align:left;line-height:1.4}'
                 '.tw18-table .tw-fit summary{cursor:pointer;color:var(--tw-link, #1767a5);white-space:normal}'
                 '.tw18-table .tw-fit summary span{display:block;padding-left:14px;font-size:11px}'
                 '.tw18-table .tw-fit-body{max-height:220px;overflow:auto;margin-top:8px;'
                 'padding:8px;background:var(--tw-panel-bg, #fff);border:1px solid var(--tw-border, #dce3e9)}'
                 '.tw18-table .tw-fit-body dl{margin:0}.tw18-table .tw-fit-body dt{font-weight:600}'
                 '.tw18-table .tw-fit-body dd{margin:0 0 8px}.tw18-table .tw-fit-body pre{'
                 'white-space:pre-wrap;overflow-wrap:anywhere;font:11px/1.4 monospace;margin:0}'
                 '.tw18-table .tw-fit-date{white-space:nowrap}'
                 '.tw18-table .tw-checks{white-space:pre-line;text-align:left;min-width:260px;max-width:420px;color:var(--tw-warning-text, #944900);line-height:1.4}'
                 '.tw18-table .tw-path{width:clamp(160px,24vw,280px);text-align:left;font-weight:normal}'
                 '.tw18-table .tw-path summary{display:block;list-style:none;cursor:pointer;color:var(--tw-link, #1767a5);border-radius:3px}'
                 '.tw18-table .tw-path summary::-webkit-details-marker{display:none}'
                 '.tw18-table .tw-path summary:hover{text-decoration:underline}'
                 '.tw18-table .tw-path summary:focus-visible{outline:2px solid var(--tw-accent, #1767a5);outline-offset:2px}'
                 '.tw18-table .tw-path-tail{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;'
                 'text-align:left;font-family:ui-monospace,SFMono-Regular,Consolas,monospace}'
                 '.tw18-table .tw-path-expanded{margin-top:6px}'
                 '.tw18-table .tw-path-hint{display:block;font-size:11px;color:var(--tw-muted, #526170);margin-bottom:4px}'
                 '.tw18-table .tw-path-full{display:block;box-sizing:border-box;width:100%;min-width:0;max-width:100%;'
                 'padding:6px;border:1px solid var(--tw-control-border, #aebdcb);border-radius:3px;background:var(--tw-control-bg, #fff);color:var(--tw-control-text, #152c3f);'
                 'font:12px/1.4 ui-monospace,SFMono-Regular,Consolas,monospace;resize:vertical;'
                 'white-space:pre-wrap;overflow-wrap:anywhere;direction:ltr;text-align:left}</style>')
        # Keep the shared numeric frames untouched: only the viewer gets HTML.
        safe = frame.rename(columns=lambda column: escape(str(column)))
        formatters = {}
        for column in frame.columns:
            if column in PATH_COLUMNS:
                formatter = lambda value, name=column: _path_cell(value, name)
            elif column == 'Override Definition':
                formatter = _override_cell
            elif column == 'Override Saved At':
                formatter = _override_date_cell
            elif column == 'Checks':
                formatter = lambda value: '<div class="tw-checks">' + escape(str(value)) + '</div>' if value else ''
            else:
                formatter = lambda value, name=column: _display_cell(value, fit_display_places(name))
            formatters[escape(str(column))] = formatter
        table = safe.to_html(index=False, escape=False, border=0, na_rep='—', formatters=formatters)
        return style + '<div class="tw18-table">' + table + '</div>'

    def render(self):
        if not self.frames:
            return
        self.source_status.value = summary_source_notice(self.frames['tensile_samples']) + import_status_notice(self.frames)
        samples = self._filtered(self.frames['tensile_samples'])
        summary = self._filtered(self.frames['tensile_summary_details'])
        self.comparison.set_frames(self.frames, summary['Group'].unique() if 'Group' in summary else [],
                                   color_map=self.color_map, group_labels=self.group_labels)
        basis_note = ''
        if not samples.empty and 'Elongation basis' in samples:
            labels = []
            for group, frame in samples.groupby('Group', sort=False):
                eligible = frame.loc[frame['Included'] & frame['Data use mode'].map(lambda mode: property_allowed(mode, 'el'))]
                basis = str(eligible['EL plot source'].iloc[0]) if len(eligible) else 'Excluded'
                target = eligible['Target gauge length (mm)'].iloc[0] if len(eligible) else np.nan
                if len(eligible) and eligible['Elongation basis'].iloc[0] == 'Estimated standard gauge':
                    if np.isfinite(target):
                        basis += f' ({target:.2f} mm)'
                labels.append(escape(str(group)) + ': ' + escape(basis))
            basis_note = help_html('EL sources by group', '; '.join(labels) + '. Instron EL is reported separately, never used for identity verification.')
        self.panels[0].value = (help_html('Summary definitions', '<p>Mean ± sample SD of included specimens, not properties of an average curve. '
                               'Turn on Details under Included n to see shape counts and YS, UTS and failure EL counts by source. Recon. is reconstructed EL. '
                               'Tensile shape n counts specimens eligible for the full curve; Pre-UTS shape n also includes '
                               'specimens usable only through UTS. Shape counts show selection eligibility, not fit success. '
                               'Counts use loaded specimens as the denominator. '
                               'Instron uses available matched values; differing valid counts are shown in each cell. '
                               'SD requires at least two values. “—” means unavailable. '
                               'Use <b>Selectable summary table</b> to select a rectangle of cells and copy CSV/TSV with separate Mean, SD and n values. '
                               'Elongation: Instron = reported break result; Calc = selected CSV endpoint; '
                               'Reconstruct = its gauge reconstruction, blank unless enabled and available. '
                               'Instron columns remain available for uniform elongation and tensile toughness. '
                               'Missing endpoints and uncertain load-history selections are flagged in Checks. '
                               'Results display two decimals; elastic-fit R² and fit-strain details display five. '
                               'Calculations and checks retain full precision.</p>')
                               + basis_note + summary_html(summary, self.color_map, self.group_labels))
        self.panels[1].value = ('<p><b>Data use</b> changes the global default for statistics, averages, work hardening and all plots. '
                               'Choose <b>This analysis only</b> for an explicit exception; choose <b>Global default</b> to remove it. '
                               'Other analyses’ explicit overrides are preserved. '
                               'Excluded values stay visible: crossed out here and shaded amber in the Specimens export. '
                               'Use Summary for eligible averages; Excel averages do not skip shaded cells. '
                               'Duplicate candidates are withheld until only one copy remains included. '
                               'After UTS: keep YS, UTS, E and uniform EL / pre-peak WH. After yield: keep YS and E, plus Instron UTS when available. '
                               'Unreliable throughout: keep Instron UTS only. The recorded CSV stress peak is still available in the audit. '
                               '“After yield” requires trustworthy strain through the 0.2% offset intersection. '
                               'Partial AVE failures do not contribute full tensile shapes or strength–EL pairs. '
                               '<b>Exclude from shape</b> keeps all valid properties and strength–EL pairs, but omits '
                               'the specimen from tensile / work-hardening curve contributions and representative selection. '
                               'Landmark shapes use eligible curves and are anchored to each property’s eligible group mean; counts may differ. '
                               'Files/folders marked with ! are ignored entirely. '
                               '<b>Checks</b> shows failures/review items only; a blank cell means none were flagged. '
                               'Click a specimen name to inspect calculations and exact comparison values. '
                               'Below each name, <b>CSV</b> is the actual filename and <b>Assigned Instron row</b> is its '
                               'current summary assignment; the main name is the assigned operator label. '
                               'Click the filename for its full path. UTS-compatible alternatives in Checks are '
                               'review hints only, scoped to that dataset; nothing is renamed or rematched.</p>'
                               '<p>For elongation, <b>Instron</b> is the reported break result, <b>Calc</b> is the '
                               'selected CSV endpoint, and <b>Reconstruct</b> '
                               'is its gauge reconstruction, blank unless enabled and available. '
                               'The inspector explains the sudden-drop and 10%-of-peak rules and identifies the selected criterion. '
                               '<b>EL selection</b> identifies manual overrides; edit or restore them in the inspector. '
                               'Uniform elongation and tensile toughness retain <b>Calc / Instron</b> columns; '
                               'Calc toughness uses the selected measured/reconstructed basis. “—” means unavailable. '
                               'Instron uniform elongation is imported when supplied; toughness import is not yet supported. '
                               'Clear load collapses remain usable without a recorded ISO confirmation; '
                               'uncertain terminal estimates are flagged for review. '
                               'the last reading is never used unconditionally. '
                               'EL differences do not generate specimen-matching failures.</p>' + basis_note)
        self._render_specimens()
        if self.summary_data_popup.overlay.layout.display != 'none':
            self._populate_summary_data()
        self._pending_rows()

    def _render_specimens(self, *, refresh_inspector=True):
        if not self.frames:return
        samples = self._filtered(self.frames['tensile_samples'])
        if not self.show_fully_excluded.value and 'Data use mode' in samples:
            samples = samples.loc[samples['Data use mode'].ne('exclude')]
        columns, groups, rows = specimen_table_data(samples, self.frames['instron_comparison'])
        self._present_rows(rows)
        with self.specimens.hold_sync():
            self.specimens.columns = columns
            self.specimens.column_groups = groups
            self.specimens.rows = rows
            self.specimens.context = uuid.uuid4().hex
        if refresh_inspector:self.inspector.set_rows(rows)
        included = int(samples['Included'].sum()) if not samples.empty else 0
        flagged = int(specimen_review_mask(samples).sum())
        self.status.value = f'{len(samples)} displayed specimens · {included} included · {flagged} needing review.'

    def update_exclusion_reason(self, ident, reason, scope):
        # Update annotations in existing table frames; numeric values, group
        # statistics, comparison plots and review plots do not change.
        for frame in self.frames.values():
            if 'Specimen ID' not in frame:continue
            mask = frame['Specimen ID'].eq(ident)
            if 'Exclusion Reason' in frame:frame.loc[mask, 'Exclusion Reason'] = reason
            if scope == 'global' and 'Global Exclusion Reason' in frame:
                frame.loc[mask, 'Global Exclusion Reason'] = reason
        self._render_specimens(refresh_inspector=False)
