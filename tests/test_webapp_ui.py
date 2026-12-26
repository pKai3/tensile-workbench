from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tensile.app.workbench import graph_menu_options, NEW_GRAPH_ACTION
import launch_workbench


class WebAppTests(WidgetTestCase):
    def make_app(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        shutil.copy2(ROOT / 'tensile_core.py', root / 'tensile_core.py')
        project = json.loads((ROOT / 'tensile_workbench_defaults.json').read_text())
        base = project['graphs'][0]
        project['graphs'] = []
        for index, name in enumerate(('Baseline', 'New graph', 'Annealed')):
            graph = deepcopy(base)
            graph.update(id=str(index), name=name)
            graph['definition']['name'] = name
            graph['settings'].update(groups=[], families=[], live_update=False)
            project['graphs'].append(graph)
        project['selected_graph'] = '0'
        for name in ('tensile_workbench_defaults.json', 'tensile_workbench.project.json'):
            (root / name).write_text(json.dumps(project))
        (root / 'data').mkdir()
        with redirect_stdout(io.StringIO()):
            return self.make_workbench(root, data_dir=root / 'data', output_dir=root / 'output')

    def test_drafts_follow_named_graphs_and_create_action_is_always_last(self):
        app = self.make_app()
        before = deepcopy(app.store.data['graphs'])
        self.assertEqual(app.graph.options, (('Baseline', '0'), ('Annealed', '2'),
                                           ('Untitled analysis (draft)', '1'), ('＋ Create new analysis…', NEW_GRAPH_ACTION)))
        self.assertEqual(app.store.data['graphs'], before)
        self.assertEqual(app.graph.value, '0')
        # Current drafts use the same presentation as older saved drafts.
        current = deepcopy(before)
        current[1]['name'] = 'New analysis 2'
        self.assertEqual(graph_menu_options(current)[-2], ('Untitled analysis 2 (draft)', '1'))
        # A user-named analysis that includes "graph" is never relabelled.
        current[1]['name'] = 'My graph of heat treatments'
        self.assertIn(('My graph of heat treatments', '1'), graph_menu_options(current))

    def test_create_action_creates_once_and_is_never_saved_as_a_graph_id(self):
        app = self.make_app()
        app.graph.value = NEW_GRAPH_ACTION
        self.assertEqual(len(app.store.data['graphs']), 4)
        self.assertNotEqual(app.graph.value, NEW_GRAPH_ACTION)
        self.assertEqual(app.graph.options[-1][1], NEW_GRAPH_ACTION)
        self.assertEqual(app.store.data['selected_graph'], app.graph.value)
        self.assertNotIn(NEW_GRAPH_ACTION, [g['id'] for g in app.store.data['graphs']])
        self.assertEqual(app.store.data['graphs'][-1]['name'], 'New analysis')
        self.assertEqual(app.store.data['graphs'][1]['name'], 'New graph')
        app.name.value = 'Tempered'
        self.assertEqual(app.graph.options[-1][1], NEW_GRAPH_ACTION)
        self.assertIn(('Tempered', app.graph.value), app.graph.options)
        saved = json.loads(app.store.path.read_text())
        self.assertEqual(saved['graphs'][-1]['name'], 'Tempered')

    def test_failed_creation_restores_real_selection_and_preserves_graphs(self):
        app = self.make_app()
        app.save_current()
        before = app.store.path.read_bytes()
        with patch.object(app.store, 'add_graph', side_effect=RuntimeError('synthetic conflict')):
            app.graph.value = NEW_GRAPH_ACTION
        self.assertEqual(app.graph.value, '0')
        self.assertEqual(app.store.path.read_bytes(), before)
        self.assertIn('Could not create analysis', app.save_status.value)

    def test_switching_named_graph_and_refresh_do_not_select_create_action(self):
        app = self.make_app()
        app.graph.value = '2'
        self.assertEqual(app.store.data['selected_graph'], '2')
        before = app.store.path.read_bytes()
        app._refresh_graph_options()
        self.assertEqual(app.graph.value, '2')
        self.assertEqual(app.store.path.read_bytes(), before)

    def test_properties_fold_contains_tables_and_buttons_without_recalculation(self):
        app = self.make_app()
        self.assertFalse(hasattr(app, 'range_button'))
        self.assertFalse(hasattr(app, 'range_from'))
        self.assertEqual(app.controls['renderer'].options[0], ('Static', 'static'))
        self.assertEqual(app.properties_panel.selected_index, 0)
        content = app.properties_panel.children[0]
        self.assertIn(app.tables.ui, content.children)
        self.assertTrue(any(app.table_export_button in getattr(child, 'children', ()) for child in content.children))
        with patch.object(app, '_refresh_properties') as calculate:
            app.properties_panel.selected_index = None
            app.properties_panel.selected_index = 0
            app.tables.review_settings.click()
            self.assertEqual(app.tables.review_popup.overlay.layout.display, 'flex')
            self.assertIn(app.tables.threshold, app.tables.review_popup.body.children)
            app.tables.review_popup.done.click()
            self.assertEqual(app.tables.review_popup.overlay.layout.display, 'none')
        calculate.assert_not_called()

    def test_illustrated_display_modes_keep_saved_settings_compatible(self):
        app = self.make_app()
        app.individual_display.value = 'groups'
        for mode, individuals, both in [('individuals', True, False), ('both', True, True),
                                         ('groups', False, False)]:
            with self.subTest(mode=mode), patch.object(app, '_refresh_properties') as refresh:
                app.individual_display.value = mode
                self.assertEqual(app.controls['show_individuals'].value, individuals)
                self.assertEqual(app.controls['show_both_versions'].value, both)
                saved = app._current()['settings']
                self.assertEqual(saved['show_individuals'], individuals)
                self.assertEqual(saved['show_both_versions'], both)
                refresh.assert_called_once()
        app.controls['renderer'].value = 'plotly'
        app.individual_display.value = 'both'
        app._apply_graph('2')
        app._apply_graph('0')
        self.assertEqual(app.controls['renderer'].value, 'plotly')
        self.assertEqual(app.individual_display.value, 'both')

    def test_reduction_area_opens_next_to_gauge_without_recalculation(self):
        app=self.make_app()
        self.assertEqual(list(app.workspace_tool_buttons)[-2:],['gauge','area'])
        self.assertIsNone(app.reduction_area)
        with patch.object(app.session,'specimen_variable_catalogue',return_value=[]) as catalogue, patch.object(app,'_refresh_properties') as calculate:
            app.workspace_tool_buttons['area'].click()
            self.assertIsNotNone(app.reduction_area)
            catalogue.assert_called_with(app.controls['groups'].value)
            self.assertEqual(app.reduction_area.popup.overlay.layout.display,'flex')
            app.reduction_area.popup.done.click()
            self.assertEqual(app.reduction_area.popup.overlay.layout.display,'none')
        calculate.assert_not_called()

    def test_ra_close_batches_dropdown_hydration_and_one_refresh(self):
        app=self.make_app()
        with patch.object(app.session,'specimen_variable_catalogue',return_value=[]):
            app._open_reduction_area()
        def hydrate():app._changed()
        with patch.object(app,'_variable_options',side_effect=hydrate), \
             patch.object(app.specimen_charts,'refresh_variables',side_effect=hydrate), \
             patch.object(app,'_apply_analysis_changes') as apply:
            app.reduction_area._mark_saved()
            app.reduction_area._mark_saved()
            apply.assert_not_called()
            app.reduction_area.popup._handle_event(None,{'action':'close'},[])
            apply.assert_called_once_with(refresh_on_close=True)
            app.reduction_area.popup.close()
            apply.assert_called_once()

    def test_advanced_notebook_mode_is_still_available(self):
        with patch.object(launch_workbench.subprocess, 'call', return_value=0) as call, redirect_stdout(io.StringIO()):
            self.assertEqual(launch_workbench.main(['--notebook', '--no-browser']), 0)
        command = call.call_args.args[0]
        self.assertIn('jupyterlab', command)
        self.assertIn(str(ROOT / 'tensile_workbench.ipynb'), command)
        self.assertIn('--no-browser', command)
        self.assertNotIn('--notebook', command)


if __name__ == '__main__':
    unittest.main()
