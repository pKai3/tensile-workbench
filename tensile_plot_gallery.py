"""Shared category/card folding and responsive packing for the plot results."""
from collections import OrderedDict


class GalleryGroups:
    def __init__(self, widgets, board, folds):
        self.w, self.board, self.folds = widgets, board, folds
        self._owned, self._panels = [], {}
        self.grouped = False

    def clear(self):
        self.board.children = ()
        self.board.remove_class('tw-grouped-plot-board')
        for item in reversed(self._owned):
            item.close()
        self._owned, self._panels = [], {}
        self.grouped = False

    def _panel(self, key, title, body, kind):
        w = self.w
        panel = w.Accordion(children=[body], titles=[title],
                            selected_index=None if self.folds.get(key, False) else 0,
                            layout=w.Layout(width='100%', min_width='0', margin='0'))
        panel.add_class('tw-plot-results-' + kind)
        panel.observe(lambda change: self.folds.__setitem__(key, change['new'] is None),
                      names='selected_index')
        self._panels[key] = panel
        self._owned.append(panel)
        return panel

    def sync(self):
        """Keep collapsed branches alike when switching between static and interactive."""
        for key, panel in self._panels.items():
            panel.selected_index = None if self.folds.get(key, False) else 0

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
                grid = w.GridBox(children=members, layout=w.Layout(
                    width='100%', min_width='0', grid_gap='16px', align_items='flex-start',
                    grid_template_columns='repeat(auto-fit, minmax(min(100%, 420px), 1fr))'))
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
