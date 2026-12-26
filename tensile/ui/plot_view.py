"""Resolution-independent gallery of static SVG previews.

No data access, calculations or exports. Thumbnails are native buttons with
SVG backgrounds; a shared popup shell fits the selected image to the viewport.
"""
from base64 import b64encode
from html import escape
from tensile.ui.help import help_widget, control_row
from tensile.runtime.widget_lifecycle import close_owned_widget
import uuid

from tensile.ui.group_picker import GroupCheckboxes
from tensile.ui.activity import busy
from tensile.ui.popup import SettingsPopup
from tensile.ui.plot_gallery import GalleryGroups, plot_entry_heading, plot_entry_status, plot_entry_warning


class PlotView:
    def __init__(self, widgets, columns, plot_width, *, folds=None):
        w = self.w = widgets
        self.columns, self.plot_width = columns, plot_width
        self._items, self._cards, self._owned = [], [], []
        self._item_widgets = {}
        self._item_parts = {}
        self._setting_focus = False
        self._focused_key = None
        self._scope = 'tensile-view-' + uuid.uuid4().hex
        self.board = w.GridBox(layout=w.Layout(width='100%', grid_gap='16px', align_items='flex-start'))
        self.board.add_class('tw-plot-board')
        self.gallery = GalleryGroups(w, self.board, {} if folds is None else folds)
        self.empty = w.HTML('Choose plot types; selected plots appear here automatically.')
        self.choice = w.Dropdown(description='Plot:', layout=w.Layout(width='min(100%, 560px)'))
        self.choice.tooltip = 'Switch the enlarged plot without recalculating the results.'
        # A self-contained data URI avoids binary-widget transfer differences
        # between Jupyter kernel/manager versions. It remains a real SVG image.
        self.focus_image = w.HTML(layout=w.Layout(width='100%', height='auto', margin='0', overflow='hidden'))
        self.viewport = w.Box([self.focus_image], layout=w.Layout(width='100%',
                              overflow='hidden', align_items='center', justify_content='center'))
        self.viewport.add_class('tw-static-plot-viewport')
        self.focus_status = w.HTML(layout=w.Layout(display='none'))
        self.focus = w.VBox([self.choice, self.focus_status, self.viewport], layout=w.Layout(
            width='100%', min_width='0', overflow='hidden', grid_gap='10px'))
        self.focus_popup = SettingsPopup(w, on_close=self._focus_closed, width='1600px')
        self.focus_popup.bind_plot_picker(self.choice)
        self.focus_popup.ui.add_class('tw-dismiss-outside-media')
        self.focus_popup.done.description = 'Close'
        self.focus_popup.done.tooltip = 'Return to all plots.'
        self.focus_popup.dialog.add_class('tw-media-dialog')
        self.focus_popup.dialog.add_class('tw-static-plot-dialog')
        self.focus_popup.dialog.layout.max_height = '90dvh'
        self.focus_popup.dialog.layout.padding = '16px'
        self.focus_popup.body.layout.overflow = 'hidden'
        self.hint = help_widget(w, 'Viewing plots', 'Click a plot to enlarge it. Use Left and Right to switch enlarged plots. Vector previews stay sharp at any size.')
        self.toolbar = control_row(w, [columns, plot_width, self.hint])
        self.ui = w.VBox([self.toolbar, self.empty, self.board, self.focus_popup.ui], layout=w.Layout(width='100%'))
        self.ui.add_class(self._scope)
        self.choice.observe(self._select_focus, names='value')
        self.apply_layout()

    def _dispose_cards(self):
        for widget in reversed(self._owned):
            close_owned_widget(widget)
        self._owned = []
        self._cards = []
        self._item_widgets = {}
        self._item_parts = {}

    def clear(self, message='Choose plot types; selected plots appear here automatically.'):
        self.close_focus()
        self.gallery.clear()
        self._dispose_cards()
        self._items = []
        self.focus_popup.set_plot_choices([])
        self.focus_image.value = ''
        self.empty.value = escape(message)
        self.empty.layout.display = ''

    def _build_card(self, item):
        owned_start = len(self._owned)
        heading, status, warning = self.w.HTML(), self.w.HTML(), self.w.HTML()
        self._item_parts[item['key']] = {'heading': heading, 'status': status, 'warning': warning}
        self._owned.extend((heading, status, warning))
        body = [heading, status, warning]
        if item.get('result') is not None:
            result = item['result']
            scope = self._scope + '-plot-' + uuid.uuid4().hex
            width, height = result['figure'].get_size_inches()
            source = b64encode(result['svg']).decode('ascii')
            css = self.w.HTML('<style>.' + scope + '.jupyter-button {'
                'background-image:url("data:image/svg+xml;base64,' + source + '");'
                'background-repeat:no-repeat;background-position:center;background-size:contain;'
                'background-color:white;border:0;border-radius:0;box-shadow:none;'
                'padding:0;display:block;width:100%;height:auto;min-height:0;'
                f'aspect-ratio:{float(width)}/{float(height)};'
                'font-size:0;cursor:zoom-in;}'
                '.' + scope + '.jupyter-button:focus-visible{outline:2px solid var(--tw-accent,var(--jp-brand-color1,#1976d2));outline-offset:2px;}'
                '</style>', layout=self.w.Layout(height='0px', min_height='0px', margin='0', overflow='hidden'))
            thumb = self.w.Button(description='Enlarge ' + item['label'], tooltip='Click to enlarge: ' + item['label'],
                                 layout=self.w.Layout(width='100%', height='auto', margin='0'))
            thumb.add_class(scope)
            thumb.add_class('tw-plot-thumbnail')
            thumb.on_click(lambda _, key=item['key']: self.open_focus(key))
            body.extend((css, thumb))
            self._owned.extend((css, thumb))
        card = self.w.VBox(body, layout=self.w.Layout(width='100%', min_width='0'))
        self._owned.append(card)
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
        self._setting_focus = True
        try:
            self.focus_popup.set_plot_choices([item for item in self._items if item.get('result') is not None])
            if self._focused_key in [value for _, value in self.choice.options]:
                self.choice.value = self._focused_key
        finally:
            self._setting_focus = False

    def set_items(self, items):
        """Each item has key, label and result (or error). Reuse computed figures."""
        previous = self._focused_key
        self.gallery.clear()
        self._dispose_cards()
        self._items = list(items)
        self._cards = [self._build_card(item) for item in self._items]
        self.gallery.show(self._items, self._cards)
        self.empty.layout.display = 'none' if self._items else ''
        self._sync_choices()
        self.apply_layout()
        if previous in [value for _, value in self.choice.options]:
            self.open_focus(previous)
        else:
            self.close_focus()

    def reconcile_items(self, items):
        """Apply changed results while preserving every unchanged card."""
        items = list(items)
        self.retain_items({item['key'] for item in items})
        existing = {item['key']: (item, card) for item, card in zip(self._items, self._cards)}
        cards, replaced = [], set()
        for item in items:
            old, card = existing.get(item['key'], ({}, None))
            if card is None or old.get('result') is not item.get('result'):
                if card is not None:
                    widgets = set(self._item_widgets.pop(item['key']))
                    for widget in reversed(self._owned):
                        if widget in widgets:
                            close_owned_widget(widget)
                    self._owned = [widget for widget in self._owned if widget not in widgets]
                card = self._build_card(item)
                replaced.add(item['key'])
            else:
                self._refresh_card(item)
            cards.append(card)
        self._items, self._cards = items, cards
        self.gallery.reconcile_items(items, cards)
        self._sync_choices()
        if self._focused_key in replaced:
            focused = next(item for item in items if item['key'] == self._focused_key)
            if focused.get('result') is not None:
                self.open_focus(self._focused_key)
            else:
                self.close_focus()
        self.empty.layout.display = 'none' if items else ''
        self.apply_layout()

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

    def retain_items(self, keys, message='Choose plot types; selected plots appear here automatically.'):
        """Discard deselected previews without rebuilding surviving widgets."""
        keys = set(keys)
        kept = [(item, card) for item, card in zip(self._items, self._cards) if item['key'] in keys]
        removed = set(self._item_widgets) - keys
        if self._focused_key is not None and self._focused_key not in keys:
            self.close_focus()
            self.focus_image.value = ''
        self.gallery.retain_items(keys)
        widgets = {widget for key in removed for widget in self._item_widgets.pop(key)}
        for key in removed:
            self._item_parts.pop(key, None)
        for widget in reversed(self._owned):
            if widget in widgets:
                close_owned_widget(widget)
        self._owned = [widget for widget in self._owned if widget not in widgets]
        self._items = [item for item, _ in kept]
        self._cards = [card for _, card in kept]
        self._setting_focus = True
        try:
            self.focus_popup.set_plot_choices([item for item in self._items if item.get('result') is not None])
            if self._focused_key is not None:
                self.choice.value = self._focused_key
        finally:
            self._setting_focus = False
        if not self._items:
            self.empty.value = escape(message)
        self.empty.layout.display = 'none' if self._items else ''

    def apply_layout(self):
        if self.gallery.grouped:
            return
        columns, width = self.columns.value, self.plot_width.value
        # Selected columns are an upper bound: narrow notebooks must not crush
        # scientific labels or acquire a horizontal gallery scrollbar.
        self.board.layout.max_width = 'none' if columns == 0 else f'{columns*width + (columns-1)*16}px'
        self.board.layout.grid_template_columns = (
            'minmax(0, 1fr)' if columns == 1 else
            f'repeat(auto-fit, minmax(min(100%, {width}px), 1fr))')
        for card in self._cards:
            card.layout.max_width = f'{width}px'

    def open_focus(self, key):
        item = next((item for item in self._items if item['key'] == key and item.get('result') is not None), None)
        if item is None:
            return
        self._focused_key = key
        self._setting_focus = True
        try:
            self.choice.value = key
            source = b64encode(item['result']['svg']).decode('ascii')
            width, height = item['result']['figure'].get_size_inches()
            ratio = float(width) / float(height)
            self.focus_popup.dialog.layout.width = (
                f'min(92vw, calc({88 * ratio:.2f}dvh - {160 * ratio - 32:.0f}px))')
            self.focus_image.value = ('<img alt="' + escape(item['label'], quote=True) +
                '" src="data:image/svg+xml;base64,' + source +
                '" style="display:block;width:100%;height:auto;max-height:calc(90dvh - 130px);object-fit:contain;margin:auto;">')
            self.focus_status.value = plot_entry_status(item)
            self.focus_status.layout.display = '' if self.focus_status.value else 'none'
        finally:
            self._setting_focus = False
        if self.focus_popup.overlay.layout.display == 'none':
            self.focus_popup.open('Static plot preview', [self.focus])

    def close_focus(self):
        self.focus_popup.close()

    def _focus_closed(self):
        self._focused_key = None
        self.focus_status.value = ''
        self.focus_status.layout.display = 'none'

    def _select_focus(self, _):
        if not self._setting_focus and self.choice.value is not None:
            self.open_focus(self.choice.value)


class DualPlotView:
    """Switch between the static SVG gallery and a lazy Plotly alternative."""
    def __init__(self, widgets, columns, plot_width, renderer, *, alignment=None, sizing=None):
        self.w, self.columns, self.plot_width, self.renderer = widgets, columns, plot_width, renderer
        self.alignment, self.sizing = alignment, sizing
        self.on_unfold = None
        self.on_clear = None
        self._folds = {}
        self.static = PlotView(widgets, columns, plot_width, folds=self._folds)
        self.static.gallery.on_fold_change = self._fold_changed
        self.plotly = None
        self._items = []
        self._plotly_current = False
        self._toolbar_actions = ()
        self.ui = widgets.VBox([self.static.ui], layout=widgets.Layout(width='100%'))
        renderer.observe(self._switch, names='value')

    @property
    def board(self):
        return self.active.board

    @property
    def active(self):
        return self.plotly if self.renderer.value == 'plotly' and self.plotly else self.static

    @busy('Preparing plot view…')
    def _switch(self, _=None):
        if self.renderer.value == 'plotly':
            if self.plotly is None:
                from tensile.plotting.plotly import PlotlyView
                self.plotly = PlotlyView(self.w, self.columns, self.plot_width, folds=self._folds)
                self.plotly.gallery.on_fold_change = self._fold_changed
                self.set_toolbar_actions(self._toolbar_actions)
            if not self._plotly_current:
                self.plotly.set_items(self._items)
                self._plotly_current = True
        self.active.gallery.sync()
        self.ui.children = (self.active.ui,)
        self.apply_layout()

    def set_items(self, items):
        self._items = list(items)
        self.static.set_items(items)
        if self.plotly is not None:
            self.plotly.clear()
        self._plotly_current = False
        self._switch()

    def clear(self, message='Choose plot types; selected plots appear here automatically.'):
        if self.on_clear is not None:
            self.on_clear()
        self._items = []
        self.ui.children = (self.active.ui,)
        self.static.clear(message)
        if self.plotly is not None:
            self.plotly.clear(message)
        self._plotly_current = False

    def retain_items(self, keys, message='Choose plot types; selected plots appear here automatically.'):
        """Prune both existing views without rendering or creating either view."""
        keys = set(keys)
        self._items = [item for item in self._items if item['key'] in keys]
        self.static.retain_items(keys, message)
        if self.plotly is not None:
            self.plotly.retain_items(keys, message)

    def reconcile_items(self, items):
        self._items = list(items)
        self.static.reconcile_items(self._items)
        if self.plotly is not None:
            self.plotly.reconcile_items(self._items)
            self._plotly_current = True
        elif self.renderer.value == 'plotly':
            self._switch()
        alignment = self.alignment.value if self.alignment is not None else 'left'
        sizing = self.sizing.value if self.sizing is not None else 'same'
        for view in (self.static, self.plotly):
            if view is not None:
                view.gallery.apply_layout(alignment, sizing)

    def mark_pending(self, keys):
        keys = set(keys)
        self._items = [{**item, 'updating': True} if item['key'] in keys else item for item in self._items]
        self.static.mark_pending(keys)
        if self.plotly is not None:
            self.plotly.mark_pending(keys)

    def replace_item(self, item):
        items = [item if existing['key'] == item['key'] else existing for existing in self._items]
        if not any(existing['key'] == item['key'] for existing in self._items):
            items.append(item)
        self.reconcile_items(items)

    def is_folded(self, location):
        category, card, _ = location
        return any(self._folds.get(key, False) for key in [(category,), (category, card)])

    @property
    def items(self):
        return self._items

    def _fold_changed(self, key, folded):
        if folded:
            changed, items = False, []
            for item in self._items:
                location = item.get('gallery')
                if location and location[:len(key)] == key and not item.get('pending'):
                    # Clear the widget while hidden, so even the first frame
                    # of a reopened section has no stale curve.
                    item = {**item, 'pending': True}
                    item.pop('result', None)
                    item.pop('error', None)
                    changed = True
                items.append(item)
            if changed:
                self.set_items(items)
        elif self.on_unfold and any(item.get('pending') and not self.is_folded(item['gallery'])
                                    for item in self._items):
            self.on_unfold()

    def apply_layout(self):
        alignment = self.alignment.value if self.alignment is not None else 'left'
        sizing = self.sizing.value if self.sizing is not None else 'same'
        for view in (self.static, self.plotly):
            if view is not None:
                view.apply_layout()
                view.gallery.apply_layout(alignment, sizing)

    def set_toolbar_actions(self, actions):
        self._toolbar_actions = tuple(actions)
        for view in (self.static, self.plotly):
            if view is not None:
                controls = tuple(widget for widget in (self.alignment, self.sizing) if widget is not None)
                view.toolbar.children = (*controls, *self._toolbar_actions, view.hint)
