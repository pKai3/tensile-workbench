"""Palette persistence and rendering with small synthetic data only."""
from contextlib import redirect_stdout
from copy import deepcopy
from colorsys import rgb_to_hsv
import io
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from matplotlib.colors import to_hex, to_rgb, is_color_like
import ipywidgets as widgets

from selection_fixture import make_fixture
from test_relative_comparison import frames
from tensile_colors import (PALETTES, COLOR_SLOTS, group_color_map, palette_colors,
                            palette_preview, reconcile_color_slots)
from tensile_comparison import ComparisonView
from tensile_plotly import figure_to_plotly
from tensile_workbench import TensileWorkbench
from workbench_project import validate_project


class PaletteTests(unittest.TestCase):
    def test_reference_colours_and_stronger_custom_themes(self):
        self.assertEqual(len(PALETTES), 16)
        self.assertEqual(palette_colors('retro_reference')[:4],
                         ('#E377C2', '#7F7F7F', '#BCBD22', '#17BECF'))
        self.assertEqual(palette_colors('classic')[-4:],
                         tuple(color.lower() for color in palette_colors('retro_reference')[:4]))
        for name in ('pastel_coastal', 'pastel_orchard', 'pastel_berry',
                     'muted', 'vivid', 'earth', 'ocean'):
            with self.subTest(palette=name):
                saturation = [rgb_to_hsv(*to_rgb(color))[1] for color in palette_colors(name)]
                self.assertGreater(sum(saturation) / len(saturation), .55)

    def test_palettes_preview_cycle_legacy_and_override_priority(self):
        groups = [f'Group {i:02}' for i in range(12)]
        for key, (_, colors) in PALETTES.items():
            with self.subTest(palette=key):
                self.assertTrue(all(is_color_like(color) for color in colors))
                self.assertGreaterEqual(len(colors), 10)
                self.assertEqual(len(colors), len(set(colors)))
                self.assertEqual(palette_preview(key).count('aria-label='), len(colors))
                result = group_color_map(groups, key, {'Group 01': '#112233', 'Removed': '#445566'})
                self.assertEqual(result['Group 01'], '#112233')
                self.assertNotIn('Removed', result)
                self.assertEqual(result['Group 00'], colors[0].lower())
                self.assertEqual(result[f'Group {len(colors):02}'], colors[0].lower())
                self.assertEqual(len(set(group_color_map(groups[:10], key).values())), 10)
        custom = palette_colors('classic', ['#010203', '#040506'])
        self.assertEqual(custom[:2], ('#010203', '#040506'))
        self.assertEqual(len(custom), 10)
        self.assertEqual(group_color_map(['A'], classic_colors=[(1., 0., 0.)]), {'A': '#ff0000'})
        self.assertIn('#ff0000', palette_preview('classic', [(1., 0., 0.)]))

    def test_removed_groups_release_slots_without_recolouring_survivors(self):
        slots = reconcile_color_slots(['A', 'B', 'C'])
        slots = reconcile_color_slots(['B', 'C'], slots)
        self.assertEqual(slots, {'B': 1, 'C': 2})
        for index in range(30):
            group = f'New {index}'
            added = reconcile_color_slots(['B', 'C', group], slots)
            self.assertEqual(added, {'B': 1, 'C': 2, group: 0})
            slots = reconcile_color_slots(['B', 'C'], added)
        self.assertEqual(reconcile_color_slots([], slots), {})

    def test_shrinking_overflow_repairs_duplicates_and_reordering_keeps_colours(self):
        groups = [f'Group {i:02}' for i in range(12)]
        slots = reconcile_color_slots(groups)
        selected = groups[:8] + groups[10:]
        slots = reconcile_color_slots(selected, slots)
        self.assertEqual(set(slots.values()), set(range(10)))
        self.assertEqual([slots[group] for group in groups[:8]], list(range(8)))
        self.assertEqual(reconcile_color_slots(selected[::-1], slots), slots)

    def test_bad_palette_rejected(self):
        for value in ('unknown', '', None, [], {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                group_color_map({}, value)

    def test_comparison_recolours_existing_frames_and_keeps_numbers(self):
        view = ComparisonView(widgets)
        self.addCleanup(view.clear)
        view.set_frames(frames(), ['A', 'B'], color_map={'A': '#112233', 'B': '#445566'})
        view.ui.selected_index = 0
        before = view.summary.copy()
        first = view.charts['0.2% yield strength']
        self.assertEqual(first.data[0].marker.color, ('#112233', '#445566'))
        view.set_frames(frames(), ['A', 'B'], color_map={'A': '#778899', 'B': '#445566'})
        self.assertTrue(view.summary.equals(before))
        self.assertIsNot(view.charts['0.2% yield strength'], first)
        self.assertEqual(view.charts['0.2% yield strength'].data[0].marker.color, ('#778899', '#445566'))


class PaletteWorkbenchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='palette-synthetic-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        make_fixture(self.root)
        shutil.copytree(self.root / 'data' / 'Alloy A', self.root / 'data' / 'Alloy M')
        shutil.copytree(self.root / 'data' / 'Alloy A', self.root / 'data' / 'Alloy Z')
        with redirect_stdout(io.StringIO()):
            self.app = TensileWorkbench(self.root)
        self.addCleanup(self.app.tables.inspector.clear)
        self.addCleanup(self.app.tables.comparison.clear)

    def test_save_reopen_graph_switch_and_override_without_recalculation(self):
        app = self.app
        app.override_group.value = 'Alloy A'
        self.assertEqual(app.controls['color_palette'].value, 'classic')
        with (patch.object(app.session.engine, 'specimen_properties', side_effect=AssertionError('Recalculated')),
              patch.object(app.session, 'render', side_effect=AssertionError('Rendered'))):
            app.controls['color_palette'].value = 'pastel_coastal'
        expected = palette_colors('pastel_coastal')[0].lower()
        self.assertEqual(app.override_color.value, expected)
        self.assertIn(expected, app.palette_swatches.value)
        self.assertEqual(app.tables.comparison.color_map['Alloy A'], expected)
        app.override_color_enabled.value = True
        app.override_color.value = '#112233'
        app._apply_overrides()
        app.controls['color_palette'].value = 'pastel_berry'
        self.assertEqual(app.override_color.value, '#112233')
        self.assertEqual(app.session.color_map(app.state(), app._current()['definition'])['Alloy A'], '#112233')
        with redirect_stdout(io.StringIO()):
            reopened = TensileWorkbench(self.root)
        self.addCleanup(reopened.tables.inspector.clear)
        self.addCleanup(reopened.tables.comparison.clear)
        reopened.override_group.value = 'Alloy A'
        self.assertEqual(reopened.controls['color_palette'].value, 'pastel_berry')
        self.assertEqual(reopened.override_color.value, '#112233')
        reopened._apply_graph('1')
        self.assertEqual(reopened.controls['color_palette'].value, 'classic')
        reopened._apply_graph('0')
        self.assertEqual(reopened.controls['color_palette'].value, 'pastel_berry')
        bad = deepcopy(reopened.store.data)
        bad['graphs'][0]['settings']['color_palette'] = 'missing'
        with self.assertRaises(ValueError):
            validate_project(bad)
        self.assertFalse((self.root / 'output').exists())

    def test_family_consistency_static_plotly_and_faint_individuals(self):
        session = self.app.session
        expected = palette_colors('pastel_orchard')[0].lower()
        for family in ('representative', 'landmark', 'pointwise', 'comparison', 'work_hardening',
                       'work_hardening_landmark', 'work_hardening_comparison', 'ys_vs_el', 'uts_vs_el'):
            with self.subTest(family=family):
                state = {**self.app.state(), 'family': family, 'graph_index': 0,
                         'color_palette': 'pastel_orchard', 'show_individuals': True}
                result = session.render(state)
                lines = result['figure'].axes[0].lines
                self.assertTrue(lines)
                self.assertTrue(all(to_hex(line.get_color()) == expected for line in lines))
                plotly = figure_to_plotly(result['figure'])
                self.assertTrue(all(trace.line.color == expected for trace in plotly.data))
                self.assertTrue(any(trace.opacity < 1 for trace in plotly.data))
        self.assertFalse((self.root / 'output').exists())

    def test_popup_bulk_edits_refresh_data_without_recalculation(self):
        app = self.app
        app.controls['groups'].value = ('Alloy A', 'Alloy M', 'Alloy Z')
        frames = {key: frame.copy(deep=True) for key, frame in app.tables.frames.items()}
        editor = app.labels_editor
        app.workspace_tool_buttons['colours'].click()
        self.assertEqual(app.workspace_popup.body.children, app.labels_panel.children)
        self.assertEqual(app.workspace_popup.done.description, '×')
        self.assertEqual(list(editor.rows), ['Alloy A', 'Alloy M', 'Alloy Z'])
        editor.rows['Alloy A']['label'].value = 'Annealed <A>'
        editor.rows['Alloy A']['color'].value = '#009e73'
        editor.rows['Alloy Z']['label'].value = 'Heat treated Z'
        self.assertNotIn('Alloy A', app._current()['definition'].get('color_overrides', {}))
        app.workspace_popup.done.click()
        self.assertEqual(app.workspace_popup.overlay.layout.display, 'none')
        self.assertEqual(app._current()['definition']['name_overrides']['Alloy A'], 'Annealed <A>')
        self.assertEqual(app._current()['definition']['color_overrides']['Alloy A'], '#009e73')
        app.plot_labels_button.click()
        self.assertEqual(editor.rows['Alloy A']['label'].value, 'Annealed <A>')
        self.assertEqual(editor.rows['Alloy Z']['label'].value, 'Heat treated Z')
        app.controls['color_palette'].value = 'orchid_teal'
        self.assertEqual(editor.rows['Alloy A']['color'].value, '#009e73')
        self.assertEqual(editor.rows['Alloy M']['color'].value,
                         app.session.color_map(app.state(), {})['Alloy M'])
        with (patch.object(app.session.engine, 'specimen_properties', side_effect=AssertionError('Recalculated')),
              patch.object(app.session, 'render', side_effect=AssertionError('Rendered'))):
            editor.rows['Alloy A']['label'].value = 'Renamed <A>'
            editor.apply.click()
        self.assertTrue(editor.apply.disabled)
        self.assertEqual(app._current()['definition']['name_overrides']['Alloy Z'], 'Heat treated Z')
        for key, frame in frames.items():
            self.assertTrue(app.tables.frames[key].equals(frame), key)
        self.assertIn('#009e73', app.tables.panels[0].value)
        self.assertIn('Renamed &lt;A&gt;', app.tables.panels[0].value)
        self.assertNotIn('Renamed <A>', app.tables.panels[0].value)
        self.assertIn('#009e73', app.group_picker.summary.value)
        for rows in (app.tables.specimens.rows, app.tables.group_review.rows, app.tables.yield_review.rows):
            a_rows = [row for row in rows if row['group'] == 'Alloy A']
            self.assertTrue(a_rows)
            self.assertTrue(all(row['group_color'] == '#009e73' for row in a_rows))
            self.assertTrue(all(row['group_label'] == 'Renamed <A>' for row in a_rows))
        app.tables.open_inspector(app.tables.specimens.rows[0]['id'])
        self.assertIn('#009e73', app.tables.inspector.group_badge.value)
        app.tables._populate_summary_data()
        self.assertEqual(app.tables.summary_copy.color_map, app.tables.color_map)
        self.assertIn('Alloy A', app.tables.summary_copy.tsv_text)
        self.assertNotIn('#009e73', app.tables.summary_copy.tsv_text)
        # A later representative/modulus Apply cannot undo the new presentation.
        app.override_button.click()
        self.assertEqual(app._current()['definition']['name_overrides']['Alloy A'], 'Renamed <A>')
        self.assertEqual(app._current()['definition']['color_overrides']['Alloy A'], '#009e73')
        editor.rows['Alloy A']['reset'].click()
        editor.apply.click()
        self.assertNotIn('Alloy A', app._current()['definition']['color_overrides'])
        self.assertEqual(editor.rows['Alloy A']['color'].value, app.session.color_map(app.state(), {})['Alloy A'])
        app.workspace_popup.done.click()
        self.assertIsNone(app.labels_panel.selected_index)
        self.assertEqual(app.workspace_popup.body.children, ())
        self.assertFalse((self.root / 'output').exists())

    def test_short_names_are_local_to_workspace_and_can_be_cleared(self):
        app = self.app
        app.controls['groups'].value = ('Alloy A', 'Alloy Z')
        row = app.labels_editor.rows['Alloy A']
        row['label'].value = 'Annealed material'
        self.assertTrue(row['nickname'].continuous_update)
        row['nickname'].value = '  AB  '
        self.assertFalse(app.labels_editor.apply.disabled)
        self.assertEqual(row['nickname'].value, '  AB  ')
        app.labels_editor.apply.click()
        spec = app._current()['definition']
        self.assertEqual(spec['nickname_overrides'], {'Alloy A': 'AB'})
        self.assertEqual(app.session.engine.get_display_name('Alloy A', spec['name_overrides']),
                         'Annealed material')
        self.assertIn('AB', app.group_picker.summary.value)
        self.assertEqual(app.group_picker.boxes['Alloy A'].description, 'AB')
        self.assertIn(('AB', 'Alloy A'), app.tables.uts_review.group.options)
        app._apply_graph(app._current()['id'])
        self.assertEqual(app.labels_editor.rows['Alloy A']['nickname'].value, 'AB')
        app.viewer.set_items([{'key': 'synthetic', 'label': 'Review · AB',
            'hover_groups': {'Alloy A': ('Annealed material', 'AB')},
            'group_caption': ('Alloy A', 'Annealed material', 'Review · ', ''), 'pending': True,
            'gallery': ('Work hardening', 'Considère', 'Considère')}])
        signature = app._current_signature()
        app.labels_editor.rows['Alloy A']['nickname'].value = ''
        with patch.object(app.session, 'render', side_effect=AssertionError('Rendered')):
            app.labels_editor.apply.click()
        self.assertEqual(app._current_signature(), signature)
        self.assertEqual(app.viewer.items[0]['label'], 'Review · Annealed material')
        self.assertEqual(app.viewer.items[0]['hover_groups'], {})
        self.assertEqual(app._current()['definition']['nickname_overrides'], {})
        self.assertEqual(app.group_picker.boxes['Alloy A'].description, 'Alloy A')
        self.assertIn('Annealed material', app.group_picker.summary.value)

    def test_appearance_drafts_follow_analysis_and_order_and_fail_atomically(self):
        app = self.app
        app.controls['groups'].value = ('Alloy A', 'Alloy Z')
        editor = app.labels_editor
        editor.rows['Alloy Z']['label'].value = 'Pending Z'
        editor.rows['Alloy A']['color'].value = '#112233'
        app.display_order_select.value = 'Alloy Z'
        app.display_order_up.click()
        self.assertEqual(editor.grid.children[4:8], editor.rows['Alloy Z']['cells'])
        app._apply_graph('1')
        self.assertTrue(editor.apply.disabled)
        self.assertEqual(editor.rows['Alloy A']['color'].value, palette_colors('classic')[0])
        app._apply_graph('0')
        self.assertEqual(editor.rows['Alloy Z']['label'].value, 'Pending Z')
        self.assertEqual(editor.rows['Alloy A']['color'].value, '#112233')
        before = deepcopy(app._current()['definition'])
        app.workspace_tool_buttons['colours'].click()
        with patch.object(app.store, 'save', side_effect=RuntimeError('Synthetic save failure')):
            app.workspace_popup.done.click()
        self.assertEqual(app._current()['definition'], before)
        self.assertIn('Not applied', editor.status.value)
        self.assertEqual(app.workspace_popup.overlay.layout.display, 'flex')
        self.assertFalse(editor.apply.disabled)
        editor.discard.click()
        self.assertEqual(editor.rows['Alloy Z']['label'].value, 'Alloy Z')
        self.assertTrue(editor.apply.disabled)
        self.assertIn(app.plot_labels_button, app.viewer.static.toolbar.children)
        app.controls['renderer'].value = 'plotly'
        self.assertIn(app.plot_labels_button, app.viewer.plotly.toolbar.children)
        self.assertNotIn(app.plot_labels_button, app.analysis_ui.children)

    def test_escape_saves_current_appearance_and_discard_does_not(self):
        app = self.app
        app.controls['groups'].value = ('Alloy A', 'Alloy Z')
        app.workspace_tool_buttons['colours'].click()
        editor = app.labels_editor
        editor.rows['Alloy A']['nickname'].value = 'AB'
        app.workspace_popup._handle_event(None, {'action': 'close'}, None)
        self.assertEqual(app._current()['definition']['nickname_overrides']['Alloy A'], 'AB')
        self.assertEqual(app.workspace_popup.overlay.layout.display, 'none')
        app.workspace_tool_buttons['colours'].click()
        editor.rows['Alloy A']['nickname'].value = 'Discard me'
        editor.discard.click()
        app.workspace_popup.done.click()
        self.assertEqual(app._current()['definition']['nickname_overrides']['Alloy A'], 'AB')

    def test_unselected_groups_do_not_reserve_colours_and_property_colours_unchanged(self):
        app = self.app
        app.controls['color_palette'].value = 'pastel_berry'
        app.controls['groups'].value = ('Alloy Z',)
        app.override_group.value = 'Alloy Z'
        self.assertEqual(app.override_color.value, palette_colors('pastel_berry')[0].lower())
        base = {**app.state(), 'graph_index': 0, 'family': 'properties_by_group'}
        for palette in ('classic', 'pastel_berry'):
            result = app.session.render({**base, 'color_palette': palette})
            means = {line.get_label(): to_hex(line.get_color())
                     for ax in result['figure'].axes for line in ax.lines if not line.get_label().startswith('_')}
            self.assertEqual(means, {'0.2% YS': '#1f77b4', 'UTS': '#d95f02', 'EL': '#2ca02c'})

    def test_reclaimed_colours_survive_reopen_analysis_switch_and_saved_overrides(self):
        app = self.app
        with redirect_stdout(io.StringIO()):
            app.controls['color_palette'].value = 'retro_reference'
            app.controls['groups'].value = ('Alloy A', 'Alloy Z')
            before = app.session.color_map(app.state(), {})
            app.controls['groups'].value = ('Alloy Z',)
            app.controls['groups'].value = ('Alloy M', 'Alloy Z')
        after = app.session.color_map(app.state(), {})
        self.assertEqual(after, {'Alloy M': before['Alloy A'], 'Alloy Z': before['Alloy Z']})
        app.override_group.value = 'Alloy Z'
        app.override_color_enabled.value = True
        app.override_color.value = '#112233'
        with redirect_stdout(io.StringIO()):
            app._apply_overrides()
            app.controls['groups'].value = ('Alloy M',)
            app.controls['groups'].value = ('Alloy A', 'Alloy M')
        saved = app._current()
        self.assertEqual(saved['settings'][COLOR_SLOTS], {'Alloy A': 1, 'Alloy M': 0})
        self.assertEqual(saved['definition']['color_overrides'], {'Alloy Z': '#112233'})
        expected = app.session.color_map(app.state(), saved['definition'])
        self.assertEqual(set(expected), {'Alloy A', 'Alloy M'})
        with redirect_stdout(io.StringIO()):
            reopened = TensileWorkbench(self.root)
        self.addCleanup(reopened.tables.inspector.clear)
        self.addCleanup(reopened.tables.comparison.clear)
        self.assertEqual(reopened.session.color_map(reopened.state(), reopened._current()['definition']), expected)
        reopened._apply_graph('1')
        self.assertEqual(reopened.state()[COLOR_SLOTS], {'Alloy A': 0})
        reopened._apply_graph('0')
        self.assertEqual(reopened.state()[COLOR_SLOTS], {'Alloy A': 1, 'Alloy M': 0})
        with redirect_stdout(io.StringIO()):
            reopened.controls['groups'].value = ('Alloy A', 'Alloy M', 'Alloy Z')
        self.assertEqual(reopened.session.color_map(reopened.state(), reopened._current()['definition'])['Alloy Z'], '#112233')

    def test_invalid_saved_automatic_assignments_are_rejected(self):
        for invalid in ([], None, {'A': -1}, {'A': True}, {'A': '1'}, {'': 0}):
            project = deepcopy(self.app.store.data)
            project['graphs'][0]['settings'][COLOR_SLOTS] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_project(project)


if __name__ == '__main__':
    unittest.main()
