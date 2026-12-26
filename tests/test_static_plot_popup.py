"""The static plot gallery opens a fitted modal without changing plot results."""
import unittest
from tests.widget_fixture import WidgetTestCase

import ipywidgets as w

from tensile.ui.plot_view import PlotView


class Figure:
    def get_size_inches(self):
        return (6, 4)


class StaticPlotPopupTests(WidgetTestCase):
    def test_fitted_popup_switches_and_returns_to_gallery(self):
        view = PlotView(w, w.Dropdown(options=[1, 2], value=1),
                        w.IntSlider(value=640, min=300, max=1200))
        self.addCleanup(view.clear)
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400"/>'
        view.set_items([{'key': key, 'label': label, 'result': {'figure': Figure(), 'svg': svg}}
                        for key, label in [('one', 'First'), ('two', 'Second')]])

        view.open_focus('one')
        self.assertEqual(view.focus_popup.overlay.layout.display, 'flex')
        self.assertNotEqual(view.board.layout.display, 'none')
        self.assertIsNone(view.focus_popup.dialog.layout.height)
        self.assertIn('calc(', view.focus_popup.dialog.layout.width)
        self.assertEqual(view.viewport.layout.overflow, 'hidden')
        self.assertEqual(view.focus_popup.body.layout.overflow, 'hidden')
        self.assertIn('object-fit:contain', view.focus_image.value)
        self.assertIn('alt="First"', view.focus_image.value)

        view.choice.value = 'two'
        self.assertEqual(view._focused_key, 'two')
        self.assertIn('alt="Second"', view.focus_image.value)
        view.focus_popup.done.click()
        self.assertEqual(view.focus_popup.overlay.layout.display, 'none')
        self.assertIsNone(view._focused_key)
        self.assertNotEqual(view.board.layout.display, 'none')

    def test_arrow_navigation_groups_and_skips_unavailable_plots(self):
        view = PlotView(w, w.Dropdown(options=[1]), w.IntSlider(value=640, min=300, max=1200))
        self.addCleanup(view.clear)
        result = {'figure': Figure(), 'svg': b'<svg/>'}
        view.set_items([
            {'key': key, 'label': key, 'result': result if key != 'b' else None,
             'gallery': (section, key, key)}
            for key, section in [('a','Tensile response'), ('b','Work hardening'),
                                 ('c','Work hardening'), ('d','Properties & trends')]
        ])
        self.assertEqual(view.focus_popup.events.plot_sections,
                         ['Tensile response', 'Work hardening', 'Properties & trends'])
        def step(direction):
            view.focus_popup._handle_event(None, {'action': 'step_plot', 'direction': direction}, [])
        view.open_focus('a')
        step(-1)
        self.assertEqual(view._focused_key, 'a')
        step(1)
        self.assertEqual(view._focused_key, 'c')
        step(1)
        step(1)
        self.assertEqual(view._focused_key, 'd')
        step(-1)
        self.assertEqual(view._focused_key, 'c')
        view.close_focus()
        step(1)
        self.assertIsNone(view._focused_key)


if __name__ == '__main__':
    unittest.main()
