"""Lazy, read-only group overview of the same fits used by the inspector."""
from html import escape
from tensile_colors import group_badge
from tensile_help import help_html, help_widget, control_row
import re
import json
import asyncio
from tensile_ui_tasks import REVIEW_EXECUTOR as _REVIEW_EXECUTOR


import uuid

import numpy as np

from tensile_activity import busy, loading_html
from tensile_widget_lifecycle import close_owned_widget
from tensile_inspector import (ENGINEERING_STRESS_COLOR, FIT_REVIEW_COLORS, INSTRON_UTS_COLOR,
                               inspection_figure, inspection_ranges,
                               layer_swatch, uts_inspection_figure, instron_uts_summary)
from tensile_properties import DEFAULT_FIT_FRACTIONS, specimen_calculation, specimen_uts
from tensile_settings import UTS_DEFAULTS, uts_processing
from tensile_selection import DATA_MODES, property_allowed, specimen_id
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
    for trace in figure.data:
        if trace.meta['inspector_layer'] != 'measured':
            continue
        x, y = np.asarray(trace.x, float), np.asarray(trace.y, float)
        keep = np.isfinite(x) & (x >= left) & (x <= right)
        keep = keep | np.r_[False, keep[:-1]] | np.r_[keep[1:], False] if len(keep) else keep
        ids = np.flatnonzero(keep)
        gaps = np.flatnonzero(np.diff(ids) > 1) + 1
        trace.x = np.insert(x[ids], gaps, np.nan)
        trace.y = np.insert(y[ids], gaps, np.nan)
        trace.connectgaps = False
        trace.line.simplify = True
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


def fit_review_exclusion_label(row, *, uts):
    """Distinguish a full exclusion from a property or shape restriction."""
    mode = row.get('mode', 'all' if row['included'] else 'exclude')
    if row.get('withheld'):
        return 'Withheld · duplicate', 'Duplicate review · results withheld'
    if not row['included'] or mode == 'exclude':
        return 'Excluded', DATA_MODES['exclude']
    if not property_allowed(mode, 'uts' if uts else 'ys', calculated=True):
        return ('Calc UTS excluded' if uts else 'YS excluded'), DATA_MODES[mode]
    if mode == 'exclude_shape':
        return 'Shape excluded', DATA_MODES[mode] + ' · eligible properties retained'
    if mode != 'all':
        return 'Partial data', DATA_MODES[mode]
    return '', ''


class GroupYieldReview:
    def __init__(self, widgets, loader=None, on_inspect=None, *, get_uts_settings=None, apply_uts_settings=None):
        self.w, self.loader, self.on_inspect = widgets, loader, on_inspect
        self.get_uts_settings, self.apply_uts_settings = get_uts_settings, apply_uts_settings
        self.uts = get_uts_settings is not None
        self._saved_settings, self._draft_settings = None, None
        self._uts_scope_key, self._uts_sync = None, False
        self.rows, self.entries, self._owned = [], [], []
        self.active, self.dirty, self.syncing = False, True, False
        self.generation, self._width = None, 1200
        self._render_task = None
        self._pending_groups = set()
        self.input_key = None
        self._row_signature = None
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
                   'selected raw interval; check the fitted line against the surrounding curve too. '
                   'Calc YS interpolates the offset-line crossing on the raw prepared measurements. '
                   'Use <b>Inspect / adjust</b> to open the specimen inspector. '
                   'Exclusions remain visible for review and are labelled on each card.</p>')
        extent_controls = []
        view_controls = []
        chart_toolbar = [self.shared_axes, self.columns, self.reset]
        if self.uts:
            self.uts_extent = w.ToggleButtons(
                options=[('UTS zoom', 'zoom'), ('Stress focus', 'focus'), ('Full curve', 'full')],
                value='zoom', style={'button_width': '98px'},
                layout=w.Layout(width='auto', max_width='100%'),
                tooltips=['Zoom in around the calculated UTS',
                          'Keep the full strain range and focus the stress scale around UTS',
                          'Show the whole recorded curve in true coordinates'])
            self.uts_extent.observe(self._extent_changed, names='value')
            self.uts_log_y = w.Checkbox(description='Log Y', value=False, indent=False,
                                        layout=w.Layout(width='74px', flex='0 0 74px', margin='0'),
                                        tooltip='Use a logarithmic Y-axis. Zero and negative values are not shown.')
            self.uts_log_y.observe(self._extent_changed, names='value')
            self.uts_all_values = w.Checkbox(description='All values', value=False, indent=False,
                layout=w.Layout(width='auto'),
                tooltip='Include every derivative value in automatic Y limits. By default, derivative-driven '
                        'expansion is limited to −1 to 5 times the peak stress; stress traces and UTS markers '
                        'remain included. This changes the view only. Manual axis limits take priority.')
            self.uts_all_values.observe(self._uts_range_changed, names='value')
            self.uts_range_note = w.HTML()
            self.uts_engineering = w.Checkbox(
                description='Engineering stress', indent=False, value=False,
                layout=w.Layout(width='auto'),
                tooltip='Compare measured engineering and true stress on the same true-strain axis.')
            self.uts_engineering.observe(self._engineering_changed, names='value')
            self.uts_full_note = w.HTML('<small>After necking, the converted trace is nominal true stress, '
                                        'not the local stress in the neck. Stress is shown over the full recording; '
                                        'the derivative is evaluated only on supported analysis-curve intervals.</small>',
                                        layout=w.Layout(display='none'))
            self._uts_manual_axes = {}
            limits_panel = self._build_uts_axis_controls()
            view_controls = [control_row(w, [self.uts_extent, self.uts_engineering, self.uts_log_y, self.uts_all_values])]
            chart_toolbar = [self.shared_axes, self.columns, self.uts_limits_button, self.reset]
            extent_controls = [limits_panel, self.uts_full_note, self.uts_range_note]
            legend = self._uts_legend()
            self.uts_preprocessing = w.Accordion(
                children=[self._build_uts_controls()], selected_index=None,
                layout=w.Layout(width='100%', min_width='0', margin='4px 0'))
            self.uts_preprocessing.set_title(0, 'Preprocessing settings')
            review_help = help_widget(w, 'Reviewing UTS fits',
                'Compare specimens on the same axes. Preview applies the settings only to this grid; '
                'Apply saves the shared default or an override for the selected sample group. '
                'The hollow red triangle uses Instron’s reported strain at maximum force when available. '
                'Otherwise the CSV peak strain is used for placement and explicitly labelled as a proxy.')
        self.legend = w.HTML(self._legend_markup(legend))
        self.ui = w.VBox([
            control_row(w, [self.group, self.show_excluded, review_help]),
            self.group_badge, *([self.uts_preprocessing] if self.uts else []),
            *view_controls, control_row(w, chart_toolbar), *extent_controls,
            self.legend, self.status, self.plot,
        ], layout=w.Layout(width='100%', min_width='0', grid_gap='5px'))
        self.group.observe(self._changed, names='value')
        self.show_excluded.observe(self._changed, names='value')
        self.shared_axes.observe(lambda _: self._update_axes(), names='value')
        self.columns.observe(lambda _: self._resize(self._width), names='value')
        self.reset.on_click(lambda _: self._update_axes())

    @staticmethod
    def _legend_markup(legend):
        return ('<div class="tw-plot-key-surface" style="padding:4px 6px;border-radius:3px">'
                + legend + '</div>')

    def _uts_legend(self):
        colors = {**FIT_REVIEW_COLORS, 'instron': INSTRON_UTS_COLOR,
                  'engineering': ENGINEERING_STRESS_COLOR}
        settings = self._draft_settings or self._saved_settings or UTS_DEFAULTS
        layers = [('Raw true stress', 'measured', 'circle', None)]
        if any(settings[key] for key in ('smooth', 'despike', 'median')):
            layers.append(('Fitted true stress' if settings['smooth'] else 'Filtered true stress', 'fit', None, None))
        derivative = ('Fitted derivative' if settings['smooth'] else
                      'Filtered-stress derivative' if settings['despike'] or settings['median'] else
                      'Raw-stress derivative')
        layers += [(derivative, 'criterion', None, 'dash'),
                  ('Calc UTS', 'criterion', 'triangle-up', None),
                  ('Instron UTS', 'instron', 'triangle-up-open', None)]
        if self.uts_engineering.value:
            layers.insert(2, ('Engineering stress', 'engineering', None, 'dot'))
        return ' &nbsp; '.join(layer_swatch(colors[role], symbol, dash) + ' ' + label
                                for label, role, symbol, dash in layers)

    def _engineering_changed(self, change):
        self.legend.value = self._legend_markup(self._uts_legend())
        self._changed(change)

    def _build_uts_axis_controls(self):
        w = self.w
        self.uts_limits_button = w.ToggleButton(description='Axis limits', icon='sliders',
                                               layout=w.Layout(width='auto', flex='0 0 auto'))
        fields = self.uts_axis_fields = {}
        pairs = []
        for index, name in enumerate(('X · True strain (%)', 'Y · Stress / rate (MPa)')):
            fields[index] = tuple(w.Text(description=end, placeholder='Auto', continuous_update=False,
                                        style={'description_width': 'initial'},
                                        layout=w.Layout(width='116px'))
                                  for end in ('Min', 'Max'))
            for control, end in zip(fields[index], ('minimum', 'maximum')):
                control.tooltip = f'{name}: {end}. Leave both limits blank for auto.'
            pairs.append(w.HBox([w.HTML(name), *fields[index]], layout=w.Layout(
                width='auto', flex_flow='row wrap', align_items='center', grid_gap='4px')))
        self.uts_limits_apply = w.Button(description='Apply limits', layout=w.Layout(width='auto'))
        self.uts_limits_reset = w.Button(description='Reset to auto', icon='undo', layout=w.Layout(width='auto'))
        self.uts_limits_note = w.HTML()
        panel = w.VBox([control_row(w, [*pairs, self.uts_limits_apply, self.uts_limits_reset]), self.uts_limits_note],
                       layout=w.Layout(display='none', width='100%'))
        def show(change):
            panel.layout.display = '' if change['new'] else 'none'
            if change['new']:
                self._read_uts_axis_fields()
        self.uts_limits_button.observe(show, names='value')
        self.uts_limits_apply.on_click(lambda _: self._apply_uts_axes())
        self.uts_limits_reset.on_click(lambda _: self._reset_uts_axes())
        return panel

    def _uts_axes_key(self):
        # Each mode remembers its bounds. X is unchanged by switching Y scale.
        return self.uts_extent.value, self.uts_log_y.value

    def _read_uts_axis_fields(self):
        extent, log = self._uts_axes_key()
        for index, controls in self.uts_axis_fields.items():
            limits = self._uts_manual_axes.get((extent, log if index == 1 else None, index))
            for i, field in enumerate(controls):
                field.value = str(limits[i]) if limits else ''
        self.uts_limits_note.value = '<small>Leave both limits for an axis blank to use auto.</small>'
        self._update_uts_auto_placeholders()

    def _update_uts_auto_placeholders(self):
        if not self.uts:
            return
        _, log = self._uts_axes_key()
        for index, controls in self.uts_axis_fields.items():
            ranges = [entry['ranges'][index] for entry in self.entries
                      if index == 0 or log == (entry['figure'].layout.yaxis.type == 'log')]
            values = [min(v[0] for v in ranges), max(v[1] for v in ranges)] if ranges and self.shared_axes.value else ()
            for i, field in enumerate(controls):
                field.placeholder = f'Auto: {(10**values[i] if index == 1 and log else values[i]):.4g}' if values else 'Auto'

    def _apply_uts_axes(self):
        extent, log = self._uts_axes_key()
        pending = {}
        try:
            for index, controls in self.uts_axis_fields.items():
                name = 'XY'[index]
                pair = tuple(field.value.strip() for field in controls)
                key = (extent, log if index == 1 else None, index)
                if not any(pair):
                    pending[key] = None
                    continue
                try:
                    lo, hi = map(float, pair)
                except ValueError:
                    raise ValueError(f'{name}: enter both bounds as numbers, or leave both blank.') from None
                if not np.isfinite([lo, hi]).all() or lo >= hi:
                    raise ValueError(f'{name}: minimum must be finite and smaller than maximum.')
                if index == 1 and log and lo <= 0:
                    raise ValueError('Log Y limits must be greater than zero (in MPa).')
                pending[key] = (lo, hi)
        except ValueError as error:
            self.uts_limits_note.value = '<b>Limits not applied:</b> ' + escape(str(error))
            return
        self._uts_manual_axes.update(pending)
        self._read_uts_axis_fields()
        self._update_axes()

    def _reset_uts_axes(self):
        extent, log = self._uts_axes_key()
        self._uts_manual_axes.pop((extent, None, 0), None)
        self._uts_manual_axes.pop((extent, log, 1), None)
        self._read_uts_axis_fields()
        # A Plotly pan may exist only in the browser. Remounting the grid
        # resets that viewport even when the Python ranges were already auto.
        if self.active and self.entries:
            self.render()
        else:
            self._update_axes()

    def _apply_display_bounds(self, ranges):
        if not self.uts:
            return ranges
        extent, log = self._uts_axes_key()
        x = self._uts_manual_axes.get((extent, None, 0)) or ranges[0]
        y = self._uts_manual_axes.get((extent, log, 1))
        return x, (np.log10(y).tolist() if log else y) if y else ranges[1]

    def _build_uts_controls(self):
        w = self.w
        style = {'description_width': 'initial'}
        def value(key, label, bounds, step):
            return w.BoundedFloatText(value=UTS_DEFAULTS[key], min=bounds[0], max=bounds[1],
                step=step, description=label, style=style, layout=w.Layout(width='220px'))
        self.uts_controls = {
            'smooth': w.Checkbox(description='Smooth stress', value=UTS_DEFAULTS['smooth'],
                                 indent=False, layout=w.Layout(width='auto')),
            'smoothing_method': w.Dropdown(description='Method:', options=[('Savitzky–Golay', 'savgol'),
                ('Smoothing spline', 'spline')], value=UTS_DEFAULTS['smoothing_method'], style=style,
                layout=w.Layout(width='270px')),
            'sg_window_pct': value('sg_window_pct', 'SG window (pp):', (.05, 5), .05),
            'sg_poly_order': w.Dropdown(description='SG order:', options=list(range(1, 6)),
                value=UTS_DEFAULTS['sg_poly_order'], style=style, layout=w.Layout(width='160px')),
            'smoothing_strength': value('smoothing_strength', 'Spline strength (× noise):', (.01, 100), .1),
            'spline_scale_pct': value('spline_scale_pct', 'Spline scale (pp):', (.05, 5), .05),
            'spline_adaptive': w.Checkbox(description='Protect sharp peaks',
                value=UTS_DEFAULTS['spline_adaptive'], indent=False, layout=w.Layout(width='auto')),
            'modulus_gpa': value('modulus_gpa', 'Modulus (GPa):', (1, 1000), 1.),
            'despike': w.Checkbox(description='Hampel despiking', indent=False, layout=w.Layout(width='auto')),
            'despike_window': value('despike_window', 'Hampel window (pp):', (.05, 5), .05),
            'despike_sigma': value('despike_sigma', 'Hampel threshold (σ):', (1, 10), .5),
            'median': w.Checkbox(description='Rolling median', indent=False, layout=w.Layout(width='auto')),
            'median_window': value('median_window', 'Median window (pp):', (.05, 5), .05),
        }
        self.uts_preview = w.Button(description='Preview fits', icon='eye')
        self.uts_scope = w.Dropdown(description='Edit:', options=[('Analysis defaults', 'default'),
            ('Selected group', 'group')], style=style, layout=w.Layout(width='250px'))
        self.uts_scope.observe(lambda _: self._scope_changed(), names='value')
        self.uts_apply = w.Button(description='Save analysis defaults', icon='check', button_style='primary',
                                  layout=w.Layout(width='auto'))
        self.uts_clear = w.Button(description='Remove group override', icon='times',
                                  layout=w.Layout(width='auto'))
        self.uts_clear.on_click(lambda _: self._use_uts_settings(save=True, clear=True))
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
            w.HTML('<b>Smoothing &amp; filters</b> · Shared by UTS, work hardening and Considère. '
                   'Groups inherit the analysis defaults unless you save an override.'),
            control_row(w, [self.uts_scope, help_widget(w, 'Shared stress curve',
                'Order: measured engineering stress → plastic support (true plastic strain ≥0.2%) → optional Hampel → optional median → selected smoother. '
                'SG fits overlapping local polynomials on an evenly spaced engineering-strain grid. Each window supplies its central stress and its own slope. Windows advance one grid point. The plotted stress line is not differentiated. '
                'SG window is the full width in engineering-strain percentage points; it uses no noise estimate. '
                'UTS, WH and Considère reuse those same stress/slope estimates. Linear interpolation locates a crossing between adjacent estimates; no extra cubic is fitted. UTS selects the highest-stress supported descending crossing, choosing the latest only when stresses are exactly equal. There is no allowance for a lower later peak. The selected stress and strain are reported together. Elastic modulus and offset yield use raw measurements. '
                'The spline fits measured engineering stress directly with a curvature penalty and strain-cell weights. '
                'Its scale is an approximate half-amplitude wavelength in engineering-strain percentage points, not an SG window. '
                'Larger scales suppress longer fluctuations. The default is 0.5 pp. '
                'Protect sharp peaks automatically reduces the scale by 20% when a near-peak fitted maximum exceeds nearby measured stress by more than 0.02% of peak stress. '
                'The local check uses ±0.05 strain pp (wider for sparse readings); reduction stops at 0.05 pp and an unmet check is flagged. '
                'The chosen scale and residual RMS are available in Inspect / adjust. This is an empirical overshoot check, not a confidence interval or proof of necking. '
                'Repeated strain readings use their mean stress in the analysis curve. '
                'The spline no longer uses neighbouring-point noise or the old strength multiplier. It preserves broad secondary peaks; it does not force a single crossing. '
                'With smoothing off, prepared samples are joined linearly; with all filters off, no stress filter is applied. '
                'The modulus converts the shared curve to plastic-strain coordinates for hardening. '
                'Hampel and median widths are in engineering-strain percentage points.')]),
            control_row(w, [c['smooth'], c['smoothing_method'], c['modulus_gpa']]),
            control_row(w, [c['sg_window_pct'], c['sg_poly_order'], c['spline_scale_pct'], c['spline_adaptive']]),
            control_row(w, [c['despike'], c['despike_window'], c['despike_sigma']]),
            control_row(w, [c['median'], c['median_window']]),
            control_row(w, [self.uts_preview, self.uts_apply, self.uts_reset, self.uts_clear]), self.uts_status],
            layout=w.Layout(width='100%', padding='8px 10px', grid_gap='5px'))

    def _sync_uts_controls(self, _=None):
        c = self.uts_controls
        sg = c['smoothing_method'].value == 'savgol'
        c['smoothing_method'].disabled = not c['smooth'].value
        # Retain the old saved value for compatibility, without applying or
        # reinterpreting it as the new strain-scale control.
        c['smoothing_strength'].layout.display = 'none'
        c['smoothing_strength'].disabled = True
        for key in ('spline_scale_pct', 'spline_adaptive'):
            c[key].layout.display = 'none' if sg else ''
            c[key].disabled = not c['smooth'].value or sg
        for key in ('sg_window_pct', 'sg_poly_order'):
            c[key].layout.display = '' if sg else 'none'
            c[key].disabled = not c['smooth'].value or not sg
        c['despike_window'].disabled = c['despike_sigma'].disabled = not c['despike'].value
        c['median_window'].disabled = not c['median'].value
        if not self._uts_sync and self._saved_settings is not None:
            applied = self._draft_settings or self._saved_settings
            if any(ctrl.value != applied[key] for key, ctrl in c.items()):
                self.uts_status.value = 'Settings edited. Preview to compare fits or Apply to save.'

    def _scope_changed(self):
        if not self._uts_sync:
            self._read_saved_uts()
            if self.active:
                self.render()

    def _read_saved_uts(self, *, force=False):
        if not self.uts:
            return
        group = self.group.value
        previous_group = self._uts_scope_key[0] if self._uts_scope_key else None
        default = self.get_uts_settings()
        override = self.get_uts_settings(group) if group is not None else None
        self._uts_sync = True
        try:
            if group != previous_group:
                self.uts_scope.value = 'group' if override else 'default'
            editing_group = self.uts_scope.value == 'group'
            key = (group, editing_group, default, override)
            if force or key != self._uts_scope_key:
                self._uts_scope_key = key
                self._saved_settings = (override or default) if editing_group else default
                self._draft_settings = None
                for name, control in self.uts_controls.items():
                    control.value = self._saved_settings[name]
                self._sync_uts_controls()
                self.dirty = True
                self.uts_status.value = ('This group uses a saved override.' if override else
                                         'This group inherits the analysis defaults.')
            self.uts_apply.description = 'Save group override' if editing_group else 'Save analysis defaults'
            self.uts_apply.disabled = self.apply_uts_settings is None or (editing_group and group is None)
            self.uts_clear.layout.display = '' if override else 'none'
            self.uts_clear.disabled = self.apply_uts_settings is None
        finally:
            self._uts_sync = False

    def _reset_uts_settings(self):
        self._read_saved_uts(force=True)
        self.render()

    @busy('Updating Calc UTS fits…')
    def _use_uts_settings(self, *, save, clear=False):
        try:
            settings = uts_processing({'uts_processing': {k: control.value for k, control in self.uts_controls.items()}})
            if save:
                group = self.group.value if clear or self.uts_scope.value == 'group' else None
                self.apply_uts_settings(None if clear else settings, group)
                self._read_saved_uts(force=True)
                if clear:
                    status = 'Group override removed. This group now inherits the analysis defaults.'
                elif group is not None:
                    status = 'Group override saved.'
                else:
                    status = 'Analysis defaults saved. Groups with overrides are unchanged.'
                self.uts_status.value = status + ' Plots update automatically.'
            else:
                self._draft_settings = settings
                self.uts_status.value = '<b>Preview only.</b> Saved properties and charts are unchanged.'
            self.render()
        except Exception as error:
            self.uts_status.value = '<b>Not applied:</b> ' + escape(str(error))

    def mark_pending(self, groups):
        self._pending_groups = set(groups)
        if self.group.value in self._pending_groups:
            self.dirty = True
            if self.active:
                self.render()

    def set_rows(self, rows):
        self.rows = list(rows)
        self.syncing = True
        try:
            previous = self.group.value
            groups = list(dict.fromkeys(row['group'] for row in self.rows))
            nicknames = {row['group']: row.get('group_nickname') for row in self.rows}
            labels = [nicknames.get(group) or group for group in groups]
            self.group.options = [(f'{label} · {group}' if labels.count(label) > 1 else label, group)
                                  for label, group in zip(labels, groups)]
            self.group.value = previous if previous in groups else groups[0] if groups else None
        finally:
            self.syncing = False
        self._sync_group_badge()
        self._read_saved_uts()
        scope = [row for row in self.rows if row['group'] == self.group.value]
        key = self.input_key(self.group.value) if self.input_key and self.group.value else None
        signature = json.dumps([self.group.value, scope, key], sort_keys=True, default=str)
        if signature != self._row_signature:
            self.dirty = True
            self._row_signature = signature
        if self.active and self.dirty:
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

    def _extent_changed(self, change):
        self.uts_full_note.layout.display = '' if self.uts_extent.value != 'zoom' else 'none'
        self._read_uts_axis_fields()
        self._changed(change)

    def _changed(self, _):
        if not self.syncing:
            self._sync_group_badge()
            self._read_saved_uts()
            self.dirty = True
            if self.active:
                self.render()

    def _dispose(self):
        if self._render_task is not None:
            self._render_task.cancel()
            self._render_task = None
        self.generation = None
        self.plot.children = self.grid.children = ()
        if self.uts:
            self.uts_range_note.value = ''
        for widget in reversed(self._owned):
            close_owned_widget(widget)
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
            x, y = self._apply_display_bounds(common if self.shared_axes.value else entry['ranges'])
            with entry['figure'].batch_update():
                entry['figure'].update_xaxes(range=x, autorange=False)
                entry['figure'].update_yaxes(range=y, autorange=False)
                limit_zoom(entry['figure'])
        self._update_uts_auto_placeholders()
        self._update_uts_range_note()

    def _uts_range_changed(self, _):
        # Reuse the already-computed traces: display changes must not refit.
        for entry in self.entries:
            entry['ranges'] = self._uts_ranges(entry['figure'],
                stress_focus=self.uts_extent.value == 'focus', all_values=self.uts_all_values.value)
        self._update_axes()

    def _update_uts_range_note(self):
        if not self.uts:
            return
        count = 0
        for entry in self.entries:
            figure = entry['figure']
            lo, hi = figure.layout.yaxis.range
            if figure.layout.yaxis.type == 'log':
                lo, hi = 10**lo, 10**hi
            count += any(np.any(np.isfinite(values) & ((values < lo) | (values > hi)))
                         for trace in figure.data if 'derivative' in (trace.name or '').lower()
                         for values in [np.asarray(trace.y, float)])
        self.uts_range_note.value = (
            f'<small>Derivative values extend beyond the displayed Y range in {count} of {len(self.entries)} plots. '
            'Use <b>All values</b> or <b>Axis limits</b> to inspect them. Calculations are unchanged.</small>'
            if count else '')

    @staticmethod
    def _uts_ranges(figure, *, stress_focus=False, all_values=False):
        result = []
        for field, fallback in (('x', [0., 10.]), ('y', [0., 1000.])):
            values = [np.asarray(getattr(trace, field), float) for trace in figure.data]
            values = np.concatenate(values) if values else np.array([])
            values = values[np.isfinite(values)]
            if field == 'y' and stress_focus and not all_values:
                # Keep full strain, but don't let the large early hardening
                # rate flatten the part of the stress curve around necking.
                anchors = [float(v) for trace in figure.data
                           if trace.name in ('Calc UTS', 'Instron UTS')
                           for v in trace.y if np.isfinite(v) and v > 0]
                if not anchors:
                    stress = [float(v) for trace in figure.data if trace.name == 'Raw true stress'
                              for v in trace.y if np.isfinite(v) and v > 0]
                    anchors = [max(stress)] if stress else []
                if anchors:
                    bounds = [.75*min(anchors), 1.27*max(anchors)]
                    result.append(np.log10(bounds).tolist() if figure.layout.yaxis.type == 'log' else bounds)
                    continue
            if field == 'y' and not all_values:
                # A fracture drop over a tiny strain interval can produce a
                # huge derivative. It must not flatten the entire group grid.
                # Cap only its contribution to automatic limits, never data.
                stress = [np.asarray(trace.y, float) for trace in figure.data
                          if 'derivative' not in (trace.name or '').lower()]
                stress = np.concatenate(stress) if stress else np.array([])
                stress = stress[np.isfinite(stress)]
                if len(stress) and np.max(stress) > 0:
                    scale = float(np.max(stress))
                    bounded = [stress]
                    for trace in figure.data:
                        if 'derivative' in (trace.name or '').lower():
                            rate = np.asarray(trace.y, float)
                            bounded.append(np.clip(rate[np.isfinite(rate)], -scale, 5*scale))
                    values = np.concatenate(bounded)
            if field == 'y' and figure.layout.yaxis.type == 'log':
                values = np.log10(values[values > 0])
                fallback = [0., 3.]
            if len(values):
                pad = max(.02, float(np.ptp(values)) * .06)
                result.append([float(values.min()-pad), float(values.max()+pad)])
            else:
                result.append(fallback)
        return result

    @busy('Loading group fits…')
    def render(self):
        if self.uts:
            self.legend.value = self._legend_markup(self._uts_legend())
        self._dispose()
        if self.group.value in self._pending_groups:
            placeholders = [self.w.HTML('<b>' + escape(row['sample']) + '</b><br>'
                + loading_html('Updating fit…'), layout=self.w.Layout(height='300px'))
                for row in self.rows if row['group'] == self.group.value]
            self._owned.extend(placeholders)
            self.grid.children = tuple(placeholders)
            self.plot.children = (self.grid,)
            self.status.value = loading_html('Updating specimen values…')
            return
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
        options = dict(draft=self._draft_settings, extent=self.uts_extent.value,
                       log_y=self.uts_log_y.value, engineering=self.uts_engineering.value,
                       all_values=self.uts_all_values.value) if self.uts else {}
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            calculated, failures = self._calculate(rows, records, options)
            self._mount(rows, calculated, failures, token)
            return
        # One placeholder per pending specimen; other controls remain live.
        placeholders = [self.w.HTML('<b>' + escape(row['sample']) + '</b><br>' +
                       loading_html('Preparing fit…'), layout=self.w.Layout(height='300px')) for row in rows]
        self._owned.extend(placeholders)
        self.grid.children = tuple(placeholders)
        self.plot.children = (self.grid,)
        self.status.value = loading_html('Preparing specimen fits…')
        async def finish():
            try:
                calculated, failures = await loop.run_in_executor(_REVIEW_EXECUTOR, self._calculate, rows, records, options)
                if self.generation != token:
                    return
                self.grid.children = ()
                for placeholder in placeholders:
                    close_owned_widget(placeholder)
                self._owned = [w for w in self._owned if w not in placeholders]
                self._mount(rows, calculated, failures, token)
            except asyncio.CancelledError:
                pass
            except Exception as error:
                if self.generation == token:
                    self._dispose()
                    self.status.value = '<b>Fits unavailable:</b> ' + escape(str(error))
            finally:
                if self.generation == token:
                    self._render_task = None
        self._render_task = loop.create_task(finish())

    def _calculate(self, rows, records, options):
        calculated, failures = [], {}
        for row in rows:
            try:
                record = dict(records[row['id']])
                if self.uts:
                    if options["draft"] is not None:
                        record = {**record, '_uts_processing': options["draft"]}
                    fit = specimen_uts(record, include_curve=True)
                    values = record.get('_review_reference', {}).get('values', {})
                    figure = uts_inspection_figure(record, fit, reported_uts=values.get('uts', np.nan),
                                                   reported_uniform=values.get('uniform', np.nan),
                                                   full_curve=options["extent"] != 'zoom',
                                                   log_y=options["log_y"],
                                                   show_engineering=options["engineering"])
                    ranges = self._uts_ranges(figure, stress_focus=options["extent"] == 'focus',
                                              all_values=options["all_values"])
                    calculation = {'fit': fit, 'figure': figure, 'instron_summary': instron_uts_summary(fit, values),
                                   'properties': {'Fit review required': bool(fit['reason'] or fit.get('review_reasons'))}}
                else:
                    calculation = specimen_calculation(record, record.get('_review_fit_fractions', DEFAULT_FIT_FRACTIONS))
                    ranges = inspection_ranges(calculation, 'yield',
                        reported_ys=record.get('_review_reference', {}).get('values', {}).get('ys', np.nan))
                calculated.append((row, record, calculation, ranges))
            except Exception as error:
                failures[row['id']] = str(error)
        return calculated, failures

    def _mount(self, rows, calculated, failures, token):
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
            title = '<b>' + escape(row['sample']) + '</b>'
            info, review_notice = '', ''
            label, explanation = fit_review_exclusion_label(row, uts=self.uts)
            if label:
                reason = row.get('reason')
                explanation += (f' · {reason}' if isinstance(reason, str) and reason.strip() else '')
                title += (' <span style="display:inline-block;white-space:nowrap;margin-left:4px;'
                         'padding:0 6px;border-radius:9px;font-size:.85em;font-weight:600;'
                         'background:var(--tw-warning-bg,#fff4dc);color:var(--tw-warning-text,#944900)"'
                         ' title="' + escape(explanation, quote=True) + '">' + escape(label) + '</span>')
            content = []
            if row['id'] in by_id:
                _, record, calculation, ranges = by_id[row['id']]
                p = calculation['properties']
                number = lambda value: f'{value:.2f}' if np.isfinite(value) else '—'
                if self.uts:
                    fit = calculation['fit']
                    info += ('<br>Calc UTS unavailable' if fit['reason'] else
                             '<br>Calc UTS ' + number(fit['stress_mpa']) + ' MPa · uniform EL '
                             + number(fit['strain_pct']) + '%')
                    figure = calculation.pop('figure')
                    info += '<br>' + calculation['instron_summary']
                    checks = [fit['reason']] if fit['reason'] else fit.get('review_reasons', [])
                    if checks:
                        label = ('UTS unavailable' if fit['reason'] else 'UTS estimate'
                                 if fit.get('selection_kind', '').endswith('_fallback') else 'Review fit')
                        review_notice = help_html(label, '<br>'.join(escape(check) for check in checks))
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
                        review_notice = help_html('Review fit', escape(sensitivity or p['Notes']))
                    figure = yield_fit_figure(record, calculation, crop_range=crop, reviewed=reviewed)
                x_range, y_range = self._apply_display_bounds(common if self.shared_axes.value else ranges)
                # Serialize the intended initial scales before mounting. Early
                # widget relayout messages can otherwise be lost in Voilà.
                figure.update_layout(width=self._chart_width,
                                     xaxis_range=x_range, yaxis_range=y_range)
                figure = go.FigureWidget(figure)
                self.entries.append({'id': row['id'], 'figure': figure, 'ranges': ranges, 'calculation': calculation})
                content.append(figure)
            else:
                content.append(w.HTML('<b>Fit unavailable:</b> ' + escape(failures[row['id']])))
            heading = w.HTML('<div style="line-height:1.45;overflow-wrap:anywhere">' + title
                + ('<div class="tw-fit-warning">'
                   + review_notice + '</div>' if review_notice else '') + info + '</div>',
                layout=w.Layout(width='100%', min_width='0', min_height='84px', overflow='visible', margin='0'))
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
        self._update_uts_auto_placeholders()
        self._update_uts_range_note()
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
