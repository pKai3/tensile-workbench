"""Two-workbook exports; numeric, wide curve columns and no hidden plot methods."""
from datetime import datetime
from contextlib import suppress
from pathlib import Path
import json
import math
import os
import tempfile
import numpy as np
import pandas as pd
from tensile.analysis.gauge import group_basis_label, group_policy
from tensile.analysis.fit import fit_display_places
from tensile.analysis.fracture import FRACTURE_METHOD, endpoint_available
from tensile.data.selection import DATA_MODES, curve_allowed, record_mode
from tensile.storage.order import sort_group_frame
from tensile.storage.locations import LOCATION, SPECIMEN_COUNT


SPECIMEN_USAGE_LEGEND = (
    'Amber measurements were excluded from Summary; other available measurements are eligible. '
    'Excel averages ignore colour and can include excluded numbers. '
    'See Data use for curve-only exclusions.'
)


def write_workbook(path, sheets, *, specimen_exclusions=None):
    """Stream formatted rows, retaining full values without styling blank padding."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.comments import Comment
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    path = Path(path)
    for name, frame in sheets.items():
        if len(frame) >= 1048576 or len(frame.columns) > 16384:
            raise ValueError(f'{name} exceeds Excel worksheet limits')
    workbook = Workbook(write_only=True)
    font = Font(name='Arial', size=10)
    heading_font = Font(name='Arial', size=10, bold=True, color='FFFFFF')
    heading_fill = PatternFill('solid', fgColor='24445C')
    excluded_fill = PatternFill('solid', fgColor='FFFFE4A8')
    heading_alignment = Alignment(wrap_text=True, vertical='center')
    checks_alignment = Alignment(wrap_text=True, vertical='top')
    styles = {}

    def style(sheet, number_format='General', kind='body'):
        key = number_format, kind
        if key not in styles:
            template = WriteOnlyCell(sheet)
            template.font = heading_font if kind == 'header' else font
            template.number_format = number_format
            if kind == 'header':
                template.fill = heading_fill
                template.alignment = heading_alignment
            elif kind in ('excluded', 'excluded_header'):
                template.fill = excluded_fill
                if kind == 'excluded_header':
                    template.alignment = heading_alignment
            elif kind == 'checks':
                template.alignment = checks_alignment
            # Reuse workbook-bound style arrays as immutable values. Assigning
            # individual font/format objects per datapoint repeats hashing work.
            styles[key] = template._style
        return styles[key]

    temporary = None
    try:
        for name, frame in sheets.items():
            sheet = workbook.create_sheet(name[:31])
            sheet.sheet_view.showGridLines = False
            sheet.freeze_panes = 'B2' if name in ('Summary', 'Specimens', 'Audit') else 'A2'
            if frame.empty and not len(frame.columns):
                sheet.append(['No data available'])
                continue
            headers = [str(c) for c in frame.columns]
            numeric_styles, excluded_styles, text_styles, header_cells = [], [], [], []
            exclusions = specimen_exclusions if name == 'Specimens' else None
            body_style = style(sheet)
            for i, header in enumerate(headers, 1):
                lower = header.lower()
                integer = (lower.endswith(' n') or lower in ('n', 'included n', 'available n', 'pairs with checks')
                           or 'row (1-based)' in lower)
                number_format = '0' if integer else '0.' + '0' * fit_display_places(lower)
                if name == 'Group significance':
                    if header in ('Raw p', 'Holm p'):
                        number_format = '0.0E+00'
                    elif header == 'Confidence level':
                        number_format = '0.##%'
                    elif header == 'Threshold (α)':
                        number_format = '0.######'
                numeric_styles.append(style(sheet, number_format))
                if exclusions is not None:
                    excluded_styles.append(style(sheet, number_format, 'excluded'))
                text_styles.append(style(sheet, kind='checks') if header == 'Checks' else body_style)
                cell = WriteOnlyCell(sheet, header)
                cell.data_type = 's'  # Headers and specimen names are literal, never formulas.
                cell._style = style(sheet, kind='header')
                if exclusions is not None and header == 'Excluded properties':
                    cell._style = style(sheet, kind='excluded_header')
                    cell.comment = Comment(SPECIMEN_USAGE_LEGEND, 'Tensile Workbench')
                    cell.comment.width = 320
                    cell.comment.height = 100
                header_cells.append(cell)
                sheet.column_dimensions[get_column_letter(i)].width = (
                    65 if header == 'Checks' else min(38, max(18, len(header) * .65)))
            # Streaming worksheets require layout settings before their first row.
            sheet.row_dimensions[1].height = 45
            sheet.auto_filter.ref = f'A1:{get_column_letter(len(headers))}{len(frame) + 1}'
            sheet.append(header_cells)
            whole_variable = name in ('Group variables', 'Specimen variables') and 'Variable ID' in headers
            id_column = headers.index('Variable ID') if whole_variable else None
            value_column = headers.index('Value') if whole_variable else None
            integer_style = style(sheet, '0') if whole_variable else None
            for row_index, row in enumerate(frame.itertuples(index=False, name=None)):
                cells = []
                for i, value in enumerate(row):
                    if isinstance(value, np.generic):
                        value = value.item()
                    if isinstance(value, (dict, list, tuple)):
                        value = json.dumps(value)
                    elif isinstance(value, float):
                        if not math.isfinite(value):
                            value = None
                    elif value is not None and not isinstance(value, (str, int, bool)) and pd.isna(value):
                        value = None
                    if value is None:
                        cells.append(None)  # Preserve position, omit the blank cell from XML.
                        continue
                    cell = WriteOnlyCell(sheet, value)
                    if (whole_variable and i == value_column and row[id_column] in (LOCATION, SPECIMEN_COUNT)
                            and isinstance(value, (int, float)) and not isinstance(value, bool)):
                        cell._style = integer_style
                        cells.append(cell)
                        continue
                    if isinstance(value, str):
                        cell.data_type = 's'
                        cell._style = text_styles[i]
                    elif isinstance(value, (int, float)) and not isinstance(value, bool):
                        cell._style = (excluded_styles[i] if exclusions is not None
                                       and exclusions[row_index, i] else numeric_styles[i])
                    else:
                        # Keep inferred date/time formats and native booleans.
                        cell._style = style(sheet, cell.number_format)
                    cells.append(cell)
                sheet.append(cells)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.' + path.stem, suffix='.xlsx', delete=False) as f:
            temporary = Path(f.name)
        workbook.save(temporary)
        os.replace(temporary, path)
    finally:
        # Successful saves remove their streaming XML files. On a conversion or
        # save failure close the streams and remove any remaining temporary XML.
        for sheet in workbook.worksheets:
            writer = getattr(sheet, '_writer', None)
            if writer is not None:
                with suppress(Exception):
                    if not sheet.closed:
                        sheet.close()
                if os.path.exists(writer.out):
                    writer.cleanup()
        workbook.close()
        if temporary is not None and temporary.exists():
            temporary.unlink()


def flatten_info(metadata):
    rows = [{'Setting': 'Exported at', 'Value': datetime.now().astimezone().isoformat()}]
    def visit(key, value):
        if isinstance(value, dict):
            for k, v in value.items():
                visit(f'{key}.{k}' if key else k, v)
        elif isinstance(value, (list, tuple)):
            for i, v in enumerate(value):
                visit(f'{key}[{i}]', v)
        else:
            rows.append({'Setting': key, 'Value': value})
    visit('', metadata)
    return pd.DataFrame(rows)


def export_results(frames, path, metadata, *, significance_alpha=None, group_order=()):
    from tensile.ui.tables import specimen_export_frame, summary_wide, SPECIMEN_DETAIL_FIELDS
    from tensile.analysis.properties import EL_SOURCE_FIELDS
    samples = frames['tensile_samples']
    checks = frames['specimen_diagnostics'].copy()
    comparison = frames['instron_comparison']
    # Use exactly the UI's numeric schema, not its formatted strings or the
    # internal acquisition dictionaries. Search filters never change exports.
    specimens = specimen_export_frame(samples, comparison, eligible=False)
    eligible = specimen_export_frame(samples, comparison)
    # The eligibility view only blanks property cells. Colour those that
    # actually contain measurements, not missing data or curve-only exclusions.
    excluded = (specimens.notna() & eligible.isna()).to_numpy()
    summary = summary_wide(frames['tensile_summary_details'])
    # Provenance and acquisition bookkeeping belong only in the audit sheet.
    # Keep stable specimen IDs for joins; never depend on display row order.
    visible_fields = {'Included', 'Exclusion Reason', 'Inclusion Scope', 'Checks',
                      '0.2% Offset Yield Strength (MPa)', 'UTS (MPa)', 'Uniform Elongation (%)',
                      'Failure Elongation (%)', 'Measured failure elongation (%)', 'Reconstructed EL (%)',
                      'Reduction in area (%)', 'Toughness (MJ/m^3)', 'Fitted E (GPa)',
                      *(field for _, field in EL_SOURCE_FIELDS),
                      *(field for _, field in SPECIMEN_DETAIL_FIELDS)}
    if not samples.empty:
        source = samples.set_index('Specimen ID')
        for field in samples:
            if field not in visible_fields and field not in checks:
                checks[field] = checks['Specimen ID'].map(source[field])
        # These lengths are useful for auditing the gauge calculation even
        # though the corresponding display columns remain in Specimens.
        for field in ('AVE dot spacing (mm)', 'Target gauge length (mm)'):
            checks[field] = checks['Specimen ID'].map(source[field]) if field in source else np.nan
    if 'Estimated toughness (MJ/m^3)' in checks:
        applied = checks['Gauge correction status'].eq('Applied') & checks['Elongation basis'].eq('Estimated standard gauge')
        checks['Estimated toughness (MJ/m^3)'] = checks['Estimated toughness (MJ/m^3)'].where(applied)
        checks = checks.rename(columns={'Estimated toughness (MJ/m^3)': 'Reconstructed toughness (MJ/m^3)'})
    if 'Elongation basis' in checks:
        checks['Elongation basis'] = checks['Elongation basis'].replace({'Estimated standard gauge': 'Reconstructed gauge'})
    lookup = {'0.2% yield strength': '0.2% Offset Yield Strength (MPa)',
              'UTS': 'UTS (MPa)', 'Uniform elongation': 'Uniform Elongation (%)',
              'Fitted elastic modulus': 'Fitted E (GPa)'}
    for label, field in lookup.items():
        if comparison.empty or field not in samples:
            continue
        match = comparison[comparison['Property'].str.casefold() == label.casefold()].drop_duplicates('Specimen ID').set_index('Specimen ID')
        for key in ('Difference (calc - Instron)', 'Difference (%)'):
            checks[label + ' · ' + key] = checks['Specimen ID'].map(match[key])
    if 'Override Definition' in checks:
        def description(value):
            try:
                obj = json.loads(value) if value else {}
                return '; '.join(f'{key}: {obj[key]}' for key in ('mode', 'strain_bounds', 'endpoints') if key in obj)
            except (ValueError, TypeError):
                return str(value)
        checks['Override Definition'] = checks['Override Definition'].map(description)
    # Shared IDs are join keys; avoid repeating the main property values here.
    checks = checks.drop(columns=[c for c in (visible_fields | {'Elastic fit R2'}) if c in checks
                                 and c not in ('AVE dot spacing (mm)', 'Target gauge length (mm)')])
    metadata = {**metadata, 'definitions': {
        'calculated_basis': 'Tensile plots/statistics use the selected CSV endpoint, or its gauge reconstruction. A valid saved manual row overrides automatic selection. Toughness integrates through the chosen measurement. Automatic selection uses a supported sudden drop, otherwise the first below-10%-of-peak crossing. Truncated exports may supply review-flagged sudden-drop or progressive terminal-unloading estimates; absence of 2%/10% confirmation does not automatically suppress EL. No unconditional final-reading fallback. Pre-peak properties and WH use measured data. No Instron substitution.',
        'elongation_columns': 'Instron is imported Strain 1 at break. Calc is total engineering strain (elastic plus plastic) at the selected CSV endpoint, without a strain setback; it is not permanent elongation measured after rejoining broken pieces. Reconstruct applies the gauge model to that same endpoint and is blank unless enabled and available. Audit preserves the selected criterion, review reason, original rows/time, load-loss evidence and settings, plus last valid/max retained strain.',
        'reduction_in_area': 'Measured microscope RA (%) = 100 * (1 - final projected area / initial area). One published value per specimen. Summary uses available included measurements only; SD is sample SD and needs at least two values. Missing RA is blank. RA remains eligible in partial strain-data exclusion modes; whole-specimen exclusion removes it from statistics and charts.',
        'instron_comparison': 'Differences compare measured calculations with original Instron values, never reconstructed values.',
        'instron_sources': 'CSV summaries take priority over PDF result tables. PDF fallback preserves printed specimen rows, units and precision; Audit identifies source files, format, pages and hashes. Without a summary, Calc and raw curves remain available, Instron values remain blank and filenames identify specimens. Missing summaries do not imply failed name/UTS agreement. Missing gauge metadata cannot be reconstructed.',
        'checks': 'Failure/review messages appear in the Specimens Checks column. Identity is verified by name/export row and original CSV UTS agreement within printed-digit rounding tolerance. EL is not an identity check and differences from Instron break EL are not matching failures. Unverified assignments keep candidate values in Audit but withhold reference statistics, gauge reconstruction and automatic Location. No numerical rematching. Duplicate candidates contribute no results until the existing Data use controls retain one copy.',
        'table_layout': 'Summary and Specimens share the viewer\'s property names, order and analysis basis. In Specimens, blank means a value is unavailable. Uniform elongation and tensile toughness retain Calc and Instron columns; unsupported or missing imports remain blank. Elongation has Instron, Calc and Reconstruct columns. Summary mean, SD and n are separate numeric columns. Specimens adds a stable Specimen ID to join Audit. Audit contains source, fit, gauge and comparison details, not an additional user table.',
        'selection': 'Global specimen data-use modes apply unless this analysis explicitly overrides them. After-UTS AVE failure retains YS/UTS/E/uniform EL and pre-peak WH; after-yield failure retains YS/E and Instron UTS; unreliable strain throughout retains Instron UTS. All partial modes also retain independent microscope RA when measured. Calc UTS is the Considère crossing of the independently smoothed measured curve; the CSV peak is kept in Diagnostics. All partial modes exclude full tensile shape, failure EL and full-test toughness, including corresponding Instron properties. Specimens retains included and excluded measurements in one sheet. Amber cells do not contribute to Summary. The Data use and Excluded properties columns record the effective policy in text. Individual curve exports retain every loaded specimen in the selected groups, even when hidden or excluded; Curve checks gives data-use mode and reason. Measured inspection curves are not inputs to averages. Hard-ignored ! files never load.',
        'landmark_populations': 'Trusted eligible curves supply stage shapes, remapped between each property\'s eligible group mean coordinates. Strength and elongation may have different n. Error bars are coordinate-specific specimen SD, not fit uncertainty. No shape or invalid ordered mean landmarks means no curve. Pointwise curves use eligible shape specimens only.',
        'strength_el_populations': 'Individual strength-EL dots always require both eligible values. Each plot independently selects all eligible values per property (default) or paired specimens for group means and sample SDs. In independent mode each axis has its own count, SD requires at least two values on that axis, and the group marker need not be the centre of the dots. Summary tables always use property-specific populations. Saved settings/views record ys_vs_el_mean_population and uts_vs_el_mean_population; absent keys use independent in this version. Explicit saved choices are preserved.',
        'reviewed_checks': 'Mark checks reviewed clears only current review notifications. Audit retains the original Checks, Reviewed checks and Review status. Acknowledgements are saved per specimen and expire when the data, calculated properties or check text changes. Review status never changes numerical results or data-use policies.',
        'gauge': 'Strain 1 gauge length is the AVE-measured initial dot spacing. Target and enabled state are per sample group within this analysis.',
        'estimate': 'Post-peak reconstruction assumes both gauge intervals capture the localisation. Longer targets are allowed with warnings. Not a standards-compliant measurement.',
        'gauge_formula': 'r = L_dots / L_target; pre-peak strain unchanged; post-peak strain_est = strain_u + r * (strain_measured - strain_u). Failure EL_est = EL_u + r * (EL_measured - EL_u). All strains are total engineering strain in percent; stress unchanged throughout.',
        'failure_endpoint': FRACTURE_METHOD + '. Original load sequence; engineering-stress proxy if force is absent. No smoothing or strain sorting for detection. A single-step drop must exceed five times the previous change and meet both a 5%-of-peak minimum and twelve noise units, even if a later reading falls below 2%. A separate sustained-collapse heuristic selects a supported rapid leading edge using time/row and strain-rate contrasts. Otherwise use the reading before the first below-10%-of-peak crossing. Supported terminal unloading can supply a review-flagged estimate when neither threshold is recorded. Gaps never supply drop evidence. These are application rules, not standards certification; current licensed clause wording and five-times attribution remain unverified. See the guide for safeguards.',
        'instron_el_marker': 'Inspector-only: an Instron EL just outside CSV bounds within half the summary printed unit plus applicable CSV precision and floating-point allowance is displayed at the boundary. Tables and marker hover preserve the imported EL. This never changes analysis EL, reconstruction or specimen matching.',
        'failure_gap_policy': 'Acquisition gaps split the search into uninterrupted sections; later sections remain eligible. All thresholds use the original test maximum. Adjacent-drop comparisons, local rate/strain baselines and confirmation never span a gap. A missing crossing into the below-10% tail remains unresolved; substantial cross-gap load loss requires review of a later endpoint. Only the actual final section can supply a terminal estimate, with eight uninterrupted preceding increments. A gap alone never justifies selecting a final reading.',
        'failure_override': 'A specimen-wide manual EL override selects an original post-peak measurement row. It replaces the analysis endpoint in Calc EL, toughness, tensile curves and reconstruction, but not raw data, Instron results or pre-peak properties. Specimens identifies Manual versus Automatic selection; Audit retains the automatic result, selected row, reason and save time. Saved policy/history includes the source fingerprint and automatic snapshot. Stale overrides are not applied and require review.',
        'precision': 'Full numeric precision stored; two decimal places for ordinary results, five for elastic-fit R2, its warning threshold and fit/yield strain details. Counts and row identifiers remain integers.'}}
    from tensile.ui.comparison import relative_comparison
    agreement = sort_group_frame(relative_comparison(frames), summary.get('Group', []))
    metadata['definitions']['relative_comparison'] = (
        'Calc-Instron agreement uses included specimens with finite paired measured values and nonzero Instron values. '
        'Mean and sample SD of 100*(Calc-Instron)/Instron are calculated per specimen, not from a ratio of group means. '
        'Positive means Calc is higher. Gauge-reconstructed values are not compared with uncorrected Instron. '
        'Failure EL is the selected measured CSV endpoint versus the Instron summary endpoint. '
        'SD Calc and SD Instron use exactly those same paired specimens in original units; '
        'SD change (%) is 100*(SD Calc/SD Instron-1), distinct from SD of paired percentage differences. '
        'SD change is unavailable for n<2 or zero Instron SD. Lower scatter is not proof of greater accuracy. '
        'Missing comparisons remain absent; n=1 has no SD. Checks are retained, not automatic exclusions. '
        'UTS is retained here for audit, but omitted from the comparison plots; discrepancies stay in specimen Checks.')
    from tensile.analysis.group_significance import DEFAULT_ALPHA, significance_export_frame
    alpha = DEFAULT_ALPHA if significance_alpha is None else significance_alpha
    significance = significance_export_frame(frames['tensile_summary_details'], alpha=alpha, group_order=group_order)
    metadata['definitions']['group_significance'] = (
        'Two-sided Welch tests on eligible specimen values. Holm adjusts the testable pairs separately for each '
        'property and source; significant means Holm p < Threshold (α). Welch confidence bounds are pointwise '
        'and unadjusted, with confidence level 1 − α, so they need not agree with the Holm result. '
        'No substitute values are pooled across measured, reported or reconstructed sources. '
        'Not tested comparisons retain counts and available means with a reason and blank p-values.')
    sheets = {'Summary': summary, 'Specimens': specimens, 'Group significance': significance}
    for key, title in (('import_summary', 'Import counts'), ('import_diagnostics', 'Import issues')):
        if key in frames and not frames[key].empty:
            sheets[title] = frames[key]
    variables = metadata.get('group_variables', {})
    if variables:
        sheets['Group variables'] = pd.DataFrame([
            {'Group': group, 'Variable ID': ident, 'Variable': variable['name'],
             'Unit': variable.get('unit', ''), 'Value': value}
            for ident, variable in variables.items() for group, value in variable.get('values', {}).items()
        ], columns=['Group', 'Variable ID', 'Variable', 'Unit', 'Value'])
    if not agreement.empty:
        sheets['Calc-Instron agreement'] = agreement
    variables = metadata.get('specimen_variables', {})
    if variables:
        sheets['Specimen variables'] = pd.DataFrame([
            {'Specimen ID': specimen, 'Variable ID': ident, 'Variable': variable['name'],
             'Unit': variable.get('unit', ''), 'Value': value}
            for ident, variable in variables.items() for specimen, value in variable.get('values', {}).items()
        ], columns=['Specimen ID', 'Variable ID', 'Variable', 'Unit', 'Value'])
    sheets.update({'Audit': checks, 'Export info': flatten_info({
        'Specimens colour key': SPECIMEN_USAGE_LEGEND, **metadata})})
    write_workbook(path, sheets, specimen_exclusions=excluded)


def export_curves(results, engine, path):
    sheets, seen, checks, names = {}, set(), [], {}
    def add(sheet, label, x, y, *, extra=None, info=None):
        x, y = np.asarray(x, float), np.asarray(y, float)
        identity = tuple((k, (info or {}).get(k)) for k in
                         ('Specimen ID', 'Data use mode', 'Exclusion reason', 'Included in group shape'))
        signature = (sheet, label, identity, x.tobytes(), y.tobytes(),
                     tuple((k, np.asarray(v, float).tobytes()) for k, v in (extra or {}).items()))
        if signature in seen:
            return
        seen.add(signature)
        key = (sheet, label)
        names[key] = names.get(key, 0) + 1
        if names[key] > 1:
            label += f' · variant {names[key]}'
        wh = sheet.startswith('WH')
        considere = sheet.startswith('Considère')
        columns = sheets.setdefault(sheet, {})
        x_label = 'total true strain (%)' if considere else 'true plastic strain (%)' if wh else 'strain (%)'
        columns[label + ' · ' + x_label] = pd.Series(x)
        y_label = (' · WH rate (MPa)' if wh else
                   ' · measured mean stress (MPa)' if sheet == 'Tensile pointwise' else ' · stress (MPa)')
        columns[label + y_label] = pd.Series(y)
        for suffix, values in (extra or {}).items():
            columns[label + ' · ' + suffix] = pd.Series(values)
        checks.append({'Sheet': sheet, 'Curve': label, 'Points': len(x),
                       'Start strain (%)': x[0] if len(x) else np.nan,
                       'End strain (%)': x[-1] if len(x) else np.nan, **(info or {})})

    for view_number, view in enumerate(results, 1):
        state, spec = view['state'], view['graph_spec']
        family = state['family']
        records, models = view.get('export_records', {}), view.get('export_models') or {}
        methods = {'landmark': ['landmark'], 'pointwise': ['pointwise'], 'comparison': ['pointwise', 'landmark']}.get(family, [])
        for group, model in models.items():
            basis = group_basis_label(state, spec, group)
            for method in methods:
                curve = model[method]
                if curve is None:
                    checks.append({'Sheet': 'Tensile ' + method, 'Curve': group, 'Status': model.get(method + '_diagnostic', 'Unavailable'), 'View': view_number})
                    continue
                x, y = curve['x'], curve['y']
                area = engine.compute_toughness_safe(x, y)
                specimen_areas = [engine.compute_toughness_safe(r['strain_pct'], r['stress_mpa']) for r in records[group]]
                mean = float(np.nanmean(specimen_areas))
                complete = method == 'landmark' or curve.get('complete', False)
                info = {'Group': group, 'Method': method, 'Basis': basis, 'View': view_number,
                        'Target gauge (mm)': group_policy(state, spec, group)['target_gauge_mm'] or np.nan,
                        'n': len(records[group]), 'Complete': complete,
                        'Curve toughness (MJ/m^3)': area, 'Mean specimen toughness (MJ/m^3)': mean,
                        'Difference (%)': 100 * (area - mean) / mean if complete and np.isfinite(mean) and mean else np.nan,
                        'Status': model.get(method + '_diagnostic', '')}
                extra = None
                if method == 'pointwise':
                    y = np.array(y, copy=True)
                    tail = np.array(y, copy=True)
                    split = len(curve['measured_x']) - 1
                    y[split + 1:] = np.nan
                    tail[:split] = np.nan
                    if not len(curve.get('predicted_x', [])):
                        tail[:] = np.nan
                    extra = {'projected stress (MPa)': tail}
                if method == 'landmark':
                    info['Shape n'] = curve.get('shape_n', curve.get('n'))
                    info['Property counts'] = json.dumps(curve.get('property_counts', {}), sort_keys=True)
                add('Tensile ' + method, group + ' · ' + basis, x, y, extra=extra, info=info)
                if method == 'landmark':
                    for point in curve.get('point_statistics', []):
                        entry = {'Sheet': 'Tensile landmark', 'Curve': group + ' · ' + basis,
                                 'Landmark': point['name'], 'Landmark strain (%)': point['x'],
                                 'Landmark stress (MPa)': point['y'], 'Strain SD (%)': point['x_sd'],
                                 'Stress SD (MPa)': point['y_sd'], 'Basis': basis,
                                 'Strain n': point.get('x_n', curve.get('n')),
                                 'Stress n': point.get('y_n', curve.get('n'))}
                        if entry not in checks:
                            checks.append(entry)
        if family == 'representative':
            for group, rows in records.items():
                basis = group_basis_label(state, spec, group)
                record = engine.choose_representative_curve(group, rows, spec.get('representative_overrides', {}).get(group))
                if record is not None:
                    add('Tensile representatives', group + ' · ' + record['sample'] + ' · ' + basis,
                        record['strain_pct'], record['stress_mpa'], info={'Basis': basis, 'Specimen ID': record['specimen_id'], 'View': view_number})
        individual_records = view.get('individual_export_records', records)
        tensile_view = family in ('landmark', 'pointwise', 'comparison', 'representative')
        wh = view.get('individual_wh_settings')
        for group, rows in (individual_records.items() if tensile_view or wh is not None else ()):
            for record in rows:
                mode, selection = record_mode(record), record.get('_selection', {})
                included = selection.get('included', mode != 'exclude')
                duplicate = selection.get('identity_review', '') or selection.get('duplicate_review', '')
                status = 'Withheld pending identity review' if selection.get('identity_review') else 'Withheld pending duplicate review' if duplicate else DATA_MODES[mode]
                tag = f' · {status}' if mode != 'all' or duplicate else ''
                label = group + ' · ' + record['sample'] + tag
                info = {'Specimen ID': record['specimen_id'], 'Data use': status, 'Data use mode': mode,
                        'Exclusion reason': duplicate or selection.get('reason', ''), 'View': view_number}
                # Use the selected endpoint/basis for valid analyses; retain all
                # original measured pairs if strain or reconstruction is unusable.
                corrected = record.get('_gauge', {}).get('Gauge correction status') == 'Applied'
                reconstruct = tensile_view and group_policy(state, spec, group)['enabled']
                use_analysis = (tensile_view and included and mode in ('all', 'exclude_shape')
                                and record.get('_fracture') and endpoint_available(record['_fracture'])
                                and (not reconstruct or corrected))
                if use_analysis:
                    x, y = record['strain_pct'], record['stress_mpa']
                    basis = group_basis_label(state, spec, group)
                else:
                    measured = record.get('_measured_record', record)
                    raw = measured.get('_acquisition', {})
                    x = raw.get('strain', measured['strain_pct'])
                    y = raw.get('stress', measured['stress_mpa'])
                    basis = 'Original measured AVE · inspection only'
                    if reconstruct and mode in ('all', 'exclude_shape') and included:
                        basis += ' (reconstruction unavailable)'
                add('Tensile individuals', label + ' · ' + basis, x, y,
                    info={**info, 'Basis': basis, 'Included in group shape': included and curve_allowed(record)})
                if wh is not None:
                    wh_info = {**info, 'Basis': 'Measured pre-peak response',
                               'Included in group shape': included and curve_allowed(record, prepeak=True)}
                    curve = None
                    if included and mode in ('all', 'exclude_shape', 'after_uts'):
                        curve = engine.compute_work_hardening_curve(*engine.uniform_curve(record), use_supplied_endpoint=True,
                            youngs_modulus_mpa=wh['youngs_modulus_overrides'].get(group, wh['youngs_modulus_mpa']),
                            min_plastic_strain_percent=wh['min_plastic_strain_percent'],
                            num_points=wh['num_points'],
                            **wh.get('wh_filter_overrides', {}).get(group, wh['wh_filter_settings']))
                    if curve is not None:
                        wx, wy, _ = curve
                        valid = np.isfinite(wx) & np.isfinite(wy)
                        if valid.sum() >= 5:
                            add('WH individuals', label, wx[valid], wy[valid], info=wh_info)
                            continue
                    checks.append({'Sheet': 'WH individuals', 'Curve': label,
                                   'Status': 'No usable pre-peak WH curve; measured data in Tensile individuals.',
                                   **wh_info})
        for identity, curve in getattr(view['figure'], '_considere_data', {}).items():
            by_specimen = view['figure']._considere_is_specimen
            representative = family == 'work_hardening_considere_representative'
            sheet = 'Considère representatives' if representative else 'Considère specimens' if by_specimen else 'Considère curves'
            basis = 'Measured pre-peak representative' if representative else 'Measured pre-peak specimen' if by_specimen else 'Pre-peak landmark average'
            add(sheet, curve['export_label'], curve['strain'], curve['stress'],
                extra={'hardening rate (MPa)': curve['rate']},
                info={'Basis': basis, 'Specimen ID': curve.get('specimen_id'), 'E (GPa)': curve['modulus_gpa']})
        for identity, curve in getattr(view['figure'], '_considere_specimen_context', {}).items():
            stress = (curve['stress'] if view['figure']._considere_specimen_stress
                      else np.full_like(curve['stress'], np.nan))
            add('Considère specimen overlay', curve['export_label'], curve['strain'], stress,
                extra={'hardening rate (MPa)': curve['rate']},
                info={'Basis': 'Individual loading response overlaid on landmark curves',
                      'Specimen ID': identity, 'E (GPa)': curve['modulus_gpa']})
        for sheet, group, index, x, y in getattr(view['figure'], '_export_wh', []):
            if index is not None and wh is not None:
                continue  # Individual WH is exported independently of plot visibility.
            label = group if index is None else group + ' · ' + records[group][index]['sample']
            info = {'Basis': 'Measured pre-peak response', 'View': view_number}
            if sheet == 'WH representatives':
                item = view['representatives'][group]
                label = group + ' · ' + item['label']
                info['Specimen ID'] = item['record']['specimen_id']
                info['Basis'] = 'Measured pre-peak representative'
            if sheet == 'WH landmark':
                landmark = models.get(group, {}).get('landmark') or {}
                info.update({'Shape n': landmark.get('shape_n'),
                             'Property counts': json.dumps(landmark.get('property_counts', {}), sort_keys=True)})
            add(sheet, label, x, y, info=info)
    if not sheets:
        return  # scatter plots already have their data in the results workbook
    frames = {name: pd.DataFrame(columns) for name, columns in sheets.items()}
    frames['Curve checks'] = pd.DataFrame(checks)
    write_workbook(path, frames)
