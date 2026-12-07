"""Lazy, read-only group overview of the same fits used by the inspector."""
from html import escape
from tensile_colors import group_badge
from tensile_help import help_widget, control_row
import re
import uuid

import numpy as np

from tensile_activity import busy
from tensile_inspector import (FIT_REVIEW_COLORS, INSTRON_UTS_COLOR, inspection_figure, inspection_ranges,
                               layer_swatch, uts_inspection_figure)
from tensile_properties import DEFAULT_FIT_FRACTIONS, specimen_calculation, specimen_uts
from tensile_settings import UTS_DEFAULTS, uts_processing
from tensile_selection import DATA_MODES, specimen_id
from tensile_plot_theme import apply_plot_theme


FIT_LAYERS = {'measured', 'fit_points', 'elastic_fit', 'offset', 'yield_calc', 'yield_instron'}


def yield_fit_figure(record, calculation, *, crop_range=None, reviewed=False):
    """Reuse inspector traces and exact fit diagnostics; only the view is reduced."""
    figure = inspection_figure({'record': record, 'calculation': calculation,
                                'reference': record.get('_review_reference', {'values': {}})}, mode='yield')
    figure.data = tuple(trace for trace in figure.data
                        if (trace.meta or {}).get('inspector_layer') in FIT_LAYERS)
    figure.layout.shapes = tuple(shape for shape in figure.layout.shapes
                                if shape.name == 'inspector:fit_points')
    # Keep acquisition order, reversals and gaps in the displayed yield region.
    # Include neighbours at crop boundaries and insert a gap between disjoint
    # runs, so reducing the display payload never draws invented connections.
    left, right = crop_range or figure.layout.xaxis.range
    measured = next(trace for trace in figure.data if trace.meta['inspector_layer'] == 'measured')
    x, y = np.asarray(measured.x, float), np.asarray(measured.y, float)
    keep = np.isfinite(x) & (x >= left) & (x <= right)
    keep = keep | np.r_[False, keep[:-1]] | np.r_[keep[1:], False] if len(keep) else keep
    ids = np.flatnonzero(keep)
    gaps = np.flatnonzero(np.diff(ids) > 1) + 1
    measured.x = np.insert(x[ids], gaps, np.nan)
    measured.y = np.insert(y[ids], gaps, np.nan)
    measured.connectgaps = False
    measured.line.simplify = True
    p = calculation['properties']
    r2 = p['Elastic fit R2']
    label = f'R² = {r2:.5f}' if np.isfinite(r2) else 'R² unavailable'
    if p['Fit review required']:
        label += ' · Reviewed' if reviewed else ' · Review fit'
    figure.add_annotation(text=label, x=0, y=1, xref='paper', yref='paper',
                          xanchor='left', yanchor='bottom', yshift=8, showarrow=False,
                          font={'size': 12, 'color': '#a65b00' if p['Fit review required'] and not reviewed else '#334155'})
    figure.update_layout(height=300, width=380, autosize=False, showlegend=False,
                         margin={'l': 60, 'r': 12, 't': 34, 'b': 52},
                         font={'size': 11},
                         xaxis_title={'text': 'Engineering strain (%)', 'standoff': 8},
                         yaxis_title={'text': 'Stress (MPa)', 'standoff': 6})
    return figure


class GroupYieldReview:
    def __init__(self, widgets, loader=None, on_inspect=None, *, get_uts_settings=None, apply_uts_settings=None):
        self.w, self.loader, self.on_inspect = widgets, loader, on_inspect
        self.get_uts_settings, self.apply_uts_settings = get_uts_settings, apply_uts_settings
        self.uts = get_uts_settings is not None
        self._saved_settings, self._draft_settings = None, None
        self.rows, self.entries, self._owned = [], [], []
        self.active, self.dirty, self.syncing = False, True, False
        self.generation, self._width = None, 1200
        w = widgets
        self.group_badge = w.HTML()
        self.group = w.Dropdown(description='Group:', layout=w.Layout(width='min(100%, 480px)'))
        self.show_excluded = w.Checkbox(description='Show fully excluded specimens', value=True, indent=False,
                                       layout=w.Layout(width='auto'))
        self.shared_axes = w.Checkbox(description='Use the same axes', value=True, indent=False,
                                     layout=w.Layout(width='auto'))
        self.columns = w.Dropdown(description='Columns:', options=[1, 2, 3], value=3,
                                  layout=w.Layout(width='150px'))
        self.reset = w.Button(description='Reset zoom', icon='home', tooltip='Restore the detail axes for all specimens in this view.', layout=w.Layout(width='auto'))
        self.group.tooltip = ('Compare Calc UTS fits for every specimen in this group.' if self.uts
                              else 'Compare elastic fits and yield selections for every specimen in this group.')
        self.shared_axes.tooltip = 'Use identical strain and stress ranges to compare specimen fits directly.'
        self.show_excluded.tooltip = 'Show excluded specimens for review without changing their inclusion.'
        self.status = w.HTML()
        colors = FIT_REVIEW_COLORS
        legend = ' &nbsp; '.join(layer_swatch(colors[role], symbol, dash) + ' ' + label for label, role, symbol, dash in [
            ('Measured CSV', 'measured', None, None), ('Fit points', 'fit', 'circle', None),
            ('Elastic fit', 'fit', None, 'dash'), ('0.2% offset', 'criterion', None, 'dash'),
            ('Calc YS', 'criterion', 'diamond', None), ('Instron YS', 'instron', 'diamond-open', None)])
        self.grid = w.GridBox(layout=w.Layout(width='100%', min_width='0', grid_gap='14px',
                                              grid_template_columns='repeat(3, minmax(0, 1fr))'))
        self.plot = w.VBox(layout=w.Layout(width='100%', min_width='0'))
        review_help = help_widget(w, 'Reviewing yield fits', '<p>Compare the saved yield fits for one sample group. R² describes agreement inside the '
                   'selected interval; check the fitted line against the surrounding curve too. '
                   'Use <b>Inspect / adjust</b> to open the specimen inspector. '
                   'Exclusions remain visible for review and are labelled on each card.</p>')
        if self.uts:
            uts_colors = {**colors, 'instron': INSTRON_UTS_COLOR}
            legend = ' &nbsp; '.join(layer_swatch(uts_colors[role], symbol, dash) + ' ' + label for label, role, symbol, dash in [
                ('Raw true stress', 'measured', 'circle', None), ('Fitted true stress', 'fit', None, None),
                ('Fitted derivative', 'criterion', None, 'dash'), ('Calc UTS', 'criterion', 'triangle-up', None),
                ('Instron UTS', 'instron', 'triangle-up-open', None)])
            review_help = help_widget(w, 'Reviewing UTS fits',
                'Compare specimens on the same axes. Preview applies the settings only to this grid; '
                'Apply saves them for Calc UTS, uniform elongation and Considère across all analyses. '
                'A hollow red triangle shows matched Instron engineering UTS converted to true stress at the measured CSV peak strain. '
                'The strain comes from the CSV, not the Instron report.')
        self.ui = w.VBox([
            control_row(w, [self.group, self.show_excluded, review_help]),
            self.group_badge, *([self._build_uts_controls()] if self.uts else []),
            w.HBox([self.shared_axes, self.columns, self.reset],
                   layout=w.Layout(flex_flow='row wrap', align_items='center', grid_gap='12px')),
            w.HTML('<div class="tw-plot-key-surface" style="padding:4px 6px;border-radius:3px">'
                   + legend + '</div>'), self.status, self.plot,
        ], layout=w.Layout(width='100%', min_width='0'))
        self.group.observe(self._changed, names='value')
        self.show_excluded.observe(self._changed, names='value')
        self.shared_axes.observe(lambda _: self._update_axes(), names='value')
        self.columns.observe(lambda _: self._resize(self._width), names='value')
        self.reset.on_click(lambda _: self._update_axes())

    def _build_uts_controls(self):
        w = self.w
        style = {'description_width': 'initial'}
        def value(key, label, bounds, step):
            return w.BoundedFloatText(value=UTS_DEFAULTS[key], min=bounds[0], max=bounds[1],
                step=step, description=label, style=style, layout=w.Layout(width='220px'))
        self.uts_controls = {
            'domain': w.Dropdown(options=[('Engineering strain', 'engineering'),
                ('True plastic strain (original WH derivative)', 'plastic')], description='Fit in:',
                style=style, layout=w.Layout(width='min(100%, 370px)')),
            'window_pct': value('window_pct', 'Polynomial window (pp):', (.05, 5), .05),
            'poly_order': w.Dropdown(options=range(1, 6), value=2, description='Polynomial order:',
                                     style=style, layout=w.Layout(width='160px')),
            'modulus_gpa': value('modulus_gpa', 'Modulus (GPa):', (1, 1000), 1.),
            'despike': w.Checkbox(description='Hampel despiking', indent=False, layout=w.Layout(width='auto')),
            'despike_window': value('despike_window', 'Hampel window (pp):', (.05, 5), .05),
            'despike_sigma': value('despike_sigma', 'Hampel threshold (σ):', (1, 10), .5),
            'median': w.Checkbox(description='Rolling median', indent=False, layout=w.Layout(width='auto')),
            'median_window': value('median_window', 'Median window (pp):', (.05, 5), .05),
        }
        self.uts_preview = w.Button(description='Preview fits', icon='eye')
        self.uts_apply = w.Button(description='Apply to all analyses', icon='check', button_style='primary',
                                  disabled=self.apply_uts_settings is None)
        self.uts_reset = w.Button(description='Use saved settings', icon='undo')
        self.uts_status = w.HTML()
        self.uts_preview.on_click(lambda _: self._use_uts_settings(save=False))
        self.uts_apply.on_click(lambda _: self._use_uts_settings(save=True))
        self.uts_reset.on_click(lambda _: self._reset_uts_settings())
        for ctrl in self.uts_controls.values():
            ctrl.observe(self._sync_uts_controls, names='value')
        c = self.uts_controls
        self._sync_uts_controls()
        return w.VBox([
            w.HTML('<b>Smoothing</b> · Windows are full widths in percentage points of the selected strain coordinate. '
                   'Hampel and median run before the polynomial fit.'),
            control_row(w, [c['domain'], c['window_pct'], c['poly_order'], c['modulus_gpa']]),
            control_row(w, [c['despike'], c['despike_window'], c['despike_sigma'], c['median'], c['median_window']]),
            control_row(w, [self.uts_preview, self.uts_apply, self.uts_reset]), self.uts_status])

    def _sync_uts_controls(self, _=None):
        c = self.uts_controls
        c['modulus_gpa'].disabled = c['domain'].value != 'plastic'
        c['despike_window'].disabled = c['despike_sigma'].disabled = not c['despike'].value
        c['median_window'].disabled = not c['median'].value
        if self._saved_settings is not None:
            applied = self._draft_settings or self._saved_settings
            if any(ctrl.value != applied[key] for key, ctrl in c.items()):
                self.uts_status.value = 'Settings edited. Preview to compare fits or Apply to save.'

    def _read_saved_uts(self):
        if not self.uts:
            return
        saved = self.get_uts_settings()
        if saved != self._saved_settings:
            self._saved_settings, self._draft_settings = saved, None
            for key, control in self.uts_controls.items():
                control.value = saved[key]
            self._sync_uts_controls()
            self.uts_status.value = 'Showing saved settings.'
            self.dirty = True

    def _reset_uts_settings(self):
        self._saved_settings = None
        self._read_saved_uts()
        self.render()

    @busy('Updating Calc UTS fits…')
    def _use_uts_settings(self, *, save):
        try:
            settings = uts_processing({'uts_processing': {k: control.value for k, control in self.uts_controls.items()}})
            if save:
                self.apply_uts_settings(settings)
                self._read_saved_uts()
                self._draft_settings = None
                self.uts_status.value = 'Saved for all analyses. Tables are updated; use Update plots to regenerate charts.'
            else:
                self._draft_settings = settings
                self.uts_status.value = '<b>Preview only.</b> Saved properties and charts are unchanged.'
            self.render()
        except Exception as error:
            self.uts_status.value = '<b>Not applied:</b> ' + escape(str(error))

    def set_rows(self, rows):
        self.rows = list(rows)
        self.syncing = True
        try:
            previous = self.group.value
            groups = list(dict.fromkeys(row['group'] for row in self.rows))
            self.group.options = groups
            self.group.value = previous if previous in groups else groups[0] if groups else None
        finally:
            self.syncing = False
        self._sync_group_badge()
        self.dirty, self.generation = True, None
        if self.active:
            self.render()

    def set_active(self, value):
        self.active = bool(value)
        if self.active:
            self._read_saved_uts()
        if self.active and self.dirty:
            self.render()

    def _sync_group_badge(self):
        row = next((row for row in self.rows if row['group'] == self.group.value), None)
        self.group_badge.value = group_badge(row['group'], row.get('group_color'), row.get('group_label')) if row else ''

    def _changed(self, _):
        if not self.syncing:
            self._sync_group_badge()
            self.dirty = True
            if self.active:
                self.render()

    def _dispose(self):
        self.generation = None
        self.plot.children = self.grid.children = ()
        for widget in reversed(self._owned):
            widget.close()
        self._owned, self.entries = [], []

    def clear(self):
        self.set_rows([])
        self._dispose()
        self.status.value = 'Select sample groups to review their UTS fits.' if self.uts else 'Select sample groups to review their yield fits.'

    def _resize(self, width):
        self._width = max(200, int(width))
        columns = min(self.columns.value, max(1, self._width // 350))
        self.grid.layout.grid_template_columns = f'repeat({columns}, minmax(0, 1fr))'
        chart_width = self._chart_width = max(180, (self._width - 14 * (columns - 1)) // columns - 22)
        for entry in self.entries:
            entry['figure'].update_layout(width=chart_width)

    def _update_axes(self):
        from tensile_plotly import limit_zoom
        if not self.entries:
            return
        common = [[min(entry['ranges'][axis][0] for entry in self.entries),
                   max(entry['ranges'][axis][1] for entry in self.entries)] for axis in (0, 1)]
        for entry in self.entries:
            x, y = common if self.shared_axes.value else entry['ranges']
            with entry['figure'].batch_update():
                entry['figure'].update_xaxes(range=x, autorange=False)
                entry['figure'].update_yaxes(range=y, autorange=False)
                limit_zoom(entry['figure'])

    @staticmethod
    def _uts_ranges(figure):
        result = []
        for field, fallback in (('x', [0., 10.]), ('y', [0., 1000.])):
            values = [np.asarray(getattr(trace, field), float) for trace in figure.data]
            values = np.concatenate(values) if values else np.array([])
            values = values[np.isfinite(values)]
            if len(values):
                pad = max(.02, float(np.ptp(values)) * .06)
                result.append([float(values.min()-pad), float(values.max()+pad)])
            else:
                result.append(fallback)
        return result

    @busy('Loading group fits…')
    def render(self):
        self._dispose()
        self.dirty = False
        token = self.generation = uuid.uuid4().hex
        rows = sorted((row for row in self.rows if row['group'] == self.group.value
                       and (self.show_excluded.value or row['included'])),
                      key=lambda row: tuple(int(part) if part.isdecimal() else part.casefold()
                                            for part in re.split(r'(\d+)', str(row['sample']))))
        if not rows or self.loader is None:
            self.status.value = 'No specimens to display.'
            return
        try:
            records = {specimen_id(record): record for record in self.loader(self.group.value)}
        except Exception as error:
            self.status.value = '<b>Fits unavailable:</b> ' + escape(str(error))
            return
        calculated, failures = [], {}
        for row in rows:
            try:
                record = records[row['id']]
                if self.uts:
                    if self._draft_settings is not None:
                        record = {**record, '_uts_processing': self._draft_settings}
                    fit = specimen_uts(record, include_curve=True)
                    reported_uts = record.get('_review_reference', {}).get('values', {}).get('uts', np.nan)
                    figure = uts_inspection_figure(record, fit, reported_uts=reported_uts)
                    ranges = self._uts_ranges(figure)
                    calculation = {'fit': fit, 'figure': figure, 'instron_uts': reported_uts,
                                   'properties': {'Fit review required': bool(fit['reason'])}}
                else:
                    calculation = specimen_calculation(record, record.get('_review_fit_fractions', DEFAULT_FIT_FRACTIONS))
                    ranges = inspection_ranges(calculation, 'yield',
                        reported_ys=record.get('_review_reference', {}).get('values', {}).get('ys', np.nan))
                calculated.append((row, record, calculation, ranges))
            except Exception as error:
                failures[row['id']] = str(error)
        # Crop only the display arrays, to the union of yield-detail regions.
        # This retains everything needed when switching shared/individual axes.
        crop = ([min(item[3][0][0] for item in calculated), max(item[3][0][1] for item in calculated)]
                if calculated else None)
        by_id = {item[0]['id']: item for item in calculated}
        common = [[min(item[3][axis][0] for item in calculated),
                   max(item[3][axis][1] for item in calculated)] for axis in (0, 1)] if calculated else None
        self._resize(self._width)
        cards = []
        w = self.w
        import plotly.graph_objects as go
        from tensile_plotly import width_probe
        for row in rows:
            mode = row.get('mode', 'all' if row['included'] else 'exclude')
            info = '<b>' + escape(row['sample']) + '</b>'
            if mode != 'all':
                info += '<br><span style="color:var(--tw-muted,#64748b)">' + escape(DATA_MODES[mode]) + '</span>'
            if row.get('withheld'):
                info += '<br><span style="color:var(--tw-warning-text,#a65b00)">Duplicate review · results withheld</span>'
            content = []
            if row['id'] in by_id:
                _, record, calculation, ranges = by_id[row['id']]
                p = calculation['properties']
                number = lambda value: f'{value:.2f}' if np.isfinite(value) else '—'
                if self.uts:
                    fit = calculation['fit']
                    info += ('<br>' + escape(fit['reason']) if fit['reason'] else
                             '<br>Calc UTS ' + number(fit['stress_mpa']) + ' MPa · uniform EL '
                             + number(fit['strain_pct']) + '%')
                    figure = calculation.pop('figure')
                    if np.isfinite(calculation['instron_uts']) and calculation['instron_uts'] > 0:
                        info += '<br>Instron UTS ' + number(calculation['instron_uts']) + ' MPa (engineering)'
                        if not any(trace.name == 'Instron UTS' for trace in figure.data):
                            info += ' · no CSV peak strain for marker'
                    else:
                        info += '<br>Instron UTS unavailable'
                    figure.update_layout(height=300, showlegend=False, autosize=False,
                                         margin={'l': 60, 'r': 12, 't': 25, 'b': 52}, font={'size': 11})
                else:
                    info += ('<br>' + escape(p['Fit method']) + ' · E ' + number(p['Fitted E (GPa)']) +
                         ' GPa · YS ' + number(p['Yield (MPa)']) + ' MPa')
                    reviewed = bool(row.get('reviewed_checks')) and not row.get('check_warning')
                    if reviewed:
                        info += '<br><span style="color:var(--tw-muted,#64748b)">✓ Checks reviewed</span>'
                    elif p['Fit review required']:
                        sensitivity = (p.get('Automatic fit sensitivity warning', '')
                                       if p['Fit method'] == 'Automatic' else '')
                        review_label = 'Fit sensitive to selected range' if sensitivity else 'Fit needs review · inspect for details'
                        info += ('<br><span style="color:var(--tw-warning-text,#a65b00)" title="' + escape(sensitivity or p['Notes'], quote=True) +
                                 '">' + review_label + '</span>')
                    figure = yield_fit_figure(record, calculation, crop_range=crop, reviewed=reviewed)
                x_range, y_range = common if self.shared_axes.value else ranges
                # Serialize the intended initial scales before mounting. Early
                # widget relayout messages can otherwise be lost in Voilà.
                figure.update_layout(width=self._chart_width,
                                     xaxis_range=x_range, yaxis_range=y_range)
                figure = go.FigureWidget(figure)
                self.entries.append({'id': row['id'], 'figure': figure, 'ranges': ranges, 'calculation': calculation})
                content.append(figure)
            else:
                content.append(w.HTML('<b>Fit unavailable:</b> ' + escape(failures[row['id']])))
            heading = w.HTML('<div style="line-height:1.45;overflow-wrap:anywhere">' + info + '</div>',
                             layout=w.Layout(width='100%', min_width='0', height='84px', overflow='auto', margin='0'))
            button = w.Button(description='Inspect / adjust',
                              icon='search', disabled=self.on_inspect is None,
                              tooltip=('Open the saved Calc UTS fit in the specimen inspector.' if self.uts else
                                  'Open this specimen in the calculation inspector to review checks or preview a manual fit.'),
                              layout=w.Layout(width='auto', align_self='flex-start'))
            def inspect(_, ident=row['id'], generation=token):
                if generation == self.generation and self.on_inspect:
                    self.on_inspect(ident)
            button.on_click(inspect)
            card = w.VBox([heading, *content, button], layout=w.Layout(width='100%', min_width='0',
                          overflow='hidden', padding='10px', border='1px solid var(--tw-border,#cbd5e1)'))
            self._owned.extend([heading, *content, button, card])
            cards.append(card)
        self.plot.add_class('tw-plot-theme-host')
        probe = width_probe(self._resize, on_theme=lambda theme:
            [apply_plot_theme(entry['figure'], theme) for entry in self.entries],
            charts=tuple(entry['figure'] for entry in self.entries))
        self._owned.append(probe)
        self.grid.children = tuple(cards)
        self.plot.children = (probe, self.grid)
        review_count = sum(entry['calculation']['properties']['Fit review required'] for entry in self.entries)
        self.status.value = f'{len(rows)} specimens · {review_count} fit' + (' needs' if review_count == 1 else 's need') + ' review.'
        if failures:
            self.status.value += f' {len(failures)} could not be loaded; see their cards.'
        self._resize(self._width)
