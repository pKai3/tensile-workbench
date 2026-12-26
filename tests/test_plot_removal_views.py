"""Removing output choices preserves surviving gallery widgets and exploration."""
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import ipywidgets as w
import matplotlib.pyplot as plt

from tensile.ui.plot_view import DualPlotView, PlotView
from tensile.plotting.plotly import PlotlyView


class PlotRemovalViewTests(WidgetTestCase):
    def controls(self):
        return w.Dropdown(options=[1, 2], value=1), w.IntSlider(value=640, min=300, max=1200)

    def items(self):
        figure, axis = plt.subplots()
        self.addCleanup(plt.close, figure)
        axis.plot([0, 1], [0, 1], label='Synthetic')
        result = {'figure': figure, 'svg': b'<svg xmlns="http://www.w3.org/2000/svg"/>'}
        return [
            {'key': 'a', 'label': 'A', 'result': result, 'gallery': ('Response', 'mean', 'Mean')},
            {'key': 'b', 'label': 'B', 'result': result, 'gallery': ('Response', 'mean', 'Mean')},
            {'key': 'c', 'label': 'C', 'pending': True, 'gallery': ('Response', 'other', 'Other')},
            {'key': 'd', 'label': 'D', 'error': 'Synthetic unavailable', 'gallery': ('Properties', 'trend', 'Trend')},
        ]

    def test_static_removes_cards_and_empty_groups_preserving_folds_and_popup(self):
        view = PlotView(w, *self.controls(), folds={('Response',): True})
        self.addCleanup(view.clear)
        view.set_items(self.items())
        section = view.gallery._panels['Response',]
        mean = view.gallery._panels['Response', 'mean']
        grid = mean.children[0]
        retained_card = view._cards[1]
        removed_widgets = list(view._item_widgets['a']) + list(view._item_widgets['d'])
        removed_panel = view.gallery._panels['Properties',]
        view.open_focus('b')
        image = view.focus_image.value
        with patch.object(view.gallery, 'show', side_effect=AssertionError('Gallery rebuilt')):
            view.retain_items({'b', 'c'})
        self.assertIs(view.board.children[0], section)
        self.assertIs(view.gallery._panels['Response', 'mean'], mean)
        self.assertIs(mean.children[0], grid)
        self.assertEqual(grid.children, (retained_card,))
        self.assertIsNone(section.selected_index)
        self.assertEqual(section.titles, ('Response (2 plots)',))
        self.assertEqual(mean.titles, ('Mean (1)',))
        self.assertEqual(view._focused_key, 'b')
        self.assertEqual(view.choice.value, 'b')
        self.assertEqual(view.focus_image.value, image)
        self.assertEqual(view.focus_popup.overlay.layout.display, 'flex')
        self.assertTrue(all(widget.comm is None for widget in removed_widgets))
        self.assertIsNone(removed_panel.comm)
        view.retain_items({'c'})
        self.assertIsNone(view._focused_key)
        self.assertEqual(view.focus_popup.overlay.layout.display, 'none')
        view.retain_items(set(), 'No outputs selected.')
        self.assertEqual(view.board.children, ())
        self.assertEqual(view.empty.value, 'No outputs selected.')
        self.assertFalse(view.gallery.grouped)
        self.assertEqual(view._owned, [])

    def test_plain_static_gallery_keeps_surviving_card(self):
        view = PlotView(w, *self.controls())
        self.addCleanup(view.clear)
        items = [{key: value for key, value in item.items() if key != 'gallery'} for item in self.items()[:2]]
        view.set_items(items)
        card = view._cards[1]
        view.retain_items({'b'})
        self.assertEqual(view.board.children, (card,))
        self.assertEqual([item['key'] for item in view._items], ['b'])

    def test_plotly_preserves_charts_zoom_lazy_frames_and_open_popup(self):
        view = PlotlyView(w, *self.controls())
        self.addCleanup(view.clear)
        items = self.items()
        items[2] = {**items[2], 'result': items[0]['result']}
        items[2].pop('pending')
        view.set_items(items)
        self.assertTrue(view._ensure_chart('a'))
        self.assertTrue(view._ensure_chart('b'))
        chart, frame, card = view._charts['b'], view._frames['b'], view._cards['b']
        lazy_frame = view._frames['c']
        removed_chart, removed_frame = view._charts['a'], view._frames['a']
        chart.update_xaxes(range=[.2, .8])
        chart.data[0].visible = 'legendonly'
        view.open_focus('b')
        popup = view._popup_chart
        popup.update_xaxes(range=[.3, .7])
        with patch('tensile_plotly.figure_to_plotly', side_effect=AssertionError('Plot converted')):
            view.retain_items({'b', 'c'})
        self.assertIs(view._charts['b'], chart)
        self.assertIs(view._frames['b'], frame)
        self.assertIs(view._cards['b'], card)
        self.assertIs(view._frames['c'], lazy_frame)
        self.assertNotIn('c', view._charts)
        self.assertEqual(chart.layout.xaxis.range, (.2, .8))
        self.assertEqual(chart.data[0].visible, 'legendonly')
        self.assertIs(view._popup_chart, popup)
        self.assertEqual(popup.layout.xaxis.range, (.3, .7))
        self.assertEqual(view.choice.value, 'b')
        self.assertIsNone(removed_chart.comm)
        self.assertIsNone(removed_frame.comm)
        self.assertFalse(view._ensure_chart('a', removed_frame))
        view.retain_items({'c'})
        self.assertIsNone(view._focused_key)
        self.assertIsNone(view._popup_chart)
        self.assertIsNone(chart.comm)
        self.assertIsNone(popup.comm)

    def test_dual_view_prunes_both_views_without_constructing_or_converting(self):
        renderer = w.Dropdown(options=['static', 'plotly'], value='static')
        view = DualPlotView(w, *self.controls(), renderer)
        self.addCleanup(view.clear)
        view.set_items(self.items())
        view.retain_items({'a', 'b'})
        self.assertIsNone(view.plotly)
        renderer.value = 'plotly'
        view.plotly._ensure_chart('b')
        chart = view.plotly._charts['b']
        static_card = view.static._cards[1]
        renderer.value = 'static'
        with patch('tensile_plotly.figure_to_plotly', side_effect=AssertionError('Plot converted')):
            view.retain_items({'b'})
            renderer.value = 'plotly'
        self.assertIs(view.plotly._charts['b'], chart)
        self.assertIs(view.static._cards[0], static_card)
        self.assertEqual([item['key'] for item in view.items], ['b'])
        self.assertEqual([item['key'] for item in view.plotly._items], ['b'])
        self.assertTrue(view._plotly_current)

    def test_static_progress_and_completion_replace_only_the_target_card(self):
        view = PlotView(w, *self.controls())
        self.addCleanup(view.clear)
        items = self.items()[:2]
        view.set_items(items)
        old_a, kept_b = view._cards
        section = view.gallery._panels['Response',]
        grid = view.gallery._panels['Response', 'mean'].children[0]
        view.open_focus('a')
        view.reconcile_items([{**item, 'updating': True, 'render_key': 'next'} for item in items])
        self.assertIs(view._cards[0], old_a)
        self.assertIs(view._cards[1], kept_b)
        status = view._item_parts['a']['status'].value
        self.assertIn('Updating…', status)
        self.assertIn('Previous plot shown', status)
        self.assertIn('@keyframes', status)
        self.assertIn('role="status"', status)
        self.assertEqual(view.focus_status.value, status)
        updated = {**items[0], 'result': {**items[0]['result'], 'svg': b'<svg>updated</svg>'}}
        with patch.object(view.gallery, 'show', side_effect=AssertionError('Gallery rebuilt')):
            view.replace_item(updated)
        self.assertIsNone(old_a.comm)
        self.assertIs(view._cards[1], kept_b)
        self.assertIs(view.gallery._panels['Response',], section)
        self.assertIs(view.gallery._panels['Response', 'mean'].children[0], grid)
        self.assertEqual(view._focused_key, 'a')
        self.assertEqual(view.focus_status.layout.display, 'none')
        self.assertEqual(view._item_parts['a']['status'].layout.display, 'none')
        extra = {**items[1], 'key': 'extra', 'label': 'Extra', 'gallery': ('New section', 'extra', 'Extra')}
        view.reconcile_items([extra, updated, view._items[1]])
        self.assertIs(view._cards[2], kept_b)
        self.assertIs(view.gallery._panels['Response',], section)
        self.assertEqual([panel.titles[0] for panel in view.board.children],
                         ['New section (1 plot)', 'Response (2 plots)'])
        view.replace_item({key: value for key, value in {**updated, 'error': 'Synthetic failure'}.items() if key != 'result'})
        self.assertIsNone(view._focused_key)
        self.assertIn('Synthetic failure', view._item_parts['a']['status'].value)
        self.assertIn('role="alert"', view._item_parts['a']['status'].value)

    def test_plotly_incremental_completion_preserves_other_zoom_and_popup(self):
        view = PlotlyView(w, *self.controls())
        self.addCleanup(view.clear)
        items = self.items()[:2]
        view.set_items(items)
        view._ensure_chart('a')
        view._ensure_chart('b')
        old_a, kept_b = view._charts['a'], view._charts['b']
        kept_card, kept_frame = view._cards['b'], view._frames['b']
        kept_b.update_xaxes(range=[.2, .8])
        view.open_focus('b')
        popup = view._popup_chart
        popup.update_xaxes(range=[.3, .7])
        view.mark_pending({'a', 'b'})
        self.assertIs(view._popup_chart, popup)
        self.assertIn('Updating…', view.focus_status.value)
        with patch('tensile_plotly.figure_to_plotly', side_effect=AssertionError('Peer converted')):
            view.replace_item({**items[0], 'result': dict(items[0]['result'])})
        self.assertIsNone(old_a.comm)
        self.assertIs(view._charts['b'], kept_b)
        self.assertIs(view._cards['b'], kept_card)
        self.assertIs(view._frames['b'], kept_frame)
        self.assertIs(view._popup_chart, popup)
        self.assertEqual(kept_b.layout.xaxis.range, (.2, .8))
        self.assertEqual(popup.layout.xaxis.range, (.3, .7))
        view.reconcile_items([{**item, 'updating': False, 'stale': True} if item['key'] == 'b' else item
                              for item in view._items])
        self.assertIs(view._charts['b'], kept_b)
        self.assertIs(view._popup_chart, popup)
        self.assertIn('Not up to date', view.focus_status.value)
        self.assertNotIn('tw-plot-spinner', view.focus_status.value)
        view.replace_item({**items[1], 'result': dict(items[1]['result'])})
        self.assertIsNot(view._charts['b'], kept_b)
        self.assertIsNot(view._popup_chart, popup)
        self.assertEqual(view._focused_key, 'b')
        self.assertEqual(view.focus_status.layout.display, 'none')
        self.assertIsNone(popup.comm)
        view.replace_item({'key': 'b', 'label': 'B', 'gallery': items[1]['gallery'], 'error': 'Failed'})
        self.assertIsNone(view._focused_key)
        self.assertNotIn('b', view._charts)
        self.assertIn('Failed', view._item_parts['b']['status'].value)

    def test_dual_background_operations_do_not_call_public_clear_callback(self):
        renderer = w.Dropdown(options=['static', 'plotly'], value='plotly')
        view = DualPlotView(w, *self.controls(), renderer)
        self.addCleanup(view.clear)
        cleared = []
        view.on_clear = lambda: cleared.append(True)
        items = self.items()[:2]
        view.reconcile_items([{**item, 'updating': True} for item in items])
        self.assertIsNotNone(view.plotly)
        self.assertIs(view.active, view.plotly)
        view.mark_pending({'a'})
        self.assertIn('Updating…', view.static._item_parts['a']['status'].value)
        self.assertIn('Updating…', view.plotly._item_parts['a']['status'].value)
        view.replace_item(items[0])
        view.retain_items({'a'})
        view.set_items(items)
        self.assertEqual(cleared, [])
        view.clear()
        self.assertEqual(cleared, [True])


if __name__ == '__main__':
    unittest.main()
