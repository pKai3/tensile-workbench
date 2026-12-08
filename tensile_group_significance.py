"""Source-specific pairwise tests on the existing specimen summary statistics."""
from dataclasses import dataclass, replace
from html import escape
from itertools import combinations
import math

from tensile_colors import group_badge
from tensile_help import control_row, help_widget
from tensile_order import sort_group_frame


@dataclass(frozen=True)
class GroupComparison:
    group_a: str
    group_b: str
    n_a: int
    n_b: int
    mean_a: float
    mean_b: float
    difference: float
    p: float | None = None
    p_adjusted: float | None = None
    unavailable: str = ''


def _beta_fraction(a, b, x):
    """Evaluate the incomplete beta continued fraction (NIST DLMF 8.17.22)."""
    def floor_nonzero(value):
        return value if abs(value) > 1e-300 else math.copysign(1e-300, value)

    c, d = 1.0, 1 / floor_nonzero(1 - (a + b) * x / (a + 1))
    fraction = d
    for m in range(1, 301):
        j = 2 * m
        even = m * (b - m) * x / ((a + j - 1) * (a + j))
        odd = -(a + m) * (a + b + m) * x / ((a + j) * (a + j + 1))
        for coefficient in (even, odd):
            c = floor_nonzero(1 + coefficient / c)
            d = 1 / floor_nonzero(1 + coefficient * d)
            update = c * d
            fraction *= update
        if abs(update - 1) < 4e-15:
            return fraction
    raise ArithmeticError('The incomplete beta continued fraction did not converge.')


def _student_t_two_sided(t, df):
    """Two tails of Student's t via the regularized beta with a stable complement."""
    square = t * t
    if math.isinf(square):
        return 0.0
    if square == 0:
        return 1.0
    x, y = df / (df + square), square / (df + square)
    if not x or not y:
        return float(not y)
    a, b = df / 2, .5
    # Use log1p for the coordinate close to one without subtracting two
    # nearly equal floats. Swap parameters when evaluating the upper tail.
    log_x, log_y = ((math.log1p(-y), math.log(y)) if x > y
                    else (math.log(x), math.log1p(-x)))
    scale = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * log_x + b * log_y)
    if y > (b + 1) / (a + b + 2):
        p = scale * _beta_fraction(a, b, x) / a
    else:
        p = 1 - scale * _beta_fraction(b, a, y) / b
    return min(1.0, max(0.0, p))


def _welch(a, b):
    n_a, mean_a, sd_a = int(a.n), float(a.Mean), float(a.SD)
    n_b, mean_b, sd_b = int(b.n), float(b.Mean), float(b.SD)
    # Computing the mean of repeated decimal floats can leave an artificial
    # nonzero SD; honor the actual extrema of the eligible specimen set.
    if getattr(a, 'Min', float('nan')) == getattr(a, 'Max', float('nan')):
        sd_a = 0.0
    if getattr(b, 'Min', float('nan')) == getattr(b, 'Max', float('nan')):
        sd_b = 0.0
    delta = mean_a - mean_b
    result = GroupComparison(a.Group, b.Group, n_a, n_b, mean_a, mean_b, delta)
    if n_a < 2 or n_b < 2:
        return replace(result, unavailable='Need n ≥ 2 in each group')
    if (not all(math.isfinite(v) for v in (mean_a, mean_b, sd_a, sd_b, delta))
            or min(sd_a, sd_b) < 0):
        return replace(result, unavailable='Missing mean or sample SD')
    if sd_a == sd_b == 0:
        return replace(result, unavailable='Both groups have zero variance')

    # Work in units of the larger SD to avoid squaring tiny/large values.
    scale = max(sd_a, sd_b)
    v_a, v_b = (sd_a / scale)**2 / n_a, (sd_b / scale)**2 / n_b
    total = v_a + v_b
    df = 1 / ((v_a / total)**2 / (n_a - 1) + (v_b / total)**2 / (n_b - 1))
    try:
        p = _student_t_two_sided(delta / scale / math.sqrt(total), df)
    except ArithmeticError:
        return replace(result, unavailable='Numerical limit')
    return replace(result, p=p)


def compare_groups(details, property_name, source, group_order=()):
    """Welch tests, with a Holm family of testable pairs for one property/source.

    `details` contains each group's eligible specimen n, mean and sample SD.
    The Summary has already applied property-specific inclusion and sources.
    """
    if details.empty:
        return []
    subset = details[(details['Property'] == property_name) & (details['Source'] == source)]
    stats = sort_group_frame(subset, group_order).itertuples(index=False)
    results = [_welch(a, b) for a, b in combinations(stats, 2)]
    valid = sorted((i for i, r in enumerate(results) if r.p is not None),
                   key=lambda i: results[i].p)
    last = 0.0
    for rank, i in enumerate(valid):
        last = min(1.0, max(last, (len(valid) - rank) * results[i].p))
        results[i] = replace(results[i], p_adjusted=last)
    return results


def _p_text(value):
    if value is None:
        return '—'
    if value == 0:
        return '&lt;1e−300'
    return f'<span title="{value:.15g}">{value:.4g}</span>'


class GroupSignificanceView:
    """On-demand view over the analysis population, not the specimen search."""
    def __init__(self, widgets, metrics):
        w = widgets
        self.metrics = metrics
        self.details = None
        self.active = False
        self.order = ()
        self.labels, self.colors = {}, {}
        self.syncing = False
        layout = w.Layout(width='auto', max_width='100%')
        style = {'description_width': 'initial'}
        self.property = w.Dropdown(description='Property:', options=list(metrics), layout=layout, style=style)
        self.source = w.Dropdown(description='Source:', layout=layout, style=style)
        self.panel = w.HTML(layout=w.Layout(width='100%', min_width='0', max_width='100%'))
        self.panel.add_class('tw18-table-panel')
        self.ui = w.VBox([
            control_row(w, [self.property, self.source, help_widget(w, 'Interpreting significance',
                'Two-sided Welch tests compare specimen means without assuming equal group variances. '
                'They assume independent specimens and are sensitive to non-normal data and outliers, '
                'particularly at small n. P-values do not establish a meaningful effect or prove equivalence. '
                'Holm correction is applied separately to the testable pairs for each property and source, '
                'not across different properties or sources. Specimen search and review filters do not affect these tests.')]),
            self.panel], layout=w.Layout(width='100%', min_width='0', grid_gap='6px'))
        self.property.observe(self._property_changed, names='value')
        self.source.observe(lambda _: self.render(), names='value')
        self._property_changed()

    def _property_changed(self, _=None):
        self.syncing = True
        try:
            source = self.source.value
            sources = self.metrics[self.property.value][1]
            self.source.options = sources
            if source in dict(sources).values():
                self.source.value = source
            elif 'Calc' in dict(sources).values():
                self.source.value = 'Calc'
            elif 'Calculated' in dict(sources).values():
                self.source.value = 'Calculated'
        finally:
            self.syncing = False
        self.render()

    def set_summary(self, details, order=(), labels=None, colors=None):
        self.details = details
        self.order = order
        self.labels, self.colors = labels or {}, colors or {}
        self.render()

    def set_active(self, active):
        self.active = active
        self.render()

    def render(self):
        if not self.active or self.syncing:
            return
        comparisons = ([] if self.details is None else
                       compare_groups(self.details, self.property.value, self.source.value, self.order))
        if not comparisons:
            self.panel.value = '<p>Select at least two sample groups and update the property tables.</p>'
            return
        unit = self.metrics[self.property.value][0]
        delta_unit = 'pp' if unit == '%' else escape(unit)

        def badge(group):
            return group_badge(group, self.colors.get(group), self.labels.get(group))

        def mean(value):
            return f'{value:.2f}' if math.isfinite(value) else '—'

        rows = []
        for r in comparisons:
            difference = f'{r.difference:+.2f}' if math.isfinite(r.difference) else '—'
            if r.p_adjusted is None:
                result = 'Not tested: ' + escape(r.unavailable)
            else:
                result = '<strong>Significant</strong>' if r.p_adjusted < .05 else 'Not significant'
            cells = [badge(r.group_a), badge(r.group_b), str(r.n_a), str(r.n_b), mean(r.mean_a),
                     mean(r.mean_b), difference, _p_text(r.p), _p_text(r.p_adjusted), result]
            rows.append('<tr>' + ''.join(f'<td>{cell}</td>' for cell in cells) + '</tr>')
        headers = ['Group A', 'Group B', 'n A', 'n B', f'Mean A ({escape(unit)})',
                   f'Mean B ({escape(unit)})', f'Δ A − B ({delta_unit})', 'Raw p', 'Holm p', 'Result']
        self.panel.value = (
            '<p class="tw-settings-hint">Welch t-tests · Holm-adjusted p &lt; 0.05 · '
            'Only eligible specimen values from the selected source.</p>'
            '<style>.tw-significance{overflow:auto;max-height:510px;width:100%;box-sizing:border-box;'
            'border:1px solid var(--tw-border,#cbd5e1)}.tw-significance table{border-collapse:collapse;'
            'width:100%;font-size:12px}.tw-significance th,.tw-significance td{padding:6px 9px;'
            'border-bottom:1px solid var(--tw-border,#cbd5e1);text-align:right;white-space:nowrap}'
            '.tw-significance th{position:sticky;top:0;z-index:1;background:var(--tw-table-head-bg,#e8eef4);'
            'color:var(--tw-table-head-text,#152c3f)}.tw-significance th:nth-child(-n+2),'
            '.tw-significance td:nth-child(-n+2),.tw-significance th:last-child,'
            '.tw-significance td:last-child{text-align:left}.tw-significance tbody tr:nth-child(even)'
            '{background:var(--tw-table-stripe-bg,#f6f8fa)}</style>'
            '<div class="tw-significance"><table aria-label="Pairwise group significance"><thead><tr>'
            + ''.join(f'<th scope="col">{h}</th>' for h in headers)
            + '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>')
