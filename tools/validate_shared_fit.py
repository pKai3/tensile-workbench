#!/usr/bin/env python3
"""Repeatable synthetic evidence; never opens application or research data.

Run from any directory. Prints a compact Markdown summary. An explicitly
supplied --output-dir additionally receives the complete JSON and summary.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import scipy
from scipy.optimize import brentq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tensile.analysis.curve_fit import (fit_engineering_curve, engineering_fit_roots,
                               evaluate_engineering_fit)


STRENGTHS = (1., 1.05, 1.1)
NOISE_LEVELS = (.1, .3, .75)
POINTS = 1501


def signal(x):
    return (np.where(x < .5, 1200*x, 600+180*(1-np.exp(-(x-.5)/2)))
            - 7*np.maximum(x-7, 0)**1.5)


def derivative(x):
    return (np.where(x < .5, 1200, 90*np.exp(-(x-.5)/2))
            - 10.5*np.sqrt(np.maximum(x-7, 0)))


def evaluate_case(x, y, strength, true_rate, true_peak, bounds, yield_reference=None):
    fit = fit_engineering_curve(x, y, smoothing_strength=strength)
    row = {'strength': strength, 'available': fit['available'], 'reason': fit['reason']}
    if not fit['available']:
        return row
    roots = engineering_fit_roots(fit, derivative=True)
    roots = roots[(roots > bounds[0]) & (roots < bounds[1])]
    if not len(roots):
        row.update(available=False, reason='No supported stationary point in synthetic reference interval')
        return row
    values, _ = evaluate_engineering_fit(fit, roots)
    peak = roots[np.argmax(values)]
    queries = np.linspace(*bounds, 3001)
    near = abs(queries-true_peak) <= 1.5
    _, rate = evaluate_engineering_fit(fit, queries)
    error = rate-true_rate(queries)
    row.update(noise_estimate_mpa=fit['noise_sigma_mpa'], peak_error_pp=float(peak-true_peak),
               local_noise_min_mpa=fit['noise_sigma_min_mpa'],
               local_noise_median_mpa=fit['noise_sigma_median_mpa'],
               local_noise_max_mpa=fit['noise_sigma_max_mpa'],
               noise_window_points=fit['noise_window_points'],
               noise_global_fallback_points=fit['noise_global_fallback_points'],
               derivative_rmse_mpa_per_pp=float(np.sqrt(np.mean(error**2))),
               near_peak_derivative_rmse_mpa_per_pp=float(np.sqrt(np.mean(error[near]**2))),
               stationary_roots=len(roots), near_peak_stationary_roots=int(np.sum(abs(roots-true_peak) <= 1.5)),
               residual_budget=fit['residual_budget'], residual_sum_squares=fit['residual_sum_squares'],
               knot_count=fit['knot_count'])
    if yield_reference is not None:
        intersections = engineering_fit_roots(fit, 1200, -240)
        ys = intersections[(intersections > .5) & (intersections < 1)][0]
        row['yield_error_mpa'] = float(1200*(ys-yield_reference))
    return row


def main_cases():
    peak = brentq(derivative, 7, 8)
    yield_x = brentq(lambda x: signal(x)-1200*(x-.2), .5, 1)
    rows = []
    for irregular in (False, True):
        for noise_sd in NOISE_LEVELS:
            for seed in range(15):
                rng = np.random.default_rng(seed)
                x = (np.r_[0, np.sort(rng.uniform(0, 18, POINTS-2)), 18]
                     if irregular else np.linspace(0, 18, POINTS))
                y = signal(x)+rng.normal(0, noise_sd, len(x))
                for strength in STRENGTHS:
                    fit_row = evaluate_case(x, y, strength, derivative, peak, (1, 16), yield_reference=yield_x)
                    fit_row.update(irregular=irregular, noise_sd_mpa=noise_sd, seed=seed)
                    rows.append(fit_row)
    return rows, {'peak_strain_pct': peak, 'yield_strain_pct': yield_x,
                  'yield_stress_mpa': 1200*(yield_x-.2)}


def additional_cases():
    rows = []
    curves = (
        ('broad_quadratic', lambda x: 800-2*(x-8)**2, lambda x: -4*(x-8), (0, 16)),
        ('smooth_knee', lambda x: 900*(1-np.exp(-x/1.1))-2*x*x,
         lambda x: 900/1.1*np.exp(-x/1.1)-4*x, (0, 20)),
    )
    for name, function, rate, bounds in curves:
        for correlation in (0., .8):
            rng = np.random.default_rng(20)
            x = np.r_[bounds[0], np.sort(rng.uniform(*bounds, POINTS-2)), bounds[1]]
            error = rng.normal(0, .75, len(x))
            if correlation:
                for j in range(1, len(x)):
                    error[j] = correlation*error[j-1]+np.sqrt(1-correlation**2)*error[j]
            y = function(x)+error
            peak = brentq(rate, *bounds)
            for strength in STRENGTHS:
                row = evaluate_case(x, y, strength, rate, peak, (bounds[0]+.3, bounds[1]-.3))
                row.update(case=name, ar1_correlation=correlation)
                rows.append(row)
    return rows


def median_max(rows, key):
    values = np.abs([row[key] for row in rows])
    return f'{np.median(values):.4g}/{np.max(values):.4g}' if len(values) else 'unavailable'


def summary(result):
    lines = ['# Shared engineering spline numerical comparison', '', result['description'], '',
             f"Application default noise-allowance multiplier: {result['default_strength']}. The table retains all three compared strengths.", '',
             f"NumPy {result['numpy_version']}; SciPy {result['scipy_version']}; 1501 measured locations, seeds 0–14.", '',
             'Derivative units are MPa per strain percentage point. Near peak means ±1.5 percentage points. Root counts include isolated maxima and minima.', '',
             '| Locations | Noise MPa | Strength | Yield abs error median/max MPa | Peak abs error median/max pp | Near-peak derivative RMS median/max MPa/pp | Near-peak roots median/max |',
             '|---|---:|---:|---:|---:|---:|---:|']
    for irregular in (False, True):
        for noise in NOISE_LEVELS:
            for strength in STRENGTHS:
                rows = [r for r in result['cases'] if r['irregular'] == irregular
                        and r['noise_sd_mpa'] == noise and r['strength'] == strength and r['available']]
                metrics = [median_max(rows, key) for key in ('yield_error_mpa', 'peak_error_pp',
                           'near_peak_derivative_rmse_mpa_per_pp', 'near_peak_stationary_roots')]
                lines.append(f'| {"Irregular" if irregular else "Uniform"} | {noise} | {strength} | '
                             + ' | '.join(metrics)+' |')
    failures = [r for r in result['cases']+result['additional_cases'] if not r['available']]
    lines += ['', f'Unavailable cases: {failures}', '', '## Additional cases', '',
              '| Case | AR(1) | Strength | Median local noise MPa | Peak error pp | Near-peak derivative RMS MPa/pp | Near-peak roots |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for row in result['additional_cases']:
        if row['available']:
            lines.append(f"| {row['case']} | {row['ar1_correlation']} | {row['strength']} | "
                         f"{row['local_noise_median_mpa']:.4g} | {row['peak_error_pp']:.4g} | "
                         f"{row['near_peak_derivative_rmse_mpa_per_pp']:.4g} | {row['near_peak_stationary_roots']} |")
    lines += ['', 'AR(1) rows intentionally violate independent-noise assumptions. These are numerical synthetic checks, not experimental validation or an accuracy guarantee.', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, help='Optional directory for JSON and Markdown results')
    args = parser.parse_args()
    cases, truth = main_cases()
    result = {'description': 'Synthetic sharp yield knee, saturation and softening; plus broad-peak and correlated-noise sensitivity checks.',
              'numpy_version': np.__version__, 'scipy_version': scipy.__version__, 'default_strength': 1.1, 'truth': truth,
              'cases': cases, 'additional_cases': additional_cases()}
    markdown = summary(result)
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir/'shared-stress-fit.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
        (args.output_dir/'shared-stress-fit.md').write_text(markdown, encoding='utf-8')
    print(markdown)


if __name__ == '__main__':
    main()
