from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import tempfile
import unittest

import numpy as np

from selection_fixture import make_fixture
from tensile_considere import FAMILY
from tensile_workbench import TensileWorkbench
from workbench_project import validate_project


class UtsProcessingControlsTests(unittest.TestCase):
    def test_top_level_settings_refresh_tables_plots_and_inspector(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = TensileWorkbench(root)
            self.addCleanup(app.tables.clear)
            app.workspace_tool_buttons['processing'].click()
            self.assertEqual(app._workspace_panel_open, 'processing')
            self.assertEqual(app.uts_order.value, 2)
            self.assertEqual(app.uts_window.value, .75)
            state, spec = app.state(), app._current()['definition']
            before = app.session.property_tables(state, spec)
            first = before['tensile_samples'].iloc[0]
            app.uts_window.value = 1.45
            app.uts_order.value = 4
            app.uts_apply.click()
            self.assertEqual(app.store.data['uts_processing'], {'window_pct': 1.45, 'poly_order': 4})
            after = app.session.property_tables(state, spec)
            self.assertFalse(np.isclose(first['Uniform Elongation (%)'],
                                        after['tensile_samples'].iloc[0]['Uniform Elongation (%)']))
            self.assertTrue((after['specimen_diagnostics']['Calc UTS polynomial order'] == 4).all())
            view = app.session.render({**state, 'family': FAMILY, 'graph_index': app._index()})
            row = view['figure']._considere_rows[0]
            self.assertEqual(row['uts_rate'], row['uts_stress'])
            self.assertEqual(view['specimen_fit_policy']['uts_processing']['poly_order'], 4)
            inspector = app.tables.inspector
            inspector.select(first['Specimen ID'])
            self.assertIsNone(inspector.uts_chart)
            inspector.detail_tabs.selected_index = 1
            self.assertIn('order 4', inspector.uts_summary.value)
            self.assertIn('1.45', inspector.uts_summary.value)
            self.assertEqual(inspector.uts_chart.data[-1].name, 'Calc UTS crossing')
            self.assertAlmostEqual(inspector.uts_chart.data[-1].x[0],
                100*np.log1p(after['tensile_samples'].iloc[0]['Uniform Elongation (%)']/100))
            reordered = deepcopy(app.store.data)
            reordered['uts_processing']['poly_order'] = 6
            with self.assertRaisesRegex(ValueError, 'order'):
                validate_project(reordered)
