"""Shared category/card folding and responsive packing for the plot results."""
from collections import OrderedDict
from html import escape


class GalleryGroups:
    def __init__(self, widgets, board, folds):
        self.w, self.board, self.folds = widgets, board, folds
        self._owned, self._panels, self._grids = [], {}, []
        self.on_fold_change = None
        self._syncing = False
        self.grouped = False

    def clear(self):
        self.board.children = ()
        self.board.remove_class('tw-grouped-plot-board')
        for item in reversed(self._owned):
            item.close()
        self._owned, self._panels, self._grids = [], {}, []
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


def plot_entry_heading(item):
    from matplotlib.colors import to_hex

    color = item.get('group_color')
    swatch = (f'<span aria-hidden="true" style="display:inline-block;width:.75em;height:.75em;'
              f'border-radius:2px;background:{to_hex(color)};'
              'border:1px solid var(--tw-control-border,#94a3b8);margin-right:.45em"></span>'
              if color else '')
    return '<b>' + swatch + escape(item['label']) + '</b>'
