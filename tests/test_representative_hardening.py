from contextlib import redirect_stdout
from copy import deepcopy
import csv
import io
from pathlib import Path
import shutil
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase

import numpy as np
from openpyxl import load_workbook

from selection_fixture import make_fixture
from tensile.plotting.considere import FAMILY, REPRESENTATIVE_FAMILY, prepeak_specimen_curve
from tensile.plotting.plotly import figure_to_plotly


class RepresentativeHardeningTests(WidgetTestCase):
    def test_picker_render_shared_selection_and_export(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            shutil.copytree(root / 'data/Alloy A', root / 'data/Alloy B')
            app = self.make_workbench(root)
            app.controls['groups'].value = ('Alloy A', 'Alloy B')
            app.controls['show_both_versions'].value = True
            app.controls['considere_layouts'].value = ('full', 'necking', 'inset')
            app.family_boxes['work_hardening_representative'].value = True
            app.family_boxes[REPRESENTATIVE_FAMILY].value = True
            app.plot_picker.settings_buttons[FAMILY].click()
            self.assertTrue(app.plot_picker.settings_open)
            self.assertIs(app.plot_settings[REPRESENTATIVE_FAMILY], app.plot_settings[FAMILY])
            app.plot_picker.close_settings()

            source = deepcopy(app.session.project)
            definition = source['graphs'][0]['definition']
            definition['representative_overrides'] = {'Alloy A': 'coupon_3', 'Alloy B': 'coupon_3'}
            source['uts_processing_group_overrides'] = {
                'Alloy A': {**app.session.uts_settings('Alloy A'), 'modulus_gpa': 98.}}
            source['specimen_data_modes'] = {'Alloy B/coupon_3.csv': {
                'mode': 'exclude_shape', 'reason': 'Synthetic test',
            }}
            app.session.set_project(source)
            app.update(save=False)
            self.assertEqual(len(app._results), 4, app.details.value)
            wh, = [r for r in app._results if r['state']['family'] == 'work_hardening_representative']
            cs = [r for r in app._results if r['state']['family'] == REPRESENTATIVE_FAMILY]
            self.assertEqual({r['state']['considere_region'] for r in cs}, {'full', 'necking', 'inset'})
            e = app.session.engine
            state = {**wh['state'], 'family': 'representative', 'show_individuals': False}
            tensile = app.session.render(state)
            lines = {line.get_label(): line for line in tensile['figure'].axes[0].lines}
            selected = wh['representatives']
            self.assertEqual(selected['Alloy A']['record']['sample'], 'coupon_3')
            self.assertNotEqual(selected['Alloy B']['record']['sample'], 'coupon_3')
            for sheet, group, index, x, y in wh['figure']._export_wh:
                self.assertEqual(sheet, 'WH representatives')
                self.assertIsNone(index)
                record = selected[group]['record']
                np.testing.assert_array_equal(lines[group].get_xdata(), record['strain_pct'])
                np.testing.assert_array_equal(lines[group].get_ydata(), record['stress_mpa'])
                wx, theta, _ = e.compute_work_hardening_curve(*e.uniform_curve(record), use_supplied_endpoint=True,
                    youngs_modulus_mpa=app.session.uts_settings(group)['modulus_gpa']*1000,
                    min_plastic_strain_percent=state['min_plastic_strain'], num_points=state['wh_points'],
                    uts_fit=prepeak_specimen_curve(e, record)['uts_fit'],
                    **wh['individual_wh_settings']['wh_filter_settings'])
                np.testing.assert_array_equal(x, wx)
                np.testing.assert_array_equal(y, theta)
                for view in cs:
                    figure = view['figure']
                    data = figure._considere_data[group]
                    self.assertEqual(data['specimen_id'], record['specimen_id'])
                    props = e.specimen_properties(record)
                    ue = props['Uniform elongation (%)'] / 100
                    self.assertAlmostEqual(data['strain'][-1], np.log1p(ue)*100)
                    self.assertAlmostEqual(data['uts_stress'], props['UTS (MPa)']*(1+ue))
                    self.assertEqual(data['modulus_gpa'], app.session.uts_settings(group)['modulus_gpa'])
            self.assertEqual(sum(bool(t.showlegend) for t in figure_to_plotly(cs[-1]['figure']).data), 2)

            e.PLOT_DPI = 90
            dest = app.session.export(app._results, include_tables=True)
            self.assertEqual(len(list(dest.glob('*.png'))), 4)
            with next(dest.glob('*_considere_representatives.csv')).open(encoding='utf-8-sig') as f:
                rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), 2)
                self.assertTrue(all(row['Specimen'] for row in rows))
            book = load_workbook(next(dest.glob('*_curves.xlsx')), read_only=True)
            try:
                self.assertIn('Considère representatives', book.sheetnames)
                self.assertIn('WH representatives', book.sheetnames)
                self.assertNotIn('WH specimen average', book.sheetnames)
            finally:
                book.close()
