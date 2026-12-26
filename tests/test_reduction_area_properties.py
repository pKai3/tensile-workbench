"""Measured RA integration; synthetic curves and temporary project files only."""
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
from openpyxl import load_workbook

from selection_fixture import make_fixture
from tensile.app.workbench import PreviewSession
from tensile.analysis.measured_properties import RA_FIELD, RA_VARIABLE, reduction_area_values
from tensile.storage.settings import GROUP_FAMILY, SPECIMEN_TREND_KEY
from tensile.plotting.property_variants import SPECIMEN_FAMILY
from tensile.ui.tables import (summary_copy_frame, summary_html, specimen_display_frame,
                            specimen_export_frame, specimen_table_data)
from tensile.plotting.exports import export_results
from tensile.plotting.plotly import figure_to_plotly

COLUMN = RA_FIELD + ' · Measured'


class ReductionAreaPropertiesTests(WidgetTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='ra-properties-synthetic-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = make_fixture(self.root)
        shutil.copytree(self.root/'data'/'Alloy A', self.root/'data'/'Alloy B')
        with redirect_stdout(io.StringIO()):
            self.session = PreviewSession(self.root, self.project)
        self.state = {**self.session.defaults(), 'family': GROUP_FAMILY,
                      'groups': ['Alloy A', 'Alloy B'], 'group_order': ['Alloy A', 'Alloy B'],
                      'properties_by_group_show_ra': True}
        self.spec = self.session.graphs[0]
        self.addCleanup(self.session.engine.plt.close, 'all')

    def set_ra(self, values):
        self.project.setdefault('specimen_variables', {})[RA_VARIABLE] = {
            'name': 'Reduction in area', 'unit': '%', 'values': values}
        self.session.set_project(self.project)

    def frames(self, state=None):
        with redirect_stdout(io.StringIO()):
            return self.session.property_tables(state or self.state, self.spec)

    def render(self, **values):
        with redirect_stdout(io.StringIO()):
            return self.session.render({**self.state, **values})

    @staticmethod
    def lines(result):
        return {line.get_label(): line for axis in result['figure'].axes for line in axis.lines
                if not line.get_label().startswith('_')}

    def test_conditional_columns_order_stats_and_export(self):
        before = self.frames()
        self.assertNotIn(COLUMN+' · Mean', before['tensile_summary'])
        self.set_ra({'Alloy A/coupon_1.csv': 40., 'Alloy A/coupon_2.csv': 60.})
        frames = self.frames()
        summary = frames['tensile_summary'].set_index('Group')
        self.assertEqual(summary.loc['Alloy A', COLUMN+' · Mean'], 50.)
        self.assertAlmostEqual(summary.loc['Alloy A', COLUMN+' · SD'], np.std([40.,60.],ddof=1))
        self.assertEqual(summary.loc['Alloy A', COLUMN+' · n'], 2)
        self.assertEqual(summary.loc['Alloy B', COLUMN+' · n'], 0)
        self.assertTrue(np.isnan(summary.loc['Alloy B', COLUMN+' · Mean']))
        samples, comparisons = frames['tensile_samples'], frames['instron_comparison']
        display = specimen_display_frame(samples, comparisons)
        headers = list(display)
        self.assertEqual(headers[headers.index(COLUMN)-1], 'Elongation (%) · Reconstruct')
        self.assertEqual(headers[headers.index(COLUMN)+1], 'Tensile toughness (MJ/m³) · Calc')
        self.assertEqual(display[COLUMN].notna().sum(), 2)
        for source in ('calc','instron','both'):
            copied = summary_copy_frame(frames['tensile_summary'], source=source,statistics='all')
            self.assertEqual(list(copied)[-3:], [COLUMN+' · '+s for s in ('Mean','SD','n')])
        html = summary_html(frames['tensile_summary_details'])
        self.assertLess(html.index('Elongation (%)'), html.index('Reduction in area (%)'))
        self.assertLess(html.index('Reduction in area (%)'), html.index('Tensile toughness'))
        self.assertIn('Measured RA', html)
        all_measured = frames['tensile_summary_details'].copy()
        all_measured.loc[all_measured.Property.eq('Reduction in area') & all_measured.Group.eq('Alloy A'),'n'] = 3
        self.assertIn('n = 3', summary_html(all_measured))
        path = self.root/'synthetic-ra.xlsx'
        export_results(frames, path, {})
        book = load_workbook(path)
        self.addCleanup(book.close)
        sh = book['Specimens']; cols = [c.value for c in sh[1]]
        self.assertEqual(cols[cols.index(COLUMN)-1], 'Elongation (%) · Reconstruct')
        self.assertEqual(sh.cell(2,cols.index(COLUMN)+1).value,40.)
        self.assertIsNone(sh.cell(4,cols.index(COLUMN)+1).value)
        self.assertIn(COLUMN+' · Mean', [c.value for c in book['Summary'][1]])

    def test_partial_strain_exclusion_retains_ra_whole_exclusion_does_not(self):
        self.project['specimen_data_modes'] = {
            'Alloy A/coupon_1.csv': {'mode':'no_strain'},
            'Alloy A/coupon_2.csv': {'mode':'exclude'}}
        self.set_ra({'Alloy A/coupon_1.csv':40., 'Alloy A/coupon_2.csv':60.})
        frames = self.frames()
        row = frames['tensile_summary'].set_index('Group').loc['Alloy A']
        self.assertEqual(row[COLUMN+' · Mean'],40.)
        self.assertEqual(row[COLUMN+' · n'],1)
        self.assertTrue(np.isnan(row[COLUMN+' · SD']))
        samples, comps = frames['tensile_samples'], frames['instron_comparison']
        eligible = specimen_export_frame(samples,comps).set_index('Specimen ID')
        self.assertEqual(eligible.loc['Alloy A/coupon_1.csv',COLUMN],40.)
        self.assertTrue(np.isnan(eligible.loc['Alloy A/coupon_2.csv',COLUMN]))
        line = self.lines(self.render())['RA']
        self.assertEqual(line._tensile_counts,[1,0])
        self.assertEqual(line.get_ydata()[0],40.)

    def test_group_percentage_axes_plotly_missing_groups_and_ra_only(self):
        self.set_ra({'Alloy A/coupon_1.csv':40.,'Alloy A/coupon_2.csv':60.})
        result = self.render()
        self.assertEqual(result['figure'].axes[1].get_ylabel(),'Elongation & reduction in area (%)')
        ra = self.lines(result)['RA']
        np.testing.assert_allclose(ra.get_ydata(),[50., np.nan])
        self.assertEqual(ra._tensile_counts,[2,0])
        chart = figure_to_plotly(result['figure'])
        trace = next(trace for trace in chart.data if trace.showlegend and trace.meta['legend_label']=='RA')
        self.assertEqual(trace.yaxis,'y2')
        self.assertEqual(trace.customdata[0][1],2)
        alone = self.render(properties_by_group_show_ys=False,properties_by_group_show_uts=False,
                            properties_by_group_show_el=False)
        self.assertEqual(len(alone['figure'].axes),1)
        self.assertEqual(alone['figure'].axes[0].get_ylabel(),RA_FIELD)

    def test_specimen_trend_uses_only_measured_ra_at_true_locations(self):
        self.project.setdefault('specimen_variables', {})['height'] = {
            'name':'Height','unit':'mm','values':{'Alloy A/coupon_1.csv':0.,
             'Alloy A/coupon_2.csv':5.,'Alloy A/coupon_3.csv':20.}}
        self.set_ra({'Alloy A/coupon_1.csv':40.,'Alloy A/coupon_3.csv':60.})
        result = self.render(family=SPECIMEN_FAMILY, groups=['Alloy A'],
            properties_by_group_level='specimen', properties_by_group_x_variable='height',
            properties_by_group_show_ys=False, properties_by_group_show_uts=False,
            properties_by_group_show_el=False, **{SPECIMEN_TREND_KEY:'linear'})
        axis = result['figure'].axes[0]
        self.assertEqual(axis.get_ylabel(),RA_FIELD)
        bars = next(bars for bars in axis.containers if bars.get_label()=='RA')
        self.assertEqual([bar.get_height() for bar in bars],[40.,60.])
        self.assertEqual(bars._tensile_locations,[0.,20.])
        line = next(line for line in axis.lines if getattr(line,'_tensile_hover_label','')=='RA trendline')
        np.testing.assert_allclose(line.get_ydata(),40.+line.get_xdata())

    def test_measurement_edits_invalidate_scoped_results_without_refitting(self):
        self.set_ra({'Alloy A/coupon_1.csv':40.})
        old = self.frames(); plot = self.render()
        unchanged = self.render(groups=['Alloy B'], properties_by_group_show_ra=False)
        from tensile.analysis.properties import specimen_calculation
        with patch('tensile_properties.specimen_calculation',wraps=specimen_calculation) as calculate:
            self.set_ra({'Alloy A/coupon_1.csv':70.})
            new = self.frames(); updated = self.render()
            self.assertEqual(calculate.call_count,0)
        self.assertEqual(old['tensile_summary'].iloc[0][COLUMN+' · Mean'],40.)
        self.assertEqual(new['tensile_summary'].iloc[0][COLUMN+' · Mean'],70.)
        self.assertIsNot(plot['figure'],updated['figure'])
        again = self.render(groups=['Alloy B'],properties_by_group_show_ra=False)
        self.assertIs(again['figure'],unchanged['figure'])
        self.set_ra({})
        self.assertNotIn(COLUMN+' · Mean',self.frames()['tensile_summary'])
        # A measurement outside the selected groups must not add a blank RA column.
        self.set_ra({'Alloy B/coupon_1.csv':50.})
        self.assertNotIn(RA_FIELD,self.frames({**self.state,'groups':['Alloy A']})['tensile_samples'])

    def test_significance_and_exclusion_tools_offer_measured_ra_and_export_it(self):
        import ipywidgets as w
        from tensile.ui.tables import PropertyTablesView
        from tensile.analysis.group_significance import compare_groups, significance_export_frame
        from tensile.ui.exclusion_impact import exclusion_impact
        self.set_ra({'Alloy A/coupon_1.csv':40.,'Alloy A/coupon_2.csv':60.,
                     'Alloy B/coupon_1.csv':10.,'Alloy B/coupon_2.csv':30.})
        frames = self.frames()
        details = frames['tensile_summary_details']
        pair, = compare_groups(details,'Reduction in area','Measured')
        self.assertEqual((pair.n_a,pair.n_b,pair.difference),(2,2,30.))
        self.assertAlmostEqual(pair.p,1-3/np.sqrt(13),places=12)
        self.assertEqual(pair.p_adjusted,pair.p)
        view = PropertyTablesView(w)
        view.set_frames(frames)
        view.significance.property.value = 'Reduction in area'
        self.assertEqual(view.significance.source.value,'Measured')
        view.significance.set_active(True)
        self.assertEqual(set(view.significance.figures),{'matrix','difference'})
        self.assertIn('(pp)',view.significance.figures['difference'].layout.xaxis.title.text)
        view.significance.set_active(False)
        view.exclusion_impact.property.value = 'Reduction in area'
        self.assertEqual(view.exclusion_impact.source.value,('Measured','Measured'))
        impact = exclusion_impact(frames,'Reduction in area','Measured','Measured','%')
        self.assertEqual(impact['After n'].tolist(),[2,2])
        exported = significance_export_frame(details)
        ra = exported.loc[exported.Property.eq('Reduction in area')].iloc[0]
        self.assertEqual(ra['Source'],'Measured')
        self.assertEqual(ra['Difference unit'],'percentage points')
        self.assertAlmostEqual(ra['Holm p'],pair.p_adjusted)
        self.set_ra({'Alloy A/coupon_1.csv':40.})
        pair, = compare_groups(self.frames()['tensile_summary_details'],'Reduction in area','Measured')
        self.assertIsNone(pair.p)
        self.assertIn('n ≥ 2',pair.unavailable)
        self.set_ra({})
        empty = self.frames()
        view.set_frames(empty)
        view.significance.set_active(True)
        self.assertFalse(view.significance.figures)
        view.significance.set_active(False)
        self.assertTrue(exclusion_impact(empty,'Reduction in area','Measured','Measured','%').empty)

    def test_invalid_values_ignored_zero_is_valid(self):
        values = {str(i):value for i,value in enumerate((None,True,float('nan'),-1,101,0,100))}
        self.assertEqual(reduction_area_values({'specimen_variables':{RA_VARIABLE:{'values':values}}}),
                         {'5':0.,'6':100.})

    def test_workbench_controls_and_measurement_callback_refresh_tables(self):
        with redirect_stdout(io.StringIO()):
            app = self.make_workbench(self.root)
        self.assertFalse(app.controls['properties_by_group_show_ra'].value)
        self.assertFalse(app.specimen_charts.controls['properties_by_group_show_ra'].value)
        project = deepcopy(app.store.data)
        project.setdefault('specimen_variables',{})[RA_VARIABLE] = {
            'name':'Reduction in area','unit':'%','values':{'Alloy A/coupon_1.csv':42.}}
        app.store.save(project)
        with redirect_stdout(io.StringIO()):
            app._reduction_area_saved()
        self.assertIn(COLUMN+' · Mean',app.tables.frames['tensile_summary'])
        app.controls['properties_by_group_show_ra'].value = True
        self.assertTrue(app.state()['properties_by_group_show_ra'])
        app.specimen_charts.controls['properties_by_group_show_ra'].value = True
        self.assertTrue(app.specimen_charts.capture()['properties_by_group_show_ra'])
        self.assertIn('RA',app.specimen_charts.title.placeholder)


if __name__=='__main__':
    unittest.main()
