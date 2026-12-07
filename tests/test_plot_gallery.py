from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from selection_fixture import make_fixture
from tensile_considere import FAMILY, OVERLAY_FAMILY
from tensile_workbench import TensileWorkbench


class PlotGalleryTests(unittest.TestCase):
    def test_grouped_gallery_uses_picker_order_and_preserves_independent_folds(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            app = TensileWorkbench(root)
            controls = app.analysis_ui.children
            self.assertLess(controls.index(app.plot_options), controls.index(app.plot_display_options))
            self.assertIs(app.plot_picker.ui.children[-2], app.plot_picker.status)
            for key in ('work_hardening_landmark', 'landmark', 'representative', FAMILY, OVERLAY_FAMILY, 'uts_vs_el'):
                app.family_boxes[key].value = True
            app.controls['show_both_versions'].value = True
            app.update(save=False)
            self.assertEqual([r['state']['family'] for r in app._results],
                             ['landmark', 'landmark', 'representative', 'representative',
                              'work_hardening_landmark', 'work_hardening_landmark',
                              FAMILY, OVERLAY_FAMILY, 'uts_vs_el', 'uts_vs_el'])
            titles = [item.titles[0] for item in app.viewer.board.children]
            self.assertEqual(titles, ['Tensile response (4 plots)', 'Work hardening (4 plots)',
                                      'Properties & trends (2 plots)'])
            tensile, hardening, properties = app.viewer.board.children
            landmark, representative = tensile.children[0].children
            ordinary, considere = hardening.children[0].children
            self.assertEqual([card.titles[0] for card in (landmark, representative, ordinary, considere)],
                             ['Landmark tensile average (2)', 'Representative tensile curves (2)',
                              'Landmark-derived work hardening (2)', 'Considère criterion (2)'])
            self.assertEqual(len(considere.children[0].children), 2)
            self.assertEqual(landmark.children[0].layout.flex_flow, 'row wrap')
            self.assertEqual(landmark.children[0].layout.justify_content, 'flex-start')
            self.assertEqual(landmark.children[0].children[0].layout.flex, '0 0 min(100%, 520px)')
            self.assertEqual(app.viewer.board.layout.max_width, 'none')
            self.assertIn('tw-content-width', app.pages.layout.width)
            self.assertEqual(app.results_ui.layout.width, '100%')
            self.assertIn(app.results_ui, app.ui.children)
            self.assertNotIn(app.results_ui, app.pages.children)
            self.assertNotIn(app.controls['columns'], app.viewer.static.toolbar.children)
            app.pages.selected_index = 1
            self.assertEqual(app.results_ui.layout.display, 'none')
            app.pages.selected_index = 0
            self.assertEqual(app.results_ui.layout.display, '')

            baseline_results = tuple(map(id, app._results))
            app.controls['gallery_alignment'].value = 'centre'
            app.controls['gallery_sizing'].value = 'fill'
            self.assertEqual(landmark.children[0].layout.justify_content, 'center')
            self.assertEqual(landmark.children[0].children[0].layout.flex, '1 1 min(100%, 420px)')
            self.assertEqual(baseline_results, tuple(map(id, app._results)))

            landmark.selected_index = None
            tensile, hardening, properties = app.viewer.board.children
            hardening.selected_index = None
            tensile, hardening, properties = app.viewer.board.children
            self.assertIsNone(tensile.children[0].children[0].selected_index)
            self.assertEqual(tensile.children[0].children[1].selected_index, 0)
            self.assertEqual(properties.selected_index, 0)
            hidden = [item for item in app.viewer.items if item.get('pending')]
            self.assertEqual(len(hidden), 6)
            self.assertTrue(all('result' not in item for item in hidden))
            with patch.object(app.session, 'render', wraps=app.session.render) as render:
                app.update(save=False)
                self.assertEqual({c.args[0]['family'] for c in render.call_args_list},
                                 {'representative', 'uts_vs_el'})
                self.assertEqual(len(app._results), 4)
                self.assertIn('6 folded', app.status.value)
                render.reset_mock()

                app.controls['renderer'].value = 'plotly'
                tensile2, hardening2, _ = app.viewer.board.children
                self.assertIsNone(hardening2.selected_index)
                self.assertIsNone(tensile2.children[0].children[0].selected_index)
                hardening2.selected_index = 0
                self.assertEqual({c.args[0]['family'] for c in render.call_args_list},
                                 {'work_hardening_landmark', FAMILY, OVERLAY_FAMILY})
                self.assertEqual(len(app._results), 8)
                app.controls['renderer'].value = 'static'
                tensile3, hardening3, _ = app.viewer.board.children
                self.assertEqual(hardening3.selected_index, 0)
                self.assertIsNone(tensile3.children[0].children[0].selected_index)
