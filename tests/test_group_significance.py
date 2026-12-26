"""Numeric and widget checks on synthetic specimen data only."""
from contextlib import redirect_stdout
import io
import math
from pathlib import Path
import shutil
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import ipywidgets as w
import pandas as pd

from selection_fixture import make_fixture
from tensile.analysis.group_significance import (GroupSignificanceView, _confidence_half_width, _p_scientific,
                                        _student_t_two_sided, compare_groups,
                                        significance_figure, significance_status)
from tensile.ui.tables import PropertyTablesView, _stats
from tensile.app.workbench import PreviewSession


def detail(groups, property_name='UTS', source='Calculated'):
    return pd.DataFrame([dict(zip(('Group', 'n', 'Mean', 'SD'), row),
                              Property=property_name, Source=source) for row in groups])


class GroupSignificanceTests(WidgetTestCase):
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

    def test_threshold_changes_labels_and_plot_colors_without_changing_p_values(self):
        details = detail([('A', 2, 410., 0.), ('B', 3, 411., math.sqrt(3)),
                          ('Missing', 1, float('nan'), float('nan'))])
        first = compare_groups(details, 'UTS', 'Calculated')[0]
        self.assertAlmostEqual(_confidence_half_width(first), 4.3026527297, places=8)
        self.assertEqual(significance_status(first, first.p_adjusted), 'not-significant')
        view = GroupSignificanceView(w, {'UTS': ('MPa', [('Calculated', 'Calculated')])})
        view.set_summary(details)
        view.set_active(True)
        self.addCleanup(view._clear_chart)
        self.assertEqual(view.plot_choice.value, 'both')
        self.assertLess(view.ui.children.index(view.panel), view.ui.children.index(view.chart))
        self.assertEqual(list(view.figures), ['matrix', 'difference'])
        self.assertEqual(view.figures['matrix'].data[0].type, 'heatmap')
        self.assertEqual(view.figures['matrix'].data[0].textfont.size, 9.75)
        self.assertEqual(view.figures['difference'].data[0].type, 'scatter')
        self.assertEqual(view.max_cell_size.value, 72)
        self.assertLessEqual(view.figures['difference'].layout.width, 850)
        view.max_cell_size.value = 40
        compact = view.figures['matrix'].layout
        self.assertLessEqual(compact.height - compact.margin.t - compact.margin.b, 3 * 40)
        self.assertEqual(compact.yaxis.scaleratio, 1)
        self.assertEqual(view.chart.layout.flex_flow, 'row wrap')
        matrix_box, difference_box = view.chart.children
        for box in (matrix_box, difference_box):
            self.assertEqual(box.layout.flex, '0 0 auto')
            self.assertEqual(box.layout.width, f'min(100%, {box.layout.max_width})')
        self.assertIn('Holm p-value matrix', matrix_box.children[0].value)
        self.assertIn('Mean differences', difference_box.children[0].value)
        self.assertEqual(difference_box.layout.max_width, f"{view.figures['difference'].layout.width}px")
        self.assertEqual(view.alpha, .05)
        self.assertIn('95% confidence level', view.confidence.value)
        self.assertIn('is-not-significant">Not significant', view.panel.value)
        self.assertIn('is-unavailable">Not tested', view.panel.value)
        view.alpha_input.value = '.5'
        self.assertIn('Holm-adjusted p &lt; 0.5', view.panel.value)
        self.assertIn('is-significant">Significant', view.panel.value)
        self.assertIn(_p_scientific(first.p_adjusted), view.panel.value)
        view.alpha_input.value = 'nan'
        self.assertIn('Still using 0.5', view.alpha_error.value)
        self.assertEqual(view.alpha, .5)
        self.assertIn('50% confidence level', view.confidence.value)
        view.alpha_input.value = '.01'
        self.assertEqual(view.alpha_error.value, '')
        view.plot_choice.value = 'difference'
        self.assertEqual(view.max_cell_size.layout.display, 'none')
        forest = view.figures['difference']
        self.assertIsNotNone(forest)
        self.assertEqual(forest.data[0].name, 'Not significant')
        self.assertEqual(forest.data[0].marker.size, 12)
        self.assertEqual(forest.data[0].marker.color, '#9ba7b5')
        self.assertAlmostEqual(forest.data[0].error_x.array[0], 9.9248432009, places=8)
        self.assertIn('99% confidence level', view.confidence.value)
        self.assertIn('99% Welch confidence intervals', view.plot_notes['difference'].value)
        view.alpha_input.value = '.10'
        self.assertIn('90% confidence level', view.confidence.value)
        self.assertIn('90% Welch confidence intervals', view.plot_notes['difference'].value)
        self.assertAlmostEqual(view.figures['difference'].data[0].error_x.array[0], 2.9199855804, places=8)
        self.assertEqual(view.figures['difference'].data[0].customdata[0][2], first.p_adjusted)
        self.assertIn('without multiplicity correction', view.plot_notes['difference'].value)
        view.plot_choice.value = 'matrix'
        self.assertNotIn('difference', view.figures)
        matrix = view.figures['matrix'].data[0]
        self.assertIsNone(matrix.z[0][0])
        self.assertEqual(matrix.z[0][1], matrix.z[1][0])
        self.assertEqual(matrix.z[0][2], 0)
        view.alpha_input.value = '.5'
        self.assertEqual(view.figures['matrix'].data[0].z[0][1], 2)
        self.assertEqual(view.figures['matrix'].data[0].text[0][1], matrix.text[0][1])
        view.set_active(False)
        self.assertFalse(view.figures)
        self.assertEqual(view.chart.children, ())

    def test_plot_axis_labels_use_group_colours_separately_from_significance(self):
        results = compare_groups(detail([('A', 3, 10, 1), ('B', 3, 20, 2)]), 'UTS', 'Calculated')
        colors = {'A': '#bb7711', 'B': '#3344aa'}
        label = {'A': 'AB <short>', 'B': 'SR'}.__getitem__
        forest = significance_figure(results, 'difference', .05, 'MPa', label, colors)
        tick, = forest.layout.yaxis.ticktext
        self.assertIn('color:#bb7711', tick)
        self.assertIn('color:#3344aa', tick)
        self.assertIn('AB &lt;short&gt;', tick)
        self.assertNotIn(forest.data[0].marker.color, colors.values())
        matrix = significance_figure(results, 'matrix', .05, 'MPa', label, colors)
        self.assertIn('color:#3344aa', matrix.layout.xaxis.ticktext[1])
        self.assertEqual(matrix.layout.xaxis.ticktext, matrix.layout.yaxis.ticktext)

    def test_mean_differences_aligns_both_swatch_columns(self):
        import re
        groups = ['AB', 'SR', 'ST', 'STA']
        rows = compare_groups(detail([(g, 4, 500 + i * 10, 5) for i, g in enumerate(groups)]),
                              'UTS', 'Calculated', groups)
        figure = significance_figure(rows, 'difference', .05, 'MPa', str,
                                     {g: '#067a60' for g in groups})
        positions = []
        for tick in figure.layout.yaxis.ticktext:
            text = re.sub('<[^>]*>', '', tick)
            positions.append(([i for i, char in enumerate(text) if char == '■'], len(text)))
        self.assertEqual(len(set((tuple(swatches), length) for swatches, length in positions)), 1)
        self.assertIn('monospace', figure.layout.yaxis.tickfont.family)
        self.assertGreater(figure.layout.legend.y, 1)
        self.assertEqual(figure.layout.legend.yanchor, 'bottom')
        self.assertFalse(figure.layout.yaxis.showgrid)
        self.assertFalse(figure.layout.yaxis.zeroline)
        self.assertFalse(figure.layout.xaxis.zeroline)
        reference, = figure.layout.shapes
        self.assertEqual((reference.x0, reference.x1), (0, 0))
        for trace in figure.data:
            self.assertTrue(trace.error_x.symmetric)
            for center, half_width, position in zip(trace.x, trace.error_x.array, trace.y):
                row = rows[position]
                self.assertEqual(center, row.difference)
                self.assertAlmostEqual(half_width, _confidence_half_width(row))

    def test_matrix_keeps_the_last_long_group_label_on_both_axes(self):
        labels = {'AB': 'AB: G9 As Built', 'SR': 'SR: G9 Stress Relieved (500 °C, 2 h, AC)',
                  'ST': 'ST: G9 Solution Treated (870 °C, 30 min, WQ)',
                  'STA': 'STA: G9 Solution Treated + Aged (ST + 500 °C, 2 h, AC)'}
        result = compare_groups(detail([(g, 3, 20 + i, 1) for i, g in enumerate(labels)]),
                                'UTS', 'Calculated', list(labels))
        fig = significance_figure(result, 'matrix', .05, 'MPa', labels.__getitem__)
        for axis in (fig.layout.xaxis, fig.layout.yaxis):
            self.assertEqual(tuple(axis.tickvals), (0, 1, 2, 3))
            self.assertTrue(axis.ticktext[-1].startswith('STA:'))
            self.assertIn('<br>', axis.ticktext[-1])
            self.assertEqual(axis.tickangle, 0)
            self.assertEqual(axis.ticklabeloverflow, 'allow')
            self.assertFalse(axis.showgrid)
            self.assertFalse(axis.zeroline)
        self.assertEqual(fig.layout.yaxis.scaleanchor, 'x')
        self.assertEqual(fig.layout.yaxis.scaleratio, 1)
        self.assertEqual(fig.layout.xaxis.constrain, 'domain')
        self.assertEqual(fig.layout.xaxis.range, (-.5, 3.5))
        self.assertEqual(fig.layout.yaxis.range, (3.5, -.5))
        self.assertIn(labels['STA'], fig.data[0].customdata[0][3])

    def test_p_value_formatting_is_always_scientific(self):
        self.assertEqual(_p_scientific(.00123), '1.2 × 10⁻³')
        self.assertEqual(_p_scientific(.09999), '1.0 × 10⁻¹')
        self.assertEqual(_p_scientific(1), '1.0 × 10⁰')
        self.assertEqual(_p_scientific(None), '—')

    def test_difference_plot_with_no_testable_pairs_stays_blank(self):
        results = compare_groups(detail([('A', 1, 10, float('nan')),
                                         ('B', 3, 20, 2)]), 'UTS', 'Calculated')
        self.assertIsNone(significance_figure(results, 'difference', .05, 'MPa', str))
        matrix = significance_figure(results, 'matrix', .05, 'MPa', str).data[0]
        self.assertEqual(matrix.z[1][0], 0)
        self.assertEqual(matrix.text[1][0], '—')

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
            self.assertIn(('Calculated (selected fracture endpoint)', 'Calc'),
                          view.significance.source.options)
            self.assertEqual(view.significance.source.value, 'Instron')
            view.significance.source.value = 'Calc'
            self.assertIn('Δ A − B (pp)', view.significance.panel.value)
            view.clear()
            self.assertIn('Select at least two sample groups', view.significance.panel.value)

            # Excel includes all sources, not only the selected property/source or filtered rows.
            from openpyxl import load_workbook
            state['group_order'] = ['Alloy B', 'Alloy A']
            spec = session.graphs[0]
            folders = [session.export_properties(state, spec, significance_alpha=.10)]
            run_id = folders[0].name.removesuffix('_tables')
            self.assertRegex(run_id, r'^\d{8}_\d{6}_\d{6}_[0-9a-f]{6}$')
            self.assertEqual(len(list(folders[0].glob(f'*_{run_id}_results.xlsx'))), 1)
            plot_folder = root / 'synthetic-plot-export'
            plot_folder.mkdir()
            with patch('tensile_workbench.export_curves'):
                session._export_tables(plot_folder, [{'state': state, 'graph_spec': spec}], significance_alpha=.10)
            folders.append(plot_folder)
            for exported in folders:
                book = load_workbook(next(exported.glob('*_results.xlsx')))
                try:
                    sheet = book['Group significance']
                    header, *rows = sheet.iter_rows()
                    columns = {cell.value: i for i, cell in enumerate(header)}
                    def find(property_name, source):
                        return next(row for row in rows if row[columns['Property']].value == property_name
                                    and row[columns['Source']].value == source)

                    calc = find('UTS', 'Calculated')
                    self.assertEqual(calc[columns['Group A']].value, 'Alloy B')
                    self.assertEqual(calc[columns['A n']].value, 3)
                    self.assertEqual(calc[columns['B n']].value, 2)
                    self.assertAlmostEqual(calc[columns['Holm p']].value, uts.p_adjusted)
                    self.assertEqual(calc[columns['Holm p']].data_type, 'n')
                    self.assertEqual(calc[columns['Holm p']].number_format, '0.0E+00')
                    self.assertEqual(calc[columns['Threshold (α)']].value, .10)
                    self.assertEqual(calc[columns['Confidence level']].value, .90)
                    offset = calc[columns['Mean difference (A − B)']].value
                    self.assertAlmostEqual(calc[columns['Welch CI lower']].value,
                                           offset - _confidence_half_width(uts, .10))
                    instron = find('UTS', 'Instron')
                    self.assertEqual(instron[columns['Result']].value, 'Not tested')
                    self.assertIsNone(instron[columns['Holm p']].value)
                    self.assertTrue(instron[columns['Not tested reason']].value)
                    self.assertEqual(find('Failure elongation', 'Reconstruct')[columns['Difference unit']].value,
                                     'percentage points')
                finally:
                    book.close()


if __name__ == '__main__':
    unittest.main()
