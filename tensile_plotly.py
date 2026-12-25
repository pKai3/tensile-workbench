"""Plotly view of already-calculated Matplotlib artists; no analysis or file I/O."""
from html import escape
from pathlib import Path
from tensile_help import help_widget, control_row
import textwrap
import numpy as np
from matplotlib.colors import to_hex
from matplotlib.container import ErrorbarContainer, BarContainer
from tensile_display import preview_indices
from tensile_plot_theme import apply_plot_theme, dark_color, DARK_BACKGROUND
from tensile_considere import DETAIL_INK, detail_bounds, inset_geometry
from tensile_popup import SettingsPopup
from tensile_plot_gallery import GalleryGroups, plot_entry_heading, plot_entry_status, plot_entry_warning


def limit_zoom(figure, ranges=None):
    """Set native Plotly pan/zoom bounds from a deliberate full-view range."""
    with figure.batch_update():
        for name in figure.layout:
            if not (name.startswith('xaxis') or name.startswith('yaxis')):
                continue
            axis = figure.layout[name]
            values = ranges.get(name) if ranges is not None else axis.range
            if values is not None and len(values) == 2:
                try:
                    low, high = sorted(map(float, values))
                except (ValueError, TypeError):
                    continue
                if np.isfinite([low, high]).all() and low < high and axis.type != 'log':
                    axis.minallowed, axis.maxallowed = low, high


def width_probe(on_resize, *, on_theme=None, on_viewport=None, on_paint=None,
                trace_styles=(), charts=()):
    """Sync browser size/appearance to display-only callbacks, never calculations."""
    import anywidget
    import traitlets
    for chart in charts:
        limit_zoom(chart)
        chart.add_class('tw-themed-plot')
    class WidthProbe(anywidget.AnyWidget):
        pixels = traitlets.Int(0).tag(sync=True)
        viewport_height = traitlets.Int(0).tag(sync=True)
        theme = traitlets.Enum(['light', 'dark'], default_value='light').tag(sync=True)
        trace_styles = traitlets.List(traitlets.Dict(), default_value=[]).tag(sync=True)
        _css = '.tw-themed-plot .hoverlayer, .tw-themed-plot .hoverlayer * {pointer-events:none !important;}'
        _esm = (Path(__file__).resolve().parent / 'web/static/tensile-plot-hover.js').read_text(encoding='utf-8') + """
        export default {render({model, el}) {
          el.style.height = '0px'; el.style.overflow = 'hidden';
          el.style.width = '100%';
          // render may run before attachment, so observe this element itself.
          const target = el;
          let frame, chartInset=0;
          const measure = () => {
            cancelAnimationFrame(frame);
            frame = requestAnimationFrame(() => {
              const host=target.closest('.tw-plot-theme-host');
              // Plotly's widget wrapper can be slightly wider than its chart.
              // Measure that excess once and reserve it on later resizes.
              if(host?.clientWidth && host.scrollWidth > host.clientWidth + 1)
                chartInset=Math.max(chartInset, Math.min(32, Math.ceil(host.scrollWidth-host.clientWidth)+2));
              const width = Math.floor(Math.min(target.getBoundingClientRect().width,
                host?.clientWidth || Infinity) - chartInset);
              const height = Math.floor(globalThis.innerHeight || 0);
              let changed = false;
              if (width > 150 && width !== model.get('pixels')) {
                model.set('pixels', width); changed = true;
              }
              if (height > 0 && height !== model.get('viewport_height')) {
                model.set('viewport_height', height); changed = true;
              }
              if (changed) model.save_changes();
            });
          };
          const observer = new ResizeObserver(measure);
          observer.observe(target); measure();
          globalThis.addEventListener?.('resize', measure);
          let fallback, paint, drawing, revealUnmatched=false;
          const bounded = new WeakSet();
          const hoverListeners = new Map();
          const paintedThemes = new WeakMap();
          const recoloring = new WeakSet();
          const plots = () => el.closest('.tw-plot-theme-host')?.querySelectorAll('.tw-themed-plot') || [];
          const colorAt = (trace, path) => path.split('.').reduce((value, part) => value?.[part], trace);
          const sameColor = (actual, expected) =>
            JSON.stringify(actual)?.toLowerCase() === JSON.stringify(expected)?.toLowerCase();
          const correctColors = graph => {
            const expected=model.get('trace_styles') || [];
            if(!expected.length) return true;
            if(!graph?._fullData) return false;
            const edits=new Map();
            expected.forEach((styles, index) => {
              for(const [path, value] of Object.entries(styles)) {
                if(sameColor(colorAt(graph._fullData[index], path), value)) continue;
                if(!edits.has(path)) edits.set(path, {indexes:[], values:[]});
                const edit=edits.get(path); edit.indexes.push(index); edit.values.push(value);
              }
            });
            if(!edits.size) return true;
            if(!recoloring.has(graph) && globalThis.Plotly?.restyle) {
              recoloring.add(graph);
              (async () => {
                for(const [path, edit] of edits)
                  await globalThis.Plotly.restyle(graph, {[path]:edit.values}, edit.indexes);
              })().catch(() => {}).finally(() => {
                recoloring.delete(graph);
                painted();
              });
            }
            return false;
          };
          const painted = () => {
            const theme=document.documentElement.dataset.twTheme === 'dark' ? 'dark' : 'light';
            plots().forEach((plot, index) => {
              // Autoranged plots have their full bounds only after the first draw.
              const graph=plot.matches('.js-plotly-plot') ? plot : plot.querySelector('.js-plotly-plot');
              if(graph?._fullLayout && !hoverListeners.has(graph))
                hoverListeners.set(graph,watchPlotHover(graph));
              if(graph?._fullLayout && !bounded.has(graph)) {
                const axes={};
                for(const [name, axis] of Object.entries(graph._fullLayout)) {
                  if(/^([xy])axis[0-9]*$/.test(name) && axis.range?.length === 2 &&
                     axis.range.every(Number.isFinite) && axis.minallowed == null && axis.maxallowed == null)
                    axes[name]=axis.range.slice();
                }
                bounded.add(graph);
                if(Object.keys(axes).length) model.send({action:'zoom_bounds', index, axes});
              }
              if(graph?._fullLayout && paintedThemes.get(graph) !== theme) {
                paintedThemes.set(graph, theme);
                model.send({action:'plot_painted', index});
              }
              const colorsReady=correctColors(graph);
              if(colorsReady || revealUnmatched) plot.classList.add('tw-colors-ready');
              else plot.classList.remove('tw-colors-ready');
              const svg=plot.querySelector('.main-svg');
              const background=svg && getComputedStyle(svg).backgroundColor;
              const expected=theme === 'dark' ? 'rgb(18, 28, 40)' : 'rgb(255, 255, 255)';
              if(background === expected) {
                plot.classList.remove('tw-theme-light','tw-theme-dark');
                plot.classList.add('tw-theme-' + theme);
              }
            });
            const host=el.closest('.tw-plot-theme-host');
            if(host?.clientWidth && host.scrollWidth > host.clientWidth + 1) measure();
          };
          const watchPaint = () => {
            const host=el.closest('.tw-plot-theme-host');
            if(!el.isConnected || !host) {paint=requestAnimationFrame(watchPaint); return;}
            drawing=new MutationObserver(() => {
              cancelAnimationFrame(paint); paint=requestAnimationFrame(painted);
            });
            drawing.observe(host,{subtree:true,childList:true,attributes:true,attributeFilter:['style']});
            painted();
          };
          const appearance = () => {
            const theme = document.documentElement.dataset.twTheme === 'dark' ? 'dark' : 'light';
            revealUnmatched=false;
            clearTimeout(fallback); cancelAnimationFrame(paint); drawing?.disconnect();
            plots().forEach(plot => plot.classList.remove('tw-theme-fallback','tw-theme-light','tw-theme-dark','tw-colors-ready'));
            watchPaint();
            fallback = setTimeout(() => {
              cancelAnimationFrame(paint); revealUnmatched=true; painted();
              plots().forEach(plot => {
                if(!plot.classList.contains('tw-theme-' + theme)) plot.classList.add('tw-theme-fallback');
              });
            }, 5000);
            if(theme !== model.get('theme')) {model.set('theme',theme); model.save_changes();}
          };
          const themes = new MutationObserver(appearance);
          themes.observe(document.documentElement,{attributes:true,attributeFilter:['data-tw-theme']});
          model.on?.('change:trace_styles', painted);
          appearance();
          return () => {hoverListeners.forEach(cleanup => cleanup()); hoverListeners.clear(); observer.disconnect(); themes.disconnect(); drawing?.disconnect(); model.off?.('change:trace_styles', painted); cancelAnimationFrame(frame); cancelAnimationFrame(paint); clearTimeout(fallback); globalThis.removeEventListener?.('resize',measure);};
        }};
        """
    probe = WidthProbe(trace_styles=list(trace_styles))
    def probe_message(_, content, buffers):
        index = content.get('index')
        if not (isinstance(index, int) and 0 <= index < len(charts)):
            return
        if content.get('action') == 'plot_painted':
            if on_paint is not None:
                on_paint(charts[index])
        elif content.get('action') == 'zoom_bounds':
            chart = charts[index]
            # A delayed first paint must not overwrite a newly selected detail view.
            ranges = {name: values for name, values in content.get('axes', {}).items()
                      if name in chart.layout and chart.layout[name].minallowed is None
                      and chart.layout[name].maxallowed is None}
            if ranges:
                limit_zoom(chart, ranges)
    probe.on_msg(probe_message)
    probe.observe(lambda change: on_resize(change['new']) if change['new'] > 150 else None, names='pixels')
    if on_viewport is not None:
        probe.observe(lambda change: on_viewport(change['new']), names='viewport_height')
    if on_theme is not None:
        probe.observe(lambda change: on_theme(change['new']), names='theme')
    return probe


def visibility_probe(on_visible):
    """Create a chart only when its gallery card approaches the viewport."""
    import anywidget
    import traitlets
    class VisibilityProbe(anywidget.AnyWidget):
        visible = traitlets.Bool(False).tag(sync=True)
        _esm = """
        export default {render({model, el}) {
          el.style.height='1px'; el.style.minHeight='1px'; el.style.margin='0'; el.style.width='100%';
          let observer, frame, done=false, target;
          const stop = () => {
            observer?.disconnect(); cancelAnimationFrame(frame);
            window.removeEventListener('scroll', schedule, true);
            window.removeEventListener('resize', schedule);
          };
          const reveal = () => {
            if(done) return;
            done=true; stop();
            model.set('visible',true); model.save_changes();
          };
          const nearby = () => {
            const rect=target.getBoundingClientRect();
            if(rect.width > 0 && rect.height > 0 && rect.top < window.innerHeight + 1000 && rect.bottom > -1000) reveal();
          };
          const schedule = () => {cancelAnimationFrame(frame); frame=requestAnimationFrame(nearby);};
          const attach = () => {
            // Observe the entire reserved chart area. A one-pixel sentinel can
            // be missed when scrolling/jumping into the middle of a tall card.
            target=el.closest('.tw-lazy-plot');
            if(!el.isConnected || !target) {frame=requestAnimationFrame(attach); return;}
            if(typeof IntersectionObserver === 'undefined') {reveal(); return;}
            observer=new IntersectionObserver(entries => {
              if(entries.some(entry => entry.isIntersecting)) reveal();
            }, {rootMargin:'1000px 0px'});
            observer.observe(target);
            // Widget scroll containers can clip IntersectionObserver's margin.
            // This throttled viewport check also covers those nested scrollers.
            window.addEventListener('scroll', schedule, true);
            window.addEventListener('resize', schedule);
            nearby();
          };
          attach();
          return () => {done=true; stop();};
        }};
        """
    probe = VisibilityProbe()
    probe.observe(lambda change: on_visible() if change['new'] else None, names='visible')
    return probe


def plain(text):
    return str(text).replace(r'$\Theta$', 'Θ').replace('$', '')


def wrapped(text, width=75):
    return '<br>'.join(escape(part) for line in plain(text).splitlines()
                      for part in (textwrap.wrap(line, width) or ['']))


def resize_chart(chart, width, *, focused=False, viewport_height=None):
    """Reserve actual pixel space for the axes and every wrapped legend row."""
    width = max(200, int(width))
    right_axis = 'yaxis2' in chart.layout and chart.layout.yaxis2.overlaying == 'y'
    side_by_side = (chart.layout.meta or {}).get('considere_side_by_side', False)
    left, right, top = 85, (85 if right_axis else 25), (42 if side_by_side else 20)
    plot_height = 500 if focused else max(260, int(width * 2 / 3) - 85)
    legend_columns = 2 if width - left - right >= 240 else 1
    label_columns = max(4, int(((width - left - right) / legend_columns - 55) / 6.5))
    legend_rows = []
    categories = (chart.layout.meta or {}).get('category_labels')
    single_line = (chart.layout.meta or {}).get('considere_group_legend', False)
    legend_font, legend_x, legend_pixels = 12, 0, 0
    if single_line:
        from matplotlib.textpath import TextPath
        labels = [' '.join(trace.meta['legend_label'].splitlines()) for trace in chart.data if trace.showlegend]
        legend_columns = max(1, (len(labels) + 1) // 2)
        longest = max((TextPath((0, 0), label, size=1).get_extents().width for label in labels), default=0)
        legend_pixels = (width - right - 10) / legend_columns - 10
        single_line = width >= 540 and longest * legend_font + 40 <= legend_pixels
        if single_line:
            legend_x = (10 - left) / (width - left - right)
        else:
            legend_columns = 1 if width - left - right < 240 else 2
            label_columns = max(4, int(((width - left - right) / legend_columns - 55) / 6.5))
    axis_footer = 76
    with chart.batch_update():
        if categories is not None:
            # Reflow category labels when a card is resized or enlarged, not
            # just when the numerical figure is first rendered.
            slot = max(1, (width - left - right) / max(1, len(categories)))
            columns = max(1, min(22, int(slot * .85 / 6.5)))
            labels = [wrapped(label, columns) for label in categories]
            axis_footer = 60 + 14 * max((label.count('<br>') + 1 for label in labels), default=1)
            chart.update_xaxes(ticktext=labels, tickangle=0)
        for trace in sorted(chart.data, key=lambda trace: trace.legendrank if trace.legendrank is not None else 1000):
            if trace.showlegend:
                label = trace.meta['legend_label']
                display_label = escape(' '.join(label.splitlines())) if single_line else wrapped(label, label_columns)
                trace.name = display_label
                # FigureWidget batches assignments until the context exits.
                legend_rows.append(18 * (display_label.count('<br>') + 1) + 8)
        legend_height = sum(max(legend_rows[start:start + legend_columns])
                            for start in range(0, len(legend_rows), legend_columns))
        bottom = axis_footer + legend_height + 14
        if focused and viewport_height:
            # Leave room for the popup header, plot selector, title and caption.
            available = int(viewport_height * .9) - 180
            plot_height = max(160, min(plot_height, available - top - bottom))
        chart.update_layout(width=width, height=plot_height + top + bottom,
            margin=dict(l=left, r=right, t=top, b=bottom),
            legend=dict(y=-axis_footer / plot_height, orientation='h',
                        x=legend_x, font=dict(size=legend_font),
                        entrywidth=legend_pixels if single_line else 1 / legend_columns,
                        entrywidthmode='pixels' if single_line else 'fraction',
                        traceorder='normal', tracegroupgap=0))
        if hasattr(chart.layout.legend, 'maxheight'):
            chart.layout.legend.maxheight = max(30, legend_height + 10)
        if any(shape.name == 'Inset frame' for shape in chart.layout.shapes):
            _position_detail_callout(chart, chart.layout.xaxis.range, chart.layout.yaxis.range)


def restore_trace_colors(chart, trace_styles=None):
    """Resend explicit colours after Plotly's first paint or template redraw.

    FigureWidget omits unchanged properties from its normal restyle messages.
    A new view can therefore display a template colour despite the correct
    colour already being present in the Python model.
    """
    paths = ('line.color', 'marker.color', 'marker.line.color',
             'error_x.color', 'error_y.color', 'fillcolor')
    grouped = {}
    for index, trace in enumerate(chart.data):
        if trace_styles is None:
            colors = {}
            for path in paths:
                value = trace
                for part in path.split('.'):
                    value = getattr(value, part, None)
                    if value is None:
                        break
                if value is not None:
                    colors[path] = value
        else:
            colors = trace_styles[index]
        if colors:
            indexes, values = grouped.setdefault(tuple(colors), ([], []))
            indexes.append(index)
            values.append(colors)
    for paths, (indexes, values) in grouped.items():
        chart._send_restyle_msg({path: [colors[path] for colors in values]
                                 for path in paths}, trace_indexes=indexes)


def rendered_trace_colors(chart, *, theme='light'):
    """Send only visible explicit colours to the popup's browser-side check."""
    result = []
    for trace in chart.data:
        paths = []
        if trace.type == 'scatter':
            mode = trace.mode or 'lines'
            if 'lines' in mode:
                paths.append('line.color')
            if 'markers' in mode:
                paths.append('marker.color')
            for dimension in ('x', 'y'):
                error = getattr(trace, 'error_' + dimension)
                if error.array is not None and error.color is not None:
                    paths.append('error_' + dimension + '.color')
            if trace.fill not in (None, 'none'):
                paths.append('fillcolor')
        elif trace.type == 'bar':
            paths.append('marker.color')
        colors = {}
        for path in paths:
            value = trace
            for part in path.split('.'):
                value = getattr(value, part, None)
                if value is None:
                    break
            if isinstance(value, str):
                if theme != 'dark':
                    colors[path] = value
                elif path == 'fillcolor' and isinstance(trace.meta, dict) and trace.meta.get('inset_background'):
                    colors[path] = DARK_BACKGROUND
                else:
                    colors[path] = dark_color(value)
            elif isinstance(value, (list, tuple, np.ndarray)) and all(isinstance(color, str) for color in value):
                colors[path] = dark_color(value) if theme == 'dark' else list(value)
        result.append(colors)
    return result


def text_block(widgets, text, *, title=False):
    """HTML flow prevents titles/captions colliding with the Plotly axes."""
    size, align, padding = (17, 'center', '8px 12px 0') if title else (11, 'left', '4px 12px 10px')
    content = '<br>'.join(escape(line) for line in plain(text).splitlines())
    block = widgets.HTML(
        f'<div style="font: {size}px/1.45 Arial,sans-serif; text-align:{align}; '
        f'white-space:normal; overflow-wrap:anywhere; padding:{padding}">{content}</div>',
        layout=widgets.Layout(min_width='0'))
    block.add_class('tensile-plotly-title' if title else 'tensile-plotly-caption')
    return block


def short_hover_label(text, groups=None):
    """Shorten only a known group prefix; keep specimen names and values intact."""
    aliases = {}
    for group, (full, short) in (groups or {}).items():
        short = short.strip() if short else None
        for alias in (group, full, f'{group} · {full}'):
            aliases.setdefault(alias, set()).add(short)
    for alias in sorted(aliases, key=len, reverse=True):
        choices = aliases[alias]
        if text == alias or text.startswith(alias + ' · ') or text.startswith(alias + ' ('):
            short = next(iter(choices)) if len(choices) == 1 else None
            return short + text[len(alias):] if short else text
    return text


def figure_to_plotly(figure, *, width=640, hover_groups=None):
    """Translate calculated artists, using a simple subset for dense lines.

    Conversion is intentionally one-way: view zoom, legend clicks and resizing
    never modify the canonical figure, analysis settings or exported data.
    """
    if getattr(figure, '_considere_side_by_side', False):
        result = _axis_to_plotly(figure.axes[0], width=width, hover_groups=hover_groups)
        detail = _axis_to_plotly(figure.axes[1], width=width, hover_groups=hover_groups)
        for trace in detail.data:
            trace.update(xaxis='x2', yaxis='y2', showlegend=False)
            result.add_trace(trace)
        result.update_layout(
            xaxis=dict(domain=[0, .55], anchor='y'),
            xaxis2={**detail.layout.xaxis.to_plotly_json(), 'domain': [.66, 1], 'anchor': 'y2'},
            yaxis2={**detail.layout.yaxis.to_plotly_json(), 'anchor': 'x2'},
            annotations=[
                dict(x=x, y=1.025, xref='paper', yref='paper', text=label, showarrow=False, yanchor='bottom')
                for x, label in ((.275, 'A   Full strain range'), (.83, 'B   Near UTS'))
            ],
            meta={**(result.layout.meta or {}), 'considere_group_legend': True, 'considere_side_by_side': True},
        )
        resize_chart(result, width)
        return result
    if len(figure.axes) == 1:
        result = _axis_to_plotly(figure.axes[0], width=width, hover_groups=hover_groups)
        if hasattr(figure, '_considere_data') and (not figure._considere_is_specimen or
                                                  getattr(figure, '_considere_is_overlay', False)):
            result.layout.meta = {**(result.layout.meta or {}), 'considere_group_legend': True}
            resize_chart(result, width)
        inset = getattr(figure, '_considere_inset', None)
        if inset is not None:
            _add_considere_inset(result, inset, width, hover_groups)
        return result
    if len(figure.axes) != 2 or not getattr(figure, '_tensile_group_plot', False):
        raise ValueError('Unsupported multi-axis figure; use Static plots.')
    result = _axis_to_plotly(figure.axes[0], width=width, allow_empty=True, hover_groups=hover_groups)
    secondary = _axis_to_plotly(figure.axes[1], width=width, allow_empty=True, hover_groups=hover_groups)
    for trace in secondary.data:
        trace.yaxis = 'y2'
        trace.legendgroup = 'right-' + trace.legendgroup
        result.add_trace(trace)
    right_axis = secondary.layout.yaxis.to_plotly_json()
    right_axis.update(overlaying='y', side='right', showgrid=False, mirror=False)
    result.update_layout(yaxis2=right_axis, yaxis_mirror=False)
    resize_chart(result, width)
    return result


def _add_considere_inset(chart, inset, width, hover_groups=None):
    from plotly import graph_objects as go

    secondary = _axis_to_plotly(inset, width=width, hover_groups=hover_groups)
    xl, xh = inset.get_xlim()
    yl, yh = inset.get_ylim()
    log_y = inset.get_yscale() == 'log'
    # Draw the inset on its own subplot, in the normal axes layer. A
    # raised trace on the overview can cover both subplots' tick labels.
    chart.add_trace(go.Scatter(x=[xl, xh, xh, xl, xl], y=[yl, yl, yh, yh, yl],
        xaxis='x2', yaxis='y2', mode='none', fill='toself', fillcolor='#ffffff',
        showlegend=False, hoverinfo='skip', meta={'inset_background': True}))
    for trace in secondary.data:
        trace.update(xaxis='x2', yaxis='y2', showlegend=False)
        chart.add_trace(trace)
    xticks = [float(t) for t in inset.get_xticks() if xl <= t <= xh]
    yticks = [float(t) for t in inset.get_yticks() if yl <= t <= yh]
    axis = dict(showline=True, mirror=True, zeroline=False, fixedrange=True, showgrid=False,
                layer='above traces',
                ticks='outside', ticklen=3, tickfont={'size': 9})
    chart.update_layout(
        xaxis2={**axis, 'anchor': 'y2', 'range': [xl, xh], 'tickvals': xticks},
        yaxis2={**axis, 'anchor': 'x2', 'type': 'log' if log_y else 'linear',
                'range': np.log10([yl, yh]).tolist() if log_y else [yl, yh],
                'tickvals': yticks if len(yticks) >= 2 else None})
    # A translucent grid above the opaque inset background remains visible.
    grid = dict(color='#8190a0', width=1, dash='solid')
    for direction in ('xaxis', 'yaxis'):
        chart.layout[direction].update(showgrid=True, gridcolor='rgba(129,144,160,.35)', griddash=grid['dash'])
    grid_lo, grid_hi = np.log10([yl, yh]) if log_y else (yl, yh)
    grid_y = np.log10(yticks) if log_y else yticks
    segments = [f'M {t},{grid_lo} L {t},{grid_hi}' for t in xticks if xl < t < xh]
    segments += [f'M {xl},{t} L {xh},{t}' for t in grid_y if grid_lo < t < grid_hi]
    if segments:
        chart.add_shape(type='path', path=' '.join(segments), xref='x2', yref='y2',
                        name='Inset grid', opacity=.35, line=grid)
    panel = {'xref': 'paper', 'yref': 'paper', 'x0': 0, 'x1': 0, 'y0': 0, 'y1': 0}
    chart.add_shape(**panel, type='rect', name='Inset surround', layer='between',
                    fillcolor='#ffffff', line={'width': 0})
    chart.add_shape(**panel, type='rect', name='Inset frame', line={'color': DETAIL_INK, 'width': 1.25})
    basic = {'xref': 'x', 'yref': 'y', 'x0': 0, 'x1': 0, 'y0': 0, 'y1': 0}
    chart.add_shape(**basic, type='rect', name='Callout source',
                    line={'color': DETAIL_INK, 'width': 1, 'dash': 'dash'})
    for side in ('left', 'right'):
        chart.add_shape(**basic, type='line', name=f'Callout leader {side}', layer='between',
                        line={'color': DETAIL_INK, 'width': 1, 'dash': 'dash'})
    _position_detail_callout(chart, chart.layout.xaxis.range, chart.layout.yaxis.range)


def _position_detail_callout(chart, view_x, view_y):
    layout = chart.layout
    height = view_y[1] - view_y[0]
    width = view_x[1] - view_x[0]
    margin = layout.margin
    aspect = max(1, layout.width - margin.l - margin.r) / max(1, layout.height - margin.t - margin.b)
    series = ((trace.x, trace.y) for trace in chart.data if trace.xaxis in (None, 'x') and trace.visible not in (False, 'legendonly'))
    log_y = layout.yaxis.type == 'log'
    (fx, fy, fw, fh), (ix, iy, iw, ih) = inset_geometry(series, view_x, view_y, aspect, log_y=log_y)
    layout.xaxis2.domain, layout.yaxis2.domain = (ix, ix+iw), (iy, iy+ih)
    for shape in layout.shapes:
        if shape.name in ('Inset frame', 'Inset surround'):
            shape.update(x0=fx, x1=fx+fw, y0=fy, y1=fy+fh)
    a, b = view_x[0] + fx * width, view_x[0] + (fx+fw) * width
    c = view_y[0] + fy * height
    box, *leaders = [shape for shape in layout.shapes if (shape.name or '').startswith('Callout ')]
    bounds = detail_bounds(layout.xaxis2.range, layout.yaxis2.range, view_x, view_y)
    box.visible = bounds is not None
    for leader in leaders:
        leader.visible = bounds is not None
    if bounds is None:
        return
    left, bottom, right, top = bounds
    if log_y:
        bottom, top, c = 10**bottom, 10**top, 10**c
    box.update(x0=left, x1=right, y0=bottom, y1=top)
    for leader, source_x, target_x in zip(leaders, (left, right), (a, b)):
        leader.update(x0=source_x, y0=top, x1=target_x, y1=c)


def _track_detail_callout(chart):
    layout = chart.layout
    if not any(shape.name == 'Callout source' for shape in layout.shapes):
        return
    original_x, original_y = layout.xaxis.range, layout.yaxis.range

    def reposition(layout, x, y, auto_x, auto_y):
        with chart.batch_update():
            _position_detail_callout(chart, original_x if auto_x or not x else x, original_y if auto_y or not y else y)

    layout.on_change(reposition, 'xaxis.range', 'yaxis.range', 'xaxis.autorange', 'yaxis.autorange')


def _axis_to_plotly(ax, *, width=640, allow_empty=False, hover_groups=None):
    """Convert one axis, including categorical labels when supplied by a plot."""
    import plotly.graph_objects as go
    categories = getattr(ax, '_tensile_category_labels', None)
    category_hover = getattr(ax, '_tensile_category_hover_labels', categories)
    error_by_line, caps, bars = {}, set(), []
    for container in ax.containers:
        if isinstance(container, BarContainer):
            bars.append(container)
            continue
        if not isinstance(container, ErrorbarContainer):
            raise ValueError('Unsupported artist container; use Static plots.')
        data_line, caplines, collections = container.lines
        caps.update(id(line) for line in caplines)
        color = to_hex(data_line.get_color())
        errors, index = {}, 0
        for dim, active in (('x', container.has_xerr), ('y', container.has_yerr)):
            if not active:
                continue
            segments = collections[index].get_segments()
            index += 1
            coordinate = 0 if dim == 'x' else 1
            values = data_line.get_xdata() if dim == 'x' else data_line.get_ydata()
            upper = [abs(float(seg[-1, coordinate] - value)) if len(seg) else 0
                     for seg, value in zip(segments, values)]
            lower = [abs(float(value - seg[0, coordinate])) if len(seg) else 0
                     for seg, value in zip(segments, values)]
            symmetric = np.allclose(upper, lower, rtol=1e-12, atol=1e-12)
            errors['error_' + dim] = dict(type='data', symmetric=symmetric, array=upper,
                thickness=1, width=4, visible=True, color=color)
            if not symmetric:
                errors['error_' + dim]['arrayminus'] = lower
        error_by_line[id(data_line)] = errors

    traces = []
    for index, container in enumerate(bars):
        patches = container.patches
        if not patches:
            continue
        label = str(container.get_label())
        centers = [p.get_x() + p.get_width() / 2 for p in patches]
        locations = getattr(container, '_tensile_locations', centers)
        labels = getattr(container, '_tensile_point_labels', [''] * len(patches))
        places = getattr(ax, '_tensile_x_places', 2)
        x_hover = (escape(plain(ax.get_xlabel())) + ': %{customdata[1]:.' + str(places) + 'f}'
                   if categories is None else '')
        traces.append(go.Bar(x=centers, y=[p.get_height() for p in patches],
            base=[p.get_y() for p in patches], width=[p.get_width() for p in patches],
            marker=dict(color=[to_hex(p.get_facecolor()) for p in patches]),
            opacity=1 if patches[0].get_alpha() is None else patches[0].get_alpha(),
            name=plain(label), meta=dict(legend_label=plain(label)), showlegend=not label.startswith('_'),
            legendgroup=getattr(container, '_tensile_series_key', f'bar-{index}'),
            legendrank=getattr(container, '_tensile_legend_rank', 1000),
            customdata=[[escape(plain(short_hover_label(name, hover_groups))), value] for name, value in zip(labels, locations)],
            hovertemplate=(escape(plain(short_hover_label(label, hover_groups))) + '<br>Specimen: %{customdata[0]}'
                           + ('<br>' + x_hover if x_hover else '') + '<br>'
                           + escape(plain(ax.get_ylabel())) + ': %{y:.2f}<extra></extra>')))
    public = [(i, str(line.get_label())) for i, line in enumerate(ax.lines)
              if not str(line.get_label()).startswith('_')]
    group_ids = {i: f'group-{j}' for j, (i, _) in enumerate(public)}
    markers = {'o': 'circle', '^': 'triangle-up', 'v': 'triangle-down', 'x': 'x',
               '+': 'cross', 's': 'square', 'D': 'diamond', 'd': 'diamond', '*': 'star', '.': 'circle'}
    dashes = {'-': 'solid', '--': 'dash', ':': 'dot', '-.': 'dashdot'}
    for index, line in enumerate(ax.lines):
        if id(line) in caps:
            continue
        x = np.asarray(line.get_xdata(), dtype=float)
        y = np.asarray(line.get_ydata(), dtype=float)
        if not len(x):
            continue
        label = str(line.get_label())
        visible_label = not label.startswith('_')
        faint = line.get_alpha() is not None and line.get_alpha() < .5
        before = [(i, name) for i, name in public if i <= index]
        after = [(i, name) for i, name in public if i >= index]
        # Specimens precede their group's mean; tails/landmarks follow it.
        parent = (after[0] if after else None) if faint else (before[-1] if before else None)
        parent = parent or (after[0] if after else (index, 'Curve'))
        group = group_ids.get(parent[0], f'curve-{index}')
        group = getattr(line, '_tensile_series_key', group)
        name = label if visible_label else parent[1]
        marker = str(line.get_marker())
        if faint:
            name = getattr(line, '_tensile_hover_label', None) or name + ' · specimen (name unavailable)'
        elif not visible_label:
            if marker in ('o', '^', 'x'):
                name += ' · ' + {'o': 'yield landmark', '^': 'UTS landmark', 'x': 'endpoint'}[marker]
            elif line.get_linestyle() == ':':
                name += ' · fitted tail'
            elif line.get_linestyle() == '--':
                name += ' · landmark average'
        has_line = line.get_linestyle() not in ('None', '', ' ', 'none')
        has_marker = marker not in ('None', '', ' ', 'none')
        mode = 'lines+markers' if has_line and has_marker else 'markers' if has_marker else 'lines'
        color = to_hex(line.get_color())
        hover_name = getattr(line, '_tensile_hover_label', None) or name
        counts = getattr(line, '_tensile_counts', None)
        custom = ([[escape(short_hover_label(category_hover[int(value)], hover_groups)), counts[i] if counts is not None else None]
                   for i, value in enumerate(x)] if categories is not None else None)
        point_labels = getattr(line, '_tensile_point_labels', None)
        if point_labels is not None:
            custom = [[escape(short_hover_label(label, hover_groups)), counts[i] if counts is not None else None]
                      for i, label in enumerate(point_labels)]
        count_hover = '<br>n=%{customdata[1]}' if counts is not None else ''
        landmark_counts = getattr(line, '_tensile_landmark_counts', None)
        if landmark_counts is not None:
            custom = [[landmark_counts['x'], landmark_counts['y']] for _ in x]
            count_hover = '<br>Strain n=%{customdata[0]}<br>Stress n=%{customdata[1]}'
        places = getattr(ax, '_tensile_x_places', 2)
        x_hover = ('Sample group: %{customdata[0]}' if categories is not None else
                   escape(plain(ax.get_xlabel())) + ': %{x:.' + str(places) + 'f}')
        if point_labels is not None:
            kind = escape(getattr(line, '_tensile_point_kind', 'Sample group'))
            x_hover = kind + ': %{customdata[0]}' + ('<br>' + x_hover if categories is None else '')
        # Dense lines only: individual property dots, landmarks and error bars
        # keep their exact values. The source artists/export arrays stay intact.
        if has_line and not has_marker and id(line) not in error_by_line:
            ids = preview_indices(x, y)
            x, y = x[ids], y[ids]
            if custom is not None:
                custom = [custom[i] for i in ids]
        trace = go.Scatter(x=x.tolist(), y=y.tolist(), mode=mode, name=plain(name),
            customdata=custom,
            meta=dict(legend_label=plain(name)),
            showlegend=visible_label, legendgroup=group, connectgaps=False,
            legendrank=getattr(line, '_tensile_legend_rank', 1000),
            opacity=1 if line.get_alpha() is None else float(line.get_alpha()),
            # Keep the calculated display samples at every zoom level. Plotly's
            # screen-space simplification can make smooth derivatives look
            # angular in an overview even though zooming shows a smooth curve.
            line=dict(color=color, width=float(line.get_linewidth()) * 1.3,
                      dash=dashes.get(line.get_linestyle(), 'solid'), simplify=False),
            marker=dict(color=color, size=float(line.get_markersize()) * 1.3, symbol=markers.get(marker, 'circle')),
            hovertemplate=(escape(plain(short_hover_label(hover_name, hover_groups))) + '<br>' + x_hover + '<br>'
                           + escape(plain(ax.get_ylabel())) + ': %{y:.2f}'
                           + count_hover + '<extra></extra>'),
            **error_by_line.get(id(line), {}))
        traces.append(trace)
    if not traces and not allow_empty:
        raise ValueError('No curves available for the Plotly view.')
    result = go.Figure(data=traces)
    # Titles and notes belong to the surrounding widget flow, not to fixed
    # paper coordinates that compete with axis titles and the legend.
    result.update_layout(template='plotly_white', autosize=True,
        xaxis=dict(title=dict(text=plain(ax.get_xlabel()), standoff=15), automargin=True,
                   range=list(ax.get_xlim()), showline=True, mirror=True, zeroline=False),
        yaxis=dict(title=dict(text=plain(ax.get_ylabel()), standoff=15), automargin=True,
                   range=list(ax.get_ylim()), showline=True, mirror=True, zeroline=False),
        font=dict(family='Arial, sans-serif', size=12),
        legend=dict(orientation='v', x=0, xanchor='left', yanchor='top',
                    tracegroupgap=8, groupclick='togglegroup', font=dict(size=11)),
        dragmode='zoom', hovermode='closest', uirevision='exploration')
    if ax.get_yscale() == 'log':
        result.update_yaxes(type='log', range=np.log10(ax.get_ylim()).tolist())
    if bars:
        # Offsets are already explicit, including bars on the secondary axis.
        result.update_layout(barmode='overlay')
    if categories is not None:
        result.update_layout(meta={'category_labels': list(categories)})
        result.update_xaxes(tickmode='array', tickvals=list(range(len(categories))),
                            ticktext=[wrapped(label, 22) for label in categories])
    elif hasattr(ax, '_tensile_numeric_ticks'):
        result.update_xaxes(tickmode='array', tickvals=list(ax._tensile_numeric_ticks))
    if getattr(ax, '_tensile_x_places', None) == 0:
        result.update_xaxes(tickformat='.0f', hoverformat='.0f')
    resize_chart(result, width)
    return result


class PlotlyView:
    """Widget gallery with a fitted popup; navigation never reruns analysis."""
    def __init__(self, widgets, columns, plot_width, *, folds=None):
        self.w, self.columns, self.plot_width = widgets, columns, plot_width
        w = widgets
        self._items, self._owned, self._charts, self._frames, self._base_figures = [], [], {}, {}, {}
        self._item_widgets, self._cards = {}, {}
        self._item_parts = {}
        self._popup_widgets, self._popup_chart = [], None
        self._focused_key = None
        self._viewport_height = 0
        self.hint = help_widget(w, 'Interacting with plots', 'Drag to zoom; use the plot toolbar to pan or reset. Zoom-out stops at the initial view. Click legend entries to hide/show groups. '
                          'Dense lines show every Nth reading; use the specimen inspector for full detail. '
                          'Use Left and Right in enlarged previews. Calculations and publication exports use the full data.')
        self.toolbar = control_row(w, [columns, plot_width, self.hint])
        self.empty = w.HTML('Choose plots and click Update plots.')
        self.board = w.GridBox(layout=w.Layout(width='100%', grid_gap='16px', align_items='flex-start'))
        self.board.add_class('tw-plot-board')
        self.gallery = GalleryGroups(w, self.board, {} if folds is None else folds)
        self.choice = w.Dropdown(description='Plot:', layout=w.Layout(width='min(100%, 650px)'))
        self.focus_content = w.VBox(layout=w.Layout(width='100%', min_width='0', overflow='hidden'))
        self.focus_status = w.HTML(layout=w.Layout(display='none'))
        self.focus = w.VBox([self.choice, self.focus_status, self.focus_content], layout=w.Layout(
            width='100%', min_width='0', overflow='hidden', grid_gap='10px'))
        self.focus_popup = SettingsPopup(w, on_close=self._focus_closed, width='1100px')
        self.focus_popup.bind_plot_picker(self.choice)
        self.focus_popup.ui.add_class('tw-dismiss-outside-media')
        self.focus_popup.done.description = 'Close'
        self.focus_popup.done.tooltip = 'Return to all plots.'
        self.focus_popup.dialog.add_class('tw-media-dialog')
        self.focus_popup.dialog.add_class('tw-plotly-dialog')
        self.focus_popup.dialog.layout.width = 'min(1100px, 92vw)'
        self.focus_popup.dialog.layout.max_height = '90dvh'
        self.focus_popup.dialog.layout.padding = '16px'
        self.focus_popup.body.layout.overflow = 'hidden'
        self.ui = w.VBox([self.toolbar, self.empty, self.board, self.focus_popup.ui], layout=w.Layout(width='100%'))
        self.choice.observe(self._choose, names='value')
        self._selecting = False

    def clear(self, message='Choose plots and click Update plots.'):
        self.close_focus()
        self.gallery.clear()
        self.focus_content.children = ()
        self._selecting = True
        self.focus_popup.set_plot_choices([])
        self._selecting = False
        for widget in reversed(self._owned):
            widget.close()
        self._owned, self._items, self._charts, self._frames, self._base_figures = [], [], {}, {}, {}
        self._item_widgets, self._cards = {}, {}
        self._item_parts = {}
        self.empty.value = escape(message)
        self.empty.layout.display = ''

    def _build_card(self, item):
        owned_start = len(self._owned)
        heading, status, warning = self.w.HTML(), self.w.HTML(), self.w.HTML()
        self._item_parts[item['key']] = {'heading': heading, 'status': status, 'warning': warning}
        self._owned.extend((heading, status, warning))
        body = [heading, status, warning]
        if item.get('result') is not None:
            frame = self.w.VBox(layout=self.w.Layout(width='100%', min_width='0'))
            frame.add_class('tw-lazy-plot')
            frame.add_class('tw-plot-theme-host')
            self._frames[item['key']] = frame
            probe = visibility_probe(lambda key=item['key'], owner=frame: self._ensure_chart(key, owner))
            placeholder = self.w.HTML('Plot loads when visible.', layout=self.w.Layout(
                height=f'{max(300, int(self.plot_width.value * 2 / 3))}px'))
            frame.children = (probe, placeholder)
            button = self.w.Button(description='Enlarge plot', icon='expand', layout=self.w.Layout(width='auto'))
            button.on_click(lambda _, key=item['key']: self.open_focus(key))
            body.extend((button, frame))
            self._owned.extend((button, probe, placeholder, frame))
        card = self.w.VBox(body, layout=self.w.Layout(width='100%', min_width='0'))
        self._owned.append(card)
        self._cards[item['key']] = card
        self._item_widgets[item['key']] = self._owned[owned_start:]
        self._refresh_card(item)
        return card

    def _refresh_card(self, item):
        parts = self._item_parts[item['key']]
        parts['heading'].value = plot_entry_heading(item)
        for name, value in (('status', plot_entry_status(item)), ('warning', plot_entry_warning(item))):
            parts[name].value = value
            parts[name].layout.display = '' if value else 'none'
        if item['key'] == self._focused_key:
            self.focus_status.value = plot_entry_status(item)
            self.focus_status.layout.display = '' if self.focus_status.value else 'none'

    def _sync_choices(self):
        self._selecting = True
        try:
            self.focus_popup.set_plot_choices([item for item in self._items if item['key'] in self._frames])
            if self._focused_key in [value for _, value in self.choice.options]:
                self.choice.value = self._focused_key
        finally:
            self._selecting = False

    def set_items(self, items):
        self.clear()
        self._items = list(items)
        cards = [self._build_card(item) for item in self._items]
        self.gallery.show(self._items, cards)
        self._sync_choices()
        self.empty.layout.display = 'none' if self._items else ''
        self.apply_layout()

    def reconcile_items(self, items):
        """Replace only changed cards, retaining peers and their interactive state."""
        items = list(items)
        self.retain_items({item['key'] for item in items})
        existing = {item['key']: item for item in self._items}
        focused = self._focused_key
        replaced = set()
        for item in items:
            old = existing.get(item['key'])
            if old is None or old.get('result') is not item.get('result'):
                if old is not None:
                    if item['key'] == focused:
                        self._dispose_popup_chart()
                        self._focused_key = None
                    widgets = {id(widget) for widget in self._item_widgets.pop(item['key'])}
                    for mapping in (self._cards, self._frames, self._charts, self._base_figures):
                        mapping.pop(item['key'], None)
                    for widget in reversed(self._owned):
                        if id(widget) in widgets:
                            widget.close()
                    self._owned = [widget for widget in self._owned if id(widget) not in widgets]
                self._build_card(item)
                replaced.add(item['key'])
            else:
                self._refresh_card(item)
        self._items = items
        self.gallery.reconcile_items(items, [self._cards[item['key']] for item in items])
        self._sync_choices()
        if focused in replaced:
            if focused in self._frames:
                self.open_focus(focused)
                if self._focused_key != focused:
                    self.close_focus()
            else:
                self.close_focus()
        self.empty.layout.display = 'none' if items else ''

    def mark_pending(self, keys):
        keys = set(keys)
        self._items = [{**item, 'updating': True} if item['key'] in keys else item for item in self._items]
        for item in self._items:
            if item['key'] in keys:
                self._refresh_card(item)

    def replace_item(self, item):
        items = [item if existing['key'] == item['key'] else existing for existing in self._items]
        if not any(existing['key'] == item['key'] for existing in self._items):
            items.append(item)
        self.reconcile_items(items)

    def retain_items(self, keys, message='Choose plots and click Update plots.'):
        """Keep existing interactive charts, zoom and popup when removing peers."""
        keys = set(keys)
        removed = set(self._item_widgets) - keys
        if self._focused_key is not None and self._focused_key not in keys:
            self.close_focus()
        self.gallery.retain_items(keys)
        widgets = {id(widget) for key in removed for widget in self._item_widgets.pop(key)}
        for key in removed:
            self._item_parts.pop(key, None)
            self._cards.pop(key, None)
            self._frames.pop(key, None)
            self._charts.pop(key, None)
            self._base_figures.pop(key, None)
        for widget in reversed(self._owned):
            if id(widget) in widgets:
                widget.close()
        self._owned = [widget for widget in self._owned if id(widget) not in widgets]
        self._items = [item for item in self._items if item['key'] in keys]
        self._selecting = True
        try:
            self.focus_popup.set_plot_choices([item for item in self._items if item['key'] in self._frames])
            if self._focused_key is not None:
                self.choice.value = self._focused_key
        finally:
            self._selecting = False
        if not self._items:
            self.empty.value = escape(message)
        self.empty.layout.display = 'none' if self._items else ''

    def _ensure_chart(self, key, owner=None):
        frame = self._frames.get(key)
        if frame is None or (owner is not None and frame is not owner):
            return False  # Ignore a visibility message from a replaced gallery.
        if key in self._charts:
            return True
        import plotly.graph_objects as go
        item = next(item for item in self._items if item['key'] == key)
        old = frame.children
        owned_start = len(self._owned)
        try:
            figure = item['result']['figure']
            base = figure_to_plotly(figure, width=self.plot_width.value, hover_groups=item.get('hover_groups'))
            chart = go.FigureWidget(base)
            _track_detail_callout(chart)
            chart._config = {**chart._config, 'displaylogo': False, 'scrollZoom': True,
                             'responsive': True, 'modeBarButtonsToRemove': ['toImage', 'select2d', 'lasso2d']}
            self._charts[key] = chart
            self._base_figures[key] = base
            probe = width_probe(lambda width: self._resize(key, width),
                                on_theme=lambda theme: apply_plot_theme(chart, theme),
                                on_viewport=self._set_viewport_height, charts=(chart,))
            title = text_block(self.w, getattr(figure, '_tensile_plot_title', figure.axes[0].get_title()), title=True)
            notes = '\n'.join(text.get_text() for text in figure.texts if text.get_text() and text.get_text() != getattr(figure, '_tensile_plot_title', None))
            caption = text_block(self.w, notes)
            caption.layout.display = '' if notes else 'none'
            frame.children = (probe, title, chart, caption)
            self._owned += [chart, probe, title, caption]
            return True
        except Exception as error:
            message = self.w.HTML('<b>Plotly unavailable:</b> ' + escape(str(error)) + '. Switch to Static plots.')
            frame.children = (message,)
            self._owned.append(message)
            return False
        finally:
            self._item_widgets[key].extend(self._owned[owned_start:])
            for widget in old:
                widget.close()

    def apply_layout(self):
        columns, width = self.columns.value, self.plot_width.value
        if not self.gallery.grouped:
            self.board.layout.max_width = 'none' if columns == 0 else f'{columns * width + (columns - 1) * 16}px'
            self.board.layout.grid_template_columns = ('minmax(0, 1fr)' if columns == 1 else
                f'repeat(auto-fit, minmax(min(100%, {width}px), 1fr))')
            for card in self.board.children:
                card.layout.max_width = f'{width}px'
        for key, chart in self._charts.items():
            self._resize(key, chart.layout.width or width)
        if self._popup_chart is not None:
            self._resize_popup(self._popup_chart.layout.width or width)

    def _resize(self, key, width):
        if key in self._charts:
            resize_chart(self._charts[key], width)

    def _resize_popup(self, width):
        if self._popup_chart is not None:
            resize_chart(self._popup_chart, width, focused=True,
                         viewport_height=self._viewport_height)

    def _set_viewport_height(self, height):
        if height > 0 and height != self._viewport_height:
            self._viewport_height = height
            if self._popup_chart is not None:
                self._resize_popup(self._popup_chart.layout.width or self.plot_width.value)

    def _dispose_popup_chart(self):
        self.focus_content.children = ()
        for widget in reversed(self._popup_widgets):
            widget.close()
        self._popup_widgets, self._popup_chart = [], None

    def _build_popup_chart(self, key):
        import plotly.graph_objects as go
        item = next(item for item in self._items if item['key'] == key)
        figure = item['result']['figure']
        gallery = self._charts[key]
        base = self._base_figures[key]
        chart = go.FigureWidget(base)
        _track_detail_callout(chart)
        chart._config = {**chart._config, 'displaylogo': False, 'scrollZoom': True,
                         'responsive': True, 'modeBarButtonsToRemove': ['toImage', 'select2d', 'lasso2d']}
        # Copy interactive view choices, but use the original explicit artist
        # colours so a fresh popup cannot alter the gallery's trace styles.
        for name in gallery.layout:
            if (name.startswith(('xaxis', 'yaxis')) and name in chart.layout
                    and gallery.layout[name].range is not None):
                chart.layout[name].range = gallery.layout[name].range
        for source, target in zip(gallery.data, chart.data):
            target.visible = source.visible
        apply_plot_theme(chart, getattr(gallery, '_tw_theme', 'light'))
        def popup_styles():
            return rendered_trace_colors(base, theme=getattr(chart, '_tw_theme', 'light'))
        def popup_theme(theme):
            apply_plot_theme(chart, theme)
            styles = popup_styles()
            probe.trace_styles = styles
            restore_trace_colors(chart, styles)
        probe = width_probe(self._resize_popup,
                            on_theme=popup_theme,
                            on_paint=lambda chart: restore_trace_colors(chart, popup_styles()),
                            on_viewport=self._set_viewport_height,
                            trace_styles=popup_styles(), charts=(chart,))
        for name in gallery.layout:
            if name.startswith(('xaxis', 'yaxis')) and name in chart.layout:
                source_axis, target_axis = gallery.layout[name], chart.layout[name]
                if source_axis.minallowed is not None and source_axis.maxallowed is not None:
                    target_axis.minallowed = source_axis.minallowed
                    target_axis.maxallowed = source_axis.maxallowed
        title = text_block(self.w, getattr(figure, '_tensile_plot_title', figure.axes[0].get_title()), title=True)
        notes = '\n'.join(text.get_text() for text in figure.texts if text.get_text() and text.get_text() != getattr(figure, '_tensile_plot_title', None))
        caption = text_block(self.w, notes)
        caption.layout.display = '' if notes else 'none'
        frame = self.w.VBox([probe, title, chart, caption],
                            layout=self.w.Layout(width='100%', min_width='0'))
        frame.add_class('tw-plot-theme-host')
        self._popup_chart = chart
        self._popup_widgets = [frame, probe, title, chart, caption]
        self.focus_content.children = (frame,)

    def open_focus(self, key):
        if not self._ensure_chart(key):
            return
        if key == self._focused_key and self.focus_popup.overlay.layout.display != 'none':
            return
        self._dispose_popup_chart()
        self._focused_key = key
        self._selecting = True
        self.choice.value = key
        self._selecting = False
        self._build_popup_chart(key)
        item = next(item for item in self._items if item['key'] == key)
        self.focus_status.value = plot_entry_status(item)
        self.focus_status.layout.display = '' if self.focus_status.value else 'none'
        if self.focus_popup.overlay.layout.display == 'none':
            self.focus_popup.open('Interactive plot', [self.focus])
        self.apply_layout()

    def close_focus(self):
        self.focus_popup.close()

    def _focus_closed(self):
        self._dispose_popup_chart()
        self._focused_key = None
        self.focus_status.value = ''
        self.focus_status.layout.display = 'none'

    def _choose(self, _):
        if not self._selecting and self.choice.value is not None:
            self.open_focus(self.choice.value)
