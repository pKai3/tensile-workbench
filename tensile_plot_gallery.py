"""Shared category/card folding and responsive packing for the plot results."""
from collections import Counter, OrderedDict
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
            item.close()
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
        self._items = [item for item, _ in kept]
        self._cards = [card for _, card in kept]
        if not self.grouped:
            self.board.children = tuple(self._cards)
            return
        retained = set(self._cards)
        labels, counts = {}, Counter()
        for item in self._items:
            category, key, label = item['gallery']
            labels[category, key] = label
            counts[category, key] += 1
            counts[category,] += 1
        owned, panels, grids = set(), {}, []
        previous_syncing, self._syncing = self._syncing, True
        try:
            for grid, cards in self._grids:
                members = [card for card in cards if card in retained]
                if members:
                    if tuple(members) != grid.children:
                        grid.children = tuple(members)
                    grids.append((grid, members))
                    owned.add(grid)
            for key, panel in self._panels.items():
                if len(key) == 2 and counts[key]:
                    panel.set_title(0, f'{labels[key]} ({counts[key]})')
                    panels[key] = panel
                    owned.add(panel)
            for key, panel in self._panels.items():
                if len(key) != 1 or not counts[key]:
                    continue
                body = panel.children[0]
                members = tuple(child for child in body.children if child in owned)
                if members != body.children:
                    body.children = members
                unit = 'plot' if counts[key] == 1 else 'plots'
                panel.set_title(0, f'{key[0]} ({counts[key]} {unit})')
                panels[key] = panel
                owned.update((body, panel))
            sections = tuple(panel for panel in self.board.children if panel in owned)
            if sections != self.board.children:
                self.board.children = sections
            for widget in reversed(self._owned):
                if widget not in owned:
                    widget.close()
            self._owned = [widget for widget in self._owned if widget in owned]
            self._panels, self._grids = panels, grids
            if not self._items:
                self.grouped = False
                self.board.remove_class('tw-grouped-plot-board')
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
