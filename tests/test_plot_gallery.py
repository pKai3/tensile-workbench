from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
import shutil

from selection_fixture import make_fixture
from tensile_considere import FAMILY, OVERLAY_FAMILY
from tensile_workbench import TensileWorkbench


class PlotGalleryTests(unittest.TestCase):
    def test_grouped_gallery_uses_picker_order_and_preserves_independent_folds(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            app = TensileWorkbench(root)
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
            self.assertIn('auto-fit', landmark.children[0].layout.grid_template_columns)
            self.assertEqual(app.viewer.board.layout.max_width, 'none')
            self.assertNotIn(app.controls['columns'], app.viewer.static.toolbar.children)
            baseline_results = tuple(map(id, app._results))
            landmark.selected_index = None
            hardening.selected_index = None
            self.assertEqual(representative.selected_index, 0)
            self.assertEqual(properties.selected_index, 0)
            self.assertEqual(baseline_results, tuple(map(id, app._results)))

            app.controls['renderer'].value = 'plotly'
            tensile2, hardening2, _ = app.viewer.board.children
            self.assertIsNone(hardening2.selected_index)
            self.assertIsNone(tensile2.children[0].children[0].selected_index)
            hardening2.selected_index = 0
            app.controls['renderer'].value = 'static'
            self.assertEqual(hardening.selected_index, 0)
            app.update(save=False)
            tensile3, hardening3, _ = app.viewer.board.children
            self.assertEqual(hardening3.selected_index, 0)
            self.assertIsNone(tensile3.children[0].children[0].selected_index)
