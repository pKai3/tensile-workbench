"""Numeric and widget checks on synthetic specimen data only."""
from contextlib import redirect_stdout
import io
import math
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import ipywidgets as w
import pandas as pd

from selection_fixture import make_fixture
from tensile_group_significance import _student_t_two_sided, compare_groups
from tensile_tables import PropertyTablesView, _stats
from tensile_workbench import PreviewSession


def detail(groups, property_name='UTS', source='Calculated'):
    return pd.DataFrame([dict(zip(('Group', 'n', 'Mean', 'SD'), row),
                              Property=property_name, Source=source) for row in groups])


class GroupSignificanceTests(unittest.TestCase):
    def test_two_sided_t_matches_reference_and_cauchy_special_case(self):
        # Unequal variances example: docs.scipy.org/doc/scipy/reference/generated/scipy.stats.ttest_ind.html
        self.assertAlmostEqual(_student_t_two_sided(-1.637098448290542, 765.1098655246868),
                               .10202110497954867, places=12)
        for t in (1e-12, .25, 1., 2., 100., 1e12):
            self.assertTrue(math.isclose(_student_t_two_sided(t, 1),
                                         2 * math.atan(1 / t) / math.pi, rel_tol=1e-13))
        self.assertEqual(_student_t_two_sided(0., 13), 1.)

    def test_welch_uses_sample_sd_unrounded_values_and_unequal_n(self):
        # For A, n=2 and SD=0. For B, n=3 and SD=sqrt(3), so SE=1 and df=2.
        details = detail([('A', 2, 410., 0.), ('B', 3, 411., math.sqrt(3))])
        row, = compare_groups(details, 'UTS', 'Calculated')
        self.assertEqual((row.n_a, row.n_b, row.difference), (2, 3, -1))
        self.assertAlmostEqual(row.p, 1 - 1 / math.sqrt(3), places=14)
        self.assertEqual(row.p, row.p_adjusted)
        reversed_row, = compare_groups(details, 'UTS', 'Calculated', ['B', 'A'])
        self.assertEqual(reversed_row.difference, 1)
        self.assertEqual(row.p, reversed_row.p)

    def test_holm_corrects_only_valid_pairs_within_the_property_source(self):
        calc = detail([('A', 3, 450, 2), ('B', 3, 480, 3), ('C', 3, 490, 4),
                       ('Missing', 1, 403, float('nan'))])
        ref = detail([('A', 3, 455, 3), ('C', 3, 501, 2)], source='Instron')
        ys = detail([('A', 3, 405, 3), ('C', 3, 435, 2)], property_name='0.2% yield strength')
        details = pd.concat([calc, ref, ys], ignore_index=True)
        with patch('tensile_group_significance._student_t_two_sided', side_effect=[.03, .01, .031]):
            comparisons = compare_groups(details, 'UTS', 'Calculated')
        tested = [(r.group_a, r.group_b, r.p_adjusted) for r in comparisons if r.p is not None]
        self.assertEqual(tested, [('A', 'B', .06), ('A', 'C', .03), ('B', 'C', .06)])
        self.assertEqual(len(comparisons), 6)
        self.assertTrue(all('Need n' in r.unavailable for r in comparisons if r.p is None))
        for prop, source in [('UTS', 'Instron'), ('0.2% yield strength', 'Calculated')]:
            row, = compare_groups(details, prop, source)
            self.assertEqual(row.p, row.p_adjusted)

    def test_two_constant_groups_are_untestable_even_with_different_means(self):
        details = detail([('A', 3, 410, 0), ('B', 3, 500, 0)])
        row, = compare_groups(details, 'UTS', 'Calculated')
        self.assertEqual(row.difference, -90)
        self.assertIsNone(row.p_adjusted)
        self.assertIn('zero variance', row.unavailable)
        # Sample SD may actually be nonzero due to floating-point averaging.
        decimal_data = pd.DataFrame([dict(Group=group, Property='UTS', Source='Calculated',
                                          **_stats([value] * 3))
                                     for group, value in [('A', .1), ('B', .2)]])
        row, = compare_groups(decimal_data, 'UTS', 'Calculated')
        self.assertIn('zero variance', row.unavailable)

    def test_tab_uses_real_summary_rules_but_not_specimen_display_filters(self):
        with tempfile.TemporaryDirectory(prefix='tensile-group-significance-synthetic-') as folder:
            root = Path(folder)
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
            details = frames['tensile_summary_details']
            ys, = compare_groups(details, '0.2% yield strength', 'Calculated')
            uts, = compare_groups(details, 'UTS', 'Calculated')
            self.assertEqual((ys.n_a, ys.n_b), (3, 3))
            self.assertEqual((uts.n_a, uts.n_b), (2, 3))

            view = PropertyTablesView(w)
            view.set_frames(frames, group_order=['Alloy B', 'Alloy A'], group_labels={'Alloy B': '<sample>'})
            tab = view.tabs.children.index(view.significance.ui)
            self.assertEqual(view.tabs.get_title(tab), 'Group significance')
            self.assertEqual(view.significance.panel.value, '')
            view.tabs.selected_index = tab
            self.assertIn('Holm p', view.significance.panel.value)
            view.significance.property.value = 'UTS'
            self.assertIn('&lt;sample&gt;', view.significance.panel.value)
            self.assertNotIn('<sample>', view.significance.panel.value)
            self.assertIn('<td>3</td><td>2</td>', view.significance.panel.value)
            previous = view.significance.panel.value
            view.filter.value = 'no specimen matches this'
            self.assertEqual(view.significance.panel.value, previous)
            view.significance.source.value = 'Instron'
            self.assertIn('Need n ≥ 2 in each group', view.significance.panel.value)
            view.significance.property.value = 'Failure elongation'
            self.assertEqual(view.significance.source.value, 'Instron')
            view.significance.source.value = 'Calc'
            self.assertIn('Δ A − B (pp)', view.significance.panel.value)
            view.clear()
            self.assertIn('Select at least two sample groups', view.significance.panel.value)


if __name__ == '__main__':
    unittest.main()
