"""Exclusion impact: summaries and plots from synthetic specimens only."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import shutil
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase

import ipywidgets as w
import numpy as np
import pandas as pd

from selection_fixture import make_fixture
from tensile.ui.exclusion_impact import _percent_change, exclusion_impact, impact_figure
from tensile.ui.tables import PropertyTablesView
from tensile.app.workbench import PreviewSession


class ExclusionImpactTests(WidgetTestCase):
    def test_baseline_includes_excluded_measurements_not_unresolved_duplicates(self):
        samples = pd.DataFrame({
            'Group': ['A'] * 4 + ['B'],
            'Specimen ID': ['A/1', 'A/2', 'A/3', 'A/4', 'B/1'],
            'Checks': [''] * 5,
            'Included': [True, True, False, False, False],
            'Duplicate review': ['', '', '', 'Unresolved duplicate', ''],
            'UTS (MPa)': [600, 800, 1000, 9000, 750],
        })
        summary = pd.DataFrame([
            {'Group': 'A', 'Property': 'UTS', 'Source': 'Calculated', 'n': 2,
             'Mean': 700, 'SD': np.sqrt(2) * 100},
            {'Group': 'B', 'Property': 'UTS', 'Source': 'Calculated', 'n': 0,
             'Mean': np.nan, 'SD': np.nan},
        ])
        frames = {'tensile_samples': samples, 'tensile_summary_details': summary,
                  'instron_comparison': pd.DataFrame()}
        result = exclusion_impact(frames, 'UTS', 'Calculated', 'Calc', 'MPa', ['B', 'A'])
        self.assertEqual(result['Group'].tolist(), ['B', 'A'])
        b, a = result.to_dict(orient='records')
        self.assertEqual((a['Before n'], a['After n']), (3, 2))
        self.assertEqual((a['Before mean (MPa)'], a['After mean (MPa)']), (800, 700))
        self.assertAlmostEqual(a['Mean change (%)'], -12.5)
        self.assertEqual(a['Before sample SD (MPa)'], 200)
        self.assertAlmostEqual(a['SD change (%)'], 100 * (np.sqrt(.5) - 1))
        self.assertEqual((b['Before n'], b['After n']), (1, 0))
        self.assertTrue(np.isnan(b['SD change (%)']))
        self.assertTrue(np.isnan(b['Mean change (%)']))
        self.assertTrue(np.isnan(_percent_change(0, 1)))
        figure = impact_figure(result, {'A': 'AB'}, {'A': '#009e73'})
        self.assertEqual(figure.layout.yaxis.ticktext, ('B', 'AB'))
        self.assertEqual(figure.data[0].name, 'Mean')
        self.assertEqual(figure.data[1].name, 'Sample SD')
        self.assertEqual(figure.data[1].marker.pattern.shape, '/')
        self.assertEqual(figure.data[1].marker.color[1], '#009e73')
        self.assertAlmostEqual(figure.data[0].x[1], -12.5)

    def test_tab_uses_summary_source_values_and_ignores_display_filters(self):
        with tempfile.TemporaryDirectory(prefix='tensile-impact-synthetic-') as directory:
            root = Path(directory)
            project = make_fixture(root)
            shutil.copytree(root / 'data' / 'Alloy A', root / 'data' / 'Alloy B')
            project['specimen_data_modes'] = {
                'Alloy A/coupon_1.csv': {'mode': 'after_yield', 'reason': 'synthetic'},
                'Alloy A/coupon_2.csv': {'mode': 'exclude_shape', 'reason': 'synthetic'},
            }
            session = PreviewSession(root, project)
            state = {**session.defaults(), 'groups': ['Alloy A', 'Alloy B']}
            with redirect_stdout(io.StringIO()):
                frames = session.property_tables(state, session.graphs[0])
            view = PropertyTablesView(w)
            view.set_frames(frames, group_labels={'Alloy B': 'STA'})
            impact = view.exclusion_impact
            tab = view.tabs.children.index(impact.ui)
            self.assertEqual(view.tabs.get_title(tab - 1), 'Calculation inspector')
            self.assertEqual(view.tabs.get_title(tab), 'Exclusion impact')
            self.assertEqual(view.tabs.get_title(tab + 1), 'Group significance')
            self.assertIsNone(impact.figure)
            view.tabs.selected_index = tab
            self.assertIsNotNone(impact.figure)
            self.assertIn('STA', impact.panel.value)
            values = exclusion_impact(frames, 'UTS', 'Calculated', 'Calc', 'MPa').iloc[0]
            self.assertEqual((values['Before n'], values['After n']), (3, 2))
            previous = impact.panel.value
            view.filter.value = 'no specimen matches'
            self.assertEqual(impact.panel.value, previous)
            impact.source.value = ('Instron', 'Instron')
            self.assertIsNone(impact.figure)
            self.assertIn('No percent changes', impact.panel.value)
            impact.property.value = 'Failure elongation'
            self.assertIn(('Reconstructed (standard gauge)', ('Reconstruct', 'Reconstruct')),
                          impact.source.options)
            view.clear()
            self.assertIn('Select sample groups', impact.panel.value)


if __name__ == '__main__':
    unittest.main()
