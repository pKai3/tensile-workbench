"""Categorical dual-axis view; synthetic temporary data only."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import shutil
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import numpy as np

from selection_fixture import make_fixture
from tensile.plotting.group_plot import GROUP_FAMILY, ordered_groups, render_group_properties, validate_group_display
from tensile.plotting.plotly import figure_to_plotly, resize_chart


class GroupPropertiesTests(WidgetTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='group-properties-synthetic-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        make_fixture(self.root)
        for group in ('Heat treated', 'Alloy Z'):
            shutil.copytree(self.root / 'data' / 'Alloy A', self.root / 'data' / group)
        with redirect_stdout(io.StringIO()):
            self.app = self.make_workbench(self.root)
        self.session = self.app.session

    def state(self, **kwargs):
        return {**self.app.state(), 'graph_index': 0, 'family': GROUP_FAMILY,
                'groups': ['Alloy A', 'Alloy Z', 'Heat treated'],
                'group_order': ['Heat treated', 'Alloy Z', 'Alloy A'], **kwargs}

    @staticmethod
    def means(result):
        return {line.get_label(): line for ax in result['figure'].axes for line in ax.lines
                if not line.get_label().startswith('_')}

    def test_means_axes_and_individuals_use_shared_properties_without_curve_fit(self):
        with patch.object(self.session.engine, 'prepare_average_curves', side_effect=AssertionError('Not needed')):
            without = self.session.render(self.state(show_individuals=False))
            individuals = self.session.render(self.state(show_individuals=True))
        means = self.means(without)
        self.assertEqual(set(means), {'0.2% YS', 'UTS', 'EL'})
        left, right = without['figure'].axes
        self.assertEqual(left.get_ylabel(), 'Strength (MPa)')
        self.assertEqual(right.get_ylabel(), 'Elongation at failure (%)')
        self.assertEqual([t.get_text() for t in left.get_xticklabels()], ['Heat treated', 'Alloy Z', 'Alloy A'])
        properties = [self.session.engine.specimen_properties(r)
                      for r in without['export_records']['Alloy A']]
        for label, field in (('0.2% YS', 'Yield (MPa)'), ('UTS', 'UTS (MPa)'), ('EL', 'Failure elongation (%)')):
            np.testing.assert_allclose(means[label].get_ydata(), np.mean([p[field] for p in properties]))
            self.assertEqual(means[label]._tensile_counts, [3, 3, 3])
        for first, second in zip(without['figure'].axes, individuals['figure'].axes):
            np.testing.assert_allclose(first.get_xlim(), second.get_xlim())
            np.testing.assert_allclose(first.get_ylim(), second.get_ylim())
            self.assertFalse(any(hasattr(line, '_tensile_hover_label') for line in first.lines))
        self.assertEqual(sum(hasattr(line, '_tensile_hover_label') for ax in individuals['figure'].axes for line in ax.lines), 27)
        self.assertFalse((self.root / 'output').exists())

    def test_missing_metric_leaves_gap_and_exclusions_apply_to_all_properties(self):
        original = self.session.engine.specimen_properties
        def missing_yield(record, *args):
            p = original(record, *args)
            if record['specimen_id'].startswith('Alloy Z/'):
                p['Yield (MPa)'] = np.nan
            return p
        self.app._specimen_changed('Alloy A/coupon_2.csv', False, 'synthetic exclusion')
        with patch.object(self.session.engine, 'specimen_properties', side_effect=missing_yield):
            result = self.session.render(self.state(show_individuals=True))
        means = self.means(result)
        self.assertTrue(np.isnan(means['0.2% YS'].get_ydata()[1]))
        self.assertEqual(means['0.2% YS']._tensile_counts, [3, 0, 2])
        self.assertEqual(means['UTS']._tensile_counts, [3, 3, 2])
        self.assertEqual(means['EL']._tensile_counts, [3, 3, 2])
        self.assertTrue(all(np.isfinite(means['EL'].get_ydata())))

    def test_plotly_categorical_labels_secondary_axis_errors_and_identity(self):
        result = self.session.render(self.state(show_individuals=True,
            properties_by_group_ylim=[0, 950], properties_by_group_el_ylim=[0, 30],
            properties_by_group_el_color='#aa2244'))
        chart = figure_to_plotly(result['figure'])
        means = {trace.meta['legend_label']: trace for trace in chart.data if trace.showlegend}
        self.assertEqual(len(chart.data), 30)
        self.assertEqual(chart.layout.yaxis.range, (0, 950))
        self.assertEqual(chart.layout.yaxis2.range, (0, 30))
        self.assertEqual(chart.layout.yaxis2.overlaying, 'y')
        self.assertEqual(chart.layout.yaxis2.side, 'right')
        self.assertEqual(chart.layout.xaxis.ticktext, ('Heat treated', 'Alloy Z', 'Alloy A'))
        self.assertEqual(means['EL'].yaxis, 'y2')
        self.assertEqual(means['EL'].marker.color, '#aa2244')
        self.assertEqual(means['EL'].customdata[0][1], 3)
        self.assertTrue(all(trace.mode == 'lines+markers' for trace in means.values()))
        self.assertTrue(all(trace.line.dash == 'solid' for trace in means.values()))
        self.assertTrue(all(trace.error_y.array[0] > 0 for trace in means.values()))
        self.assertEqual(len({trace.legendgroup for trace in chart.data}), 3)
        self.assertTrue(any('coupon_1' in trace.hovertemplate for trace in chart.data))
        resize_chart(chart, 450)
        self.assertGreaterEqual(chart.layout.margin.r, 85)
        self.assertFalse(means['EL'].connectgaps)

    def test_shared_order_controls_save_reopen_and_keep_sample_selections(self):
        self.app.controls['groups'].value = ('Alloy A', 'Alloy Z', 'Heat treated')
        self.app.family_boxes[GROUP_FAMILY].value = True
        self.app.display_order_select.value = 'Heat treated'
        self.app._move_display_order(-1)
        self.app._move_display_order(-1)
        self.app.controls['properties_by_group_error_bars'].value = False
        self.app.controls['properties_by_group_line_style'].value = 'dot'
        self.app.group_label_fields['Alloy A'].value = '0%\nCO₂'
        self.app.title_inputs[GROUP_FAMILY].value = 'Comparison'
        auto, lo, hi, _ = self.app.axes['properties_by_group_el_ylim']
        lo.value, hi.value, auto.value = 0, 40, False
        self.assertEqual(self.app.state()['group_order'], ['Heat treated', 'Alloy A', 'Alloy Z'])
        self.assertEqual(self.app.state()['groups'], ['Alloy A', 'Alloy Z', 'Heat treated'])
        with redirect_stdout(io.StringIO()):
            reopened = self.make_workbench(self.root)
        self.assertEqual(list(reopened.display_order_select.options), ['Heat treated', 'Alloy A', 'Alloy Z'])
        self.assertFalse(reopened.state()['properties_by_group_error_bars'])
        self.assertEqual(reopened.state()['properties_by_group_line_style'], 'dot')
        self.assertEqual(reopened.state()['properties_by_group_labels'], {'Alloy A': '0%\nCO₂'})
        self.assertEqual(reopened.state()['properties_by_group_el_ylim'], [0, 40])
        self.assertEqual(reopened.title_inputs[GROUP_FAMILY].value, 'Comparison')
        reopened.controls['groups'].value = ('Alloy A', 'Alloy Z')
        reopened.controls['groups'].value = ('Alloy A', 'Alloy Z', 'Heat treated')
        self.assertEqual(list(reopened.display_order_select.options), ['Heat treated', 'Alloy A', 'Alloy Z'])
        reopened._apply_graph('1')
        self.assertEqual(reopened.state()['group_order'], ['Alloy A'])
        self.assertEqual(reopened.state()['properties_by_group_line_style'], 'solid')
        self.assertEqual(reopened.group_label_fields['Alloy A'].value, '')
        reopened._apply_graph('0')
        self.assertEqual(reopened.state()['group_order'], ['Heat treated', 'Alloy A', 'Alloy Z'])
        self.assertEqual(reopened.group_label_fields['Alloy A'].value, '0%\nCO₂')
        reopened.controls['groups'].value = ('Alloy Z',)
        reopened.controls['groups'].value = ('Alloy A', 'Alloy Z')
        self.assertEqual(reopened.group_label_fields['Alloy A'].value, '0%\nCO₂')
        reopened.group_label_fields['Alloy A'].value = ' '
        self.assertNotIn('Alloy A', reopened.state()['properties_by_group_labels'])

    def test_connecting_styles_preserve_markers_sd_and_individuals(self):
        for style, mpl, plotly in [('solid', '-', 'solid'), ('dash', '--', 'dash'),
                                   ('dot', ':', 'dot'), ('none', 'None', 'solid')]:
            with self.subTest(style=style):
                result = self.session.render(self.state(properties_by_group_line_style=style, show_individuals=True))
                lines = self.means(result)
                self.assertTrue(all(line.get_linestyle() == mpl for line in lines.values()))
                chart = figure_to_plotly(result['figure'])
                means = [trace for trace in chart.data if trace.showlegend]
                self.assertTrue(all(trace.line.dash == plotly for trace in means))
                self.assertTrue(all(trace.mode == ('markers' if style == 'none' else 'lines+markers') for trace in means))
                self.assertTrue(all(trace.error_y.visible for trace in means))
                individuals = [trace for trace in chart.data if trace.opacity < .5]
                self.assertEqual(len(individuals), 27)
                self.assertTrue(all(trace.mode == 'markers' for trace in individuals))
        result = self.session.render(self.state(properties_by_group_line_style='none', properties_by_group_error_bars=False))
        self.assertTrue(all(line.get_linestyle() == 'None' for line in self.means(result).values()))

    def test_short_labels_only_affect_this_plot_and_keep_hover_identity(self):
        labels = {'Alloy A': '0%\nCO₂', 'Alloy Z': '5% CO₂'}
        result = self.session.render(self.state(properties_by_group_labels=labels))
        self.assertEqual([t.get_text() for t in result['figure'].axes[0].get_xticklabels()],
                         ['Heat treated', '5% CO₂', '0%\nCO₂'])
        chart = figure_to_plotly(result['figure'])
        self.assertEqual(chart.layout.xaxis.ticktext[-1], '0%<br>CO₂')
        self.assertEqual(next(trace for trace in chart.data if trace.showlegend).customdata[-1][0], 'Alloy A')
        plain = self.session.render(self.state(family='uts_vs_el'))
        changed = self.session.render(self.state(family='uts_vs_el', properties_by_group_labels=labels,
                                                properties_by_group_line_style='none'))
        self.assertIs(plain['figure'], changed['figure'])

    def test_short_names_apply_to_hover_only_with_full_name_fallback(self):
        from tensile.plotting.plotly import short_hover_label
        result = self.session.render(self.state(show_individuals=True))
        figure = result['figure']
        original = figure_to_plotly(figure)
        names = {'Alloy A': ('Alloy A', 'AB & A')}
        short = figure_to_plotly(figure, hover_groups=names)
        self.assertEqual(short.layout.to_plotly_json(), original.layout.to_plotly_json())
        for before, after in zip(original.data, short.data):
            self.assertEqual(before.x, after.x)
            self.assertEqual(before.y, after.y)
            self.assertEqual(before.name, after.name)
            if before.showlegend:
                self.assertEqual(after.customdata[0][0], 'Heat treated')
                self.assertEqual(after.customdata[-1][0], 'AB &amp; A')
        point = next(t for t in short.data if 'AB &amp; A · coupon_1' in t.hovertemplate)
        self.assertNotIn('Alloy A', point.hovertemplate)
        # No substitution inside another group's name or the specimen suffix.
        self.assertEqual(short_hover_label('Alloy AB · coupon_1', names), 'Alloy AB · coupon_1')
        self.assertEqual(short_hover_label('Alloy A · Alloy A specimen', names), 'AB & A · Alloy A specimen')
        self.assertEqual(short_hover_label('Alloy A · Alloy A', names), 'AB & A')
        ambiguous = {'one': ('Same label', 'A'), 'two': ('Same label', 'B')}
        self.assertEqual(short_hover_label('Same label · coupon_1', ambiguous), 'Same label · coupon_1')
        self.assertEqual(short_hover_label('one · Same label', ambiguous), 'A')
        self.assertEqual(figure_to_plotly(figure).to_plotly_json(), original.to_plotly_json())

    def test_long_labels_fit_five_static_categories_and_rewrap_in_plotly(self):
        base = self.session.render(self.state())
        groups = [f'Treatment {i}' for i in range(5)]
        records = {g: base['export_records']['Alloy A'] for g in groups}
        labels = {g: f'{g}: {i * 2.5:.1f}% CO2 in Ar / Air Atmosphere / titanium alloy' for i, g in enumerate(groups)}
        with redirect_stdout(io.StringIO()):
            fig = render_group_properties(self.session.engine, records, self.state(groups=groups),
                out_path=self.root / 'unused.png', name_overrides=labels, preview=True)
        self.addCleanup(self.session.engine.plt.close, fig)
        fig.canvas.draw()
        ticks = fig.axes[0].get_xticklabels()
        boxes = [tick.get_window_extent(fig.canvas.get_renderer()) for tick in ticks]
        self.assertTrue(all(a.x1 < b.x0 for a, b in zip(boxes, boxes[1:])))
        xlabel = fig.axes[0].xaxis.label.get_window_extent(fig.canvas.get_renderer())
        self.assertLess(xlabel.y1, min(box.y0 for box in boxes))
        chart = figure_to_plotly(fig, width=1100)
        wide = chart.layout.xaxis.ticktext
        resize_chart(chart, 450)
        narrow = chart.layout.xaxis.ticktext
        self.assertGreater(sum(t.count('<br>') for t in narrow), sum(t.count('<br>') for t in wide))
        self.assertEqual(chart.layout.xaxis.tickangle, 0)
        self.assertGreater(chart.layout.margin.b, 150)
        self.assertFalse((self.root / 'unused.png').exists())

    def test_bad_display_settings_rejected_without_changing_saved_graph(self):
        for settings in ({'properties_by_group_line_style': 'wrong'},
                         {'properties_by_group_line_style': []},
                         {'properties_by_group_labels': []},
                         {'properties_by_group_labels': {'Alloy A': 3}}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                validate_group_display(settings)

    def test_new_groups_append_without_losing_saved_order_and_empty_groups_leave_gaps(self):
        self.assertEqual(ordered_groups(['A', 'C', 'B'], ['B', 'hidden', 'A']), ['B', 'A', 'C'])
        self.app.controls['groups'].value = ('Alloy A', 'Alloy Z')
        for specimen in (1, 2, 3):
            self.app._specimen_changed(f'Alloy Z/coupon_{specimen}.csv', False, 'synthetic exclusion')
        result = self.session.render(self.state(groups=['Alloy A', 'Alloy Z'], group_order=['Alloy Z', 'Alloy A']))
        for line in self.means(result).values():
            self.assertTrue(np.isnan(line.get_ydata()[0]))
            self.assertEqual(line._tensile_counts, [0, 3])

    def test_export_variants_and_no_unselected_curves(self):
        results = [self.session.render(self.state(show_individuals=show)) for show in (False, True)]
        with patch.object(self.session.engine, 'PLOT_DPI', 40):
            folder = self.session.export(results, include_tables=True)
        names = [path.name for path in folder.iterdir()]
        self.assertTrue(any('10_properties_by_group_with_individuals.png' in name for name in names))
        self.assertTrue(any('10_properties_by_group_without_individuals.png' in name for name in names))
        self.assertTrue(any(name.endswith('_results.xlsx') for name in names))
        self.assertFalse(any(name.endswith('_curves.xlsx') for name in names))

    def test_group_gauge_policies_change_only_the_elongation_series(self):
        raw = self.session.render(self.state())
        project = deepcopy(self.session.project)
        project['graphs'][0]['definition']['gauge_reconstruction'] = {
            'Alloy A': {'enabled': True, 'target_gauge_mm': 25},
            'Heat treated': {'enabled': True, 'target_gauge_mm': 40}}
        self.session.set_project(project)
        original = self.session.instron.match
        def reference_with_gauge(group, record):
            reference = original(group, record)
            return {**reference, 'values': {**reference.get('values', {}), 'gauge': 50}}
        with patch.object(self.session.instron, 'match', side_effect=reference_with_gauge):
            reconstructed = self.session.render(self.state())
        before, after = self.means(raw), self.means(reconstructed)
        for metric in ('0.2% YS', 'UTS'):
            np.testing.assert_allclose(before[metric].get_ydata(), after[metric].get_ydata())
        for index, group, ratio in ((0, 'Heat treated', 1.25), (1, 'Alloy Z', 1), (2, 'Alloy A', 2)):
            expected = []
            for record in raw['export_records'][group]:
                original_record = record['_measured_record']
                meta = original_record['_acquisition']
                eu = meta['strain'][meta['peak']]
                ef = self.session.engine.specimen_properties(record)['Failure elongation (%)']
                expected.append(eu + ratio * (ef - eu))
            self.assertAlmostEqual(after['EL'].get_ydata()[index], np.mean(expected))

    def test_unrelated_filters_do_not_recompute_and_existing_single_axis_plotly_works(self):
        first = self.session.render(self.state())
        second = self.session.render(self.state(modulus_gpa=70, smooth=False, landmark_points=800))
        self.assertIs(first['figure'], second['figure'])
        scatter = self.session.render(self.state(family='uts_vs_el'))
        chart = figure_to_plotly(scatter['figure'])
        self.assertNotIn('yaxis2', chart.layout)


if __name__ == '__main__':
    unittest.main()
