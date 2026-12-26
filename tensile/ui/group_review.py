"""Lazy measured/aligned curve review. Display controls never change analysis policy."""
from html import escape
from tensile.plotting.colors import group_badge
from tensile.ui.help import help_widget, control_row
from tensile.runtime.widget_lifecycle import close_owned_widget
import uuid
import re
import numpy as np
from tensile.data.selection import specimen_id, DATA_MODES, property_allowed
from tensile.data.specimens import SpecimenTable
from tensile.analysis.properties import specimen_properties, specimen_uts
from tensile.analysis.fracture import fracture_endpoint, endpoint_available, prepared_points
import asyncio
from tensile.runtime.ui_tasks import REVIEW_EXECUTOR
from tensile.ui.activity import busy, loading_html
from tensile.plotting.display import preview_indices
from tensile.plotting.plot_theme import apply_plot_theme, swatch_style


# Short labels belong in the view's key; the exact saved policy stays in hover.
MODE_STYLES = {
    'all': ('', 'solid', 1.),
    'exclude_shape': ('Shape excluded', 'longdashdot', .9),
    'after_uts': ('EL excluded', 'dash', .9),
    'after_yield': ('Post-yield strain excluded', 'dot', .9),
    'no_strain': ('All strain excluded', 'dashdot', .8),
    'exclude': ('Fully excluded', 'longdash', .35),
}
# Fixed screen-pixel patterns shared with the specimen key. Plotly's named
# dash patterns scale with stroke width, so highlighting used to change them.
DASH_PIXELS = {'solid': '', 'dash': '8 4', 'dot': '2 4', 'dashdot': '8 3 2 3', 'longdash': '12 5',
              'longdashdot': '12 4 2 4'}
MARKERS = {'YS': ('circle', 'ys'), 'UTS': ('triangle-up', 'uts'), 'EL': ('x', 'el')}


def review_marker_points(record, axis='strain'):
    """Measured diagnostic landmarks, not reconstructed or policy-masked values.

    EL uses its acquisition row. Yield and UTS use the calculated crossings;
    on the time axis, interpolate the supporting acquisition strain brackets.
    Missing coordinates remain absent, never moved to another measurement.
    """
    p = record.get('_review_properties')
    if p is None:
        p = specimen_properties(record, apply_policy=False)
    acquisition = record.get('_acquisition', {})
    coords = np.asarray(acquisition.get(axis, record['strain_pct'] if axis == 'strain' else []), dtype=float)
    points = {}

    def add(name, x, y):
        if np.isfinite(x) and np.isfinite(y):
            points[name] = (float(x), float(y))

    yield_x, yield_y = p.get('Yield strain (%)', np.nan), p.get('Yield (MPa)', np.nan)
    if axis == 'strain':
        add('YS', yield_x, yield_y)
    elif np.isfinite(yield_x):
        x, _, ids = prepared_points(record)
        right = int(np.searchsorted(x, yield_x))
        if right < len(x) and x[right] == yield_x and 0 <= ids[right] < len(coords):
            add('YS', coords[ids[right]], yield_y)
        elif 0 < right < len(x) and 0 <= ids[right - 1] < ids[right] < len(coords):
            t0, t1 = coords[ids[right - 1]], coords[ids[right]]
            if np.isfinite(t0) and np.isfinite(t1) and t1 >= t0:
                fraction = (yield_x - x[right - 1]) / (x[right] - x[right - 1])
                add('YS', t0 + fraction * (t1 - t0), yield_y)
    uts = specimen_uts(record)
    if axis == 'strain':
        add('UTS', uts['strain_pct'], uts['stress_mpa'])
    elif uts['bracket']:
        left, right = uts['bracket']
        source_x = np.asarray(acquisition.get('strain', []), float)
        if right < len(coords) and right < len(source_x) and np.isfinite(coords[[left, right]]).all():
            when = np.interp(uts['strain_pct'], source_x[[left, right]], coords[[left, right]])
            add('UTS', when, uts['stress_mpa'])
    end = fracture_endpoint(record)
    if endpoint_available(end):
        if axis == 'strain':
            add('EL', end['strain_pct'], end['stress_mpa'])
        elif np.isfinite(end.get('row_before', np.nan)):
            index = int(end['row_before']) - 1
            if 0 <= index < len(coords):
                add('EL', coords[index], end['stress_mpa'])
    return points


class GroupCurveReview:
    def __init__(self, widgets, loader=None, on_selection=None, on_inspect=None, aligned_loader=None):
        self.w, self.loader, self.on_inspect = widgets, loader, on_inspect
        self.aligned_loader = aligned_loader
        self._load_task = None
        self._pending_groups = set()
        self.rows, self.figure = [], None
        self.active, self.dirty, self.syncing = False, True, False
        self.selected, self.generation = None, None
        self._owned, self._legend_buttons, self._marker_data = [], {}, {}
        self._aligned_model, self._contribution_notes = None, {}
        self._marker_preferences = {'measured': dict.fromkeys(MARKERS, True), 'aligned': dict.fromkeys(MARKERS, True)}
        self.view = widgets.ToggleButtons(description='View:',
            options=[('Measured', 'measured'), ('Landmark-aligned', 'aligned')],
            disabled=aligned_loader is None, style={'button_width': 'auto'})
        self.view.add_class('tw-group-view-switch')
        self.view.tooltips = ['Recorded specimen curves, before landmark alignment.',
            'Specimen shapes scaled to shared group landmarks; these show contributions to the average, not measured curves.']
        self.group_badge = widgets.HTML()
        self.group = widgets.Dropdown(description='Group:', layout=widgets.Layout(width='350px'))
        self.axis = widgets.Dropdown(description='X axis:', options=[('Recorded strain (%)', 'strain'), ('Time (s)', 'time')],
                                     layout=widgets.Layout(width='260px'))
        self.show_excluded = widgets.Checkbox(value=True, description='Show fully excluded specimens', indent=False)
        self.show_excluded.tooltip = 'Display only. Exclusions are changed with Data use in the table below.'
        self.markers = {name: widgets.Checkbox(value=True, description=label, indent=False,
                        tooltip='Show or hide the ' + name + ' markers. This does not change analysis contributions.',
                        layout=widgets.Layout(width='auto'))
                        for name, label in [('YS', '○ YS'), ('UTS', '△ UTS'), ('EL', '× EL')]}
        self.inspect = widgets.Button(description='Inspect highlighted specimen', icon='search', disabled=True,
                                      tooltip='Open calculation details and manual fit or failure controls for the highlighted curve.',
                                      layout=widgets.Layout(width='auto'))
        self.group.tooltip = 'Review the specimen curves in one sample group at a time.'
        self.axis.tooltip = 'Compare strain curves, or use time to inspect acquisition and tracking behaviour.'
        self.status = widgets.HTML()
        self.notice = widgets.HTML()
        self.marker_heading = widgets.HTML('<b>Markers:</b>')
        self.plot = widgets.VBox(layout=widgets.Layout(width='100%', min_width='0'))
        self.legend = widgets.GridBox(layout=widgets.Layout(width='100%', min_width='0', grid_gap='3px 14px',
            grid_template_columns='repeat(auto-fit, minmax(min(100%, 260px), 1fr))'))
        self.table = SpecimenTable(on_selection=on_selection, on_inspect=self.select, highlight_enabled=True,
                                   layout=widgets.Layout(width='100%'))
        from tensile.ui.plot_picker import review_selector_css
        review_help = help_widget(widgets, 'Curve review and markers', '<p>Click a curve or specimen name to highlight it, not exclude it. '
                         'Use <b>Data use</b> in the table below to change analysis contributions. '
                         'Line styles and labels show exclusions.</p>'
                         '<p>'
                         'Dense curves show every Nth reading, retaining endpoints and missing-data gaps. '
                         'Open the specimen inspector for full-resolution detail. '
                         'Curves include AVE glitches and unloading; fully excluded curves are faint. '
                         'Markers show measured Calc values (including manual overrides), not reconstruction or Instron. '
                         'Hollow markers identify excluded properties; hover for the mode. Unavailable markers are omitted. '
                         '“Broke outside dots” assumes strain was reliable through UTS. '
                         'The Measured view does not require fracture detection or reconstruction.</p>'
                         '<p>Landmark-aligned shows synthetic shape contributions using the current analysis’s settings. '
                         'Each section is mapped to the group’s landmark strains and receives the same stress adjustment '
                         'as the mean shape. The coloured curves average to the thick line; individual curves do not '
                         'have to pass through the group-mean stresses. Stage boundaries are not bridged if that adjustment '
                         'creates a discontinuity in an individual contribution. Group-mean markers default to on. '
                         'Property-only and fully excluded specimens remain listed without an aligned curve. '
                         'Gauge reconstruction, when enabled for this group, is applied before alignment.</p>')
        self.ui = widgets.VBox([
            widgets.HTML(review_selector_css(), layout=widgets.Layout(height='0', margin='0')),
            control_row(widgets, [self.view, review_help]),
            widgets.HBox([self.group, self.axis, self.show_excluded], layout=widgets.Layout(flex_flow='row wrap')),
            widgets.HBox([self.marker_heading, *self.markers.values()],
                         layout=widgets.Layout(flex_flow='row wrap', align_items='center', grid_gap='12px')),
            self.group_badge, self.notice, self.status, widgets.HTML('<b>Specimens · click to highlight</b>'),
            self.legend, self.plot, self.inspect, self.table], layout=widgets.Layout(width='100%', min_width='0'))
        for control in (self.group, self.axis, self.show_excluded):
            control.observe(self._changed, names='value')
        self.view.observe(self._view_changed, names='value')
        for control in self.markers.values():
            control.observe(lambda _: self._update_markers(), names='value')
        self.inspect.on_click(lambda _: self.on_inspect(self.selected) if self.selected and self.on_inspect else None)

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
            old = self.group.value
            groups = list(dict.fromkeys(r['group'] for r in rows))
            nicknames = {row['group']: row.get('group_nickname') for row in rows}
            labels = [nicknames.get(group) or group for group in groups]
            self.group.options = [(f'{label} · {group}' if labels.count(label) > 1 else label, group)
                                  for label, group in zip(labels, groups)]
            self.group.value = old if old in groups else groups[0] if groups else None
        finally:
            self.syncing = False
        self._sync_group_badge()
        self.dirty = True
        self.generation = None  # invalidate callbacks from the old figure immediately
        self.table.context = uuid.uuid4().hex
        self.table.rows = []
        self.table.highlighted_id = ''
        self.inspect.disabled = True
        if self.active:
            self.render()

    def set_active(self, value):
        self.active = value
        if value and self.dirty:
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

    def _view_changed(self, change):
        self._marker_preferences[change['old']] = {name: control.value for name, control in self.markers.items()}
        self.syncing = True
        try:
            aligned = change['new'] == 'aligned'
            self.axis.disabled = aligned  # preserve the measured time/strain choice
            self.marker_heading.value = '<b>Group-mean markers:</b>' if aligned else '<b>Markers:</b>'
            self.show_excluded.description = 'List fully excluded specimens' if aligned else 'Show fully excluded specimens'
            for name, control in self.markers.items():
                control.value = self._marker_preferences[change['new']][name]
        finally:
            self.syncing = False
        self._changed(None)

    def clear(self):
        self.set_rows([])
        self._dispose()
        self.table.rows = []
        self.table.context = uuid.uuid4().hex
        self.selected = None
        self.table.highlighted_id = ''
        self.inspect.disabled = True
        self.notice.value = ''

    def _dispose(self):
        if self._load_task is not None:
            self._load_task.cancel()
            self._load_task = None
        self.plot.children = ()
        self.legend.children = ()
        for widget in reversed(self._owned):
            close_owned_widget(widget)
        self._owned, self._legend_buttons, self._marker_data = [], {}, {}
        self._aligned_model, self._contribution_notes = None, {}
        if self.figure is not None:
            close_owned_widget(self.figure)
            self.figure = None

    def select(self, ident):
        if ident not in {r['id'] for r in self.rows if r['group'] == self.group.value}:
            return
        self.selected = ident
        self.table.highlighted_id = ident
        self.inspect.disabled = False
        row = next(r for r in self.rows if r['id'] == ident)
        mode = row.get('mode', 'all' if row['included'] else 'exclude')
        self.status.value = ('<b>Highlighted:</b> ' + escape(row['sample']) + ' · ' + escape(row.get('csv_filename', ident))
                            + ' · <b>' + escape(DATA_MODES[mode]) + '</b>')
        if ident in self._contribution_notes:
            self.status.value += ' · ' + escape(self._contribution_notes[ident])
        for key, button in self._legend_buttons.items():
            if key == ident:
                button.add_class('tw-review-highlighted')
            else:
                button.remove_class('tw-review-highlighted')
        if self.figure is not None:
            with self.figure.batch_update():
                for trace in self.figure.data:
                    if trace.meta.get('kind') == 'curve':
                        trace.line.width = 3.5 if trace.meta['id'] == ident else 1.3

    def _legend_entry(self, row, color, mode, token, *, has_curve=True):
        short, dash, _ = MODE_STYLES[mode]
        label = row['sample'] + (' · ' + short if short else '')
        if row['id'] in self._contribution_notes:
            label += ' · ' + self._contribution_notes[row['id']]
        button = self.w.Button(description=label,
            tooltip=DATA_MODES[mode] + '. Click to highlight, not exclude. Use Data use below for exclusions.',
            layout=self.w.Layout(width='100%', min_width='0', height='auto', min_height='28px'))
        scope = 'tw-review-key-' + token
        button.add_class(scope)
        button.add_class('tw-review-key')
        if row['id'] == self.selected:
            button.add_class('tw-review-highlighted')
        css = self.w.HTML('<style>.' + scope + '{white-space:normal!important;line-height:1.25!important;'
                         'text-align:left;text-overflow:clip;background:transparent;border:1px solid transparent;'
                         'box-shadow:none;padding:3px 5px;color:var(--tw-control-text,inherit);}.' + scope +
                         ':hover{background:var(--tw-surface-alt,#eef3f8);}.' + scope +
                         '.tw-review-highlighted{font-weight:600;background:var(--tw-selected-bg,#e8f0f8);'
                         'border-color:var(--tw-control-border,#b9cede);}</style>',
                         layout=self.w.Layout(height='0px', width='0px', overflow='hidden'))
        swatch = self.w.HTML(('<svg class="tw-plot-swatch" width="30" height="16" aria-hidden="true" '
            f'style="{swatch_style(color)};background:var(--tw-panel-bg,#fff);border-radius:2px"><line x1="0" x2="30" y1="8" y2="8" '
            f'stroke="currentColor" stroke-width="3" stroke-dasharray="{DASH_PIXELS[dash]}"/></svg>') if has_curve else '',
            layout=self.w.Layout(width='32px', flex='0 0 32px'))
        def clicked(_):
            if token == self.generation:
                self.select(row['id'])
        button.on_click(clicked)
        entry = self.w.HBox([css, swatch, button], layout=self.w.Layout(align_items='center', min_width='0'))
        self._owned.extend([button, css, swatch, entry])
        self._legend_buttons[row['id']] = button
        return entry

    def _bind_click(self, trace, ident, token):
        def clicked(trace, points, state):
            if token == self.generation and points.point_inds:
                self.select(ident)
        trace.on_click(clicked)

    def _marker_traces(self):
        import plotly.graph_objects as go
        if self.view.value == 'aligned':
            for point in (self._aligned_model or {}).get('point_statistics', []):
                name = {'yield': 'YS', 'UTS': 'UTS', 'failure': 'EL'}[point['name']]
                if self.markers[name].value:
                    yield go.Scatter(x=[point['x']], y=[point['y']], mode='markers', name='Mean ' + name,
                        customdata=[[point.get('x_n'), point.get('y_n')]],
                        showlegend=False, meta={'kind': 'mean_marker', 'property': name},
                        marker={'symbol': MARKERS[name][0], 'size': 11, 'color': 'black'},
                        hovertemplate='Group mean ' + name + '<br>Aligned strain: %{x:.3f}%'
                            '<br>Stress: %{y:.2f} MPa<br>Strain n=%{customdata[0]}'
                            '<br>Stress n=%{customdata[1]}<extra></extra>')
            return
        if not any(control.value for control in self.markers.values()):
            return
        for ident, entry in self._marker_data.items():
            row, color, mode = entry['row'], entry['color'], entry['mode']
            if entry.get('points') is None:
                entry['points'] = review_marker_points(entry['record'], self.axis.value)
            for name, (x, y) in entry['points'].items():
                if not self.markers[name].value:
                    continue
                symbol, field = MARKERS[name]
                eligible = property_allowed(mode, field)
                caption = escape(row['sample'] + ' · ' + name)
                yield go.Scatter(x=[x], y=[y], mode='markers', name=caption,
                    showlegend=False, visible=True,
                    meta={'id': ident, 'kind': 'marker', 'property': name, 'eligible': eligible},
                    marker={'symbol': symbol if eligible else symbol + '-open', 'size': 10,
                            'color': color, 'line': {'width': 1.6, 'color': color}},
                    hovertemplate=caption + '<br>' + escape(DATA_MODES[mode]) +
                        ('<br>Excluded from analysis' if not eligible else '') +
                        ('<br>Strain: %{x:.3f}%' if self.axis.value == 'strain' else '<br>Time: %{x:.3f} s') +
                        '<br>Stress: %{y:.2f} MPa<extra></extra>')

    def _update_markers(self):
        if self.figure is None or self.generation is None or self.syncing:
            return
        # Keep the same figure and line traces: marker toggles must not reset
        # zoom or change specimen visibility or analysis settings.
        with self.figure.batch_update():
            self.figure.data = tuple(t for t in self.figure.data if t.meta.get('kind') not in ('marker', 'mean_marker'))
            for trace in self._marker_traces():
                self.figure.add_trace(trace)
                if trace.meta.get('id'):
                    self._bind_click(self.figure.data[-1], trace.meta['id'], self.generation)
        apply_plot_theme(self.figure, getattr(self.figure, '_tw_theme', 'light'))

    def _mount_figure(self, figure, legend, token, x_title, y_title):
        import plotly.graph_objects as go
        figure.update_layout(template='plotly_white', height=480, autosize=True,
            margin={'l': 65, 'r': 20, 't': 15, 'b': 65}, hovermode='closest', dragmode='zoom',
            showlegend=False, uirevision=token, xaxis={'automargin': True}, yaxis={'automargin': True},
            xaxis_title=x_title, yaxis_title=y_title)
        figure.add_traces(list(self._marker_traces()))
        figure = go.FigureWidget(figure)
        self.figure = figure
        for trace in figure.data:
            if trace.meta.get('id'):
                self._bind_click(trace, trace.meta['id'], token)
        from tensile.plotting.plotly import width_probe
        def resize(width):
            if token == self.generation and self.figure is figure:
                figure.update_layout(width=max(200, int(width)), autosize=False)
        self.plot.add_class('tw-plot-theme-host')
        probe = width_probe(resize, on_theme=lambda theme: apply_plot_theme(figure, theme), charts=(figure,))
        self._owned.append(probe)
        self.legend.children = tuple(legend)
        self.plot.children = (probe, figure)
        self.select(self.selected)

    def _render_aligned(self, rows, token, payload=None):
        import plotly.graph_objects as go
        from plotly.colors import qualitative
        try:
            if payload is None:
                payload = self.aligned_loader(self.group.value) if self.aligned_loader else {}
        except ValueError as error:
            payload = {'diagnostic': str(error)}
        model = self._aligned_model = payload.get('model')
        components = {item['specimen_id']: item for item in (model or {}).get('contributions', [])}
        figure, legend = go.Figure(), []
        for index, row in enumerate(rows):
            mode = row.get('mode', 'all' if row['included'] else 'exclude')
            if mode == 'exclude' and not self.show_excluded.value:
                continue
            component = components.get(row['id'])
            color = qualitative.Dark24[index % len(qualitative.Dark24)]
            if component is None:
                self._contribution_notes[row['id']] = (
                    'No contribution' if mode == 'exclude' else
                    'Properties only; no aligned curve' if mode != 'all' else 'Aligned curve unavailable')
            else:
                figure.add_trace(go.Scatter(x=component['x'], y=component['y'], mode='lines',
                    name=row['sample'], connectgaps=False, showlegend=False, visible=True,
                    line={'color': color, 'width': 3.5 if row['id'] == self.selected else 1.3},
                    meta={'id': row['id'], 'kind': 'curve', 'mode': mode, 'basis': 'aligned'},
                    hovertemplate=escape(row['sample']) + ' · aligned contribution'
                        '<br>Aligned strain: %{x:.3f}%<br>Aligned stress: %{y:.2f} MPa<extra></extra>'))
            legend.append(self._legend_entry(row, color, mode, token, has_curve=component is not None))
        if not model:
            self.notice.value = '<b>Landmark alignment unavailable:</b> ' + escape(payload.get('diagnostic') or 'No eligible curve shapes.')
            self.legend.children = tuple(legend)
            self.select(self.selected)
            return
        figure.add_trace(go.Scatter(x=model['x'], y=model['y'], mode='lines', name='Landmark average',
            line={'color': 'black', 'width': 4}, showlegend=False, meta={'kind': 'mean'},
            hovertemplate='Landmark average<br>Aligned strain: %{x:.3f}%<br>Stress: %{y:.2f} MPa<extra></extra>'))
        counts = model['property_counts']
        self.notice.value = ('<b>Thick line: landmark average.</b> Coloured lines: synthetic shape contributions, not measured curves. '
            f"<b>{model['shape_n']} shapes</b> · YS n={counts['Yield (MPa)']} · UTS n={counts['UTS (MPa)']} · "
            f"EL n={counts['Failure elongation (%)']}. Basis: " + escape(payload.get('basis', 'Calc')) + '.')
        self._mount_figure(figure, legend, token, 'Landmark-aligned engineering strain (%)', 'Aligned engineering stress (MPa)')

    @busy('Loading sample-group curves…')
    def render(self):
        self._dispose()
        self.dirty = False
        token = self.generation = uuid.uuid4().hex
        # Use the displayed/operator specimen name, not the CSV export-row name.
        # Natural ordering keeps specimen 2 before specimen 10; stable sorting
        # preserves source order for duplicate names and equivalent zero padding.
        rows = sorted((r for r in self.rows if r['group'] == self.group.value),
                      key=lambda r: tuple(int(part) if part.isdecimal() else part.casefold()
                                          for part in re.split(r'(\d+)', str(r['sample']))))
        self.table.columns = ['Checks']
        self.table.column_groups = [{'label': 'Checks', 'span': 1}]
        self.table.context = token
        self.table.rows = [{**r, 'values': r['values'][:1], 'excluded_values': []} for r in rows]
        self.status.value = ''
        self.notice.value = ''
        if not rows or self.loader is None:
            self.inspect.disabled = True
            return
        if self.group.value in self._pending_groups:
            self.dirty = True
            placeholder = self.w.HTML(loading_html('Updating group curves…'),
                                      layout=self.w.Layout(height='480px'))
            self._owned.append(placeholder)
            self.plot.children = (placeholder,)
            return
        aligned = self.view.value == 'aligned'
        loader = self.aligned_loader if aligned else self.loader
        group = self.group.value
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            try:
                self._mount_loaded(rows, token, loader(group), aligned)
            except Exception as error:
                self.status.value = '<b>Curve review unavailable:</b> ' + escape(str(error))
            return
        placeholder = self.w.HTML(loading_html('Preparing group curves…'),
                                  layout=self.w.Layout(height='480px'))
        self._owned.append(placeholder)
        self.plot.children = (placeholder,)
        async def finish():
            try:
                payload = await loop.run_in_executor(REVIEW_EXECUTOR, loader, group)
                if self.generation != token:
                    return
                self.plot.children = ()
                close_owned_widget(placeholder)
                self._owned.remove(placeholder)
                self._mount_loaded(rows, token, payload, aligned)
            except asyncio.CancelledError:
                pass
            except Exception as error:
                if self.generation == token:
                    self._dispose()
                    self.status.value = '<b>Curve review unavailable:</b> ' + escape(str(error))
            finally:
                if self.generation == token:
                    self._load_task = None
        self._load_task = loop.create_task(finish())

    def _mount_loaded(self, rows, token, payload, aligned):
        import plotly.graph_objects as go
        from plotly.colors import qualitative
        try:
            if self.selected not in {r['id'] for r in rows}:
                self.selected = rows[0]['id']
            if aligned:
                self._render_aligned(rows, token, payload)
                return
            records = {specimen_id(r): r for r in payload}
            # Serialize a complete initial figure. Updating an empty widget
            # before its front end mounts can lose the initial add/restyle
            # messages in Voilà and leave an empty or incorrectly sized plot.
            figure = go.Figure()
            legend = []
            for index, row in enumerate(rows):
                record = records.get(row['id'])
                if record is None or (not row['included'] and not self.show_excluded.value):
                    continue
                acquisition = record.get('_acquisition', {})
                stress = np.asarray(acquisition.get('stress', record['stress_mpa']), dtype=float)
                key = 'strain' if self.axis.value == 'strain' else 'time'
                x = np.asarray(acquisition.get(key, record['strain_pct'] if key == 'strain' else np.full(len(stress), np.nan)), dtype=float)
                # Do not sort, trim, smooth or bridge invalid readings.
                valid = np.isfinite(x) & np.isfinite(stress)
                x, y = np.where(valid, x, np.nan), np.where(valid, stress, np.nan)
                color = qualitative.Dark24[index % len(qualitative.Dark24)]
                mode = row.get('mode', 'all' if row['included'] else 'exclude')
                _, dash, opacity = MODE_STYLES[mode]
                # Use a simple display subset; markers and analysis still use
                # the complete record. SVG strokes keep dash spacing stable.
                ids = preview_indices(x, y)
                figure.add_trace(go.Scatter(x=x[ids], y=y[ids], mode='lines', name=row['sample'], connectgaps=False,
                    opacity=opacity, visible=True, showlegend=False,
                    line={'color': color, 'width': 3.5 if row['id'] == self.selected else 1.3,
                          'dash': DASH_PIXELS[dash] or 'solid', 'simplify': True, 'shape': 'linear'},
                    meta={'id': row['id'], 'kind': 'curve', 'mode': mode},
                    hovertemplate=escape(row['sample']) + '<br>' + escape(DATA_MODES[mode]) +
                        ('<br>Strain: %{x:.3f}%' if key == 'strain' else '<br>Time: %{x:.3f} s') +
                        '<br>Stress: %{y:.2f} MPa<extra></extra>'))
                legend.append(self._legend_entry(row, color, mode, token))
                self._marker_data[row['id']] = {'row': row, 'record': record, 'color': color, 'mode': mode}
            self._mount_figure(figure, legend, token,
                'Recorded engineering strain (%)' if self.axis.value == 'strain' else 'Recorded time (s)',
                'Engineering stress (MPa)')
        except Exception as error:
            self.status.value = '<b>Curve review unavailable:</b> ' + escape(str(error))
