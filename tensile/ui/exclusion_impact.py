"""Compare available measured properties with the analysis's eligible population."""
from tensile.runtime.widget_lifecycle import close_owned_widget
from html import escape
import math

import numpy as np
import pandas as pd

from tensile.ui.help import control_row, help_widget
from tensile.storage.order import sort_group_frame


def _percent_change(before, after):
    return 100 * ((after - before) / before) if before and all(map(math.isfinite, (before, after))) else np.nan


def exclusion_impact(frames, property_name, source, source_short, unit, order=()):
    """Use unmasked specimen values before exclusions and Summary values after.

    The before population excludes unresolved duplicate candidates, not genuine
    specimens currently restricted by the data-use settings. Neither population
    substitutes a different property source for a missing value.
    """
    if not frames or (samples := frames['tensile_samples']).empty:
        return pd.DataFrame()
    from tensile.ui.tables import property_column, specimen_display_frame, _stats

    details = frames['tensile_summary_details']
    details = details[(details['Property'] == property_name) & (details['Source'] == source)]
    after = {row.Group: row for row in details.itertuples(index=False)}
    before = (samples.loc[samples['Duplicate review'].fillna('').eq('')]
              if 'Duplicate review' in samples else samples)
    display = specimen_display_frame(before, frames['instron_comparison'])
    key = property_column(property_name, unit, source_short)
    if key not in display:
        return pd.DataFrame()
    grouped = display[key].groupby(before['Group'], sort=False).agg(list).to_dict()
    rows = []
    for group in samples['Group'].drop_duplicates():
        original = _stats(grouped.get(group, []))
        new = after.get(group)
        mean = new.Mean if new is not None else np.nan
        sd = new.SD if new is not None else np.nan
        rows.append({'Group': group, 'Before n': original['n'], 'After n': new.n if new is not None else 0,
                     f'Before mean ({unit})': original['Mean'], f'After mean ({unit})': mean,
                     'Mean change (%)': _percent_change(original['Mean'], mean),
                     f'Before sample SD ({unit})': original['SD'], f'After sample SD ({unit})': sd,
                     'SD change (%)': _percent_change(original['SD'], sd)})
    return sort_group_frame(pd.DataFrame(rows), order)


def impact_figure(rows, labels, colors):
    import plotly.graph_objects as go

    if rows.empty or not rows[['Mean change (%)', 'SD change (%)']].notna().any().any():
        return None
    figure = go.Figure()
    groups = rows['Group'].tolist()
    positions = list(range(len(groups)))
    tick_labels = [escape(labels.get(g) or g) for g in groups]
    color_values = [colors.get(g) or '#357fa1' for g in groups]
    for field, title, pattern in (('Mean change (%)', 'Mean', ''),
                                  ('SD change (%)', 'Sample SD', '/')):
        figure.add_bar(x=rows[field].tolist(), y=positions, orientation='h', name=title,
                       customdata=[[escape(g), n0, n1] for g, n0, n1 in
                                   zip(groups, rows['Before n'], rows['After n'])],
                       marker={'color': color_values, 'pattern': {'shape': pattern}},
                       hovertemplate='%{customdata[0]}<br>' + title + ' change: %{x:+.2f}%'
                                     '<br>n before → after: %{customdata[1]} → %{customdata[2]}<extra></extra>')
    figure.update_yaxes(tickmode='array', tickvals=positions, ticktext=tick_labels,
                        autorange='reversed', zeroline=False, showgrid=False, automargin=True)
    figure.update_xaxes(title='Change relative to before exclusions (%)', zeroline=False, automargin=True)
    figure.add_vline(x=0, line={'dash': 'dot', 'color': '#64748b'})
    figure.update_layout(barmode='group', height=max(230, len(groups) * 42 + 110),
                         width=720, margin={'l': 16, 'r': 16, 't': 43, 'b': 44},
                         legend={'orientation': 'h', 'y': 1.02, 'yanchor': 'bottom'},
                         template='plotly_white')
    return figure


class ExclusionImpactView:
    def __init__(self, w, metrics, table_html):
        self.w, self.metrics, self.table_html = w, metrics, table_html
        self.frames = None
        self.active = self.syncing = False
        self.order, self.colors, self.labels = (), {}, {}
        self.figure = self.probe = None
        layout = w.Layout(width='auto', max_width='100%')
        style = {'description_width': 'initial'}
        self.property = w.Dropdown(description='Property:', options=list(metrics), value='UTS',
                                   layout=layout, style=style)
        self.source = w.Dropdown(description='Source:', layout=layout, style=style)
        self.panel = w.HTML(layout=w.Layout(width='100%', min_width='0'))
        self.panel.add_class('tw18-table-panel')
        self.chart = w.VBox(layout=w.Layout(width='100%', max_width='720px', min_width='0'))
        self.chart.add_class('tw-plot-theme-host')
        self.ui = w.VBox([control_row(w, [self.property, self.source,
            help_widget(w, 'Exclusion impact',
                'Before uses available values from loaded specimens, ignoring current exclusions and property restrictions '
                'but not counting unresolved duplicate candidates. After matches the Summary. The same property source '
                'is used on both sides. Hard-ignored or unimported specimens are never counted. '
                'Percent change is 100 × (after − before) / before. A missing or zero baseline has no percent change; '
                'sample SD needs at least two values on each side.')]), self.panel, self.chart],
            layout=w.Layout(width='100%', min_width='0', grid_gap='4px'))
        self.property.observe(self._property_changed, names='value')
        self.source.observe(lambda _: self.render(), names='value')
        self._property_changed()

    def _property_changed(self, _=None):
        self.syncing = True
        try:
            previous = self.source.value
            options = [(friendly, (source, short))
                       for friendly, source, short in self.metrics[self.property.value][1]]
            self.source.options = options
            ids = [value for _, value in options]
            if previous in ids:
                self.source.value = previous
            else:
                self.source.value = next((v for v in ids if v[0] in ('Calc', 'Calculated')), ids[0])
        finally:
            self.syncing = False
        self.render()

    def set_frames(self, frames, order=(), labels=None, colors=None):
        self.frames, self.order = frames, order
        self.labels, self.colors = labels or {}, colors or {}
        self.render()

    def set_active(self, active):
        self.active = active
        if active:
            self.render()
        else:
            self._clear_plot()

    def _clear_plot(self):
        self.chart.children = ()
        for widget in (self.probe, self.figure):
            if widget is not None:
                close_owned_widget(widget)
        self.figure = self.probe = None

    def render(self):
        if self.syncing or not self.active:
            return
        self._clear_plot()
        unit = self.metrics[self.property.value][0]
        source, short = self.source.value
        rows = exclusion_impact(self.frames, self.property.value, source, short, unit, self.order)
        if rows.empty:
            self.panel.value = '<p>Select sample groups and update the property tables.</p>'
            return
        display = rows.copy()
        display['Group'] = display['Group'].map(lambda g: self.labels.get(g) or g)
        self.panel.value = ('<p class="tw-settings-hint">Before: all available values except unresolved duplicate candidates. '
                            'After: values eligible for Summary.</p>' + self.table_html(display))
        source_figure = impact_figure(rows, self.labels, self.colors)
        if source_figure is None:
            self.panel.value += '<p>No percent changes are available for this property and source.</p>'
            return
        import plotly.graph_objects as go
        from tensile.plotting.plot_theme import apply_plot_theme
        from tensile.plotting.plotly import width_probe

        self.figure = figure = go.FigureWidget(source_figure)
        self.probe = width_probe(lambda width: figure.update_layout(width=min(width, 720)) if width > 100 else None,
                                 on_theme=lambda theme: apply_plot_theme(figure, theme), charts=(figure,))
        self.chart.children = (self.probe, figure)
