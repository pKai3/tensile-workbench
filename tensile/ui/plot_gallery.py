"""Shared category/card folding and responsive packing for the plot results."""
from tensile.runtime.widget_lifecycle import close_owned_widget
from collections import OrderedDict
from html import escape


class GalleryGroups:
    def __init__(self, widgets, board, folds):
        self.w, self.board, self.folds = widgets, board, folds
        self._owned, self._panels, self._grids = [], {}, []
        self._items, self._cards = [], []
        self.on_fold_change = None
        self._syncing = False
        self.grouped = False

    def clear(self):
        self.board.children = ()
        self.board.remove_class('tw-grouped-plot-board')
        for item in reversed(self._owned):
            close_owned_widget(item)
        self._owned, self._panels, self._grids = [], {}, []
        self._items, self._cards = [], []
        self.grouped = False

    def _panel(self, key, title, body, kind):
        w = self.w
        panel = w.Accordion(children=[body], titles=[title],
                            selected_index=None if self.folds.get(key, False) else 0,
                            layout=w.Layout(width='100%', min_width='0', margin='0'))
        panel.add_class('tw-plot-results-' + kind)
        def changed(change):
            if self._syncing:
                return
            folded = change['new'] is None
            self.folds[key] = folded
            if self.on_fold_change is not None:
                self.on_fold_change(key, folded)
        panel.observe(changed, names='selected_index')
        self._panels[key] = panel
        self._owned.append(panel)
        return panel

    def sync(self):
        """Keep collapsed branches alike when switching between static and interactive."""
        self._syncing = True
        try:
            for key, panel in self._panels.items():
                panel.selected_index = None if self.folds.get(key, False) else 0
        finally:
            self._syncing = False

    def apply_layout(self, alignment='left', sizing='same'):
        for grid, cards in self._grids:
            grid.layout.justify_content = 'center' if alignment == 'centre' else 'flex-start'
            for card in cards:
                # One width across the whole gallery, or distribute each row's
                # available width among however many plots it contains.
                card.layout.flex = ('1 1 min(100%, 420px)' if sizing == 'fill' else
                                    '0 0 min(100%, 520px)')
                card.layout.max_width = '100%'

    def show(self, items, cards):
        self.clear()
        self._items, self._cards = list(items), list(cards)
        if not items or not all('gallery' in item for item in items):
            self.board.children = tuple(cards)
            return
        self.grouped = True
        self.board.add_class('tw-grouped-plot-board')
        hierarchy = OrderedDict()
        for item, card in zip(items, cards):
            category, key, label = item['gallery']
            entries = hierarchy.setdefault(category, OrderedDict())
            entries.setdefault((key, label), []).append(card)
        w = self.w
        sections = []
        for category, entries in hierarchy.items():
            subgroups = []
            total = 0
            for (key, label), members in entries.items():
                count = len(members)
                total += count
                grid = w.Box(children=members, layout=w.Layout(
                    width='100%', min_width='0', grid_gap='16px', align_items='flex-start',
                    display='flex', flex_flow='row wrap'))
                self._grids.append((grid, members))
                self._owned.append(grid)
                subgroups.append(self._panel((category, key),
                    f'{label} ({count})', grid, 'card'))
            body = w.VBox(subgroups, layout=w.Layout(width='100%', min_width='0', grid_gap='6px'))
            self._owned.append(body)
            unit = 'plot' if total == 1 else 'plots'
            sections.append(self._panel((category,), f'{category} ({total} {unit})', body, 'category'))
        self.board.children = tuple(sections)
        self.board.layout.max_width = 'none'
        self.board.layout.grid_template_columns = 'minmax(0, 1fr)'

    def retain_items(self, keys):
        """Remove cards in place, preserving surviving containers and folds."""
        keys = set(keys)
        kept = [(item, card) for item, card in zip(self._items, self._cards) if item['key'] in keys]
        if len(kept) == len(self._items):
            return
        self.reconcile_items([item for item, _ in kept], [card for _, card in kept])

    def reconcile_items(self, items, cards):
        """Update memberships without replacing surviving sections or grids."""
        if not items:
            self.clear()
            return
        grouped = all('gallery' in item for item in items)
        if grouped != self.grouped:
            self.show(items, cards)
            return
        self._items, self._cards = list(items), list(cards)
        if not grouped:
            if tuple(cards) != self.board.children:
                self.board.children = tuple(cards)
            return
        hierarchy = OrderedDict()
        for item, card in zip(items, cards):
            category, key, label = item['gallery']
            hierarchy.setdefault(category, OrderedDict()).setdefault((key, label), []).append(card)
        previous = dict(self._panels)
        owned, panels, grids = set(), {}, []
        previous_syncing, self._syncing = self._syncing, True
        try:
            sections = []
            for category, entries in hierarchy.items():
                subgroups, total = [], 0
                for (key, label), members in entries.items():
                    identity = (category, key)
                    panel = previous.get(identity)
                    if panel is None:
                        grid = self.w.Box(layout=self.w.Layout(width='100%', min_width='0', grid_gap='16px',
                            align_items='flex-start', display='flex', flex_flow='row wrap'))
                        self._owned.append(grid)
                        panel = self._panel(identity, '', grid, 'card')
                    else:
                        grid = panel.children[0]
                    if tuple(members) != grid.children:
                        grid.children = tuple(members)
                    panel.set_title(0, f'{label} ({len(members)})')
                    total += len(members)
                    subgroups.append(panel)
                    panels[identity] = panel
                    grids.append((grid, members))
                    owned.update((grid, panel))
                panel = previous.get((category,))
                if panel is None:
                    body = self.w.VBox(layout=self.w.Layout(width='100%', min_width='0', grid_gap='6px'))
                    self._owned.append(body)
                    panel = self._panel((category,), '', body, 'category')
                else:
                    body = panel.children[0]
                if tuple(subgroups) != body.children:
                    body.children = tuple(subgroups)
                unit = 'plot' if total == 1 else 'plots'
                panel.set_title(0, f'{category} ({total} {unit})')
                panels[category,] = panel
                owned.update((body, panel))
                sections.append(panel)
            if tuple(sections) != self.board.children:
                self.board.children = tuple(sections)
            for widget in reversed(self._owned):
                if widget not in owned:
                    close_owned_widget(widget)
            self._owned = [widget for widget in self._owned if widget in owned]
            self._panels, self._grids = panels, grids
        finally:
            self._syncing = previous_syncing


def plot_entry_heading(item):
    from matplotlib.colors import to_hex

    color = item.get('group_color')
    swatch = (f'<span aria-hidden="true" style="display:inline-block;width:.75em;height:.75em;'
              f'border-radius:2px;background:{to_hex(color)};'
              'border:1px solid var(--tw-control-border,#94a3b8);margin-right:.45em"></span>'
              if color else '')
    return '<b>' + swatch + escape(item['label']) + '</b>'


def plot_entry_status(item):
    """Visible, accessible progress and error text shared by cards and popups."""
    if item.get('updating'):
        previous = ' Previous plot shown.' if item.get('result') is not None else ''
        return ('<style>@keyframes tw-plot-spin{to{transform:rotate(360deg)}}'
                '.tw-plot-spinner{display:inline-block;width:.8em;height:.8em;margin-right:.45em;'
                'border:2px solid currentColor;border-right-color:transparent;border-radius:50%;'
                'animation:tw-plot-spin .8s linear infinite;vertical-align:-.1em}'
                '@media(prefers-reduced-motion:reduce){.tw-plot-spinner{animation:none}}</style>'
                '<div role="status" aria-live="polite"><span class="tw-plot-spinner" aria-hidden="true"></span>'
                'Updating…' + previous + '</div>')
    if item.get('error'):
        return '<div role="alert"><b>Unavailable:</b> ' + escape(str(item['error'])) + '</div>'
    if item.get('stale'):
        previous = ' Previous plot shown.' if item.get('result') is not None else ''
        return '<div role="status">Not up to date.' + previous + '</div>'
    if item.get('pending'):
        return '<div role="status">Waiting to calculate.</div>'
    if item.get('result') is None:
        return '<div role="alert">Unavailable: No valid curves.</div>'
    return ''


def plot_entry_warning(item):
    if not item.get('warning'):
        return ''
    return ('<div style="background:var(--tw-warning-bg,#fff7e6);color:var(--tw-warning-text,inherit);'
            'border-left:3px solid var(--tw-warning-border,#d97706);padding:8px;white-space:normal">'
            + escape(item['warning']) + '</div>')
