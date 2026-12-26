"""Display-only population checks with synthetic in-memory curves."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

import tensile.analysis.core as core
from tensile.plotting.plotly import figure_to_plotly
from tensile.ui.group_review import GroupCurveReview


def synthetic_landmark(shape=2, ys=3, uts=3, el=2, uniform=2):
    counts = {'Yield (MPa)': ys, 'Yield strain (%)': ys, 'UTS (MPa)': uts,
              'Uniform elongation (%)': uniform, 'Failure elongation (%)': el,
              'Pre-break stress (MPa)': shape}
    points = []
    for name, x, y, xkey, ykey, marker in (
        ('yield', .7, 600., 'Yield strain (%)', 'Yield (MPa)', 'o'),
        ('UTS', 6., 800., 'Uniform elongation (%)', 'UTS (MPa)', '^'),
        ('failure', 18., 450., 'Failure elongation (%)', 'Pre-break stress (MPa)', 'x'),
    ):
        points.append(dict(name=name, x=x, y=y, x_n=counts[xkey], y_n=counts[ykey],
                           x_sd=.1 if counts[xkey] > 1 else np.nan,
                           y_sd=10. if counts[ykey] > 1 else np.nan,
                           marker=marker, marker_size=5))
    return {'n': shape, 'shape_n': shape, 'property_counts': counts,
            'point_statistics': points, 'x': np.array([0., .7, 6., 18.]),
            'y': np.array([0., 600., 800., 450.]), 'knots': np.array([0., .7, 6., 18.])}


class LandmarkCountTests(WidgetTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='landmark-counts-synthetic-')
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name) / 'not-written.png'
        self.addCleanup(plt.close, 'all')

    def render(self, landmark, family='landmark', show=False, bars=True):
        pointwise = dict(measured_x=landmark['x'].copy(), measured_y=landmark['y'].copy(),
                         predicted_x=np.array([]), predicted_y=np.array([]),
                         x=landmark['x'].copy(), y=landmark['y'].copy())
        models = {'Alloy': {'pointwise': pointwise, 'landmark': landmark}}
        records = {'Alloy': [dict(strain_pct=landmark['x'].copy(), stress_mpa=landmark['y'].copy(),
                                  sample=f'coupon_{i}', source_file=f'/synthetic/coupon_{i}.csv')
                             for i in range(landmark['shape_n'])]}
        with redirect_stdout(io.StringIO()):
            figure = core.render_average_plot(models, records, self.output, family, show,
                {'Alloy': '#336699'}, None, None, 'Synthetic counts',
                name_overrides={'Alloy': 'Custom name'}, landmark_error_bars=bars, preview=True)
        self.assertFalse(self.output.exists())
        return figure

    def test_common_count_is_compact_in_static_and_plotly(self):
        landmark = synthetic_landmark(shape=8, ys=8, uts=8, el=8, uniform=8)
        self.assertEqual(core.landmark_population_suffix(landmark), '(n=8)')
        for show in (False, True):
            figure = self.render(landmark, show=show)
            self.assertEqual(figure.axes[0].get_legend_handles_labels()[1], ['Custom name (n=8)'])
            chart = figure_to_plotly(figure)
            legend = [trace for trace in chart.data if trace.showlegend]
            self.assertEqual([trace.meta['legend_label'] for trace in legend], ['Custom name (n=8)'])

    def test_split_counts_for_both_variants_and_comparison_without_geometry_changes(self):
        landmark = synthetic_landmark(shape=6, ys=8, uts=8, el=7, uniform=8)
        before = deepcopy(landmark)
        suffix = '(shape n=6; YS/UTS/EL n=8/8/7)'
        for family in ('landmark', 'comparison'):
            for show in (False, True):
                figure = self.render(landmark, family=family, show=show)
                self.assertEqual(figure.axes[0].get_legend_handles_labels()[1], ['Custom name ' + suffix])
                chart = figure_to_plotly(figure)
                self.assertEqual([trace.meta['legend_label'] for trace in chart.data if trace.showlegend],
                                 ['Custom name ' + suffix])
                count = sum(hasattr(line, '_tensile_hover_label') for line in figure.axes[0].lines)
                self.assertEqual(count, 6 if show else 0)
        np.testing.assert_array_equal(landmark['x'], before['x'])
        np.testing.assert_array_equal(landmark['y'], before['y'])
        self.assertEqual(landmark['point_statistics'], before['point_statistics'])
        self.assertEqual(landmark['property_counts'], before['property_counts'])

    def test_pointwise_only_retains_its_shape_count(self):
        figure = self.render(synthetic_landmark(), family='pointwise')
        self.assertEqual(figure.axes[0].get_legend_handles_labels()[1], ['Custom name (n=2)'])

    def test_marker_key_sits_above_group_legend_when_landmarks_are_shown(self):
        for family, bars in (('landmark', True), ('comparison', True),
                             ('comparison', False), ('pointwise', True)):
            figure = self.render(synthetic_landmark(), family=family, bars=bars)
            figure.canvas.draw()
            renderer = figure.canvas.get_renderer()
            legend_bounds = figure.axes[0].get_legend().get_window_extent(renderer)
            axes_bounds = figure.axes[0].bbox
            self.assertAlmostEqual(legend_bounds.x1, axes_bounds.x1, delta=15)
            self.assertAlmostEqual(legend_bounds.y0, axes_bounds.y0, delta=15)
            key = [text for text in figure.texts if 'Mean YS' in text.get_text()]
            if family == 'pointwise' or (family == 'comparison' and not bars):
                self.assertEqual(key, [])
                continue
            self.assertEqual(len(key), 1)
            key_bounds = key[0].get_window_extent(renderer)
            self.assertGreaterEqual(key_bounds.y0, legend_bounds.y1)
            self.assertAlmostEqual((key_bounds.x0 + key_bounds.x1) / 2,
                                   (legend_bounds.x0 + legend_bounds.x1) / 2, delta=1)
            self.assertLessEqual(key_bounds.y1, figure.bbox.y1)
            self.assertGreater(key_bounds.y0, figure.axes[0].bbox.y0)

    def test_representative_tensile_legend_is_bottom_right(self):
        record = dict(strain_pct=np.array([0., 1., 2.]),
                      stress_mpa=np.array([0., 500., 400.]),
                      failure_elongation_pct=2., sample='coupon_1',
                      source_file='/synthetic/coupon_1.csv')
        with redirect_stdout(io.StringIO()):
            figure = core.render_representative_tensile_plot(
                {'Alloy': [record]}, self.output, {'Alloy': '#336699'},
                (0, 3), (0, 600), preview=True)
        figure.canvas.draw()
        legend_bounds = figure.axes[0].get_legend().get_window_extent(figure.canvas.get_renderer())
        axes_bounds = figure.axes[0].bbox
        self.assertAlmostEqual(legend_bounds.x1, axes_bounds.x1, delta=15)
        self.assertAlmostEqual(legend_bounds.y0, axes_bounds.y0, delta=15)

    def test_coordinate_hover_with_and_without_sd_bars_including_singletons(self):
        for landmark in (synthetic_landmark(shape=2, ys=3, uts=3, el=3),
                         synthetic_landmark(shape=1, ys=2, uts=2, el=1, uniform=1)):
            for bars in (False, True):
                figure = self.render(landmark, bars=bars)
                chart = figure_to_plotly(figure)
                markers = [trace for trace in chart.data if trace.customdata is not None]
                self.assertEqual(len(markers), 3)
                for point, trace in zip(landmark['point_statistics'], markers):
                    self.assertEqual(list(trace.customdata[0]), [point['x_n'], point['y_n']])
                    self.assertIn('Strain n=%{customdata[0]}', trace.hovertemplate)
                    self.assertIn('Stress n=%{customdata[1]}', trace.hovertemplate)
                    self.assertEqual(list(trace.x), [point['x']])
                    self.assertEqual(list(trace.y), [point['y']])
                    if bars and np.isfinite(point['x_sd']):
                        self.assertAlmostEqual(trace.error_x.array[0], point['x_sd'])
                        self.assertEqual(trace.error_x.color, trace.marker.color)
                    if bars and np.isfinite(point['y_sd']):
                        self.assertAlmostEqual(trace.error_y.array[0], point['y_sd'])
                        self.assertEqual(trace.error_y.color, trace.marker.color)

    def test_coordinate_only_difference_does_not_get_an_unqualified_count(self):
        landmark = synthetic_landmark(shape=8, ys=8, uts=8, el=8, uniform=6)
        self.assertEqual(core.landmark_population_suffix(landmark),
                         '(shape n=8; YS/UTS/EL n=8/8/8)')
        chart = figure_to_plotly(self.render(landmark))
        uts = next(trace for trace in chart.data if trace.customdata is not None and trace.marker.symbol == 'triangle-up')
        self.assertEqual(list(uts.customdata[0]), [6, 8])

    def test_group_review_marker_hover_uses_same_coordinate_counts(self):
        landmark = synthetic_landmark(el=3)
        review = SimpleNamespace(view=SimpleNamespace(value='aligned'), _aligned_model=landmark,
                                 markers={name: SimpleNamespace(value=True) for name in ('YS', 'UTS', 'EL')})
        traces = list(GroupCurveReview._marker_traces(review))
        for point, trace in zip(landmark['point_statistics'], traces):
            self.assertEqual(list(trace.customdata[0]), [point['x_n'], point['y_n']])
            self.assertIn('Stress n=%{customdata[1]}', trace.hovertemplate)

    def test_landmark_wh_legends_only_shape_count_with_inputs_in_log(self):
        result = (np.linspace(.2, 2., 10), np.linspace(2000., 800., 10), None)
        unequal = synthetic_landmark(shape=2, ys=3, uts=4, el=99, uniform=3)
        equal = synthetic_landmark(shape=2, ys=2, uts=2, el=99, uniform=2)
        legacy = deepcopy(equal)
        legacy.pop('shape_n')
        legacy.pop('property_counts')
        for landmark in (unequal, equal, legacy):
            for show in (False, True):
                log = io.StringIO()
                with patch.object(core, 'compute_landmark_work_hardening_curve', return_value=result), \
                     patch.object(core, 'compute_work_hardening_curve', return_value=result), \
                     redirect_stdout(log):
                    figure = core.render_landmark_work_hardening_plot(
                        {'Alloy': {'landmark': landmark}}, {'Alloy': [(result[0], result[1])]}, self.output,
                        {'Alloy': '#336699'}, show_individual=show, preview=True)
                expected = 'Alloy (shape n=2)'
                self.assertEqual(figure.axes[0].get_legend_handles_labels()[1], [expected])
                chart = figure_to_plotly(figure)
                self.assertEqual([trace.meta['legend_label'] for trace in chart.data if trace.showlegend],
                                 [expected])
                if landmark is unequal:
                    self.assertIn('input populations=(shape n=2; YS/UTS/UE n=3/4/3)', log.getvalue())
                self.assertNotIn('99', log.getvalue())
                np.testing.assert_array_equal(figure._export_wh[-1][3], result[0])
                np.testing.assert_array_equal(figure._export_wh[-1][4], result[1])
                self.assertFalse(self.output.exists())

    def test_landmark_wh_uts_markers_and_log_scale_are_display_only(self):
        modulus = 115000.
        landmark = {**synthetic_landmark(), 'mean_uts': 800.}
        engineering = np.array([0., 5.8])
        stress = np.array([0., 780.])
        end = lambda e, y: 100 * (np.log1p(e/100) - y*(1+e/100)/modulus)
        rates = np.linspace(1800., 600., 12)
        rates[2] = -30.
        landmark_result = (np.linspace(.2, end(6., 800.), 12), rates, None)
        specimen_result = (np.linspace(.2, end(5.8, 780.), 12), rates, None)
        for log_y in (False, True):
            with patch.object(core, 'compute_landmark_work_hardening_curve', return_value=landmark_result), \
                 patch.object(core, 'compute_work_hardening_curve', return_value=specimen_result), \
                 patch.object(core, 'shared_landmark_fit', side_effect=AssertionError('Marker must use the UTS property landmark')), \
                 redirect_stdout(io.StringIO()):
                figure = core.render_landmark_work_hardening_plot(
                    {'Alloy': {'landmark': landmark}}, {'Alloy': [(engineering, stress)]}, self.output,
                    {'Alloy': '#336699'}, show_individual=True, use_supplied_endpoint=True,
                    youngs_modulus_mpa=modulus, ylim=(0, 2500), preview=True, log_y=log_y)
            ax = figure.axes[0]
            specimen, specimen_uts, mean, mean_uts = ax.lines
            self.assertLess(specimen.get_alpha(), .3)
            self.assertEqual(mean.get_linestyle(), '-')
            for marker, expected, height in ((specimen_uts, specimen_result, 780.*1.058),
                                             (mean_uts, landmark_result, 800.*1.06)):
                self.assertEqual(marker.get_marker(), '^')
                self.assertAlmostEqual(marker.get_xdata()[0], expected[0][-1])
                self.assertAlmostEqual(marker.get_ydata()[0], height)
                self.assertNotEqual(marker.get_ydata()[0], expected[1][-1])
            self.assertEqual(ax.get_yscale(), 'log' if log_y else 'linear')
            self.assertEqual(np.isnan(specimen.get_ydata()[2]), log_y)
            self.assertEqual(figure._export_wh[0][-1][2], -30.)
            chart = figure_to_plotly(figure)
            self.assertEqual(len({trace.legendgroup for trace in chart.data}), 1)
            self.assertEqual([t.marker.symbol for t in chart.data if t.mode == 'markers'],
                             ['triangle-up', 'triangle-up'])
            if log_y:
                self.assertGreater(ax.get_ylim()[0], 0)
                self.assertEqual(chart.layout.yaxis.type, 'log')
                np.testing.assert_allclose(10**np.asarray(chart.layout.yaxis.range), ax.get_ylim())

    def test_uts_markers_and_error_bars_are_independent_of_derivative_and_its_support(self):
        landmark = {**synthetic_landmark(), 'mean_uts': 800.}
        modulus = 115000.
        fits = [{'strain_pct': 5.8, 'stress_mpa': 780.},
                {'strain_pct': 6.2, 'stress_mpa': 820.}]
        curves = [(np.array([0., f['strain_pct']]), np.array([0., f['stress_mpa']])) for f in fits]
        points = [(100*(np.log1p(f['strain_pct']/100) -
                       f['stress_mpa']*(1+f['strain_pct']/100)/modulus),
                   f['stress_mpa']*(1+f['strain_pct']/100)) for f in fits]
        positions = []
        for height in (250., 2500.):
            # Deliberately short, unrelated derivative: markers must remain at
            # the calculator's UTS coordinates even outside that line's support.
            derivative = (np.array([.2, .4]), np.array([height, height]), None)
            with patch.object(core, 'compute_landmark_work_hardening_curve', return_value=derivative), \
                 patch.object(core, 'compute_work_hardening_curve', return_value=derivative), \
                 patch.object(core, 'shared_landmark_fit', side_effect=AssertionError('Marker refitted')), \
                 redirect_stdout(io.StringIO()):
                figure = core.render_landmark_work_hardening_plot(
                    {'Alloy': {'landmark': landmark}}, {'Alloy': curves}, self.output,
                    {'Alloy': '#336699'}, show_individual=True, uts_error_bars=True,
                    specimen_fits={'Alloy': fits}, youngs_modulus_mpa=modulus, preview=True)
            markers = [line for line in figure.axes[0].lines if line.get_marker() == '^']
            actual = [(line.get_xdata()[0], line.get_ydata()[0]) for line in markers]
            np.testing.assert_allclose(actual[:2], points)
            self.assertAlmostEqual(actual[2][1], 848.)
            self.assertGreater(figure.axes[0].get_xlim()[1], max(x for x, _ in actual))
            self.assertGreater(figure.axes[0].get_ylim()[1], max(y for _, y in actual))
            chart = figure_to_plotly(figure)
            triangle = next(t for t in chart.data if t.error_y.array is not None)
            self.assertAlmostEqual(triangle.error_y.array[0], np.std(points, axis=0, ddof=1)[1])
            self.assertAlmostEqual(triangle.error_x.array[0], np.std(points, axis=0, ddof=1)[0])
            positions.append(actual)
        np.testing.assert_array_equal(*positions)

    def test_landmark_tensile_and_hardening_specimen_settings_are_independent(self):
        from selection_fixture import make_fixture
        from tensile.app.workbench import TensileWorkbench
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            app = self.make_workbench(root)
            wh = 'work_hardening_landmark'
            app.family_boxes['landmark'].value = True
            app.family_boxes[wh].value = True
            app.controls['landmark_specimen_display'].value = 'groups'
            app.controls[wh + '_specimen_display'].value = 'both'
            app.controls['landmark_wh_log_y'].value = True
            app.update(save=False)
            views = {(v['state']['family'], v['state']['show_individuals']): v['figure'] for v in app._results}
            self.assertEqual(set(views), {('landmark', False), (wh, False), (wh, True)}, app.details.value)
            self.assertEqual(views[('landmark', False)].axes[0].get_yscale(), 'linear')
            self.assertEqual(views[(wh, True)].axes[0].get_yscale(), 'log')
            self.assertTrue(any(line.get_alpha() == .18 for line in views[(wh, True)].axes[0].lines))
            app.controls['landmark_specimen_display'].value = 'individuals'
            app.update(save=False)
            tensile = next(v['figure'] for v in app._results if v['state']['family'] == 'landmark')
            self.assertTrue(any(line.get_alpha() == .18 for line in tensile.axes[0].lines))
            app.controls[wh + '_specimen_display'].value = 'groups'
            app.controls['landmark_wh_uts_bars'].value = True
            app.update(save=False)
            hardening = next(v['figure'] for v in app._results if v['state']['family'] == wh)
            ax = hardening.axes[0]
            self.assertEqual(len(ax.containers), 1)
            self.assertFalse(any(line.get_alpha() == .18 for line in ax.lines))

    def test_wh_comparison_inherits_shape_only_legend(self):
        from tensile.app.workbench import PreviewSession
        result = (np.linspace(.2, 2., 10), np.linspace(2000., 800., 10), None)
        landmark = synthetic_landmark(shape=2, ys=3, uts=4, uniform=3)
        for show in (False, True):
            first, ax = plt.subplots()
            ax.plot(result[0], result[1], label='Alloy (n=2)')
            common = dict(out_path=self.output, color_map={'Alloy': '#336699'},
                          xlim=None, ylim=None, show_individual=show, preview=True)
            with patch.object(core, 'render_work_hardening_plot', return_value=first), \
                 patch.object(core, 'compute_landmark_work_hardening_curve', return_value=result), \
                 redirect_stdout(io.StringIO()):
                figure = PreviewSession._compare_wh(SimpleNamespace(engine=core),
                    {'Alloy': {'landmark': landmark}}, {'Alloy': []}, common, {})
            expected = ['Alloy (n=2) · original', 'Alloy (shape n=2) · landmark']
            self.assertEqual(figure.axes[0].get_legend_handles_labels()[1], expected)
            chart = figure_to_plotly(figure)
            self.assertEqual([trace.meta['legend_label'] for trace in chart.data if trace.showlegend], expected)
            self.assertFalse(self.output.exists())

    def test_legacy_count_without_metadata(self):
        self.assertEqual(core.landmark_population_suffix({'n': 4}), '(n=4)')


if __name__ == '__main__':
    unittest.main()
