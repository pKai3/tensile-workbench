from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import numpy as np

from selection_fixture import make_fixture
from tensile.plotting.plotly import figure_to_plotly
from tensile.plotting.plot_theme import apply_plot_theme
from tensile.analysis.core import scatter_specimen_labels
from tensile.app.workbench import PROPERTY_FAMILIES


class StrengthElongationTests(WidgetTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='strength-el-synthetic-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        make_fixture(self.root)
        with redirect_stdout(io.StringIO()):
            self.app = self.make_workbench(self.root)
        self.session = self.app.session

    def state(self, family='ys_vs_el', **kwargs):
        # Most existing cases specifically cover the optional paired behaviour.
        return {**self.app.state(), 'graph_index': 0, 'family': family,
                'ys_vs_el_mean_population': 'paired', 'uts_vs_el_mean_population': 'paired', **kwargs}

    def test_default_is_independent_and_missing_settings_use_it(self):
        for family in PROPERTY_FAMILIES:
            self.assertEqual(self.app.controls[family + '_mean_population'].value, 'independent')
            self.assertEqual(self.session.defaults()[family + '_mean_population'], 'independent')
        project = deepcopy(self.session.project)
        for graph in project['graphs']:
            for family in PROPERTY_FAMILIES:
                graph['settings'].pop(family + '_mean_population', None)
        self.session.set_project(project)
        state = self.session.defaults()
        for family in PROPERTY_FAMILIES:
            self.assertEqual(state.pop(family + '_mean_population'), 'independent')
        state.update(family='ys_vs_el', show_individuals=False)
        result = self.session.render(state)
        self.assertIn('(n=3)', self.mean_line(result).get_label())

    @staticmethod
    def mean_line(result):
        return next(line for line in result['figure'].axes[0].lines
                    if not line.get_label().startswith('_'))

    @staticmethod
    def individual_lines(result):
        return [line for line in result['figure'].axes[0].lines
                if hasattr(line, '_tensile_hover_label')]

    def test_both_views_use_table_properties_without_fitting_average_curves(self):
        frames = self.session.property_tables(self.app.state(), self.app._current()['definition'])
        rows = frames['tensile_samples'].query('Included')
        for family, metric in (('ys_vs_el', '0.2% Offset Yield Strength (MPa)'), ('uts_vs_el', 'UTS (MPa)')):
            with self.subTest(family=family), \
                 patch.object(self.session.engine, 'prepare_average_curves', side_effect=AssertionError('Not a curve plot')):
                without = self.session.render(self.state(family, show_individuals=False))
                with_points = self.session.render(self.state(family, show_individuals=True))
            for result in (without, with_points):
                mean = self.mean_line(result)
                self.assertAlmostEqual(mean.get_xdata()[0], rows['Failure Elongation (%)'].mean())
                self.assertAlmostEqual(mean.get_ydata()[0], rows[metric].mean())
                self.assertIn('(n=3)', mean.get_label())
                bars = result['figure'].axes[0].containers[0]
                x_segment, y_segment = (collection.get_segments()[0] for collection in bars.lines[2])
                self.assertAlmostEqual(np.ptp(x_segment[:, 0]) / 2, rows['Failure Elongation (%)'].std())
                self.assertAlmostEqual(np.ptp(y_segment[:, 1]) / 2, rows[metric].std())
            self.assertEqual(len(self.individual_lines(without)), 0)
            self.assertEqual(len(self.individual_lines(with_points)), 3)
            np.testing.assert_allclose([line.get_xdata()[0] for line in self.individual_lines(with_points)], rows['Failure Elongation (%)'])
            np.testing.assert_allclose([line.get_ydata()[0] for line in self.individual_lines(with_points)], rows[metric])
        self.assertFalse((self.root / 'output').exists())

    def test_exclusion_changes_points_mean_sd_and_count(self):
        self.app._specimen_changed('Alloy A/coupon_2.csv', False, 'synthetic')
        for family in PROPERTY_FAMILIES:
            result = self.session.render(self.state(family, show_individuals=True))
            self.assertEqual(len(self.individual_lines(result)), 2)
            self.assertIn('(n=2)', self.mean_line(result).get_label())
            self.assertNotIn('coupon_2.csv', str([line._tensile_hover_label for line in self.individual_lines(result)]))
        self.app._specimen_changed('Alloy A/coupon_3.csv', False, '')
        result = self.session.render(self.state(show_individuals=True))
        self.assertIn('(n=1)', self.mean_line(result).get_label())
        self.assertFalse(result['figure'].axes[0].containers)

    def test_unresolved_yield_keeps_uts_and_pairs_the_mean_elongation(self):
        original = self.session.engine.specimen_properties
        def partially_unresolved(record, *args):
            properties = original(record, *args)
            # Isolate population selection from the evolving fracture detector.
            properties['Failure elongation (%)'] = 11. * int(record['sample'].split('_')[-1])
            if record['sample'] == 'coupon_3':
                properties.update({'Yield (MPa)': np.nan, 'Yield status': 'unresolved', 'Notes': 'synthetic missing fit'})
            return properties
        with patch.object(self.session.engine, 'specimen_properties', side_effect=partially_unresolved):
            ys = self.session.render(self.state(show_individuals=True))
            uts = self.session.render(self.state('uts_vs_el', show_individuals=True))
        self.assertEqual(len(self.individual_lines(ys)), 2)
        self.assertAlmostEqual(self.mean_line(ys).get_xdata()[0], 16.5)  # first two eligible ELs, not all three
        self.assertEqual(len(self.individual_lines(uts)), 3)
        self.assertAlmostEqual(self.mean_line(uts).get_xdata()[0], 22.)
        self.assertIn('synthetic missing fit', ys['log'])
        self.session._previews.clear()
        def all_unresolved(record, *args):
            return {**original(record, *args), 'Yield (MPa)': np.nan}
        with patch.object(self.session.engine, 'specimen_properties', side_effect=all_unresolved):
            with self.assertRaisesRegex(ValueError, 'No valid paired strength/elongation'):
                self.session.render(self.state())

    def test_plotly_retains_means_errors_and_specimen_hover_identity(self):
        result = self.session.render(self.state(show_individuals=True))
        chart = figure_to_plotly(result['figure'])
        self.assertEqual(len(chart.data), 4)
        self.assertTrue(all(trace.mode == 'markers' for trace in chart.data))
        means = [trace for trace in chart.data if trace.showlegend]
        self.assertEqual(len(means), 1)
        self.assertIn('(n=3)', means[0].meta['legend_label'])
        self.assertEqual(means[0].marker.symbol, 'diamond')
        self.assertGreater(means[0].error_x.array[0], 0)
        self.assertGreater(means[0].error_y.array[0], 0)
        self.assertEqual(means[0].error_x.color, means[0].marker.color)
        self.assertEqual(means[0].error_y.color, means[0].marker.color)
        apply_plot_theme(chart, 'dark')
        self.assertEqual(means[0].error_x.color, means[0].marker.color)
        self.assertEqual(means[0].error_y.color, means[0].marker.color)
        apply_plot_theme(chart, 'light')
        self.assertEqual(means[0].error_x.color, means[0].marker.color)
        self.assertEqual(len({trace.legendgroup for trace in chart.data}), 1)
        self.assertIn('Alloy A · coupon_1', chart.data[0].hovertemplate)
        self.assertNotIn('.csv', chart.data[0].hovertemplate)
        without = self.session.render(self.state(show_individuals=False, property_error_bars=False))
        self.assertEqual(len(figure_to_plotly(without['figure']).data), 1)
        self.assertFalse(without['figure'].axes[0].containers)

    def test_shared_axes_with_and_without_individuals_in_both_renderers(self):
        for family in PROPERTY_FAMILIES:
            for error_bars in (False, True):
                with self.subTest(family=family, error_bars=error_bars):
                    results = [self.session.render(self.state(family, show_individuals=show,
                                property_error_bars=error_bars)) for show in (False, True)]
                    axes = [result['figure'].axes[0] for result in results]
                    np.testing.assert_allclose(axes[0].get_xlim(), axes[1].get_xlim())
                    np.testing.assert_allclose(axes[0].get_ylim(), axes[1].get_ylim())
                    for line in self.individual_lines(results[1]):
                        self.assertLess(axes[0].get_xlim()[0], line.get_xdata()[0])
                        self.assertGreater(axes[0].get_xlim()[1], line.get_xdata()[0])
                        self.assertLess(axes[0].get_ylim()[0], line.get_ydata()[0])
                        self.assertGreater(axes[0].get_ylim()[1], line.get_ydata()[0])
                    plots = [figure_to_plotly(result['figure']) for result in results]
                    self.assertEqual(plots[0].layout.xaxis.range, plots[1].layout.xaxis.range)
                    self.assertEqual(plots[0].layout.yaxis.range, plots[1].layout.yaxis.range)
            for show in (False, True):
                result = self.session.render(self.state(family, show_individuals=show,
                    **{family+'_xlim': [10, 25], family+'_ylim': [500, 850]}))
                np.testing.assert_allclose(result['figure'].axes[0].get_xlim(), [10, 25])
                np.testing.assert_allclose(result['figure'].axes[0].get_ylim(), [500, 850])

    def test_hover_labels_use_operator_names_or_csv_stems_and_disambiguate_duplicates(self):
        rows = [{'sample': f'706_Solution Treatment_1_{n}'} for n in (2, 8, 10)]
        self.assertEqual(scatter_specimen_labels(rows), [row['sample'] for row in rows])
        rows[0]['specimen_label'] = 'Wall_07'
        self.assertEqual(scatter_specimen_labels(rows)[0], 'Wall_07')
        self.assertEqual(scatter_specimen_labels([{'sample': 'dogbone-east'}, {'sample': 'round-west'}]),
                         ['dogbone-east', 'round-west'])
        rows = [{'sample': 'coupon_1', 'specimen_id': f'Alloy/{sub}/coupon_1.csv'} for sub in ('A', 'B')]
        labels = scatter_specimen_labels(rows)
        self.assertEqual(len(set(labels)), 2)
        self.assertTrue(all('/' not in label for label in labels))
        self.assertEqual(scatter_specimen_labels(rows[::-1]), labels[::-1])

    def test_independent_axes_titles_labels_and_colours(self):
        project = deepcopy(self.session.project)
        project['graphs'][0]['definition'].update(name_overrides={'Alloy A': 'Custom alloy'},
            color_overrides={'Alloy A': '#aa2244'}, workbench_titles={'ys_vs_el': 'Synthetic yield map'})
        self.session.set_project(project)
        result = self.session.render(self.state(ys_vs_el_xlim=[10, 25], ys_vs_el_ylim=[500, 850],
            tensile_xlim=[0, 1], tensile_ylim=[0, 1], show_individuals=True))
        ax = result['figure'].axes[0]
        np.testing.assert_allclose(ax.get_xlim(), [10, 25])
        np.testing.assert_allclose(ax.get_ylim(), [500, 850])
        self.assertEqual(ax.get_title(), 'Synthetic yield map')
        self.assertEqual(ax.get_ylabel(), '0.2% YS (MPa)')
        self.assertEqual(self.mean_line(result).get_color(), '#aa2244')
        self.assertIn('Custom alloy', self.mean_line(result).get_label())
        uts = self.session.render(self.state('uts_vs_el', tensile_xlim=[0, 1], tensile_ylim=[0, 1]))
        self.assertGreater(uts['figure'].axes[0].get_xlim()[1], 18)
        with self.assertRaisesRegex(ValueError, 'ys_vs_el_xlim'):
            self.session.render(self.state(ys_vs_el_xlim=[10, 5]))

    def test_curve_filter_changes_do_not_recompute_property_plots(self):
        first = self.session.render(self.state())
        second = self.session.render(self.state(modulus_gpa=70, min_plastic_strain=.7,
            landmark_points=800, wh_points=1600, pointwise_points=1200,
            tail_enabled=False, smooth=False, tensile_xlim=[0, 5]))
        self.assertIs(first['figure'], second['figure'])

    def test_mean_population_is_independent_per_plot_and_invalidates_only_that_plot(self):
        ys = self.session.render(self.state())
        uts = self.session.render(self.state('uts_vs_el'))
        self.assertIsNot(ys['figure'], self.session.render(
            self.state(ys_vs_el_mean_population='independent'))['figure'])
        self.assertIs(uts['figure'], self.session.render(
            self.state('uts_vs_el', ys_vs_el_mean_population='independent'))['figure'])
        with self.assertRaisesRegex(ValueError, 'mean population'):
            self.session.render(self.state(ys_vs_el_mean_population='unknown'))

    def test_legends_split_counts_only_when_different(self):
        rows = [{'sample': f'coupon_{i}'} for i in range(3)]
        engine = self.session.engine
        for family, strength in [('ys_vs_el', 'YS'), ('uts_vs_el', 'UTS')]:
            for missing_el in (False, True):
                def properties(record, *args):
                    return {'Failure elongation (%)': np.nan if missing_el and record is rows[-1] else 10.,
                            'Yield (MPa)': 600., 'UTS (MPa)': 800.}
                for population in ('paired', 'independent'):
                    suffix = ('(n=3)' if not missing_el else '(n=2)' if population == 'paired'
                              else f'(n {strength}=3; n EL=2)')
                    for show in (False, True):
                        with patch.object(engine, 'specimen_properties', side_effect=properties), redirect_stdout(io.StringIO()):
                            figure = engine.render_strength_elongation_plot({'Alloy A': rows},
                                self.root / 'not-written.png', {'Alloy A': '#336699'}, family,
                                show_individual=show, mean_population=population, preview=True)
                        expected = 'Alloy A ' + suffix
                        self.assertEqual(figure.axes[0].get_legend_handles_labels()[1], [expected])
                        chart = figure_to_plotly(figure)
                        self.assertEqual([trace.meta['legend_label'] for trace in chart.data if trace.showlegend],
                                         [expected])
                        engine.plt.close(figure)
        self.assertFalse((self.root / 'not-written.png').exists())

    def test_independent_means_allow_disjoint_populations_and_single_axis_sd(self):
        # No individual is eligible for both coordinates; the independent group
        # summary remains meaningful. n=1 must not fabricate an SD on that axis.
        values = {'coupon_1': (10., np.nan), 'coupon_2': (np.nan, 600.),
                  'coupon_3': (np.nan, 900.)}
        def properties(record, *args):
            x, y = values[record['sample']]
            return {'Failure elongation (%)': x, 'Yield (MPa)': y}
        with patch.object(self.session.engine, 'specimen_properties', side_effect=properties):
            results = [self.session.render(self.state(show_individuals=show,
                ys_vs_el_mean_population='independent')) for show in (False, True)]
            with self.assertRaisesRegex(ValueError, 'No valid paired'):
                self.session.render(self.state())
        for result in results:
            mean = self.mean_line(result)
            self.assertAlmostEqual(mean.get_xdata()[0], 10.)
            self.assertAlmostEqual(mean.get_ydata()[0], 750.)
            self.assertIn('n YS=2; n EL=1', mean.get_label())
            self.assertEqual(len(self.individual_lines(result)), 0)
            bars = result['figure'].axes[0].containers[0]
            self.assertFalse(bars.has_xerr)
            self.assertTrue(bars.has_yerr)
            trace = next(t for t in figure_to_plotly(result['figure']).data if t.showlegend)
            self.assertIsNone(trace.error_x.array)
            self.assertAlmostEqual(trace.error_y.array[0], np.std([600., 900.], ddof=1))
        np.testing.assert_allclose(results[0]['figure'].axes[0].get_xlim(),
                                   results[1]['figure'].axes[0].get_xlim())
        np.testing.assert_allclose(results[0]['figure'].axes[0].get_ylim(),
                                   results[1]['figure'].axes[0].get_ylim())
        self.session._previews.clear()
        values['coupon_1'] = (np.nan, np.nan)
        with patch.object(self.session.engine, 'specimen_properties', side_effect=properties):
            with self.assertRaisesRegex(ValueError, 'No valid independently eligible'):
                self.session.render(self.state(ys_vs_el_mean_population='independent'))

    def test_controls_save_reopen_and_export_all_four_variants(self):
        self.app.family_boxes['ys_vs_el'].value = True
        self.app.family_boxes['uts_vs_el'].value = True
        self.app.controls['show_both_versions'].value = True
        self.app.controls['property_error_bars'].value = False
        self.app.controls['ys_vs_el_mean_population'].value = 'paired'
        auto, low, high, _ = self.app.axes['ys_vs_el_xlim']
        low.value, high.value, auto.value = 5, 25, False
        self.app.title_inputs['ys_vs_el'].value = 'Yield map'
        self.app.save_current()
        with redirect_stdout(io.StringIO()):
            reopened = self.make_workbench(self.root)
        self.assertTrue(reopened.family_boxes['ys_vs_el'].value)
        self.assertTrue(reopened.family_boxes['uts_vs_el'].value)
        self.assertFalse(reopened.controls['property_error_bars'].value)
        self.assertEqual(reopened.controls['ys_vs_el_mean_population'].value, 'paired')
        self.assertEqual(reopened.controls['uts_vs_el_mean_population'].value, 'independent')
        self.assertEqual(reopened.state()['ys_vs_el_xlim'], [5, 25])
        self.assertIsNone(reopened.state()['uts_vs_el_xlim'])
        self.assertEqual(reopened.title_inputs['ys_vs_el'].value, 'Yield map')
        with redirect_stdout(io.StringIO()):
            reopened.update()
        self.assertEqual(len(reopened._results), 4)
        # Focused synthetic export verifies filenames, not research output generation.
        with patch.object(reopened.session.engine, 'PLOT_DPI', 50):
            folder = reopened.session.export(reopened._results)
        names = sorted(path.name for path in folder.glob('*.png'))
        for expected in ('08_ys_vs_el_with_individuals', '08_ys_vs_el_without_individuals',
                         '09_uts_vs_el_with_individuals', '09_uts_vs_el_without_individuals'):
            self.assertTrue(any(expected in name for name in names))
        metadata = json.loads((folder / 'settings.json').read_text())
        self.assertEqual(len(metadata['views']), 4)
        self.assertTrue(all(view['ys_vs_el_mean_population'] == 'paired' for view in metadata['views']))
        self.assertTrue(all(view['uts_vs_el_mean_population'] == 'independent' for view in metadata['views']))


if __name__ == '__main__':
    unittest.main()
