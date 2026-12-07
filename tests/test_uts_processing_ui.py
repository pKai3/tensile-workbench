from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import tempfile
import unittest

import numpy as np

from selection_fixture import make_fixture
from tensile_considere import FAMILY
from tensile_inspector import uts_inspection_figure
from tensile_workbench import TensileWorkbench
from workbench_project import validate_project


class UtsProcessingControlsTests(unittest.TestCase):
    def test_matched_instron_uts_marker_uses_csv_peak_and_yield_review_colours(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = TensileWorkbench(root)
            self.addCleanup(app.tables.clear)
            view = app.tables.uts_review
            load = view.loader

            def matched(group):
                records = load(group)
                # The first report has a verified value; the next has only
                # an unverified candidate and must not get a marker.
                return [{**record, '_review_reference': reference}
                        for record, reference in zip(records, [
                            {'values': {'uts': 772.25}},
                            {'values': {}, 'candidate_values': {'uts': 850.0}},
                            {'values': {}},
                        ])]

            view.loader = matched
            app.tables.show_group_uts()
            first, missing, _ = view.entries
            fit = first['calculation']['fit']
            traces = {trace.name: trace for trace in first['figure'].data}
            self.assertEqual(traces['Raw true stress'].marker.color, '#334155')
            self.assertEqual(traces['Fitted true stress'].line.color, '#16a085')
            self.assertEqual(traces['Fitted derivative'].line.color, '#d97706')
            self.assertEqual(traces['Calc UTS crossing'].marker.color, '#d97706')
            marker = traces['Instron UTS']
            self.assertEqual(marker.marker.symbol, 'triangle-up-open')
            self.assertEqual(marker.marker.color, '#dc2626')
            self.assertGreater(marker.marker.size, traces['Calc UTS crossing'].marker.size)
            self.assertGreater(marker.zorder, traces['Calc UTS crossing'].zorder or 0)
            self.assertEqual(traces['Calc UTS crossing'].marker.symbol, 'triangle-up')
            strain = fit['raw_strain_pct'] / 100
            self.assertAlmostEqual(marker.x[0], 100 * np.log1p(strain))
            self.assertAlmostEqual(marker.y[0], 772.25 * (1 + strain))
            self.assertEqual(marker.customdata[0][0], 772.25)
            self.assertIn('CSV peak engineering strain', marker.hovertemplate)
            self.assertIn('Instron UTS 772.25 MPa (engineering)', view.grid.children[0].children[0].value)
            self.assertNotIn('Instron UTS', [trace.name for trace in missing['figure'].data])
            self.assertIn('Instron UTS unavailable', view.grid.children[1].children[0].value)
            record = matched(view.group.value)[0]
            overlap = uts_inspection_figure(record, {**fit, 'raw_strain_pct': fit['strain_pct']},
                                            reported_uts=fit['stress_mpa'])
            calc, instron = overlap.data[-2:]
            np.testing.assert_allclose(calc.x, instron.x)
            np.testing.assert_allclose(calc.y, instron.y)
            self.assertGreater(instron.zorder, calc.zorder or 0)
            no_strain = uts_inspection_figure(record, {**fit, 'raw_strain_pct': np.nan}, reported_uts=772.25)
            self.assertNotIn('Instron UTS', [trace.name for trace in no_strain.data])
            for shared in (False, True):
                view.shared_axes.value = shared
                self.assertLessEqual(first['figure'].layout.xaxis.range[0], marker.x[0])
                self.assertGreaterEqual(first['figure'].layout.xaxis.range[1], marker.x[0])
                self.assertGreaterEqual(first['figure'].layout.yaxis.range[1], marker.y[0])

    def test_group_preview_apply_and_inspect(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = TensileWorkbench(root)
            self.addCleanup(app.tables.clear)
            self.assertNotIn('processing', app.workspace_tool_buttons)
            self.assertNotIn('poly_order', app.controls)
            app.tables.show_group_uts()
            view = app.tables.uts_review
            self.assertEqual(app.tables.tabs.get_title(app.tables.tabs.selected_index), 'Group UTS fits')
            self.assertEqual(len(view.entries), 3)
            settings = view.uts_controls
            self.assertEqual(settings['poly_order'].value, 2)
            self.assertEqual(settings['window_pct'].value, .75)
            state, spec = app.state(), app._current()['definition']
            before = app.session.property_tables(state, spec)
            first = before['tensile_samples'].iloc[0]
            settings['domain'].value = 'plastic'
            settings['window_pct'].value = 1.45
            settings['poly_order'].value = 4
            settings['despike'].value = True
            settings['median'].value = True
            view.uts_preview.click()
            self.assertIn('Preview only', view.uts_status.value)
            self.assertNotIn('uts_processing', app.store.data)
            self.assertTrue(all(entry['calculation']['fit']['settings']['domain'] == 'plastic' for entry in view.entries))
            view.uts_apply.click()
            self.assertIn('Saved for all analyses', view.uts_status.value)
            self.assertEqual(app.store.data['uts_processing']['domain'], 'plastic')
            self.assertEqual(app.session._wh_settings(state, spec)['wh_filter_settings']['poly_order'], 4)
            self.assertNotIn('poly_order', app._current()['settings'])
            after = app.session.property_tables(state, spec)
            self.assertFalse(np.isclose(first['Uniform Elongation (%)'],
                                        after['tensile_samples'].iloc[0]['Uniform Elongation (%)']))
            self.assertTrue((after['specimen_diagnostics']['Calc UTS polynomial order'] == 4).all())
            plot = app.session.render({**state, 'family': FAMILY, 'graph_index': app._index()})
            row = plot['figure']._considere_rows[0]
            self.assertNotEqual(row['status'], 'Calc UTS crossing')
            self.assertAlmostEqual(row['uts_residual'], row['uts_rate'] - row['uts_stress'])
            self.assertAlmostEqual(row['uts_strain'],
                100*np.log1p(after['tensile_samples']['Uniform Elongation (%)'].mean()/100))
            self.assertEqual(plot['specimen_fit_policy']['uts_processing']['poly_order'], 4)
            button = view.grid.children[0].children[-1]
            self.assertEqual(button.description, 'Inspect / adjust')
            button.click()
            inspector = app.tables.inspector
            self.assertEqual(inspector.choice.value, first['Specimen ID'])
            self.assertEqual(inspector.view.value, 'uts')
            self.assertEqual(app.tables.tabs.get_title(app.tables.tabs.selected_index), 'Calculation inspector')
            self.assertIn('order 4', inspector.uts_summary.value)
            self.assertIn('true plastic strain', inspector.uts_summary.value)
            self.assertEqual(inspector.uts_chart.data[-1].name, 'Calc UTS crossing')
            self.assertAlmostEqual(inspector.uts_chart.data[-1].x[0],
                100*np.log1p(after['tensile_samples'].iloc[0]['Uniform Elongation (%)']/100))
            inspector.uts_settings_button.click()
            self.assertEqual(app.tables.tabs.get_title(app.tables.tabs.selected_index), 'Group UTS fits')
            rejected = deepcopy(app.store.data)
            rejected['uts_processing']['poly_order'] = 6
            with self.assertRaisesRegex(ValueError, 'order'):
                validate_project(rejected)
