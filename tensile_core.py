"""Standalone numerical library for Tensile Workbench.

No batch entry point, analysis definitions, file discovery on import, or
dependency on plot_tensile scripts. Shared engineering fits provide stress
and derivatives to the material-response calculations.
All output writes require explicit calls with destination paths.
"""

import sys

import csv

import hashlib

import re

import itertools

import shutil

import os

import tempfile

from datetime import datetime

from pathlib import Path

import numpy as np

import pandas as pd

import matplotlib.pyplot as plt

from tensile_properties import specimen_properties, uniform_curve
from tensile_uts import fit_uts
from tensile_filters import hampel_filter, rolling_median_filter, local_polynomial_derivative, strain_window_to_points
from tensile_order import ordered_groups
from tensile_fracture import detect_drop_onset, loading_curve, fracture_endpoint, fracture_curve, endpoint_available
from tensile_selection import curve_allowed, discover_sample_groups, group_display_name
from tensile_columns import FORCE_COLS, STRESS_COLS, STRAIN_COLS, is_measurement_header
from tensile_units import CurveImportError, conversion, measurement_column

NAME_LOOKUP = {}  # Display labels come from the saved project.

EXCEL_DECIMAL_PLACES = 2

LANDMARK_ERROR_BARS = True

PLOT_FIGSIZE = (9, 6)

PLOT_DPI = 600

LANDMARK_POINTS_PER_STAGE = 400

LANDMARK_YIELD_FIT_FRACTIONS = (0.20, 0.50)

LANDMARK_YIELD_R2_WARNING = 0.98

POINTS = 600

TENSILE_MEAN_TAIL = {
    "enabled": True,
    "setback_percent": 0.20,       # retreat before earliest fracture-drop onset
    "fit_window_percent": 3.0,    # fit only this final measured strain window
    "polynomial_order": 2,        # 1 = linear, 2 = quadratic
    "max_extension_ratio": 2.0,   # maximum extrapolation / fitted strain span
    "adaptive_fit": False,       # widen fit / permit a peak in a rising tail
    "fracture_slope_fraction": 0.30,  # Legacy saved setting; v2 detection no longer uses strain slope.
}

YOUNGS_MODULUS_MPA = 115000.0

WH_MIN_PLASTIC_STRAIN_PERCENT = 0.2

WH_POINTS = 800

WH_DESPIKE_ENABLED = True

WH_DESPIKE_WINDOW_PERCENT = 0.30

WH_DESPIKE_SIGMA = 4.0

WH_MEDIAN_FILTER_ENABLED = True

WH_MEDIAN_FILTER_WINDOW_PERCENT = 0.30

WH_SMOOTH_ENABLED = True

WH_SMOOTH_WINDOW_PERCENT = 0.75

WH_POLY_ORDER = 2

WH_XLIM = (1.0, 10.0)

WH_YLIM = (0, 4500)

UNIT_ROW_PATTERN = re.compile(r"^\s*\([^)]+\)\s*$")

def get_display_name(folder_name: str, overrides=None) -> str:
    return group_display_name(folder_name, NAME_LOOKUP, overrides)

def find_first_col(df, candidates):
    for kind, known in (('stress', STRESS_COLS), ('strain', STRAIN_COLS), ('force', FORCE_COLS)):
        if candidates == known:
            return measurement_column(df, kind)
    for c in candidates:
        if c in df.columns:
            return c
    lower_map = {col.lower(): col for col in df.columns}
    for c in candidates:
        if c.lower() in lower_map:
            return lower_map[c.lower()]
    return None

def detect_units_row(df):
    if df.shape[0] == 0:
        return False, {}

    row0 = df.iloc[0]
    matches, units = 0, {}
    for col, val in row0.items():
        if isinstance(val, str) and UNIT_ROW_PATTERN.match(val):
            matches += 1
            units[col] = val.strip()[1:-1]

    has_units = matches >= max(2, int(0.4 * len(df.columns)))
    return has_units, (units if has_units else {})

def coerce_numeric(df, skip_first_row=False):
    if skip_first_row and df.shape[0] > 0:
        df = df.iloc[1:].reset_index(drop=True)
    for c in df.columns:
        # Ordinary exports already contain valid numeric tokens. Parse those
        # directly; string cleanup across every reading dominates large imports.
        values = df[c]
        numbers = pd.to_numeric(values, errors="coerce")
        needs_cleanup = numbers.isna() & values.notna()
        if needs_cleanup.any():
            text = values.loc[needs_cleanup].astype(str).str.strip()
            # Preserve decimal commas and unusual whitespace, without stripping
            # arbitrary punctuation or interpreting thousands separators.
            decimal = text.str.fullmatch(r'[+-]?\d+,\d+(?:[eE][+-]?\d+)?')
            if decimal.any():
                text.loc[decimal] = text.loc[decimal].str.replace(',', '.', regex=False)
            numbers.loc[needs_cleanup] = pd.to_numeric(text, errors="coerce")
        df[c] = numbers
    return df

def as_float_series(s):
    return pd.to_numeric(s, errors="coerce")

def compute_stress_mpa(df, units_map):
    """
    Use stress column if present.
    If only force exists, skip the file because geometry-based stress calculation
    has been removed.
    """
    stress_col = find_first_col(df, STRESS_COLS)
    if stress_col:
        stress = as_float_series(df[stress_col])
        return (stress * conversion(stress_col, units_map, 'stress')).rename('Stress (MPa)')

    force_col = find_first_col(df, FORCE_COLS)
    if force_col:
        print(f"[WARN] Found force column '{force_col}' but no stress column; skipping.")
    return None

def compute_strain_percent(df, units_map):
    """
    Return strain as percent (%).

    Handles:
      - Explicit percent columns (kept as-is)
      - Explicit fractional strain units (converted ×100)
      - Explicit microstrain units (converted ×0.0001)

    Missing/unknown/conflicting units and true-only channels are rejected.

    Does NOT compute strain from extension/displacement.
    """
    strain_col = find_first_col(df, STRAIN_COLS)
    if strain_col is not None:
        s = as_float_series(df[strain_col])
        return (s * conversion(strain_col, units_map, 'strain')).rename('Strain (%)')

    return None

def compute_toughness_safe(strain_percent, stress_mpa):
    """
    Toughness for one specimen in MJ/m^3.
    """
    s_pct = np.asarray(strain_percent, dtype=float)
    st = np.asarray(stress_mpa, dtype=float)

    mask = np.isfinite(s_pct) & np.isfinite(st)
    if mask.sum() < 2:
        return np.nan

    return np.trapezoid(st[mask], s_pct[mask] / 100.0)

def summarize_toughness_stats(models, plot_spec):
    """Compare synthetic curve integrals with the mean specimen integral.

    Stress (MPa) times dimensionless engineering strain gives MJ/m^3. Integrate
    the exact sampled curves used for display, regardless of plot axis limits.
    A close area match is a diagnostic, not proof of pointwise curve accuracy.
    Do not report a full-curve percentage difference for an incomplete mean.
    """
    rows = []
    for g, model in sorted(models.items()):
        curves = model["curves"]
        T = [compute_toughness_safe(s_pct, st) for (s_pct, st) in curves]
        T = [t for t in T if np.isfinite(t)]

        n_valid = len(T)
        mean_T = float(np.mean(T)) if n_valid > 0 else np.nan
        sd_T = float(np.std(T, ddof=1)) if n_valid > 1 else np.nan

        pointwise, landmark = model["pointwise"], model["landmark"]
        pointwise_area = compute_toughness_safe(pointwise["x"], pointwise["y"]) if pointwise else np.nan
        landmark_area = compute_toughness_safe(landmark["x"], landmark["y"]) if landmark else np.nan
        complete = bool(pointwise and pointwise["complete"])
        def difference(area, valid=True):
            return 100*(area-mean_T)/mean_T if valid and np.isfinite(area) and np.isfinite(mean_T) and mean_T != 0 else np.nan
        rows.append({
            "Analysis": plot_spec["name"],
            "Group": g,
            "Display Name": get_display_name(g, plot_spec.get("name_overrides")),
            "n_curves": len(curves),
            "n_valid": n_valid,
            "Toughness Mean (MJ/m^3)": mean_T,
            "Toughness SD (MJ/m^3)": sd_T,
            "Toughness Min (MJ/m^3)": float(np.min(T)) if n_valid > 0 else np.nan,
            "Toughness Max (MJ/m^3)": float(np.max(T)) if n_valid > 0 else np.nan,
            "Pointwise Curve Area (MJ/m^3)": pointwise_area,
            "Pointwise Difference (%)": difference(pointwise_area, complete),
            "Pointwise Measured Area (MJ/m^3)": compute_toughness_safe(pointwise["measured_x"], pointwise["measured_y"]) if pointwise else np.nan,
            "Pointwise Fitted Tail Area (MJ/m^3)": (compute_toughness_safe(pointwise["predicted_x"], pointwise["predicted_y"]) if len(pointwise["predicted_x"]) else 0.0) if pointwise else np.nan,
            "Pointwise Coverage": "complete to mean detected fracture EL" if complete else ("partial" if pointwise else "unavailable"),
            "Pointwise Start Strain (%)": float(pointwise["x"][0]) if pointwise else np.nan,
            "Pointwise End Strain (%)": float(pointwise["x"][-1]) if pointwise else np.nan,
            "Pointwise Diagnostic": model["pointwise_diagnostic"],
            "Landmark Curve Area (MJ/m^3)": landmark_area,
            "Landmark Difference (%)": difference(landmark_area),
            "Landmark Start Strain (%)": float(landmark["x"][0]) if landmark else np.nan,
            "Landmark End Strain (%)": float(landmark["x"][-1]) if landmark else np.nan,
            "Landmark Diagnostic": model["landmark_diagnostic"] or "stage-aligned; selected endpoint retained in the full tensile shape",
            "Mean Failure Elongation (%)": model["mean_failure"],
        })
    return rows

def compute_uniform_properties(strain_percent, engineering_stress_mpa):
    """
    Return engineering UTS and uniform elongation for one specimen.

    The same fit defines both the stress and strain at the Considère crossing.
    """
    landmark = fit_uts(strain_percent, engineering_stress_mpa)
    return landmark['stress_mpa'], landmark['strain_pct']

def shared_curve_processing(processing=None, legacy_settings=None):
    """Translate old filter arguments into the one current curve-fit policy."""
    from tensile_settings import uts_processing
    if processing is not None:
        return uts_processing({'uts_processing': processing})
    legacy_settings = legacy_settings or {}
    aliases = {'smooth_enabled': 'smooth', 'despike_enabled': 'despike',
               'despike_window_percent': 'despike_window', 'despike_sigma': 'despike_sigma',
               'median_filter_enabled': 'median', 'median_filter_window_percent': 'median_window'}
    values = {new: legacy_settings[old] for old, new in aliases.items() if old in legacy_settings}
    obsolete = {'smooth_window_percent': WH_SMOOTH_WINDOW_PERCENT, 'poly_order': WH_POLY_ORDER}
    if any(key in legacy_settings and legacy_settings[key] != default for key, default in obsolete.items()):
        import warnings
        warnings.warn('Polynomial derivative window/order no longer select a calculation method; '
                      'use processing.smoothing_strength for the shared engineering spline.',
                      DeprecationWarning, stacklevel=3)
    return uts_processing({'uts_processing': values})


def shared_landmark_fit(landmark, processing=None):
    """Fit the chosen engineering mean once, independently of plot sampling."""
    if landmark is None:
        return None
    if 'uts_fit' in landmark:
        return landmark['uts_fit']
    import json
    policy = shared_curve_processing(processing)
    key = json.dumps(policy, sort_keys=True)
    cache = landmark.setdefault('_shared_curve_fits', {})
    if key not in cache:
        x, y = landmark.get('fit_support', (landmark['x'], landmark['y']))
        cache[key] = fit_uts(x, y, include_curve=True, **policy)
    return cache[key]


def fitted_true_response(fit, *, youngs_modulus_mpa, num_points=WH_POINTS,
                         min_plastic_strain_percent=0., end=None):
    """Transform one engineering fit and its analytic slope without refitting.

    Engineering strain is supplied in percent. Rates are per unit true strain.
    The plastic rate is undefined where d(epsilon_p)/d(epsilon_true) <= 0.
    A resolved fitted maximum bounds the material-response display. An explicit
    loading bound can expose supported response without inventing a UTS root.
    """
    from tensile_uts import evaluate_uts_fit
    if fit is None or fit.get('engineering_fit') is None:
        return None
    E = float(youngs_modulus_mpa)
    if not np.isfinite(E) or E <= 0:
        raise ValueError('The work-hardening elastic modulus must be positive and finite.')
    curve = fit.get('curve')
    support = np.asarray(curve[0] if curve is not None else fit['engineering_fit'].get('x', []), float)
    support = support[np.isfinite(support) & (support > -100)]
    if len(support) < 2:
        return None
    start, supported_end = max(0., float(support.min())), float(support.max())
    peak = float(fit.get('strain_pct', np.nan))
    resolved = np.isfinite(peak) and start < peak <= supported_end
    if resolved:
        end = peak
    else:
        loading_end = fit.get('loading_end_pct', supported_end)
        if end is None or not np.isfinite(end):
            end = loading_end
        elif np.isfinite(loading_end):
            end = min(end, loading_end)
    end = min(float(end), supported_end)
    if not start < end:
        return None
    query = np.linspace(start, end, max(2, int(num_points)))
    intervals = fit['engineering_fit'].get('support', ())
    separators = [(left[1] + right[0]) / 2 for left, right in zip(intervals[:-1], intervals[1:])
                  if left[1] < right[0] and start < (left[1] + right[0]) / 2 < end]
    if separators:
        query = np.unique(np.r_[query, separators])
    if not fit.get('settings', {}).get('smooth', True):
        # Raw linear pieces have a defined slope inside each interval, not at
        # corners. Midpoints represent those pieces without turning every
        # measure-zero slope jump into a missing-data interval when averaging.
        knots = np.asarray(fit['engineering_fit'].get('x', ()), float)
        interior = (knots[:-1] + knots[1:]) / 2
        query = np.unique(np.r_[start, interior[(interior > start) & (interior < end)], separators, end])
    engineering, slope = evaluate_uts_fit(fit, query)
    factor = 1 + query / 100
    true_strain = np.log1p(query / 100)
    stress = factor * engineering
    total_rate = stress + 100 * factor**2 * slope
    plastic_strain = true_strain - stress / E
    denominator = 1 - total_rate / E
    valid = (np.isfinite(stress) & np.isfinite(total_rate) & np.isfinite(plastic_strain)
             & (denominator > 0) & (100 * plastic_strain >= min_plastic_strain_percent))
    plastic_rate = np.divide(total_rate, denominator, out=np.full_like(total_rate, np.nan), where=valid)
    # Keep gaps and invalid coordinate transformations as gaps, never sort them
    # into a fabricated monotone plastic-strain curve.
    displayed_plastic = np.where(valid, 100 * plastic_strain, np.nan)
    return {'engineering_strain': query, 'strain': 100 * true_strain, 'stress': stress,
            'rate': total_rate, 'plastic_strain': displayed_plastic, 'plastic_rate': plastic_rate,
            'plastic_strain_unmasked': 100 * plastic_strain,
            'plastic_valid': valid, 'resolved_uts': bool(resolved), 'fit': fit}


def compute_work_hardening_curve(
    strain_percent, engineering_stress_mpa,
    youngs_modulus_mpa=YOUNGS_MODULUS_MPA,
    min_plastic_strain_percent=WH_MIN_PLASTIC_STRAIN_PERCENT,
    num_points=WH_POINTS, *, uts_fit=None, processing=None,
    derivative_support=None, use_supplied_endpoint=False, **legacy_settings,
):
    """Evaluate plastic hardening from the same fit used by UTS and Considere.

    Existing array callers use the common engineering fit once. Workbench
    specimen callers supply their cached full fit, including measured support
    beyond UTS; truncated plot arrays never become a second fit.
    """
    if uts_fit is None:
        x, y = np.asarray(strain_percent, float), np.asarray(engineering_stress_mpa, float)
        if derivative_support is not None:
            sx, sy = map(np.asarray, derivative_support)
            x, y = np.r_[x, sx], np.r_[y, sy]
        uts_fit = fit_uts(x, y, include_curve=True, **shared_curve_processing(processing, legacy_settings))
    response = fitted_true_response(uts_fit, youngs_modulus_mpa=youngs_modulus_mpa,
        num_points=num_points, min_plastic_strain_percent=min_plastic_strain_percent,
        end=(float(np.asarray(strain_percent)[-1]) if use_supplied_endpoint and len(strain_percent) else None))
    if response is None or np.count_nonzero(response['plastic_valid']) < 2:
        return None
    return response['plastic_strain'], response['plastic_rate'], response['stress']


def average_hardening_curves(curves, num_points=WH_POINTS):
    """Average specimen rates on common support without bridging invalid gaps."""
    if not curves:
        return None
    finite = [np.isfinite(x) & np.isfinite(y) for x, y in curves]
    if any(np.count_nonzero(mask) < 2 for mask in finite):
        return None
    left = max(float(np.min(x[mask])) for (x, _), mask in zip(curves, finite))
    right = min(float(np.max(x[mask])) for (x, _), mask in zip(curves, finite))
    if not left < right:
        return None
    grid = np.linspace(left, right, int(num_points))
    rows = []
    for (x, y), mask in zip(curves, finite):
        row = np.full_like(grid, np.nan)
        indices = np.flatnonzero(mask)
        for part in np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1):
            if len(part) < 2:
                continue
            # The analytic positive-denominator mask guarantees increasing
            # plastic strain inside each connected supported segment.
            xx, yy = x[part], y[part]
            if np.any(np.diff(xx) <= 0):
                continue
            inside = (grid >= xx[0]) & (grid <= xx[-1])
            row[inside] = np.interp(grid[inside], xx, yy)
        rows.append(row)
    rows = np.asarray(rows)
    valid = np.isfinite(rows).all(axis=0)
    mean = np.full_like(grid, np.nan)
    mean[valid] = np.mean(rows[:, valid], axis=0)
    return (grid, mean) if valid.any() else None

def require_excel_export():
    """Fail before a run writes any outputs if its Excel dependency is absent."""
    try:
        import openpyxl
    except ImportError as error:
        raise RuntimeError(
            'Excel output requires openpyxl. Install it in this Python environment:\n'
            f'  "{sys.executable}" -m pip install openpyxl'
        ) from error
    if not isinstance(EXCEL_DECIMAL_PLACES, int) or not 0 <= EXCEL_DECIMAL_PLACES <= 15:
        raise ValueError("EXCEL_DECIMAL_PLACES must be an integer from 0 to 15.")
    return openpyxl

def write_excel_table(frame, output_path, sheet_name="Results"):
    """Export a plain numeric table, formatting display without rounding data.

    One former CSV becomes one workbook. Missing numeric results stay blank,
    strings remain literal text, and existing files are replaced only after a
    complete temporary workbook has been saved successfully.
    """
    openpyxl = require_excel_export()
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    output_path = Path(output_path)
    if output_path.suffix.lower() != ".xlsx":
        raise ValueError(f"Excel output requires an .xlsx filename: {output_path}")
    if len(frame) + 1 > 1048576 or len(frame.columns) > 16384:
        raise ValueError(f"Table exceeds Excel worksheet limits: {output_path}")
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = sheet_name
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "A2"
    number_format = "0" + ("." + "0" * EXCEL_DECIMAL_PLACES if EXCEL_DECIMAL_PLACES else "")
    count_columns = {"n", "n_curves", "n_valid", "count"}
    body_font = Font(name="Arial", size=10)
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="24445C")
    numeric_alignment = Alignment(horizontal="right", vertical="center")
    text_alignment = Alignment(horizontal="left", vertical="center")
    headers = [str(column) for column in frame.columns]
    widths = [min(32, max(14, len(header) + 2)) for header in headers]

    for col, header in enumerate(headers, 1):
        cell = sheet.cell(1, col, header)
        cell.data_type = "s"
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    sheet.row_dimensions[1].height = 45

    for row_index, row in enumerate(frame.itertuples(index=False, name=None), 2):
        for col_index, value in enumerate(row, 1):
            if isinstance(value, np.generic):
                value = value.item()
            if value is None or pd.isna(value):
                value = None
            elif isinstance(value, float) and not np.isfinite(value):
                value = str(value)  # preserve +/-inf as an explicit nonnumeric result
            cell = sheet.cell(row_index, col_index, value)
            cell.font = body_font
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                cell.number_format = "0" if headers[col_index-1].lower() in count_columns else number_format
                cell.alignment = numeric_alignment
            else:
                cell.alignment = text_alignment
                if isinstance(value, str):
                    # A sample/path/label beginning '=' must never become a formula.
                    cell.data_type = "s"
                    widths[col_index-1] = min(60, max(widths[col_index-1], len(value) + 2))

    for col, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(col)].width = width
    if headers:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(frame)+1}"
    else:
        sheet["A1"] = "No data available"
        sheet["A1"].font = body_font
        sheet.column_dimensions["A"].width = 24

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(prefix=f".{output_path.stem}_", suffix=".xlsx",
                                         dir=output_path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
        workbook.save(temporary_path)
        os.replace(temporary_path, output_path)
    except PermissionError as error:
        raise PermissionError(f"Cannot write {output_path}. Close it in Excel and check folder permissions.") from error
    finally:
        workbook.close()
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
    print(f"[OK] Wrote {output_path}")

def trim_nonnegative_percent(strain_percent, stress):
    mask = (~strain_percent.isna()) & (~stress.isna())
    strain_percent, stress = strain_percent[mask], stress[mask]

    if len(strain_percent) == 0:
        return strain_percent.iloc[0:0], stress.iloc[0:0]

    cond = (strain_percent.values >= 0) & (stress.values >= 0)
    if not np.any(cond):
        return strain_percent.iloc[0:0], stress.iloc[0:0]

    first = np.argmax(cond)
    strain_percent, stress = strain_percent.iloc[first:], stress.iloc[first:]

    s, st = strain_percent.values, stress.values
    keep = np.concatenate(([True], np.diff(s) >= 0))
    return pd.Series(s[keep]), pd.Series(st[keep])

def read_tensile_csv_table(csv_path):
    """Find the measurement header, ignoring any preceding results tables.

    Match complete supported column names, not fragments such as "Tensile
    stress at Maximum Force" in an Instron summary. Keep the units row for the
    existing conversion logic. The source file is never modified.
    """
    for encoding in ("utf-8-sig", "cp1252"):
        for sep in (",", ";", "\t"):
            try:
                with open(csv_path, encoding=encoding, newline="") as source:
                    reader = csv.reader(source, delimiter=sep)
                    header_line = 0
                    for row in reader:
                        if is_measurement_header(row):
                            break
                        # Count physical lines, including embedded newlines in
                        # quoted summary fields.
                        header_line = reader.line_num
                    else:
                        continue

                    # Rewind to the actual header. Passing the remaining stream
                    # avoids pandas skiprows counting quoted multiline records
                    # differently from physical lines in the summary section.
                    source.seek(0)
                    for _ in range(header_line):
                        source.readline()
                    frame = pd.read_csv(source, sep=sep, dtype=str)
                frame.columns = [str(column).strip() for column in frame.columns]
                frame.attrs["measurement_header_line"] = header_line + 1
                return frame
            except (OSError, UnicodeError, csv.Error, pd.errors.ParserError,
                    pd.errors.EmptyDataError):
                continue
    return None


def load_and_prepare_curve(csv_path, return_metadata=False, *, strict=False):
    """Load the complete recorded curve; display-only trimming happens later."""
    df_raw = read_tensile_csv_table(csv_path)

    if df_raw is None:
        return None

    has_units, units_map = detect_units_row(df_raw)
    # Only these channels enter the analysis. Keep the original text frame for
    # units and printed-precision checks, but do not convert unused CSV columns.
    columns = list(dict.fromkeys(column for kind in ('strain', 'stress', 'force', 'time')
                                 if (column := measurement_column(df_raw, kind)) is not None))
    df = coerce_numeric(df_raw.loc[:, columns].copy(), skip_first_row=has_units)

    try:
        stress = compute_stress_mpa(df, units_map if has_units else {})
        strain_pct = compute_strain_percent(df, units_map if has_units else {})
    except CurveImportError:
        if strict:
            raise
        return None

    if stress is None or strain_pct is None:
        return None

    from tensile_gauge import acquisition_metadata, prepared_indices
    from types import SimpleNamespace
    metadata = acquisition_metadata(SimpleNamespace(find_first_col=find_first_col,
        FORCE_COLS=FORCE_COLS, STRAIN_COLS=STRAIN_COLS), df, units_map, strain_pct, stress)
    from tensile_instron import raw_check_precision
    metadata['check_resolution'] = raw_check_precision(df_raw, has_units,
        find_first_col(df, STRESS_COLS), find_first_col(df, STRAIN_COLS), metadata)
    indices = prepared_indices(metadata)
    if len(indices) < 5 and not (return_metadata and np.isfinite(metadata['stress']).sum() >= 5):
        return None
    s_sorted, st_sorted = metadata['strain'][indices], metadata['stress'][indices]
    if return_metadata:
        return s_sorted, st_sorted, metadata, indices
    return s_sorted, st_sorted

def find_sample_groups(root: Path):
    return discover_sample_groups(root)

def average_group_curves(curves, num_points=600):
    """Fixed-population mean over the interval shared by every valid curve."""
    if not curves:
        return None, None, None, None

    valid_curves = [c for c in curves if c is not None and len(c[0]) > 1 and len(c[1]) > 1]
    if not valid_curves:
        return None, None, None, None

    starts = [np.nanmin(c[0]) for c in valid_curves]
    ends = [np.nanmax(c[0]) for c in valid_curves]

    grid_min = max(starts)
    grid_max = min(ends)

    if not np.isfinite(grid_min) or not np.isfinite(grid_max) or grid_max <= grid_min:
        return None, None, None, None

    grid = np.linspace(grid_min, grid_max, num_points)

    mats = []
    for s_pct, st in valid_curves:
        uniq_s, uniq_idx = np.unique(s_pct, return_index=True)
        uniq_st = st[uniq_idx]
        if len(uniq_s) < 2:
            continue
        mats.append(np.interp(grid, uniq_s, uniq_st, left=np.nan, right=np.nan))

    if not mats:
        return None, None, None, None

    M = np.vstack(mats)
    counts = np.sum(np.isfinite(M), axis=0)

    valid_cols = counts == len(valid_curves)
    if not np.any(valid_cols):
        return None, None, None, None

    grid = grid[valid_cols]
    M = M[:, valid_cols]
    counts = counts[valid_cols]

    mean = np.nanmean(M, axis=0)
    std = np.nanstd(M, axis=0)

    if np.all(~np.isfinite(mean)):
        return None, None, None, None

    return grid, mean, std, counts

def tensile_fracture_onset(strain, stress, slope_fraction=0.30):
    """Supplied-order compatibility wrapper; legacy slope argument is unused."""
    return detect_drop_onset(strain, stress, slope_fraction)['strain_pct']

def build_tensile_mean_tail(curves, points, settings, fracture_ends=None):
    """Return measured x/y, predicted x/y, and diagnostic for plots/area checks."""
    order = settings["polynomial_order"]
    window = float(settings["fit_window_percent"])
    setback = float(settings["setback_percent"])
    ratio = float(settings["max_extension_ratio"])
    adaptive = settings.get("adaptive_fit", False)
    slope_fraction = float(settings.get("fracture_slope_fraction", 0.30))
    if order not in (1, 2) or not np.isfinite([window,setback,ratio]).all() or window <= 0 or setback < 0 or ratio <= 0:
        raise ValueError("Tensile mean-tail settings require order 1/2, positive window/ratio and nonnegative setback.")
    clean = []
    for x, y in curves:
        x, y = np.asarray(x), np.asarray(y)
        valid = np.isfinite(x) & np.isfinite(y)
        x, idx = np.unique(x[valid], return_index=True)
        y = y[valid][idx]
        if len(x) >= 2:
            clean.append((x, y))
    empty = np.array([], dtype=float)
    if not clean:
        return empty, empty, empty, empty, "no valid curves"
    if len(clean) < 2:
        x, y = clean[0]
        return x, y, empty, empty, "one specimen; no mean-tail estimate"
    start = max(x[0] for x, _ in clean)
    ends = (list(fracture_ends) if fracture_ends is not None else
            [tensile_fracture_onset(x, y, slope_fraction) for x, y in clean])
    if len(ends) != len(clean) or not np.isfinite(ends).all():
        return empty, empty, empty, empty, 'No supported CSV endpoint; review required'
    end = min(ends)-setback
    target = float(np.mean(ends))
    if end <= start:
        return empty, empty, empty, empty, "no common pre-fracture interval"
    x = np.linspace(start, end, max(30, points))
    y = np.mean([np.interp(x, sx, sy) for sx, sy in clean], axis=0)
    if adaptive:
        return fit_adaptive_tensile_tail(x, y, target, points, settings)
    # Fit only post-peak data, preventing a local fit across the tensile maximum.
    fit_start = max(end-window, x[int(np.argmax(y))])
    fit = x >= fit_start
    span = end-x[fit][0]
    if fit.sum() < 8 or span <= 0:
        return x, y, empty, empty, "insufficient post-peak data for tail fit"
    if target-end > ratio*span:
        return x, y, empty, empty, "extension exceeds max_extension_ratio; estimate omitted"
    # Anchor the polynomial exactly to the last measured average value.
    u = (x[fit]-end)/span
    px = np.linspace(end, target, max(30, int(points*(target-end)/(end-start))))
    pu = (px-end)/span
    for degree in range(order, 0, -1):
        matrix = np.column_stack([u**i for i in range(1, degree+1)])
        coeff = np.linalg.lstsq(matrix, y[fit]-y[-1], rcond=None)[0]
        py = y[-1]+sum(c*pu**i for i,c in enumerate(coeff, 1))
        gradient = sum(i*c*pu**(i-1) for i,c in enumerate(coeff, 1))
        # Reject upward-turning or non-positive post-necking extrapolations.
        if np.isfinite(py).all() and np.all(py > 0) and np.all(gradient <= 1e-8):
            return x, y, px, py, f"order {degree}; join {end:.2f}%, mean end {target:.2f}%"
    return x, y, empty, empty, "polynomial failed tail-shape checks; estimate omitted"

def fit_adaptive_tensile_tail(x, y, target, points, settings):
    """Anchored local polynomial, with wider data support for variable ductility.

    Prefer the requested window; widen only to satisfy the extension limit or
    shape checks. A rising join may turn through one maximum, but cannot grow
    indefinitely. Failed fits remain omitted, not clipped into plausible shapes.
    """
    empty = np.array([], dtype=float)
    end = x[-1]
    extension = target-end
    window = max(float(settings["fit_window_percent"]), 1.05*extension/float(settings["max_extension_ratio"]))
    # Stay clear of elastic loading and the initial yielding transition.
    plastic_start = max(x[0], 1.0)
    px = np.linspace(end, target, max(30, int(points*extension/(end-x[0]))))
    for width in (window, 1.5*window, 2*window):
        fit = x >= max(end-width, plastic_start)
        span = end-x[fit][0] if fit.any() else 0
        if fit.sum()<8 or span<=0 or extension>float(settings["max_extension_ratio"])*span:
            continue
        u=(x[fit]-end)/span
        pu=(px-end)/span
        # Robust near-join trend determines whether an initial rise is allowed.
        recent = x >= max(end-min(1.0, span/3), x[fit][0])
        trend = np.polyfit(x[recent]-end, y[recent], 1)[0]
        for degree in range(settings["polynomial_order"], 0, -1):
            matrix=np.column_stack([u**i for i in range(1, degree+1)])
            coeff=np.linalg.lstsq(matrix,y[fit]-y[-1],rcond=None)[0]
            predicted=y[-1]+sum(c*pu**i for i,c in enumerate(coeff,1))
            gradient=sum(i*c*pu**(i-1) for i,c in enumerate(coeff,1))
            residual=(y[-1]+matrix@coeff)-y[fit]
            # A poor description of the measured tail is not safe to project.
            if np.sqrt(np.mean(residual**2))>0.015*np.max(y):
                continue
            valid=np.isfinite(predicted).all() and np.all(predicted>0)
            if trend<=0:
                valid = valid and np.all(gradient<=1e-8)
            else:
                valid = valid and degree==2 and coeff[1]<0 and gradient[0]>0 and gradient[-1]<=0
                # Limit the projected rise to 10% above the measured maximum.
                valid = valid and np.max(predicted)<=1.10*np.max(y)
            if valid:
                return x,y,px,predicted,f"adaptive order {degree}, fit {span:.2f} pp; join {end:.2f}%, mean end {target:.2f}%"
    return x,y,empty,empty,"adaptive fit lacks support or fails shape checks; estimate omitted"

def landmark_population_suffix(landmark, *, prepeak_only=False):
    """Keep equal counts compact; distinguish shapes from eligible properties.

    Test both coordinates before displaying an unqualified n. The short split
    form names the three main properties; coordinate-specific n stays in hover
    and exports. Old models without property metadata used the shape cohort.
    """
    shape_n = landmark.get('shape_n', landmark.get('n', 0))
    counts = landmark.get('property_counts') or {}
    primary = ('Yield (MPa)', 'UTS (MPa)',
               'Uniform elongation (%)' if prepeak_only else 'Failure elongation (%)')
    coordinates = (*primary, 'Yield strain (%)', 'Uniform elongation (%)')
    if not prepeak_only:
        coordinates += ('Pre-break stress (MPa)',)
    if all(counts.get(key, shape_n) == shape_n for key in coordinates):
        return f'(n={shape_n})'
    names = 'YS/UTS/UE' if prepeak_only else 'YS/UTS/EL'
    values = '/'.join(str(counts.get(key, shape_n)) for key in primary)
    return f'(shape n={shape_n}; {names} n={values})'


def draw_landmark_points(ax, landmark, color, error_bars, comparison=False):
    """Draw specimen scatter at fixed mean landmarks, not curve-fit uncertainty."""
    for point in landmark["point_statistics"]:
        # With bars off, retain the v11 marker behavior in comparison plots.
        if comparison and not error_bars and point["name"] != "failure":
            continue
        if error_bars and (np.isfinite(point['x_sd']) or np.isfinite(point['y_sd'])):
            bars = ax.errorbar(point["x"], point["y"], xerr=point["x_sd"] if np.isfinite(point['x_sd']) else None,
                        yerr=point["y_sd"] if np.isfinite(point['y_sd']) else None, fmt=point["marker"],
                        color=color, ecolor=color, ms=point["marker_size"],
                        elinewidth=.9, capsize=3, capthick=.9, linestyle="none",
                        label="_nolegend_", zorder=4)
            line = bars.lines[0]
        else:
            line, = ax.plot(point["x"], point["y"], point["marker"], color=color,
                    ms=point["marker_size"], label="_nolegend_", zorder=4)
        # Keep this separate from specimen hover labels: a landmark is not an
        # individual curve, and strain/stress can have different populations.
        line._tensile_landmark_counts = {
            'x': point.get('x_n', landmark.get('n')),
            'y': point.get('y_n', landmark.get('n')),
        }

def finish_plot(figure, out_path, preview=False):
    """Return a live figure for previews; save/close only for batch calls."""
    if not preview:
        figure.savefig(out_path, dpi=PLOT_DPI)
        plt.close(figure)
        print(f"[OK] Saved {out_path}")
    return figure

def render_average_plot(models, records, out_path, family, show_individual,
                        color_map, xlim, ylim, title, name_overrides=None,
                        landmark_error_bars=None, preview=False, group_order=()):
    """Render cached means so paired/comparison plots and area stats agree."""
    figure, ax = plt.subplots(figsize=PLOT_FIGSIZE)
    comparison = family == "comparison"
    if landmark_error_bars is None:
        landmark_error_bars = LANDMARK_ERROR_BARS
    plotted = False
    projected = False
    for group in ordered_groups(sorted(models), group_order):
        model = models[group]
        pointwise, landmark = model["pointwise"], model["landmark"]
        if comparison and (pointwise is None or landmark is None):
            print(f"[WARN] Comparison omits {group}: both mean forms are required.")
            continue
        if not comparison and model[family] is None:
            continue
        color = color_map[group]
        population = (landmark_population_suffix(landmark) if family in ('landmark', 'comparison')
                      else f'(n={len(records[group])})')
        label = f"{get_display_name(group, name_overrides)} {population}"
        if show_individual:
            for record, specimen in zip(records[group], scatter_specimen_labels(records[group])):
                line, = ax.plot(record["strain_pct"], record["stress_mpa"], color=color, alpha=.18, lw=.7)
                line._tensile_hover_label = f'{get_display_name(group, name_overrides)} · {specimen}'
        if family in ("pointwise", "comparison"):
            ax.plot(pointwise["measured_x"], pointwise["measured_y"], color=color, label=label, lw=1.8)
            if len(pointwise["predicted_x"]):
                ax.plot(pointwise["predicted_x"], pointwise["predicted_y"], color=color, ls=":", lw=1.8)
                ax.plot(pointwise["x"][-1], pointwise["y"][-1], "x", color=color, ms=6)
                projected = True
        if family in ("landmark", "comparison"):
            ax.plot(landmark["x"], landmark["y"], color=color,
                    ls="--" if comparison else "-", lw=1.8,
                    label=None if comparison else label)
            draw_landmark_points(ax, landmark, color, landmark_error_bars, comparison)
        plotted = True
    if not plotted:
        plt.close(figure)
        print(f"[WARN] No valid {family} curves for {out_path}")
        return
    ax.set(title=title, xlabel="Engineering strain (%)", ylabel="Engineering stress (MPa)", xlim=xlim, ylim=ylim)
    legend = ax.legend(loc="lower right")
    ax.grid(True, ls="--", alpha=.6)
    marker_key = "○ Mean YS   △ Mean UTS   × Mean failure elongation"
    if comparison:
        note = "Solid: pointwise; dotted: fitted tail; dashed: landmark-aligned."
    elif family == "landmark":
        note = marker_key
    else:
        note = "Solid: common-population pointwise mean.\nDotted: fitted tail; × at mean failure elongation." if projected else "Common-population pointwise mean; no fitted tail."
    show_bar_note = family in ("landmark", "comparison") and landmark_error_bars
    if show_bar_note:
        note += "\nLandmark bars: ±1 SD (n ≥ 2); endpoint stress is at the selected fracture endpoint."
    print('[PLOT INFO] ' + note.replace('\n', ' '))
    # Publication figures retain only the marker key where all three markers
    # are drawn. Place it immediately above the rendered group legend.
    if family == "landmark" or (comparison and landmark_error_bars):
        figure.tight_layout()
        figure.canvas.draw()
        bounds = legend.get_window_extent(figure.canvas.get_renderer())
        figure.text((bounds.x0 + bounds.x1) / (2 * figure.bbox.width),
                    (bounds.y1 + 4) / figure.bbox.height, marker_key,
                    ha="center", va="bottom")
    else:
        figure.tight_layout()
    return finish_plot(figure, out_path, preview)

def failure_elongation_percent(strain_percent):
    """Return the terminal engineering strain of a prepared tensile curve."""
    strain = np.asarray(strain_percent, dtype=float)
    finite = strain[np.isfinite(strain)]
    return float(np.nanmax(finite)) if len(finite) else np.nan

def choose_representative_curve(group_name, records, override=None):
    """
    Select one specimen from a group for the representative-curves plot.

    The automatic choice minimizes absolute distance from the group's mean
    detected fracture EL. An override may match a CSV stem, filename, or full path.
    """
    valid_records = [
        record for record in records
        if np.isfinite(record.get("failure_elongation_pct", np.nan))
    ]
    if not valid_records:
        return None

    if override is not None:
        requested = str(override).strip().casefold()
        matches = []
        for record in valid_records:
            source_path = Path(record["source_file"])
            candidates = {
                str(record.get('specimen_id', '')).casefold(),
                str(record["sample"]).casefold(),
                source_path.name.casefold(),
                source_path.stem.casefold(),
                str(source_path).casefold(),
            }
            if requested in candidates:
                matches.append(record)

        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(f"Representative override '{override}' for '{group_name}' matches multiple specimens. "
                             'Choose an exact specimen path in the plot settings.')
        print(
            f"[WARN] Representative override '{override}' for '{group_name}' "
            "was not found; using automatic selection."
        )

    mean_failure = float(np.mean([
        record["failure_elongation_pct"] for record in valid_records
    ]))
    return min(
        valid_records,
        key=lambda record: (
            abs(record["failure_elongation_pct"] - mean_failure),
            str(record["sample"]).casefold(),
        ),
    )

def render_representative_tensile_plot(
    groups_records,
    out_path,
    color_map,
    xlim,
    ylim,
    name_overrides=None,
    representative_overrides=None,
    title="Representative stress–strain curves",
    show_individual=False,
    preview=False,
    group_order=(),
):
    """Plot one representative engineering stress-strain curve per group."""
    plt.figure(figsize=PLOT_FIGSIZE)
    plotted = False
    representative_overrides = representative_overrides or {}

    for group_name in ordered_groups(sorted(groups_records), group_order):
        representative = choose_representative_curve(
            group_name,
            groups_records[group_name],
            override=representative_overrides.get(group_name),
        )
        if representative is None:
            continue

        specimen_labels = scatter_specimen_labels(groups_records[group_name])
        if show_individual:
            for record, specimen in zip(groups_records[group_name], specimen_labels):
                line, = plt.plot(record["strain_pct"], record["stress_mpa"],
                                 lw=.7, alpha=.18, color=color_map[group_name])
                line._tensile_hover_label = f'{get_display_name(group_name, name_overrides)} · {specimen}'
        line, = plt.plot(
            representative["strain_pct"],
            representative["stress_mpa"],
            lw=1.6,
            color=color_map[group_name],
            label=get_display_name(group_name, name_overrides),
        )
        for record, specimen in zip(groups_records[group_name], specimen_labels):
            if record is representative:
                line._tensile_hover_label = f'{get_display_name(group_name, name_overrides)} · {specimen} (representative)'
                break
        print(
            f"[REP] {out_path.stem}: {group_name} -> "
            f"{representative['sample']} "
            f"({representative['failure_elongation_pct']:.2f}% failure elongation)"
        )
        plotted = True

    if not plotted:
        print(
            f"[WARN] Nothing plotted for {out_path} (no valid representative curves).",
            file=sys.stderr,
        )
        plt.close()
        return

    plt.xlabel("Strain (%)")
    plt.ylabel("Stress (MPa)")
    plt.title(title)
    plt.legend(loc="lower right")
    plt.xlim(xlim)
    plt.ylim(ylim)
    plt.grid(True, linestyle="--", alpha=0.6)
    plt.tight_layout()
    return finish_plot(plt.gcf(), out_path, preview)

def render_work_hardening_plot(
    groups_curves,
    out_path,
    color_map,
    show_individual=False,
    xlim=WH_XLIM,
    ylim=WH_YLIM,
    name_overrides=None,
    title="Work-hardening rate before necking",
    youngs_modulus_mpa=YOUNGS_MODULUS_MPA,
    youngs_modulus_overrides=None,
    min_plastic_strain_percent=WH_MIN_PLASTIC_STRAIN_PERCENT,
    num_points=WH_POINTS,
    wh_filter_settings=None,
    preview=False,
    specimen_labels=None,
    group_order=(),
    representative_labels=None,
    representative_support=None, use_supplied_endpoint=False, wh_filter_overrides=None,
    specimen_fits=None,
):
    """
    Plot theta = d(true stress)/d(true plastic strain) up to uniform elongation.
    """
    if not np.isfinite(youngs_modulus_mpa) or youngs_modulus_mpa <= 0:
        raise ValueError("youngs_modulus_mpa must be finite and positive (MPa).")
    if not np.isfinite(min_plastic_strain_percent) or min_plastic_strain_percent < 0:
        raise ValueError("wh_min_plastic_strain_percent must be finite and non-negative.")
    if isinstance(num_points, bool) or not isinstance(num_points, (int, np.integer)) or num_points < 10:
        raise ValueError("wh_points must be an integer of at least 10.")
    modulus_overrides = youngs_modulus_overrides or {}
    for group_name, modulus in modulus_overrides.items():
        if not np.isfinite(modulus) or modulus <= 0:
            raise ValueError(f"Invalid modulus for {group_name}: use a positive value in MPa.")
        if group_name not in groups_curves:
            print(f"[WARN] Modulus override '{group_name}' matches no selected data folder.",
                  file=sys.stderr)
    plt.figure(figsize=PLOT_FIGSIZE)
    plotted = False
    all_rates = []
    x_max = 0.0

    for group_name in ordered_groups(sorted(groups_curves), group_order):
        filters = (wh_filter_overrides or {}).get(group_name, wh_filter_settings) or {}
        wh_curves = []
        wh_indices = []
        for specimen_index, (s_pct, stress_eng) in enumerate(groups_curves[group_name]):
            result = compute_work_hardening_curve(
                s_pct, stress_eng,
                youngs_modulus_mpa=modulus_overrides.get(group_name, youngs_modulus_mpa),
                min_plastic_strain_percent=min_plastic_strain_percent,
                num_points=num_points,
                uts_fit=((specimen_fits or {}).get(group_name, [])[specimen_index]
                         if specimen_index < len((specimen_fits or {}).get(group_name, [])) else None),
                derivative_support=(representative_support or {}).get(group_name),
                use_supplied_endpoint=use_supplied_endpoint,
                **filters,
            )
            if result is None:
                continue
            eps_p_pct, theta, _ = result
            valid = np.isfinite(eps_p_pct) & np.isfinite(theta)
            if valid.sum() < 2:
                continue
            wh_curves.append((eps_p_pct, theta))
            wh_indices.append(specimen_index)
            all_rates.extend(theta[theta >= 0].tolist())
            x_max = max(x_max, float(np.nanmax(eps_p_pct)))

        if not wh_curves:
            continue

        if representative_labels is not None:
            grid_pct, mean_theta = wh_curves[0]
        else:
            averaged = average_hardening_curves(wh_curves, num_points=num_points)
            if averaged is None:
                continue
            grid_pct, mean_theta = averaged
        figure = plt.gcf()
        if not hasattr(figure, '_export_wh'):
            figure._export_wh = []
        sheet = 'WH representatives' if representative_labels is not None else 'WH specimen average'
        figure._export_wh.append((sheet, group_name, None, grid_pct, mean_theta))
        if show_individual:
            figure._export_wh.extend(('WH individuals', group_name, i, x, y)
                                     for i, (x, y) in zip(wh_indices, wh_curves))
        color = color_map[group_name]

        if show_individual:
            labels = (specimen_labels or {}).get(group_name, [])
            for specimen_index, (eps_p_pct, theta) in zip(wh_indices, wh_curves):
                line, = plt.plot(eps_p_pct, theta, alpha=0.18, lw=0.7, color=color)
                if specimen_index < len(labels):
                    line._tensile_hover_label = f'{get_display_name(group_name, name_overrides)} · {labels[specimen_index]}'

        mean_line, = plt.plot(
            grid_pct,
            mean_theta,
            lw=1.8,
            color=color,
            label=(get_display_name(group_name, name_overrides) if representative_labels is not None else
                   f"{get_display_name(group_name, name_overrides)} (n={len(wh_curves)})"),
        )
        if representative_labels is not None:
            mean_line._tensile_hover_label = (f'{get_display_name(group_name, name_overrides)} · '
                                                f'{representative_labels[group_name]} (representative)')
        mean_line._tensile_group = group_name
        plotted = True

    if not plotted:
        print(f"[WARN] Nothing plotted for {out_path} (no valid work-hardening curves).",
              file=sys.stderr)
        plt.close()
        return

    plt.xlabel("True plastic strain (%)")
    plt.ylabel(r"Work-hardening rate, $\Theta$ (MPa)")
    plt.title(title)
    if xlim is not None:
        plt.xlim(xlim)
    else:
        plt.xlim(0, x_max * 1.03 if x_max > 0 else 1)

    if ylim is not None:
        plt.ylim(ylim)
    elif all_rates:
        robust_max = float(np.nanpercentile(np.asarray(all_rates), 99.0))
        if np.isfinite(robust_max) and robust_max > 0:
            plt.ylim(0, robust_max * 1.10)

    plt.legend()
    plt.grid(True, linestyle="--", alpha=0.6)
    plt.tight_layout()
    return finish_plot(plt.gcf(), out_path, preview)

def scatter_specimen_labels(rows):
    """Specimen names for every plot; source identities are never renamed.

    Prefer the matched operator label used by the specimen table. With no
    summary label, use the actual CSV stem, never a position in the plotted list.
    """
    labels = [str(record.get('specimen_label') or record['sample']).strip() for record in rows]
    labels = [label if len(label) <= 48 else label[:18] + '…' + label[-29:] for label in labels]
    # Repeated basenames in nested exports must not become indistinguishable.
    duplicates = {label for label in labels if labels.count(label) > 1}
    for index, (record, label) in enumerate(zip(rows, labels)):
        if label in duplicates:
            identity = str(record.get('specimen_id', record.get('source_file', record['sample'])))
            suffix = hashlib.sha256(identity.encode('utf-8')).hexdigest()[:6]
            labels[index] = f'{label} [{suffix}]'
    return labels


def render_strength_elongation_plot(
    records, out_path, color_map, family, show_individual=False,
    xlim=None, ylim=None, name_overrides=None, title=None,
    error_bars=True, fit_fractions=LANDMARK_YIELD_FIT_FRACTIONS, preview=False,
    mean_population='independent', group_order=(),
):
    """Specimen properties with paired or independently eligible group means.

    EL is the selected CSV endpoint (or its reconstruction), as in the tables.
    Individual dots always require both EL and strength. Independent means/SDs
    use all eligible finite values for each axis, with separate counts. Neither
    mode substitutes zero for missing data or changes specimen eligibility.
    """
    metrics = {'ys_vs_el': ('Yield (MPa)', '0.2% YS (MPa)'),
               'uts_vs_el': ('UTS (MPa)', 'UTS (MPa)')}
    if family not in metrics:
        raise ValueError(f'Unknown strength–elongation plot: {family}')
    if mean_population not in ('paired', 'independent'):
        raise ValueError('Scatter mean population must be paired or independent.')
    metric, ylabel = metrics[family]
    figure, ax = plt.subplots(figsize=PLOT_FIGSIZE)
    plotted = False
    for group in ordered_groups(sorted(records), group_order):
        rows = records[group]
        paired, all_x, all_y = [], [], []
        for record in rows:
            p = specimen_properties(record, fit_fractions, LANDMARK_YIELD_R2_WARNING)
            x, y = p['Failure elongation (%)'], p[metric]
            if np.isfinite(x):
                all_x.append(x)
            if np.isfinite(y):
                all_y.append(y)
            if np.isfinite(x) and np.isfinite(y):
                paired.append((record, x, y))
            else:
                print(f'[STRENGTH–EL] {group}/{record["sample"]}: individual point omitted from {family}; '
                      f'EL or {metric} unavailable. {p.get("Notes", "")}')
        paired_xy = np.array([(x, y) for _, x, y in paired], dtype=float).reshape(-1, 2)
        if mean_population == 'paired':
            xs, ys = paired_xy.T
        else:
            xs, ys = np.asarray(all_x, dtype=float), np.asarray(all_y, dtype=float)
        if not len(xs) or not len(ys):
            continue
        color = color_map[group]
        display = get_display_name(group, name_overrides)
        # Both variants use the same data extent, even when points are hidden.
        # Only paired dots are drawable; the mean and its axis-specific errors
        # extend these bounds below. Never fabricate dots from unpaired values.
        if len(paired_xy):
            ax.update_datalim(paired_xy)
        if show_individual:
            labels = scatter_specimen_labels([record for record, _, _ in paired])
            for (record, x, y), short_label in zip(paired, labels):
                line, = ax.plot([x], [y], linestyle='None', marker='o', markersize=4,
                                color=color, alpha=.3)
                # Preserve specimen identity in Plotly hover without a legend row
                # per specimen or publishing absolute source-file paths.
                line._tensile_hover_label = f'{display} · {short_label}'
        nx, ny = len(xs), len(ys)
        x_sd = float(np.std(xs, ddof=1)) if nx > 1 else None
        y_sd = float(np.std(ys, ddof=1)) if ny > 1 else None
        strength_name = 'YS' if family == 'ys_vs_el' else 'UTS'
        label = (f'{display} (n={nx})' if nx == ny else
                 f'{display} (n {strength_name}={ny}; n EL={nx})')
        if error_bars and (nx > 1 or ny > 1):
            bars = ax.errorbar([np.mean(xs)], [np.mean(ys)],
                              xerr=[x_sd] if x_sd is not None else None,
                              yerr=[y_sd] if y_sd is not None else None,
                              fmt='D', linestyle='None', markersize=7, color=color,
                              capsize=4, elinewidth=1.2, label='_nolegend_')
            # The shared Plotly converter groups artists by labelled data lines.
            bars.lines[0].set_label(label)
        else:
            ax.plot([np.mean(xs)], [np.mean(ys)], linestyle='None', marker='D',
                    markersize=7, color=color, label=label)
        plotted = True
        print(f'[STRENGTH–EL] {group}: {family}; mean population={mean_population}; '
              f'n EL={nx}; n {strength_name}={ny}; paired n={len(paired)}; '
              f'mean EL={np.mean(xs):.2f}%; mean strength={np.mean(ys):.2f} MPa.')
    if not plotted:
        plt.close(figure)
        basis = 'paired' if mean_population == 'paired' else 'independently eligible'
        print(f'[WARN] No valid {basis} strength/elongation values for {family}.')
        return
    ax.set(title=title or ylabel.replace(' (MPa)', '') + ' vs elongation at failure',
           xlabel='Elongation at failure (%)', ylabel=ylabel)
    ax.margins(x=.12, y=.12)
    if xlim is not None:
        ax.set_xlim(xlim)
    if ylim is not None:
        ax.set_ylim(ylim)
    ax.legend()
    ax.grid(True, linestyle='--', alpha=.6)
    note = 'Diamonds: group means.'
    note += (' Means and SDs use paired specimens only.' if mean_population == 'paired' else
             ' Means and SDs use all eligible values per property; the diamond need not be the centre of the dots.')
    if error_bars:
        note += ' Bars: ±1 sample SD (n ≥ 2).'
    if show_individual:
        note += ' Faint circles: individual specimens.'
    note += '\nEL = selected CSV endpoint or its reconstruction; properties calculated per specimen.'
    print('[PLOT INFO] ' + note.replace('\n', ' '))
    figure.tight_layout()
    return finish_plot(figure, out_path, preview)


def compute_landmark_work_hardening_curve(landmark, **settings):
    """Differentiate the chosen mean's one shared fit; preserve its identity."""
    if landmark is None:
        return None
    fit = shared_landmark_fit(landmark, shared_curve_processing(settings.get('processing'), settings))
    return compute_work_hardening_curve(landmark['x'], landmark['y'], uts_fit=fit,
        use_supplied_endpoint=True, **settings)


def render_landmark_work_hardening_plot(
    models, groups_curves, out_path, color_map, show_individual=False,
    xlim=WH_XLIM, ylim=WH_YLIM, name_overrides=None,
    title="Landmark-derived work-hardening response",
    youngs_modulus_mpa=YOUNGS_MODULUS_MPA, youngs_modulus_overrides=None,
    min_plastic_strain_percent=WH_MIN_PLASTIC_STRAIN_PERCENT, num_points=WH_POINTS,
    wh_filter_settings=None, preview=False, specimen_labels=None, group_order=(),
    use_supplied_endpoint=False, log_y=False, uts_error_bars=False, wh_filter_overrides=None,
    specimen_fits=None,
):
    """Plot the derivative of each landmark mean; optional faint specimen rates."""
    from tensile_considere import uts_marker
    if not np.isfinite(youngs_modulus_mpa) or youngs_modulus_mpa <= 0:
        raise ValueError("youngs_modulus_mpa must be finite and positive (MPa).")
    if not np.isfinite(min_plastic_strain_percent) or min_plastic_strain_percent < 0:
        raise ValueError("wh_min_plastic_strain_percent must be finite and non-negative.")
    if isinstance(num_points, bool) or not isinstance(num_points, (int, np.integer)) or num_points < 10:
        raise ValueError("wh_points must be an integer of at least 10.")
    overrides = youngs_modulus_overrides or {}
    for group, modulus in overrides.items():
        if not np.isfinite(modulus) or modulus <= 0:
            raise ValueError(f"Invalid modulus for {group}: use a positive value in MPa.")
        if group not in groups_curves:
            print(f"[WARN] Modulus override '{group}' matches no selected data folder.", file=sys.stderr)
    figure, ax = plt.subplots(figsize=PLOT_FIGSIZE)
    plotted = False
    all_rates, log_rates = [], []
    x_max = 0.0
    if log_y:
        ax.set_yscale('log', nonpositive='mask')
    def visible_rate(rate):
        if log_y:
            log_rates.extend(rate[rate > 0])
            return np.where(rate > 0, rate, np.nan)
        return rate

    def uts_point(x, theta, strain, stress, modulus):
        # Locate the actual UTS in plastic strain rather than marking the
        # rightmost data point if strain reverses near the end.
        e = strain / 100
        position = 100 * (np.log1p(e) - stress * (1 + e) / modulus)
        if not np.isfinite(position) or not x[0]-1e-9 <= position <= x[-1]+1e-9:
            return
        rate = np.interp(position, x, theta)
        if np.isfinite(rate):
            return position, rate

    def mark(point, color, group, label, *, individual=False, samples=()):
        if point is None or (log_y and point[1] <= 0):
            return
        marker = uts_marker(ax, *point, color, size=4 if individual else 6,
                            alpha=.38 if individual else 1,
                            zorder=1.6 if individual else 3, samples=samples)
        marker._tensile_series_key = group
        marker._tensile_hover_label = label + ' · UTS'

    for group in ordered_groups(sorted(models), group_order):
        model = models[group]
        settings = {
            **((wh_filter_overrides or {}).get(group, wh_filter_settings) or {}),
            "youngs_modulus_mpa": overrides.get(group, youngs_modulus_mpa),
            "min_plastic_strain_percent": min_plastic_strain_percent,
            "num_points": num_points,
        }
        landmark = model["landmark"]
        result = compute_landmark_work_hardening_curve(landmark, **settings)
        if result is None:
            print(f"[WH LANDMARK WARNING] {Path(out_path).stem} / {group}: unavailable; plot omitted.")
            continue
        x, theta, _ = result
        valid = np.isfinite(x) & np.isfinite(theta)
        if valid.sum() < 2:
            continue
        color = color_map[group]
        samples = []
        if show_individual or uts_error_bars:
            labels = (specimen_labels or {}).get(group, [])
            for specimen_index, (strain, stress) in enumerate(groups_curves[group]):
                fits = (specimen_fits or {}).get(group, [])
                specimen_fit = fits[specimen_index] if specimen_index < len(fits) else None
                individual = compute_work_hardening_curve(strain, stress, uts_fit=specimen_fit,
                    use_supplied_endpoint=use_supplied_endpoint, **settings)
                if individual is not None:
                    ix, iy, _ = individual
                    iv = np.isfinite(ix) & np.isfinite(iy)
                    point = None
                    usable = np.flatnonzero(np.isfinite(strain) & np.isfinite(stress))
                    if specimen_fit is not None and iv.any():
                        point = uts_point(ix[iv], iy[iv], specimen_fit['strain_pct'], specimen_fit['stress_mpa'],
                                          settings['youngs_modulus_mpa'])
                        if point is not None:
                            samples.append(point)
                    elif usable.size and iv.any():
                        peak = usable[-1] if use_supplied_endpoint else usable[np.argmax(np.asarray(stress)[usable])]
                        point = uts_point(ix, iy, strain[peak], stress[peak], settings['youngs_modulus_mpa'])
                        if point is not None:
                            samples.append(point)
                    if show_individual:
                        line, = ax.plot(ix, visible_rate(iy), color=color, alpha=.18, lw=.7, zorder=1.5)
                        line._tensile_series_key = group
                        specimen = labels[specimen_index] if specimen_index < len(labels) else f'Specimen {specimen_index + 1}'
                        line._tensile_hover_label = f'{get_display_name(group, name_overrides)} · {specimen}'
                        mark(point, color, group, line._tensile_hover_label, individual=True)
                        if not hasattr(figure, '_export_wh'):
                            figure._export_wh = []
                        figure._export_wh.append(('WH individuals', group, specimen_index, ix[iv], iy[iv]))
        if not hasattr(figure, '_export_wh'):
            figure._export_wh = []
        figure._export_wh.append(('WH landmark', group, None, x, theta))
        shape_n = landmark.get('shape_n', landmark.get('n', 0))
        mean_line, = ax.plot(x, visible_rate(theta), color=color, lw=1.8,
                label=f"{get_display_name(group, name_overrides)} (shape n={shape_n})")
        mean_line._tensile_group = group
        mean_line._tensile_series_key = group
        if 'mean_uts' in landmark:
            fitted = shared_landmark_fit(landmark, settings.get('processing'))
            point = uts_point(x[valid], theta[valid], fitted['strain_pct'], fitted['stress_mpa'], settings['youngs_modulus_mpa'])
            mark(point, color, group, get_display_name(group, name_overrides),
                 samples=samples if uts_error_bars else ())
        all_rates.extend(theta[theta >= 0].tolist())
        x_max = max(x_max, float(np.nanmax(x)))
        plotted = True
        print(f"[WH LANDMARK] {Path(out_path).stem} / {group}: derivative of aligned mean; "
              f"input populations={landmark_population_suffix(landmark, prepeak_only=True)}; "
              f"mean uniform elongation={landmark['knots'][2]:.2f}%; "
              f"ends at true plastic strain={np.nanmax(x):.2f}%; "
              f"E={settings['youngs_modulus_mpa']:.2f} MPa.")
    if not plotted:
        plt.close(figure)
        print(f"[WARN] No valid landmark-derived work-hardening curves for {out_path}")
        return
    ax.set(title=title, xlabel="True plastic strain (%)",
           ylabel=r"Work-hardening rate, $\Theta$ (MPa)")
    ax.set_xlim(xlim if xlim is not None else (0, x_max * 1.03 if x_max > 0 else 1))
    if log_y:
        if not log_rates:
            plt.close(figure)
            raise ValueError('Log Y scale needs at least one positive hardening rate.')
        low, high = ax.get_ylim()
        if ylim is not None:
            if ylim[1] <= 0:
                plt.close(figure)
                raise ValueError('Set a positive Y-axis maximum for log scale.')
            high = ylim[1]
            low = ylim[0] if ylim[0] > 0 else min(low, high / 10)
            if low >= high:
                low = high / 10
        ax.set_ylim(low, high)
    elif ylim is not None:
        ax.set_ylim(ylim)
    elif all_rates:
        robust_max = float(np.nanpercentile(all_rates, 99.0))
        if np.isfinite(robust_max) and robust_max > 0:
            ax.set_ylim(0, robust_max * 1.10)
    ax.legend()
    ax.grid(True, linestyle="--", alpha=.6)
    note = "Derivative of the fitted landmark mean; specimen-rate averaging is a separate response."
    note += "\nTriangles: hardening at the fitted engineering maximum."
    if uts_error_bars:
        note += " Bars: specimen UTS SD about the fitted-curve marker."
    if log_y:
        note += " Log scale omits nonpositive rates."
    if show_individual:
        note += " Faint lines: individual specimens."
    print('[PLOT INFO] ' + note.replace('\n', ' '))
    figure.tight_layout()
    return finish_plot(figure, out_path, preview)

def group_number(group_name):
    """Extract the leading B-number, e.g. B005-2 -> 5."""
    match = re.match(r"^[Bb]0*(\d+)", str(group_name))
    return int(match.group(1)) if match else None

def matches_group_selector(group_name, selector):
    """Match an exact group or a hyphenated family such as B11 -> B11-A1."""
    name = str(group_name).casefold()
    requested = str(selector).strip().casefold()
    return name == requested or name.startswith(requested + "-")

def select_plot_groups(groups_curves, ranges=None, group_selectors=None):
    """Select the union of inclusive numeric ranges and explicit group selectors."""
    ranges = ranges or []
    group_selectors = group_selectors or []
    selected = {}
    for group_name, curves in groups_curves.items():
        number = group_number(group_name)
        range_match = (
            number is not None
            and any(int(start) <= number <= int(end) for start, end in ranges)
        )
        explicit_match = any(
            matches_group_selector(group_name, selector)
            for selector in group_selectors
        )
        if range_match or explicit_match:
            selected[group_name] = curves
    return selected

def safe_filename(text):
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(text)).strip("_.")
    return cleaned or "plot_set"

def landmark_specimen(record, fit_fractions=LANDMARK_YIELD_FIT_FRACTIONS,
                      points_per_stage=None, prepeak_only=False):
    """Three measured sections, each mapped to progress 0..1 (no extrapolation)."""
    details = specimen_properties(record, fit_fractions, LANDMARK_YIELD_R2_WARNING)
    x, y = uniform_curve(record)
    if not len(x):
        raise ValueError(details.get('Calc UTS status', 'Calc UTS unavailable'))
    if len(x) < 20:
        raise ValueError("fewer than 20 valid strain points")
    peak_x, uts = float(x[-1]), float(y[-1])
    if details['Yield status'] != 'resolved':
        raise ValueError(details['Notes'])
    yield_x, ys = details['Yield strain (%)'], details['Yield (MPa)']
    if not x[0] < yield_x < peak_x:
        raise ValueError('landmarks are not ordered start < yield < UTS')
    source_knots = target_knots = np.array([x[0], yield_x, peak_x])
    if not prepeak_only:
        endpoint = fracture_endpoint(record)
        if not endpoint_available(endpoint):
            raise ValueError('CSV fracture not detected: ' + endpoint['reason'])
        end_x = endpoint['strain_pct']
        if not peak_x < end_x:
            raise ValueError('No resolved post-UTS segment before selected fracture endpoint')
        tail_x, tail_y, _ = fracture_curve(record)
        # The selected prefix already excludes measurements after the endpoint.
        source_knots = target_knots = np.r_[source_knots, end_x]
    count = LANDMARK_POINTS_PER_STAGE if points_per_stage is None else points_per_stage
    if isinstance(count, bool) or not isinstance(count, (int, np.integer)) or count < 3:
        raise ValueError("Landmark points per stage must be an integer of at least 3")
    progress=np.linspace(0,1,count)
    stages=[np.interp(a+progress*(b-a),x,y) for a,b in zip(source_knots[:2],source_knots[1:3])]
    if not prepeak_only:
        stages.append(np.interp(peak_x+progress*(end_x-peak_x),tail_x,tail_y))
    stages[0][-1]=stages[1][0]=ys
    stages[1][-1] = uts
    if not prepeak_only:
        stages[2][0] = uts
    details.update({"Yield (MPa)":ys,"Yield strain (%)":yield_x,"UTS (MPa)":uts,
                    "Uniform elongation (%)":peak_x})
    if not prepeak_only:
        # Preserve the audit column; its source strain now equals selected EL.
        details.update({"Failure elongation (%)": end_x,
                        "Pre-break source strain (%)": end_x, "Pre-break stress (MPa)": float(stages[2][-1])})
    return target_knots,np.array(stages),details

def average_landmark_shapes(items, target_knots=None, target_stresses=None, *, return_contributions=False):
    """Equal specimen weights at equal progress within each deformation stage."""
    knots=np.mean([item[0] for item in items],axis=0)
    stages=np.mean([item[1] for item in items],axis=0)
    contributions = np.array([item[1] for item in items], dtype=float) if return_contributions else None
    if target_knots is not None:
        knots = np.asarray(target_knots, dtype=float)
        stresses = np.asarray(target_stresses, dtype=float)
        if (not np.all(np.isfinite(knots)) or not np.all(np.isfinite(stresses))
                or np.any(np.diff(knots) <= 0) or not stresses[0] < stresses[1] <= stresses[2]):
            raise ValueError('Eligible group means do not form ordered start / yield / UTS / failure landmarks')
        for j, stage in enumerate(stages):
            source_span = stage[-1] - stage[0]
            target_span = stresses[j + 1] - stresses[j]
            if abs(source_span) < 1e-10:
                if abs(target_span) > 1e-10:
                    raise ValueError('Trusted shape has a flat stage that cannot reach the eligible group means')
                if contributions is not None:
                    contributions[:, j] = contributions[:, j] + stresses[j] - stage[0]
                stages[j] = stage + stresses[j] - stage[0]
            else:
                if contributions is not None:
                    # Apply the MEAN's affine transform to every contribution,
                    # not a separate endpoint normalization for each specimen.
                    contributions[:, j] = stresses[j] + (contributions[:, j] - stage[0]) * target_span / source_span
                stages[j] = stresses[j] + (stage - stage[0]) * target_span / source_span
    progress=np.linspace(0,1,stages.shape[1])
    xs=[];ys=[]
    for j in range(len(stages)):
        cut=slice(None) if j==0 else slice(1,None)
        xs.extend((knots[j]+progress*(knots[j+1]-knots[j]))[cut])
        ys.extend(stages[j][cut])
    result = np.array(xs),np.array(ys),knots
    if contributions is not None:
        # Keep both endpoints of each stage. Different stage stress scales may
        # give an individual a discontinuity at a shared knot; a NaN separator
        # avoids inventing a steep joining segment. Their means coincide there.
        cx, cy = [], []
        for j in range(len(stages)):
            if j:
                cx.append(np.array([np.nan]))
                cy.append(np.full((len(items), 1), np.nan))
            cx.append(knots[j] + progress * (knots[j + 1] - knots[j]))
            cy.append(contributions[:, j])
        return (*result, {'x': np.concatenate(cx), 'y': np.concatenate(cy, axis=1)})
    return result

def prepare_average_curves(plot_spec, selected_records, *,
                           landmark_points_per_stage=None, pointwise_points=None, prepeak_only=False,
                           landmark_only=False, include_landmark_contributions=False):
    """Compute each mean once for plots, comparisons, exports, and integration."""
    landmark_points = (LANDMARK_POINTS_PER_STAGE if landmark_points_per_stage is None
                       else landmark_points_per_stage)
    points = POINTS if pointwise_points is None else pointwise_points
    if isinstance(landmark_points, bool) or not isinstance(landmark_points, (int, np.integer)) or landmark_points<3:
        raise ValueError("LANDMARK_POINTS_PER_STAGE must be at least 3")
    if isinstance(points, bool) or not isinstance(points, (int, np.integer)) or points<10:
        raise ValueError("Pointwise points must be an integer of at least 10")
    audit, summaries, models = [], [], {}
    tail_settings = dict(TENSILE_MEAN_TAIL)
    tail_settings.update(plot_spec.get("tensile_mean_tail", {}))
    for group,property_records in sorted(selected_records.items()):
        if not property_records:
            continue
        records = [r for r in property_records if curve_allowed(r, prepeak=prepeak_only)]
        if not records:
            models[group] = {'pointwise': None, 'landmark': None, 'mean_failure': np.nan,
                'pointwise_diagnostic': 'No eligible curve shapes',
                'landmark_diagnostic': 'No eligible curve shapes; property means remain available', 'curves': []}
            continue
        curves = ([uniform_curve(r) for r in records] if prepeak_only else
                  [fracture_curve(r)[:2] for r in records])
        ends = [fracture_endpoint(r)['strain_pct'] for r in records]
        target = float(np.mean(ends)) if not prepeak_only else np.nan
        empty = np.array([], dtype=float)
        if prepeak_only:
            mx, my, px, py, diagnostic = empty, empty, empty, empty, 'WH: only start-to-UTS stages needed'
        elif landmark_only:
            mx, my, px, py, diagnostic = empty, empty, empty, empty, 'Landmark diagnostic: pointwise average not requested'
        elif tail_settings["enabled"]:
            mx, my, px, py, diagnostic = build_tensile_mean_tail(curves, points, tail_settings, fracture_ends=ends)
        else:
            result = average_group_curves(curves, points)
            mx, my = (result[0], result[1]) if result[0] is not None else (empty, empty)
            px, py, diagnostic = empty, empty, "tail disabled; common interval only"
        pointwise = None
        if len(mx) >= 2:
            # The first predicted point duplicates the measured join. Include it
            # only once so integration and the displayed joined curve agree.
            full_x = np.concatenate((mx, px[1:]))
            full_y = np.concatenate((my, py[1:]))
            pointwise = {"x": full_x, "y": full_y, "measured_x": mx,
                         "measured_y": my, "predicted_x": px, "predicted_y": py,
                         "complete": bool(np.isclose(full_x[-1], target, rtol=0, atol=1e-6))}
        print(f"[TAIL] {group}: {diagnostic}")
        models[group] = {"pointwise": pointwise, "landmark": None,
                         "mean_failure": target, "pointwise_diagnostic": diagnostic,
                         "landmark_diagnostic": "", "curves": curves}
        fit_fractions=plot_spec.get("landmark_yield_fit_fractions",LANDMARK_YIELD_FIT_FRACTIONS)
        items=[];rejected=[];rejection_reasons=[]
        for record in records:
            try:
                item=landmark_specimen(record,fit_fractions,points_per_stage=landmark_points, prepeak_only=prepeak_only)
                if item[2]["Notes"]:
                    print(f"[LANDMARK WARNING] {group}/{record['sample']}: {item[2]['Notes']}")
                items.append(item); audit.append({"Group":group,"Status":"included",**item[2]})
            except ValueError as error:
                rejected.append(record["sample"])
                rejection_reasons.append(f"{record.get('specimen_label') or record['sample']}: {error}")
                audit.append({"Group":group,"Sample":record["sample"],"Raw source":record["source_file"],
                              "Status":"unresolved", "Notes":str(error)})
        # Do not silently change the population to make a synthetic mean work.
        if rejected or not items:
            models[group]["landmark_diagnostic"] = 'unresolved specimens — ' + '; '.join(rejection_reasons)
            print(f"[LANDMARK WARNING] {group}: plot omitted; unresolved specimens {rejected}")
            continue
        # Shapes and property means may have different eligible populations.
        # Never let a partial AVE failure contribute a fabricated curve section.
        values = [specimen_properties(r, fit_fractions, LANDMARK_YIELD_R2_WARNING) for r in property_records]
        fields = ('Yield (MPa)', 'Yield strain (%)', 'UTS (MPa)', 'Uniform elongation (%)')
        if not prepeak_only:
            fields += ('Failure elongation (%)', 'Pre-break stress (MPa)')
        summary = {'Group': group, 'n': len(items), 'Shape n': len(items)}
        for key in fields:
            cohort = [i[2][key] for i in items] if key == 'Pre-break stress (MPa)' else [p[key] for p in values]
            cohort = np.asarray(cohort, dtype=float)
            cohort = cohort[np.isfinite(cohort)]
            summary['Mean '+key] = float(np.mean(cohort)) if len(cohort) else np.nan
            summary['SD '+key] = float(np.std(cohort, ddof=1)) if len(cohort)>1 else np.nan
            summary['n '+key] = len(cohort)
        targets = [float(np.mean([i[0][0] for i in items])), summary['Mean Yield strain (%)'],
                   summary['Mean Uniform elongation (%)']]
        stresses = [float(np.mean([i[1][0][0] for i in items])), summary['Mean Yield (MPa)'], summary['Mean UTS (MPa)']]
        if not prepeak_only:
            targets.append(summary['Mean Failure elongation (%)'])
            stresses.append(summary['Mean Pre-break stress (MPa)'])
        try:
            aligned = average_landmark_shapes(items, targets, stresses,
                return_contributions=include_landmark_contributions)
            x,y,knots = aligned[:3]
        except ValueError as error:
            models[group]['landmark_diagnostic'] = str(error)
            print(f'[LANDMARK WARNING] {group}: {error}')
            continue
        models[group]['landmark'] = {'x': x, 'y': y, 'knots': knots,
            'mean_yield': summary['Mean Yield (MPa)'], 'mean_uts': summary['Mean UTS (MPa)'],
            'calc_uts_endpoint': True,
            'n': len(items), 'shape_n': len(items),
            'property_counts': {key: summary['n '+key] for key in fields},
            'shape_specimens': [r.get('specimen_id', r['source_file']) for r in records]}
        if prepeak_only:
            # A mean's fitted maximum needs measured support to its right. Use
            # exactly the same shape population and stage-alignment rules; an
            # incomplete member must not silently select a different cohort.
            try:
                if not all(curve_allowed(record) for record in records):
                    raise ValueError('The shape population includes specimens without eligible post-UTS data')
                full_items = [landmark_specimen(record, fit_fractions,
                    points_per_stage=landmark_points, prepeak_only=False) for record in records]
                failure_values = np.asarray([p['Failure elongation (%)'] for p in values], float)
                failure_values = failure_values[np.isfinite(failure_values)]
                if not len(failure_values):
                    raise ValueError('No eligible failure-elongation mean supports a post-UTS stage')
                full_targets = [*targets, float(np.mean(failure_values))]
                full_stresses = [*stresses, float(np.mean([item[2]['Pre-break stress (MPa)'] for item in full_items]))]
                support_x, support_y, _ = average_landmark_shapes(full_items, full_targets, full_stresses)
                models[group]['landmark']['fit_support'] = support_x, support_y
                models[group]['landmark']['fit_support_diagnostic'] = 'Measured post-UTS stage from the same shape population'
            except ValueError as error:
                models[group]['landmark']['fit_support_diagnostic'] = 'No shared post-UTS support: ' + str(error)
        if include_landmark_contributions:
            components = aligned[3]
            models[group]['landmark']['contributions'] = [
                {'specimen_id': r.get('specimen_id', r['source_file']),
                 'x': components['x'], 'y': components['y'][i]}
                for i, r in enumerate(records)]
        if prepeak_only:
            print(f'[LANDMARK WH] {group}: n={len(items)}, pre-peak stages only; fracture detection not required')
            continue
        # Derive error bars from original per-specimen landmark properties,
        # never from the aligned/resampled mean curve.
        models[group]["landmark"]["n"] = len(items)
        models[group]["landmark"]["point_statistics"] = [
            {"name": name, "x": summary["Mean "+x_key], "y": summary["Mean "+y_key],
             "x_sd": summary["SD "+x_key], "y_sd": summary["SD "+y_key],
             "x_n": summary['n '+x_key], "y_n": summary['n '+y_key],
             "marker": marker, "marker_size": size}
            for name,x_key,y_key,marker,size in (
                ("yield", "Yield strain (%)", "Yield (MPa)", "o", 4),
                ("UTS", "Uniform elongation (%)", "UTS (MPa)", "^", 5),
                ("failure", "Failure elongation (%)", "Pre-break stress (MPa)", "x", 6))]
        summaries.append(summary)
        print(f"[LANDMARK] {group}: n={len(items)}, YS={summary['Mean Yield (MPa)']:.2f}, UTS={summary['Mean UTS (MPa)']:.2f}, EL={summary['Mean Failure elongation (%)']:.2f}%")
    return models, audit, summaries

def compute_axes(groups_curves):
    x_max, y_max = 0.0, 0.0
    for curves in groups_curves.values():
        for s_pct, st in curves:
            if s_pct.size:
                x_max = max(x_max, float(np.nanmax(s_pct)))
            if st.size:
                y_max = max(y_max, float(np.nanmax(st)))
    x_max = x_max if x_max > 0 else 1.0
    y_max = y_max if y_max > 0 else 1.0
    return (0, x_max * 1.05), (0, y_max * 1.05)
