"""Numeric variables and independent chart variants, using synthetic data only."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import itertools
import json
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import numpy as np
from openpyxl import load_workbook

import test_group_properties as fixture
from tensile.storage.variables import GroupVariablesView, validate_variables, variable_axis, variable_usage
from tensile.plotting.property_variants import VARIANTS_KEY, TITLE_KEY, validate_variants
from tensile.plotting.group_plot import GROUP_FAMILY
from tensile.data.moves import migrate_settings, forget_group, references
from tensile.plotting.plotly import figure_to_plotly
from tensile.storage.locations import SPECIMEN_COUNT
from variable_fixture import column, cell, set_cell


class GroupVariablesTests(WidgetTestCase):
    setUp = fixture.GroupPropertiesTests.setUp
    state = fixture.GroupPropertiesTests.state
    means = staticmethod(fixture.GroupPropertiesTests.means)

    def variable(self, values=None):
        variable = dict(name='Shielding CO₂', unit='%', values=values if values is not None else
                        {'Alloy A': 0, 'Alloy Z': 12.5, 'Heat treated': 5})
        self.app._save_group_variable('co2', variable)
        return variable

    def test_validation_zero_missing_equal_and_numeric_order(self):
        v = self.variable({'Alloy A': 0, 'Alloy Z': 0})
        order, x, label, warning = variable_axis(['Alloy Z', 'Heat treated', 'Alloy A'], 'co2', {'co2': v})
        self.assertEqual(order, ['Alloy Z', 'Alloy A'])
        self.assertEqual(x, [0, 0])
        self.assertEqual(label, 'Shielding CO₂ (%)')
        self.assertIn('Heat treated', warning)
        self.assertIn('remain separate', warning)
        for value in (float('nan'), float('inf'), True, '2'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_variables({'x': {**v, 'values': {'A': value}}})
        with self.assertRaises(ValueError):
            validate_variables({'a': v, 'b': {**v, 'name': ' shielding CO₂ '}})
        for ident, groups in [('missing', ['Alloy A']), ('co2', ['Heat treated'])]:
            with self.assertRaises(ValueError):
                variable_axis(groups, ident, {'co2': v})

    def test_variable_rows_follow_shared_order_without_losing_drafts(self):
        self.app.controls['groups'].value = ('Alloy A', 'Heat treated')
        view = self.app.group_variables
        view.add.click()
        ident = view.table.columns[-1]['id']
        view.table._message(None, dict(type='paste', row=0, column=1, text='Gas\n%\n0\n5.25'), [])
        self.app.display_order_select.value = 'Heat treated'
        self.app._move_display_order(-1)
        self.assertEqual(view.table.groups, ['Heat treated', 'Alloy A'])
        self.assertEqual(cell(view, ident, 'Alloy A'), '0')
        self.assertEqual(cell(view, ident, 'Heat treated'), '5.25')
        self.assertEqual((column(view, ident)['name'], column(view, ident)['unit']), ('Gas', '%'))
        view.all_groups.value = True
        self.assertEqual(view.table.groups, ['Heat treated', 'Alloy A', 'Alloy Z'])
        set_cell(view, ident, 'Alloy Z', '12.5')
        view.all_groups.value = False
        self.assertEqual(view.table.groups, ['Heat treated', 'Alloy A'])
        view.save_all.click()
        self.assertEqual(view.table.groups, ['Heat treated', 'Alloy A'])
        self.assertEqual(self.app.store.data['group_variables'][ident]['values'],
                         {'Alloy A': 0, 'Heat treated': 5.25, 'Alloy Z': 12.5})
        with redirect_stdout(io.StringIO()):
            reopened = self.make_workbench(self.root)
        self.assertEqual(reopened.group_variables.table.groups, ['Heat treated', 'Alloy A'])
        reopened._apply_graph('1')
        self.assertEqual(reopened.group_variables.table.groups, ['Alloy A'])
        reopened._apply_graph('0')
        self.assertEqual(reopened.group_variables.table.groups, ['Heat treated', 'Alloy A'])

    def test_many_variable_rows_scroll_without_shrinking_or_changing_selection(self):
        import ipywidgets as w
        groups = [f'Owner/Batch/Alloy {i:02d}' for i in range(60)]
        selected = [groups[2], groups[0]]
        view = GroupVariablesView(w, lambda: {}, lambda: groups, lambda *_: None)
        view.refresh(selected, order=selected)
        view.add.click()
        ident = view.table.columns[0]['id']
        set_cell(view, ident, groups[2], '0')
        view.all_groups.value = True
        self.assertEqual(len(view.table.groups), 60)
        self.assertEqual(view.table.groups[:2], selected)
        self.assertEqual(view.groups, selected)
        self.assertIn('overflow:auto;max-height:440px', view.table._css)
        self.assertNotEqual(view.table_ui.layout.display, 'none')
        self.assertFalse(hasattr(view, 'fields'))
        set_cell(view, ident, groups[-1], '12.5')
        view.all_groups.value = False
        self.assertEqual(view.table.groups, selected)
        self.assertEqual(cell(view, ident, groups[2]), '0')
        view.all_groups.value = True
        self.assertEqual(cell(view, ident, groups[-1]), '12.5')

    def test_numeric_spacing_identity_and_unchanged_means(self):
        self.variable()
        result = self.session.render(self.state(properties_by_group_x_variable='co2', show_individuals=True))
        ax = result['figure'].axes[0]
        self.assertEqual(ax.get_xlabel(), 'Shielding CO₂ (%)')
        self.assertEqual(ax.get_title(), 'YS & UTS & EL vs. Shielding CO₂ (%)')
        for line in self.means(result).values():
            np.testing.assert_equal(line.get_xdata(), [0, 5, 12.5])
        chart = figure_to_plotly(result['figure'])
        self.assertIsNone(chart.layout.xaxis.ticktext)
        mean = next(t for t in chart.data if t.showlegend)
        self.assertEqual(mean.customdata[0][0], 'Alloy A')
        self.assertEqual(mean.customdata[0][1], 3)
        self.assertIn('Sample group:', mean.hovertemplate)
        self.assertTrue(mean.error_y.visible)
        without = self.session.render(self.state(properties_by_group_x_variable='co2', show_individuals=False))
        for a, b in zip(result['figure'].axes, without['figure'].axes):
            np.testing.assert_allclose(a.get_ylim(), b.get_ylim())
            np.testing.assert_allclose(a.get_xlim(), b.get_xlim())
        categorical = self.session.render(self.state(group_order=['Alloy A', 'Heat treated', 'Alloy Z']))
        for name, line in self.means(result).items():
            np.testing.assert_allclose(line.get_ydata(), self.means(categorical)[name].get_ydata())

    def test_each_property_combination_and_axis_limits(self):
        self.variable()
        for flags in itertools.product((False, True), repeat=3):
            state = self.state(properties_by_group_x_variable='co2', properties_by_group_xlim=[-1, 15],
                               properties_by_group_ylim=[0, 999], properties_by_group_el_ylim=[0, 44],
                               **dict(zip(('properties_by_group_show_' + k for k in ('ys', 'uts', 'el')), flags)))
            if not any(flags):
                with self.assertRaisesRegex(ValueError, 'at least one property'):
                    self.session.render(state)
                continue
            result = self.session.render(state)
            self.assertEqual(set(self.means(result)), {label for label, on in zip(('0.2% YS', 'UTS', 'EL'), flags) if on})
            chart = figure_to_plotly(result['figure'])
            self.assertEqual(tuple(chart.layout.xaxis.range), (-1, 15))
            self.assertEqual(len(result['figure'].axes), 2 if any(flags[:2]) and flags[2] else 1)
            self.assertEqual(tuple(chart.layout.yaxis.range), (0, 999) if any(flags[:2]) else (0, 44))

    def test_global_editor_persistence_and_cache_invalidation(self):
        view = self.app.group_variables
        view.add.click()
        ident = view.table.columns[-1]['id']
        view.table._message(None, dict(type='paste', row=0, column=1, text='Shielding CO₂\n%\n0'), [])
        view.save_all.click()
        self.assertTrue(ident)
        self.assertEqual(self.app.store.data['group_variables'][ident]['values'], {'Alloy A': 0})
        self.app.controls['properties_by_group_x_variable'].value = ident
        result = self.session.render(self.state(properties_by_group_x_variable=ident))
        self.assertIn('omitted from this plot', result['figure']._tensile_variable_warning)
        set_cell(view, ident, 'Alloy A', '2.5')
        view.save_all.click()
        changed = self.session.render(self.state(properties_by_group_x_variable=ident))
        self.assertIsNot(result['figure'], changed['figure'])
        with self.assertRaisesRegex(ValueError, 'variables changed'):
            self.session.export([result])
        self.assertFalse((self.root / 'output').exists())
        np.testing.assert_equal(self.means(changed)['UTS'].get_xdata(), [2.5])
        self.app._apply_graph('1')
        self.assertIn(ident, dict((value, label) for label, value in self.app.controls['properties_by_group_x_variable'].options))
        with redirect_stdout(io.StringIO()):
            reopened = self.make_workbench(self.root)
        self.assertEqual(reopened.store.data['group_variables'][ident]['values'], {'Alloy A': 2.5})
        before = deepcopy(reopened.store.data)
        set_cell(reopened.group_variables, ident, 'Alloy A', 'nan')
        reopened.group_variables.save_all.click()
        self.assertIn('Not saved', reopened.group_variables.table.notice)
        self.assertEqual(before, reopened.store.data)

    def test_table_drafts_saved_atomically_across_visible_and_hidden_groups(self):
        self.variable()
        view = self.app.group_variables
        set_cell(view, 'co2', 'Alloy A', '2.5')
        self.assertEqual(view.table.columns[1]['values']['Alloy A'], '2.5')
        self.assertEqual(self.app.store.data['group_variables']['co2']['values']['Alloy A'], 0)
        view.add.click()
        ident = view.table.columns[-1]['id']
        view.table._message(None, dict(type='paste', row=0, column=2, text='Temperature\n°C\n500'), [])
        self.assertEqual(column(view, ident)['name'], 'Temperature')
        self.assertEqual(cell(view, ident, 'Alloy A'), '500')
        view.all_groups.value = True
        self.assertEqual(view.table.groups, ['Alloy A', 'Alloy Z', 'Heat treated'])
        view.table._message(None, dict(type='paste', row=3, column=2, text='870\n600'), [])
        view.all_groups.value = False
        view.save_all.click()
        self.assertEqual(self.app.store.data['group_variables'][ident]['values'],
                         {'Alloy A': 500, 'Alloy Z': 870, 'Heat treated': 600})
        self.assertEqual(self.app.store.data['group_variables']['co2']['values']['Alloy A'], 2.5)
        self.assertEqual(self.app.controls['groups'].value, ('Alloy A',))
        with redirect_stdout(io.StringIO()):
            reopened = self.make_workbench(self.root)
        self.assertEqual(reopened.store.data['group_variables'], self.app.store.data['group_variables'])
        # Invalid names or numeric entries reject the entire batch, not just one column.
        saved = deepcopy(self.app.store.data)
        columns = deepcopy(view.table.columns)
        columns[1]['values']['Alloy A'] = '10'
        columns[2]['name'] = columns[1]['name']
        view.table.columns = columns
        view.save_all.click()
        self.assertIn('Not saved', view.table.notice)
        self.assertEqual(saved, self.app.store.data)
        columns = deepcopy(view.table.columns)
        columns[2]['name'] = 'Temperature'
        columns[2]['values']['Alloy A'] = 'nan'
        view.table.columns = deepcopy(columns)
        view.save_all.click()
        self.assertIn('finite number', view.table.notice)
        self.assertEqual(saved, self.app.store.data)

    def test_table_reorders_preserves_drafts_and_blank_clears(self):
        self.variable()
        view = self.app.group_variables
        self.app.controls['groups'].value = ('Alloy A', 'Heat treated')
        view.table._message(None, dict(type='paste', row=2, column=1, text='0\n9'), [])
        self.app.display_order_select.value = 'Heat treated'
        self.app._move_display_order(-1)
        self.assertEqual(view.table.groups, ['Heat treated', 'Alloy A'])
        self.assertEqual(view.table.columns[1]['values']['Heat treated'], '9')
        view.all_groups.value = True
        self.assertEqual(view.table.groups, ['Heat treated', 'Alloy A', 'Alloy Z'])
        view.table._message(None, dict(type='paste', row=2, column=1, text='\n0\n12.5'), [])
        view.save_all.click()
        self.assertEqual(self.app.store.data['group_variables']['co2']['values'], {'Alloy A': 0, 'Alloy Z': 12.5})

    def test_title_placeholder_and_scripts_follow_each_chart_without_saving_defaults(self):
        self.app._save_group_variable('gas', dict(name='Shielding CO_2', unit='%', values={'Alloy A': 0}))
        self.app._save_group_variable('area', dict(name='Area', unit='mm^2', values={'Alloy A': 10}))
        title = self.app.title_inputs[GROUP_FAMILY]
        self.app.controls['properties_by_group_x_variable'].value = 'gas'
        self.assertEqual(title.placeholder, 'YS & UTS & EL vs. Shielding CO₂ (%)')
        self.assertEqual(title.value, '')
        self.assertEqual(self.app._capture_property_chart()[TITLE_KEY], '')
        title.value = 'Custom CO_2 comparison'
        first = self.app.property_variants.active
        self.app.property_variants.add.click()
        title.value = ''
        self.app.controls['properties_by_group_x_variable'].value = 'area'
        self.app.controls['properties_by_group_show_el'].value = False
        self.assertEqual(title.placeholder, 'YS & UTS vs. Area (mm²)')
        result = self.session.render(self.state(properties_by_group_x_variable='area',
                                               properties_by_group_show_el=False, **{TITLE_KEY: ''}))
        self.assertEqual(result['figure'].axes[0].get_title(), title.placeholder)
        self.assertEqual(result['figure'].axes[0].get_xlabel(), 'Area (mm²)')
        self.app.property_variants.choice.value = first
        self.assertEqual(title.value, 'Custom CO_2 comparison')
        self.assertEqual(title.placeholder, 'YS & UTS & EL vs. Shielding CO₂ (%)')
        self.app._save_group_variable('gas', dict(name='Gas CO_2', unit='vol.%', values={'Alloy A': 0}))
        self.assertEqual(title.placeholder, 'YS & UTS & EL vs. Gas CO₂ (vol.%)')
        self.assertEqual(title.value, 'Custom CO_2 comparison')
        self.assertEqual(self.app.store.data['group_variables']['gas']['name'], 'Gas CO_2')
        custom = self.session.render(self.state(properties_by_group_x_variable='gas',
                                                **{TITLE_KEY: title.value}))
        self.assertEqual(custom['figure'].axes[0].get_title(), 'Custom CO₂ comparison')
        # Interactive titles are displayed by the viewer above the Plotly canvas.
        self.assertEqual(figure_to_plotly(custom['figure']).layout.xaxis.title.text, 'Gas CO₂ (vol.%)')

    def test_new_column_draft_survives_scope_switch_and_force_reload(self):
        view = self.app.group_variables
        view.add.click()
        view.table._message(None, dict(type='paste', row=0, column=1, text='Gas\n%\n0'), [])
        ident = view.table.columns[1]['id']
        view.all_groups.value = True
        view.all_groups.value = False
        self.assertEqual(cell(view, ident, 'Alloy A'), '0')
        view.save_all.click()
        view.table._message(None, dict(type='paste', row=2, column=1, text='9'), [])
        view.refresh(['Alloy A'], force=True)
        self.assertEqual(view.table.columns[1]['values']['Alloy A'], '9')
        self.assertEqual(self.app.store.data['group_variables'][ident]['values']['Alloy A'], 0)

    def test_delete_saved_variable_confirms_usage_preserves_charts_and_invalidates_exports(self):
        self.variable()
        self.app.controls['properties_by_group_x_variable'].value = 'co2'
        cached = self.session.render(self.state(properties_by_group_x_variable='co2'))
        view = self.app.group_variables
        self.assertEqual(view.ui.get_title(0), 'Custom variables · shared by all analyses')
        before = deepcopy(self.app.store.data)
        view.table._message(None, dict(type='delete', id='co2'), [])
        self.assertEqual(view._pending_delete['id'], 'co2')
        self.assertIn('Plot 1', view.delete_message.value)
        self.assertIn('new X-axis selection', view.delete_message.value)
        self.assertEqual(before, self.app.store.data)
        view.delete_cancel.click()
        view.delete_confirm.click()
        self.assertEqual(before, self.app.store.data)
        view.table._message(None, dict(type='delete', id='co2'), [])
        view.delete_confirm.click()
        self.assertNotIn('co2', self.app.store.data['group_variables'])
        self.assertEqual(self.app.store.data['graphs'], before['graphs'])
        self.assertEqual(self.app.controls['properties_by_group_x_variable'].value, 'co2')
        self.assertIn(('Unavailable variable · choose another', 'co2'),
                      self.app.controls['properties_by_group_x_variable'].options)
        self.assertEqual(self.app.title_inputs[GROUP_FAMILY].placeholder, 'Choose an available custom variable')
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            self.session.render(self.state(properties_by_group_x_variable='co2'))
        with self.assertRaisesRegex(ValueError, 'variables changed'):
            self.session.export([cached])
        self.assertFalse((self.root / 'output').exists())
        with redirect_stdout(io.StringIO()):
            reopened = self.make_workbench(self.root)
        self.assertNotIn('co2', reopened.store.data['group_variables'])
        self.assertEqual(reopened.controls['properties_by_group_x_variable'].value, 'co2')

    def test_table_delete_keeps_other_drafts_and_does_not_resurrect_deleted_columns(self):
        self.variable()
        view = self.app.group_variables
        view.add.click()
        new_id = view.table.columns[-1]['id']
        view.table._message(None, dict(type='paste', row=0, column=2, text='Temperature\n°C\n500'), [])
        view.table._message(None, dict(type='delete', id='co2'), [])
        view.delete_confirm.click()
        self.assertEqual(set(self.app.store.data['group_variables']), {SPECIMEN_COUNT})
        self.assertEqual([c['id'] for c in view.table.columns], [SPECIMEN_COUNT, new_id])
        self.assertEqual(view.table.columns[1]['values']['Alloy A'], '500')
        view.save_all.click()
        self.assertEqual(set(self.app.store.data['group_variables']), {SPECIMEN_COUNT, new_id})
        # Removing an unsaved column never writes the saved project.
        view.add.click()
        unsaved_id = view.table.columns[-1]['id']
        with patch.object(self.app.store, 'save') as save:
            view.table._message(None, dict(type='delete', id=unsaved_id), [])
            self.assertIn('unsaved column', view.delete_message.value)
            view.delete_confirm.click()
            save.assert_not_called()
        self.assertEqual([c['id'] for c in view.table.columns], [SPECIMEN_COUNT, new_id])
        view.table._message(None, dict(type='delete', id='unknown'), [])
        self.assertIsNone(view._pending_delete)

    def test_delete_failure_and_changed_target_keep_variable_and_force_reload_cancels(self):
        self.variable()
        view = self.app.group_variables
        view.table._message(None, dict(type='delete', id='co2'), [])
        with patch.object(view, 'on_save_all', side_effect=OSError('Save failed')):
            view.delete_confirm.click()
        self.assertIn('Not deleted', view.delete_message.value)
        self.assertIn('co2', view._drafts)
        self.assertIn('co2', self.app.store.data['group_variables'])
        changed = self.variable({'Alloy A': 5})
        view.delete_confirm.click()
        self.assertIn('saved variable changed', view.delete_message.value)
        self.assertEqual(self.app.store.data['group_variables']['co2'], changed)
        view.refresh(['Alloy A'], force=True)
        self.assertIsNone(view._pending_delete)
        view.delete_confirm.click()
        self.assertIn('co2', self.app.store.data['group_variables'])

    def test_variable_usage_covers_variants_legacy_and_deleted_graphs(self):
        settings = {'properties_by_group_x_variable': 'gas'}
        project = dict(graphs=[dict(name='Legacy', settings=settings), dict(name='Variants', settings={
            VARIANTS_KEY: [dict(name='Gas chart', settings=settings),
                           dict(name='Temperature chart', settings={'properties_by_group_x_variable': 'temp'})]})],
            deleted_graphs=[dict(graph=dict(name='Archived', settings=settings))])
        self.assertEqual(variable_usage(project, 'gas'),
                         ['Legacy — Plot 1', 'Variants — Gas chart', 'Deleted analysis: Archived — Plot 1'])
        self.assertEqual(variable_usage(project, 'missing'), [])

    def test_variants_switch_persist_add_remove_and_titles(self):
        self.variable()
        self.app.controls['properties_by_group_x_variable'].value = 'co2'
        self.app.title_inputs[GROUP_FAMILY].value = 'Strength vs gas'
        self.app.controls['properties_by_group_show_el'].value = False
        view = self.app.property_variants
        view.name.value = 'Strength'
        first = view.active
        view.add.click()
        second = view.active
        self.app.controls['properties_by_group_x_variable'].value = ''
        self.app.controls['properties_by_group_show_el'].value = True
        self.app.controls['properties_by_group_show_ys'].value = False
        self.app.controls['properties_by_group_show_uts'].value = False
        self.app.controls['properties_by_group_line_style'].value = 'dot'
        self.app.title_inputs[GROUP_FAMILY].value = 'Elongation by group'
        self.app.group_label_fields['Alloy A'].value = 'Short'
        view.choice.value = first
        self.assertEqual(self.app.title_inputs[GROUP_FAMILY].value, 'Strength vs gas')
        self.assertFalse(self.app.controls['properties_by_group_show_el'].value)
        self.assertEqual(self.app.group_label_fields['Alloy A'].value, '')
        with redirect_stdout(io.StringIO()):
            reopened = self.make_workbench(self.root)
        self.assertEqual(len(reopened.state()[VARIANTS_KEY]), 2)
        reopened.property_variants.choice.value = second
        self.assertEqual(reopened.title_inputs[GROUP_FAMILY].value, 'Elongation by group')
        self.assertEqual(reopened.group_label_fields['Alloy A'].value, 'Short')
        self.assertEqual(reopened.controls['properties_by_group_line_style'].value, 'dot')
        reopened.property_variants.remove.click()
        self.assertEqual(len(reopened.state()[VARIANTS_KEY]), 1)
        self.assertTrue(reopened.property_variants.remove.disabled)

    def test_gallery_and_export_multiple_charts_both_individual_variants(self):
        self.variable({'Alloy A': 0, 'Alloy Z': 5})
        self.app.controls['groups'].value = ('Alloy A', 'Alloy Z', 'Heat treated')
        self.app.controls['properties_by_group_x_variable'].value = 'co2'
        self.app.controls['show_both_versions'].value = True
        self.app.family_boxes[GROUP_FAMILY].value = True
        self.app.property_variants.add.click()
        self.app.controls['properties_by_group_show_el'].value = False
        with patch.object(self.app.viewer, 'set_items') as display:
            self.app.update()
        self.assertEqual(len(self.app._results), 4, self.app.details.value)
        items = display.call_args.args[0]
        self.assertEqual(len({i['key'] for i in items}), 4)
        self.assertTrue(all('Heat treated' in i['warning'] for i in items))
        self.session.engine.PLOT_DPI = 50
        destination = self.session.export(self.app._results, include_tables=True)
        self.assertEqual(len(list(destination.glob('*.png'))), 4)
        metadata = json.loads((destination / 'settings.json').read_text())
        self.assertEqual(len({v['property_chart_id'] for v in metadata['views']}), 2)
        workbook = load_workbook(next(destination.glob('*_results.xlsx')), read_only=True, data_only=True)
        rows = list(workbook['Group variables'].values)
        self.assertEqual(rows[0][-1], 'Value')
        values = [row[-1] for row in rows[1:] if row[1] != SPECIMEN_COUNT]
        self.assertEqual(values[:2], [0, 5])
        workbook.close()

    def test_separate_numeric_variables_render_independently(self):
        self.variable()
        self.app._save_group_variable('temperature', dict(name='Temperature', unit='°C',
            values={'Alloy A': 500, 'Alloy Z': 870, 'Heat treated': 600}))
        self.app.controls['groups'].value = ('Alloy A', 'Alloy Z', 'Heat treated')
        self.app.controls['show_both_versions'].value = False
        self.app.controls['properties_by_group_x_variable'].value = 'co2'
        self.app.family_boxes[GROUP_FAMILY].value = True
        self.app.property_variants.add.click()
        self.app.controls['properties_by_group_x_variable'].value = 'temperature'
        with patch.object(self.app.viewer, 'set_items'):
            self.app.update()
        first, second = self.app._results
        np.testing.assert_equal(self.means(first)['UTS'].get_xdata(), [0, 5, 12.5])
        np.testing.assert_equal(self.means(second)['UTS'].get_xdata(), [500, 600, 870])
        self.assertEqual(second['figure'].axes[0].get_xlabel(), 'Temperature (°C)')
        # Changing variables is display metadata, never a specimen-property edit.
        np.testing.assert_allclose(self.means(first)['UTS'].get_ydata(), self.means(second)['UTS'].get_ydata())

    def test_move_and_forget_values_and_variant_labels(self):
        self.variable()
        project = deepcopy(self.app.store.data)
        settings = project['graphs'][0]['settings']
        settings[VARIANTS_KEY][0]['settings']['properties_by_group_labels'] = {'Alloy A': 'Short'}
        proposal = dict(old='Alloy A', new='Owner/Alloy A', mapping={})
        moved = migrate_settings(project, proposal, audit=False)
        self.assertEqual(moved['group_variables']['co2']['values']['Owner/Alloy A'], 0)
        self.assertIn('Owner/Alloy A', moved['graphs'][0]['settings'][VARIANTS_KEY][0]['settings']['properties_by_group_labels'])
        self.assertNotIn('Alloy A', references(moved)[0])
        forgotten = forget_group(moved, 'Owner/Alloy A', live_groups=[])
        self.assertNotIn('Owner/Alloy A', references(forgotten)[0])
        self.assertIn('Alloy A', project['group_variables']['co2']['values'])

    def test_bad_variant_rejected_and_missing_variable_not_replaced(self):
        variant = self.app.state()[VARIANTS_KEY][0]
        for invalid in ([], [variant, variant], [{**variant, 'name': ''}],
                        [{**variant, 'settings': {'properties_by_group_xlim': [3, 1]}}]):
            with self.assertRaises(ValueError):
                validate_variants(invalid)
        self.app._apply_property_chart({**variant['settings'], 'properties_by_group_x_variable': 'gone'})
        self.assertEqual(self.app.controls['properties_by_group_x_variable'].value, 'gone')
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            self.session.render(self.state(properties_by_group_x_variable='gone'))
