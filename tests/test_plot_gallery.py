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
    def test_deselect_removes_all_variants_without_calculation_and_keeps_exports_current(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            app = TensileWorkbench(root)
            for family in ('representative', 'uts_vs_el'):
                app.family_boxes[family].value = True
            app.controls['show_both_versions'].value = True
            app.update(save=False)
            kept = [r for r in app._results if r['state']['family'] == 'uts_vs_el']
            kept_cards = [card for item, card in zip(app.viewer.static._items, app.viewer.static._cards)
                          if item['family'] == 'uts_vs_el']
            removed_key = next(item['key'] for item in app.viewer.items if item['family'] == 'representative')
            app.viewer.static.open_focus(removed_key)
            app.controls['live_update'].value = True
            with patch.object(app, 'update') as update, patch.object(app.session, 'render') as render, \
                    patch.object(app, '_refresh_properties') as properties:
                app.family_boxes['representative'].value = False
                update.assert_not_called()
                render.assert_not_called()
                properties.assert_not_called()
            self.assertEqual(list(map(id, app._results)), list(map(id, kept)))
            self.assertEqual(list(map(id, app.viewer.static._cards)), list(map(id, kept_cards)))
            self.assertEqual({item['family'] for item in app.viewer.items}, {'uts_vs_el'})
            self.assertIsNone(app.viewer.static._focused_key)
            self.assertEqual(app._signature, app._current_signature())
            self.assertFalse(app.export_button.disabled)
            self.assertEqual(app._current()['settings']['families'], ['uts_vs_el'])
            self.assertTrue(all(r['state']['families'] == ['uts_vs_el'] for r in app._results))
            with patch.object(app.session, 'export', return_value=root / 'fake-export') as export:
                app._export()
                self.assertEqual(list(map(id, export.call_args.args[0])), list(map(id, kept)))
            with patch.object(app, 'update') as update, patch.object(app, '_refresh_properties') as properties:
                app.family_boxes['uts_vs_el'].value = False
                update.assert_not_called()
                properties.assert_not_called()
            self.assertEqual(app._results, [])
            self.assertEqual(app.viewer.items, [])
            self.assertEqual(app.viewer.board.children, ())
            self.assertTrue(app.export_button.disabled)

    def test_deselect_with_pending_popup_edits_does_not_recalculate_or_validate_stale_results(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            app = TensileWorkbench(root)
            for family in ('representative', 'uts_vs_el'):
                app.family_boxes[family].value = True
            app.update(save=False)
            app.controls['live_update'].value = True
            app.plot_picker.open_settings('representative')
            app.title_inputs['uts_vs_el'].value = 'Pending new title'
            self.assertTrue(app._plot_settings_pending)
            with patch.object(app, 'update') as update, patch.object(app.session, 'render') as render, \
                    patch.object(app, '_refresh_properties') as properties:
                app.family_boxes['representative'].value = False
                update.assert_not_called()
                render.assert_not_called()
                properties.assert_not_called()
            self.assertFalse(app.plot_picker.settings_open)
            self.assertFalse(app._plot_settings_pending)
            self.assertNotEqual(app._signature, app._current_signature())
            self.assertTrue(app.export_button.disabled)
            self.assertEqual({item['family'] for item in app.viewer.items}, {'uts_vs_el'})

    def test_deselect_does_not_mark_an_added_uncalculated_family_ready(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            app = TensileWorkbench(root)
            for family in ('representative', 'uts_vs_el'):
                app.family_boxes[family].value = True
            app.update(save=False)
            app.family_boxes['ys_vs_el'].value = True
            with patch.object(app, 'update') as update:
                app.family_boxes['representative'].value = False
                update.assert_not_called()
            self.assertTrue(app.export_button.disabled)
            self.assertNotEqual(app._signature, app._current_signature())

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
