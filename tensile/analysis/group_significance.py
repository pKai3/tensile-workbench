"""Source-specific pairwise tests on the existing specimen summary statistics."""
from tensile.runtime.widget_lifecycle import close_owned_widget
from dataclasses import dataclass, replace
from html import escape
from itertools import combinations
import math
from textwrap import wrap

from tensile.plotting.colors import group_badge
from tensile.ui.help import control_row, help_widget
from tensile.storage.order import sort_group_frame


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
    se: float | None = None
    df: float | None = None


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
    return replace(result, p=p, se=scale * math.sqrt(total), df=df)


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


def _p_scientific(value):
    if value is None:
        return '—'
    mantissa, exponent = f'{value:.1e}'.split('e')
    power = str(int(exponent)).translate(str.maketrans('-0123456789', '⁻⁰¹²³⁴⁵⁶⁷⁸⁹'))
    return f'{mantissa} × 10{power}'


def _p_text(value):
    if value is None:
        return '—'
    title = f'{value:.15g}' if value else 'Underflow: below floating-point precision'
    return f'<span title="{title}">{_p_scientific(value)}</span>'


DEFAULT_ALPHA = .05
DEFAULT_CELL_CAP = 72


def significance_export_frame(details, *, alpha=DEFAULT_ALPHA, group_order=()):
    """Numeric results for every property/source, independent of UI filters."""
    import pandas as pd

    columns = ('Property', 'Source', 'Unit', 'Group A', 'Group B', 'A n', 'B n',
               'Mean A', 'Mean B', 'Mean difference (A − B)', 'Difference unit',
               'Raw p', 'Holm p', 'Threshold (α)', 'Result', 'Not tested reason',
               'Confidence level', 'Welch CI lower', 'Welch CI upper')
    rows = []
    if not details.empty:
        families = details[['Property', 'Source', 'Unit']].drop_duplicates()
        for family in families.itertuples(index=False):
            for pair in compare_groups(details, family.Property, family.Source, group_order):
                width = _confidence_half_width(pair, alpha)
                rows.append((family.Property, family.Source, family.Unit, pair.group_a, pair.group_b,
                             pair.n_a, pair.n_b, pair.mean_a, pair.mean_b, pair.difference,
                             'percentage points' if family.Unit == '%' else family.Unit,
                             pair.p, pair.p_adjusted, alpha, RESULTS[significance_status(pair, alpha)][0],
                             pair.unavailable, 1 - alpha,
                             pair.difference - width if width is not None else None,
                             pair.difference + width if width is not None else None))
    return pd.DataFrame(rows, columns=columns)


def _matrix_wrap(cap):
    return min(12, max(3, (cap - 12) // 8))


RESULTS = {
    'significant': ('Significant', '#08735b'),
    'not-significant': ('Not significant', '#64748b'),
    'unavailable': ('Not tested', '#a7650f'),
}


def significance_status(comparison, alpha):
    if comparison.p_adjusted is None:
        return 'unavailable'
    return 'significant' if comparison.p_adjusted < alpha else 'not-significant'


def _confidence_level(alpha):
    return f'{100 * (1 - alpha):.10g}%'


def _confidence_half_width(comparison, alpha=DEFAULT_ALPHA):
    """Pointwise Welch CI, not a simultaneous or Holm-adjusted interval."""
    if comparison.df is None or comparison.se is None or not math.isfinite(comparison.se):
        return None
    left, right = 0., 2.
    while _student_t_two_sided(right, comparison.df) > alpha:
        right *= 2
        if not math.isfinite(right):
            return None
    for _ in range(45):
        middle = left + (right - left) / 2
        if _student_t_two_sided(middle, comparison.df) > alpha:
            left = middle
        else:
            right = middle
    width = right * comparison.se
    return width if math.isfinite(width) else None


def significance_figure(comparisons, kind, alpha, unit, group_label, group_colors=None, *, cell_cap=DEFAULT_CELL_CAP):
    import plotly.graph_objects as go

    from matplotlib.colors import to_hex

    def axis_label(group, *, multiline=False):
        name = group_label(group)
        label = ('<br>'.join(escape(line) for line in wrap(name, width=_matrix_wrap(cell_cap)))
                 if multiline else escape(name))
        color = (group_colors or {}).get(group)
        return f'<span style="color:{to_hex(color)}">■</span> {label}' if color else label

    fig = go.Figure()
    margin = {'l': 18, 'r': 16, 't': 18, 'b': 38}
    if kind == 'difference':
        # Calculate each interval only for its own comparison and never
        # reinterpret the CI as Holm significance.
        estimates = [(r, _confidence_half_width(r, alpha)) for r in comparisons if r.p_adjusted is not None]
        if not estimates:
            return None
        pair = lambda r: f'{escape(group_label(r.group_a))} vs {escape(group_label(r.group_b))}'
        left_width = max(len(group_label(r.group_a)) for r, _ in estimates)
        right_width = max(len(group_label(r.group_b)) for r, _ in estimates)

        def label_column(group, width):
            # Nonbreaking padding keeps both swatch columns aligned in the SVG.
            # Reserve the same swatch slot if a group has no assigned colour.
            lead = '' if (group_colors or {}).get(group) else '\u00a0' * 2
            return lead + axis_label(group) + '\u00a0' * (width - len(group_label(group)))

        pair_order = [
            label_column(r.group_a, left_width) + '\u00a0 vs \u00a0'
            + label_column(r.group_b, right_width) + '\u2060' for r, _ in estimates]
        positions = {(r.group_a, r.group_b): i for i, (r, _) in enumerate(estimates)}
        for state in ('significant', 'not-significant'):
            subset = [(r, ci) for r, ci in estimates if significance_status(r, alpha) == state]
            if not subset:
                continue
            label, _ = RESULTS[state]
            color, outline = ('#14a66e', '#056146') if state == 'significant' else ('#9ba7b5', '#536075')
            fig.add_scatter(x=[r.difference for r, _ in subset], y=[positions[r.group_a, r.group_b] for r, _ in subset],
                            error_x={'type': 'data', 'array': [ci for _, ci in subset],
                                     'symmetric': True, 'visible': True, 'color': color},
                            customdata=[[r.n_a, r.n_b, r.p_adjusted, pair(r), _p_scientific(r.p_adjusted)] for r, _ in subset],
                            name=label, mode='markers', marker={'size': 12, 'color': color,
                                                              'line': {'width': 1.2, 'color': outline}},
                            hovertemplate='%{customdata[3]}<br>Mean difference (A − B): %{x:+.4g}'
                                          '<br>n: %{customdata[0]} / %{customdata[1]}'
                                          '<br>Holm p: %{customdata[4]}<extra></extra>')
        fig.add_vline(x=0, line={'dash': 'dot', 'color': '#64748b'})
        fig.update_xaxes(title=f'Mean difference, A − B ({unit})', automargin=True, zeroline=False)
        fig.update_yaxes(tickmode='array', tickvals=list(range(len(pair_order))), ticktext=pair_order,
                         tickfont={'family': 'SFMono-Regular, Menlo, Consolas, monospace'},
                         autorange='reversed', automargin=True, showgrid=False, zeroline=False)
        # Keep the legend outside the data area so it cannot cover the first CI.
        margin['t'] = 44
        height = min(800, max(245, 112 + len(pair_order) * 23))
    else:
        groups = list(dict.fromkeys(g for r in comparisons for g in (r.group_a, r.group_b)))
        indexes = {g: i for i, g in enumerate(groups)}
        labels = [escape(group_label(g)) for g in groups]
        z = [[None for _ in groups] for _ in groups]
        values = [['' for _ in groups] for _ in groups]
        hover = [['' for _ in groups] for _ in groups]
        codes = {'unavailable': 0, 'not-significant': 1, 'significant': 2}
        colors = [RESULTS[state][1] for state in codes]
        for r in comparisons:
            i, j = indexes[r.group_a], indexes[r.group_b]
            state = significance_status(r, alpha)
            z[i][j] = z[j][i] = codes[state]
            values[i][j] = values[j][i] = _p_scientific(r.p_adjusted)
            result = (f'Holm p: {_p_scientific(r.p_adjusted)}<br>{RESULTS[state][0]}'
                      if r.p_adjusted is not None else 'Not tested: ' + escape(r.unavailable))
            hover[i][j] = hover[j][i] = f'{labels[i]} vs {labels[j]}<br>{result}'
        names = [group_label(g) for g in groups]
        cell_size = cell_cap
        fig.add_heatmap(x=list(range(len(groups))), y=list(range(len(groups))), z=z,
                        text=values, customdata=hover, texttemplate='%{text}',
                        textfont={'color': '#ffffff', 'size': .75 * min(13, max(8, cell_size // 5))}, zmin=-.5, zmax=2.5,
                        colorscale=[[edge / 3, c] for i, c in enumerate(colors) for edge in (i, i+1)],
                        showscale=False, hoverongaps=False, xgap=2, ygap=2,
                        hovertemplate='%{customdata}<extra></extra>')
        for update in (fig.update_xaxes, fig.update_yaxes):
            update(tickmode='array', tickvals=list(range(len(groups))), ticktext=[axis_label(g, multiline=True) for g in groups],
                   tickangle=0, ticklabeloverflow='allow', automargin=True, showgrid=False, zeroline=False)
        # Fix pixels per group equally on both axes; shrink the plotting
        # domain, not the displayed data range, to absorb extra width.
        fig.update_xaxes(constrain='domain', constraintoward='left', range=[-.5, len(groups) - .5])
        fig.update_yaxes(constrain='domain', scaleanchor='x', scaleratio=1,
                         range=[len(groups) - .5, -.5])
        longest = max((len(wrap(name, _matrix_wrap(cell_cap))) for name in names), default=1)
        margin['b'] = max(38, 12 + 15 * longest)
        height = margin['t'] + margin['b'] + len(groups) * cell_size
    fig.update_layout(height=height, margin=margin,
                      legend={'orientation': 'h', 'x': 0, 'y': 1.02, 'yanchor': 'bottom'}, template='plotly_white')
    return fig


def _result_badge(state):
    label, _ = RESULTS[state]
    return f'<span class="tw-significance-badge is-{state}">{label}</span>'


class GroupSignificanceView:
    """On-demand view over the analysis population, not the specimen search."""
    def __init__(self, widgets, metrics):
        w = widgets
        self.metrics = metrics
        self.w = w
        self.details = None
        self.active = False
        self.order = ()
        self.labels, self.colors = {}, {}
        self.syncing = False
        self.alpha = DEFAULT_ALPHA
        self.figures, self.plot_notes, self._chart_widgets = {}, {}, []
        layout = w.Layout(width='auto', max_width='100%')
        style = {'description_width': 'initial'}
        self.property = w.Dropdown(description='Property:', options=list(metrics), layout=layout, style=style)
        self.source = w.Dropdown(description='Source:', layout=layout, style=style)
        self.alpha_input = w.Text(value=str(DEFAULT_ALPHA), description='Threshold (α):',
                                  continuous_update=False, style=style, layout=w.Layout(width='165px'),
                                  tooltip='Significant when Holm p is below this threshold. Enter a decimal between 0 and 1.')
        self.confidence = w.HTML(layout=w.Layout(width='auto'))
        self._update_confidence()
        self.alpha_error = w.HTML()
        self.plot_choice = w.Dropdown(description='Plots:', options=[('Both plots', 'both'),
                                     ('Holm p-value matrix', 'matrix'), ('Mean differences', 'difference'),
                                     ('Table only', 'none')], value='both', layout=layout, style=style)
        self.max_cell_size = w.IntSlider(value=DEFAULT_CELL_CAP, min=40, max=144, step=4,
            description='Max cell size (px):', continuous_update=False, style=style,
            layout=w.Layout(width='230px'), readout=True)
        self.chart = w.HBox(layout=w.Layout(width='100%', min_width='0', flex_flow='row wrap',
                                             align_items='flex-start', grid_gap='10px 20px'))
        self.panel = w.HTML(layout=w.Layout(width='100%', min_width='0', max_width='100%'))
        self.panel.add_class('tw18-table-panel')
        self.ui = w.VBox([
            control_row(w, [self.property, self.source, self.alpha_input, self.confidence, self.plot_choice, self.max_cell_size,
                            help_widget(w, 'Interpreting significance',
                'Two-sided Welch tests compare specimen means without assuming equal group variances. '
                'They assume independent specimens and are sensitive to non-normal data and outliers, '
                'particularly at small n. P-values do not establish a meaningful effect or prove equivalence. '
                'Holm correction is applied separately to the testable pairs for each property and source, '
                'not across different properties or sources. Specimen search and review filters do not affect these tests.')]),
            self.alpha_error, self.panel, self.chart], layout=w.Layout(width='100%', min_width='0', grid_gap='4px'))
        self.property.observe(self._property_changed, names='value')
        self.source.observe(lambda _: self.render(), names='value')
        self.plot_choice.observe(lambda _: self.render(), names='value')
        self.max_cell_size.observe(lambda _: self.render(), names='value')
        self.alpha_input.observe(self._alpha_changed, names='value')
        self._property_changed()

    def _update_confidence(self):
        self.confidence.value = (
            f'<span role="status" title="Confidence level for the unadjusted Welch intervals">'
            f'{_confidence_level(self.alpha)} confidence level</span>')

    def _alpha_changed(self, change):
        try:
            alpha = float(change['new'])
        except ValueError:
            alpha = math.nan
        if not 0 < alpha < 1:
            self.alpha_error.value = ('<p class="tw-settings-hint" role="alert">Enter a threshold between 0 and 1. '
                                      f'Still using {self.alpha:.8g}.</p>')
            return
        self.alpha_error.value = ''
        self.alpha = alpha
        self._update_confidence()
        self.render()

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
        if active:
            self.render()
        else:
            self._clear_chart()

    def _clear_chart(self):
        self.chart.children = ()
        for widget in reversed(self._chart_widgets):
            close_owned_widget(widget)
        self._chart_widgets.clear()
        self.figures.clear()
        self.plot_notes.clear()

    def _render_chart(self, comparisons, unit):
        self._clear_chart()
        if not comparisons or self.plot_choice.value == 'none':
            return
        groups = tuple(dict.fromkeys(g for r in comparisons for g in (r.group_a, r.group_b)))
        candidates = {g: self.labels.get(g) or g.rsplit('/', 1)[-1] for g in groups}
        count = {label: tuple(candidates.values()).count(label) for label in candidates.values()}
        group_label = lambda g: candidates[g] if count[candidates[g]] == 1 else g
        kinds = ('matrix', 'difference') if self.plot_choice.value == 'both' else (self.plot_choice.value,)
        self.chart.children = tuple(self._build_chart(kind, comparisons, unit, groups, group_label)
                                    for kind in kinds)

    def _build_chart(self, kind, comparisons, unit, groups, group_label):
        import plotly.graph_objects as go
        from tensile.plotting.plot_theme import apply_plot_theme
        from tensile.plotting.plotly import width_probe

        w = self.w
        title = 'Holm p-value matrix' if kind == 'matrix' else 'Mean differences'
        heading = w.HTML(f'<h4 style="margin:4px 0 0">{title}</h4>')
        host = w.VBox([heading], layout=w.Layout(width='min(100%, 650px)', min_width='0',
                                                 flex='0 0 auto', overflow='auto'))
        host.add_class('tw-plot-theme-host')
        self._chart_widgets.extend((heading, host))
        cap = self.max_cell_size.value
        source = significance_figure(comparisons, kind, self.alpha, unit, group_label, self.colors,
                                     cell_cap=cap)
        if source is None:
            note = w.HTML('<div class="tw-settings-hint">No testable comparisons.</div>')
            self.plot_notes[kind] = note
            self._chart_widgets.append(note)
            host.children = (heading, note)
            return host
        self.figures[kind] = figure = go.FigureWidget(source)
        # Give each matrix column room for its wrapped label. On narrow pages
        # scroll the matrix rather than dropping the last x-axis label.
        matrix_width = 65 + (len(groups) + 1) * cap
        difference_width = min(850, max(650, round(figure.layout.height * 2.2)))
        chart_width = matrix_width if kind == 'matrix' else difference_width
        host.layout.width = f'min(100%, {chart_width}px)'
        host.layout.max_width = f'{chart_width}px'
        figure.update_layout(width=chart_width)

        def resize(width):
            if width > 100 and kind == 'difference':
                figure.update_layout(width=min(width, difference_width))

        probe = width_probe(resize,
                                 on_theme=lambda theme: apply_plot_theme(figure, theme), charts=(figure,))
        if kind == 'difference':
            text = (f'Whiskers show pointwise {_confidence_level(self.alpha)} Welch confidence intervals, without multiplicity correction. '
                    'The marker color follows the Holm-adjusted p-value.')
        else:
            text = ' '.join(f'{_result_badge(state)}' for state in RESULTS)
        self.plot_notes[kind] = note = w.HTML('<div class="tw-settings-hint">' + text + '</div>')
        self._chart_widgets.extend((probe, figure, note))
        host.children = (heading, probe, figure, note)
        return host

    def render(self):
        self.max_cell_size.layout.display = '' if self.plot_choice.value in ('both', 'matrix') else 'none'
        if not self.active or self.syncing:
            return
        comparisons = ([] if self.details is None else
                       compare_groups(self.details, self.property.value, self.source.value, self.order))
        if not comparisons:
            self._clear_chart()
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
            result = _result_badge(significance_status(r, self.alpha))
            if r.p_adjusted is None:
                result += ' ' + escape(r.unavailable)
            cells = [badge(r.group_a), badge(r.group_b), str(r.n_a), str(r.n_b), mean(r.mean_a),
                     mean(r.mean_b), difference, _p_text(r.p), _p_text(r.p_adjusted), result]
            rows.append('<tr>' + ''.join(f'<td>{cell}</td>' for cell in cells) + '</tr>')
        headers = ['Group A', 'Group B', 'n A', 'n B', f'Mean A ({escape(unit)})',
                   f'Mean B ({escape(unit)})', f'Δ A − B ({delta_unit})', 'Raw p', 'Holm p', 'Result']
        self.panel.value = (
            f'<p class="tw-settings-hint" style="margin:2px 0 5px">Welch t-tests · Holm-adjusted p &lt; {self.alpha:.8g} · '
            'Only eligible specimen values from the selected source.</p>'
            '<style>.tw-significance{overflow:auto;max-height:370px;width:100%;box-sizing:border-box;'
            'border:1px solid var(--tw-border,#cbd5e1)}.tw-significance table{border-collapse:collapse;'
            'width:100%;font-size:12px}.tw-significance th,.tw-significance td{padding:4px 7px;'
            'border-bottom:1px solid var(--tw-border,#cbd5e1);text-align:right;white-space:nowrap}'
            '.tw-significance th{position:sticky;top:0;z-index:1;background:var(--tw-table-head-bg,#e8eef4);'
            'color:var(--tw-table-head-text,#152c3f)}.tw-significance th:nth-child(-n+2),'
            '.tw-significance td:nth-child(-n+2),.tw-significance th:last-child,'
            '.tw-significance td:last-child{text-align:left}.tw-significance tbody tr:nth-child(even)'
            '{background:var(--tw-table-stripe-bg,#f6f8fa)}'
            '.tw-significance-badge{display:inline-block;font-weight:600;padding:0 6px;border-radius:9px}'
            '.tw-significance-badge.is-significant{background:var(--tw-success-bg,#d2f3e5);color:var(--tw-success-text,#075842)}'
            '.tw-significance-badge.is-not-significant{background:var(--tw-surface-alt,#e9eef4);color:var(--tw-muted,#425468)}'
            '.tw-significance-badge.is-unavailable{background:var(--tw-warning-bg,#fff4dc);color:var(--tw-warning-text,#944900)}'
            '</style>'
            '<div class="tw-significance"><table aria-label="Pairwise group significance"><thead><tr>'
            + ''.join(f'<th scope="col">{h}</th>' for h in headers)
            + '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>')
        self._render_chart(comparisons, delta_unit)
