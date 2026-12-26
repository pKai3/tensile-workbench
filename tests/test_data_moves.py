"""Synthetic file-identity checks; no tensile calculations or research files."""
from copy import deepcopy
import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

from tensile.data.moves import scan_moves, migrate_settings, validate_tracking, automatic_move
from tensile.data.selection import discover_sample_groups


class DataMoveTests(WidgetTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tensile-moves-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'Alloy').mkdir()
        for name in ('a', 'b'):
            (self.root / 'Alloy' / (name + '.csv')).write_text('Synthetic identity ' + name)
        self.project = {
            'display_names': {'Alloy': 'My alloy'},
            'specimen_exclusions': {'Alloy/a.csv': 'grip slip'},
            'specimen_data_modes': {'Alloy/b.csv': {'mode': 'exclude_shape', 'reason': 'shape'}},
            'graphs': [{'id': 'graph', 'settings': {'groups': ['Alloy'], 'group_order': ['Alloy'],
                'group_color_slots': {'Alloy': 3},
                'properties_by_group_labels': {'Alloy': 'Short'}},
                'definition': {'name_overrides': {'Alloy': 'Label'},
                    'color_overrides': {'Alloy': '#123456'},
                    'youngs_modulus_overrides': {'Alloy': 110000},
                    'gauge_reconstruction': {'Alloy': {'enabled': True, 'target_gauge_mm': 25}},
                    'representative_overrides': {'Alloy': 'b'},
                    'specimen_inclusion_overrides': {'Alloy/a.csv': {'included': True, 'reason': 'graph'}}}}]}

    def scan(self, **kwargs):
        return scan_moves(self.project, self.root, discover_sample_groups(self.root), **kwargs)

    def remember(self):
        tracking, proposals, warnings = self.scan()
        self.assertFalse(proposals)
        self.assertFalse(warnings)
        self.project['data_move_tracking'] = tracking

    def move(self, destination='Owner/Project/Batch/Alloy'):
        target = self.root / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        (self.root / 'Alloy').rename(target)
        return destination

    def test_scan_only_proposes_and_explicit_apply_remaps_every_scope(self):
        sha = hashlib.sha256((self.root / 'Alloy/b.csv').read_bytes()).hexdigest()
        self.project['specimen_fit_overrides'] = {'Alloy/b.csv': {'source_sha256': sha, 'mode': 'range'}}
        self.project['specimen_failure_overrides'] = {'Alloy/b.csv': {'source_sha256': sha, 'row': 5}}
        self.project['specimen_review_acknowledgements'] = {'Alloy/b.csv': {'fingerprint': 'a' * 64, 'checks': 'Reviewed', 'saved_at': '2026-11-11'}}
        self.project['specimen_fit_history'] = [{'specimen_id': 'Alloy/b.csv', 'before': None, 'after': {}}]
        self.project['specimen_failure_history'] = [{'specimen_id': 'Alloy/b.csv', 'before': None, 'after': {}}]
        self.project['deleted_graphs'] = [{'graph': deepcopy(self.project['graphs'][0]), 'index': 0}]
        self.remember()
        new = self.move()
        before = deepcopy(self.project)
        tracking, proposals, warnings = self.scan()
        self.assertEqual(self.project, before)
        self.assertEqual(len(proposals), 1)
        self.assertFalse(warnings)
        self.assertFalse(proposals[0]['blocked'])
        self.project['data_move_tracking'] = tracking
        result = migrate_settings(self.project, proposals[0])
        validate_tracking(result)
        self.assertEqual(result['display_names'], {new: 'My alloy'})
        self.assertEqual(result['specimen_exclusions'], {new + '/a.csv': 'grip slip'})
        self.assertIn(new + '/b.csv', result['specimen_data_modes'])
        self.assertEqual(result['specimen_review_acknowledgements'][new + '/b.csv']['fingerprint'], 'a' * 64)
        self.assertNotIn('Alloy/b.csv', result['specimen_review_acknowledgements'])
        for key in ('specimen_fit_overrides', 'specimen_failure_overrides'):
            self.assertEqual(result[key][new + '/b.csv']['source_sha256'], sha)
        for key in ('specimen_fit_history', 'specimen_failure_history'):
            self.assertEqual(result[key][0]['specimen_id'], new + '/b.csv')
            self.assertEqual(result[key][0]['original_specimen_id'], 'Alloy/b.csv')
        for graph in [result['graphs'][0], result['deleted_graphs'][0]['graph']]:
            self.assertEqual(graph['settings']['groups'], [new])
            self.assertEqual(graph['settings']['group_order'], [new])
            self.assertEqual(graph['settings']['group_color_slots'], {new: 3})
            self.assertEqual(graph['settings']['properties_by_group_labels'], {new: 'Short'})
            for key in ('name_overrides', 'color_overrides', 'gauge_reconstruction', 'youngs_modulus_overrides'):
                self.assertIn(new, graph['definition'][key])
            self.assertIn(new + '/a.csv', graph['definition']['specimen_inclusion_overrides'])
        self.assertEqual(result['data_move_history'][0]['old_group'], 'Alloy')

    def test_copy_is_not_a_move_and_other_groups_are_not_hashed_on_normal_start(self):
        shutil.copytree(self.root / 'Alloy', self.root / 'Copy')
        self.remember()
        self.assertNotIn('Copy', self.project['data_move_tracking']['groups'])
        self.assertFalse(self.scan()[1])

    def test_unchanged_cache_does_not_reopen_files(self):
        self.remember()
        with patch.object(Path, 'open', side_effect=AssertionError('Unchanged CSV reopened')):
            self.scan()

    def test_reload_preserves_pending_move_until_approved(self):
        self.remember()
        new = self.move()
        tracking, first, _ = self.scan()
        self.project['data_move_tracking'] = tracking
        _, again, _ = self.scan()
        self.assertEqual(first, again)
        self.assertEqual(again[0]['new'], new)
        self.assertEqual(self.project['graphs'][0]['settings']['groups'], ['Alloy'])

    def test_duplicate_destinations_are_ambiguous(self):
        self.remember()
        new = self.move()
        shutil.copytree(self.root / new, self.root / 'Copy')
        _, proposals, warnings = self.scan()
        self.assertFalse(proposals)
        self.assertTrue(any('ambiguous' in w for w in warnings))

    def test_source_changed_during_move_does_not_transfer_override(self):
        self.remember()
        new = self.move()
        (self.root / new / 'b.csv').write_text('Different data')
        _, proposals, warnings = self.scan()
        self.assertFalse(proposals)
        self.assertTrue(warnings)

    def test_filename_rename_is_automatic_and_updates_representative(self):
        self.remember()
        (self.root / 'Alloy/b.csv').rename(self.root / 'Alloy/renamed.csv')
        _, proposals, _ = self.scan()
        self.assertTrue(automatic_move(proposals[0]))
        self.assertEqual(proposals[0]['mapping'], {'Alloy/b.csv': 'Alloy/renamed.csv'})
        result = migrate_settings(self.project, proposals[0])
        self.assertIn('Alloy/renamed.csv', result['specimen_data_modes'])
        self.assertEqual(result['graphs'][0]['definition']['representative_overrides'], {'Alloy': 'renamed'})

    def test_conflicts_block_whole_migration_without_overwriting(self):
        self.remember()
        new = self.move()
        self.project['specimen_exclusions'][new + '/a.csv'] = 'Different reason'
        _, proposals, _ = self.scan()
        self.assertIn('Conflicting', proposals[0]['blocked'])
        before = deepcopy(self.project)
        with self.assertRaises(ValueError):
            migrate_settings(self.project, proposals[0])
        self.assertEqual(self.project, before)

    def test_partial_legacy_evidence_lists_unverified_settings(self):
        sha = hashlib.sha256((self.root / 'Alloy/a.csv').read_bytes()).hexdigest()
        self.project['specimen_fit_overrides'] = {'Alloy/a.csv': {'source_sha256': sha}}
        new = self.move()
        _, proposals, _ = self.scan()
        proposal = proposals[0]
        self.assertTrue(proposal['partial_evidence'])
        self.assertIn('Alloy/b.csv', proposal['unresolved'])
        result = migrate_settings(self.project, proposal)
        self.assertIn(new + '/a.csv', result['specimen_fit_overrides'])
        self.assertIn('Alloy/b.csv', result['specimen_data_modes'])

    def test_multiple_vanished_groups_cannot_merge_into_single_destination(self):
        shutil.copytree(self.root / 'Alloy', self.root / 'Twin')
        self.project['graphs'][0]['settings']['groups'].append('Twin')
        self.remember()
        self.move('Destination')
        # Remove only this synthetic duplicate to model two missing originals.
        shutil.rmtree(self.root / 'Twin')
        _, proposals, _ = self.scan()
        self.assertEqual(len(proposals), 2)
        self.assertTrue(all('Multiple missing groups' in p['blocked'] for p in proposals))

    def test_occupied_filename_swap_preserves_every_specimen_scope_atomically(self):
        ids = ['Alloy/a.csv', 'Alloy/b.csv']
        self.project['specimen_exclusions'] = dict(zip(ids, ['first reason', 'second reason']))
        self.project['specimen_variables'] = {'location': {'values': dict(zip(ids, [1, 2]))}}
        self.project['specimen_fit_overrides'] = {ident: {'source_sha256': hashlib.sha256(
            (self.root / ident).read_bytes()).hexdigest(), 'range': [i, i + 1]} for i, ident in enumerate(ids)}
        self.project['reduction_in_area'] = {'selected': dict(zip(ids, ['image-a', 'image-b'])),
            'images': {image: {'specimen_id': ident, 'sample_group': 'Alloy'}
                       for image, ident in zip(['image-a', 'image-b'], ids)}}
        self.project['disabled_specimen_overrides'] = {'specimen_failure_overrides': {ids[0]: {'row': 9}}}
        self.remember()
        a, b = [self.root / ident for ident in ids]
        a.rename(self.root / 'temporary')
        b.rename(a)
        (self.root / 'temporary').rename(b)
        tracking, proposals, warnings = self.scan()
        self.assertFalse(warnings)
        self.assertEqual(proposals[0]['mapping'], dict(zip(ids, reversed(ids))))
        self.assertTrue(automatic_move(proposals[0]), proposals)
        self.project['data_move_tracking'] = tracking
        self.assertEqual(proposals, self.scan()[1])  # Occupied paths must not overwrite the old index.
        before = deepcopy(self.project)
        self.project = migrate_settings(self.project, proposals[0], automatic=True)
        self.assertEqual(self.project['specimen_exclusions'][ids[1]], 'first reason')
        self.assertEqual(self.project['specimen_variables']['location']['values'][ids[1]], 1)
        self.assertEqual(self.project['specimen_fit_overrides'][ids[1]], before['specimen_fit_overrides'][ids[0]])
        self.assertEqual(self.project['disabled_specimen_overrides']['specimen_failure_overrides'], {ids[1]: {'row': 9}})
        self.assertEqual(self.project['reduction_in_area']['selected'][ids[1]], 'image-a')
        self.assertEqual(self.project['reduction_in_area']['images']['image-a']['specimen_id'], ids[1])
        self.assertEqual(self.project['graphs'][0]['definition']['representative_overrides']['Alloy'], 'a')
        self.assertFalse(self.scan()[1])
        self.assertFalse(self.scan()[0]['review'])

    def test_cross_group_transfer_keeps_group_settings_and_requires_review(self):
        from tensile.data.selection import selection_state
        (self.root / 'Destination').mkdir()
        (self.root / 'Destination/c.csv').write_text('Another specimen')
        self.project['display_names']['Destination'] = 'Destination treatment'
        definition = self.project['graphs'][0]['definition']
        definition['youngs_modulus_overrides']['Destination'] = 90000
        definition['representative_overrides']['Destination'] = 'c'
        self.project['reduction_in_area'] = {'selected': {'Alloy/b.csv': 'image'},
            'images': {'image': {'specimen_id': 'Alloy/b.csv', 'sample_group': 'Alloy'}}}
        self.remember()
        (self.root / 'Alloy/b.csv').rename(self.root / 'Destination/renamed.csv')
        tracking, proposals, warnings = self.scan()
        self.assertFalse(warnings)
        proposal = proposals[0]
        self.assertEqual(proposal['kind'], 'specimens')
        self.assertFalse(automatic_move(proposal))
        self.project['data_move_tracking'] = tracking
        record = {'source_file': 'Destination/renamed.csv', 'specimen_id': 'Destination/renamed.csv'}
        included = {'specimen_inclusion_overrides': {record['specimen_id']: {'included': True}}}
        self.assertFalse(selection_state(record, included, self.project)['included'])
        self.assertEqual(proposals, self.scan()[1])
        result = migrate_settings(self.project, proposal)
        self.assertEqual(result['graphs'][0]['settings']['groups'], ['Alloy'])
        self.assertEqual(result['display_names'], self.project['display_names'])
        self.assertEqual(result['graphs'][0]['definition']['youngs_modulus_overrides'],
                         definition['youngs_modulus_overrides'])
        self.assertEqual(result['graphs'][0]['definition']['representative_overrides'], {'Destination': 'c'})
        self.assertEqual(result['reduction_in_area']['images']['image']['sample_group'], 'Destination')
        self.assertEqual(selection_state(record, {}, result)['mode'], 'exclude_shape')
        self.project = result
        self.assertFalse(self.scan()[1])
        self.assertFalse(self.scan()[0]['review'])

    def test_renamed_identical_copies_are_ambiguous_in_both_directions(self):
        (self.root / 'Alloy/b.csv').write_bytes((self.root / 'Alloy/a.csv').read_bytes())
        self.remember()
        (self.root / 'Alloy/a.csv').rename(self.root / 'Alloy/new.csv')
        (self.root / 'Alloy/b.csv').unlink()
        tracking, proposals, warnings = self.scan()
        self.assertFalse(proposals)
        self.assertTrue(warnings)
        self.assertIn('Alloy/new.csv', tracking['review'])
        self.project['data_move_tracking'] = tracking
        self.assertFalse(self.scan()[1])

    def test_modified_contents_do_not_overwrite_baseline_and_other_renames_can_recover(self):
        self.remember()
        old = self.project['data_move_tracking']['groups']['Alloy']['files']['Alloy/a.csv']
        (self.root / 'Alloy/a.csv').write_text('Modified raw measurements')
        (self.root / 'Alloy/b.csv').rename(self.root / 'Alloy/renamed.csv')
        tracking, proposals, _ = self.scan()
        self.assertEqual(tracking['groups']['Alloy']['files']['Alloy/a.csv'], old)
        self.project['data_move_tracking'] = tracking
        self.project = migrate_settings(self.project, proposals[0], automatic=True)
        tracking, proposals, warnings = self.scan()
        self.assertFalse(proposals)
        self.assertTrue(warnings)
        self.assertIn('Alloy/a.csv', tracking['review'])
        self.assertEqual(tracking['groups']['Alloy']['files']['Alloy/a.csv'], old)

    def test_unreadable_group_is_quarantined_without_forgetting_hashes(self):
        self.remember()
        old = deepcopy(self.project['data_move_tracking']['groups'])
        with patch('tensile_moves.fingerprint', side_effect=OSError('Offline')):
            tracking, proposals, warnings = self.scan()
        self.assertFalse(proposals)
        self.assertTrue(warnings)
        self.assertEqual(tracking['groups'], old)
        self.assertEqual(set(tracking['review']), {'Alloy/a.csv', 'Alloy/b.csv'})

    def test_existing_unindexed_group_is_not_mistaken_for_new_group_rename(self):
        shutil.copytree(self.root / 'Alloy', self.root / 'Existing')
        self.remember()
        self.assertNotIn('Existing', self.project['data_move_tracking']['groups'])
        shutil.rmtree(self.root / 'Alloy')
        _, proposals, _ = self.scan()
        self.assertEqual(proposals[0]['kind'], 'specimens')
        self.assertFalse(automatic_move(proposals[0]))

    def test_offline_source_does_not_transfer_settings_to_another_copy(self):
        self.remember()
        self.move('Another project/Copy')
        tracking, proposals, warnings = self.scan(source_available=lambda ident: False)
        self.assertFalse(proposals)
        self.assertTrue(any('source folder unavailable' in w for w in warnings))
        self.assertEqual(tracking['groups'], self.project['data_move_tracking']['groups'])

    def test_ui_automatically_reconnects_complete_group_rename(self):
        self.remember()
        new = self.move()
        store, panel, button, applied = self.review_panel()
        self.assertIsNone(button)
        self.assertEqual(store.data['graphs'][0]['settings']['groups'], [new])
        self.assertEqual(applied, [True])
        self.assertIn('Reconnected', panel.message.value)
        self.assertIn('automatic', store.data['data_move_history'][-1]['basis'])
        panel.refresh()
        self.assertEqual(applied, [True])

    def test_ui_automatically_reconnects_local_rename(self):
        self.remember()
        (self.root / 'Alloy/b.csv').rename(self.root / 'Alloy/renamed.csv')
        store, panel, button, applied = self.review_panel()
        self.assertIsNone(button)
        self.assertIn('Alloy/renamed.csv', store.data['specimen_data_modes'])
        self.assertEqual(applied, [True])
        self.assertFalse(store.data['data_move_tracking']['review'])


    def review_panel(self):
        import ipywidgets as w
        from tensile.ui.move_review import MoveReview
        root = self.root
        class Store:
            def __init__(self, project):
                self.data = deepcopy(project)
            def save(self, project, **kwargs):
                self.data = deepcopy(project)
        class Session:
            data_dir = root
            def reload_data(self):
                self.files = discover_sample_groups(root)
            def set_project(self, project):
                self.project = deepcopy(project)
        store, session = Store(self.project), Session()
        session.reload_data()
        applied = []
        panel = MoveReview(w, store, session, before_apply=lambda: True,
                           after_apply=lambda: applied.append(True), reload_data=session.reload_data)
        self.addCleanup(lambda: [widget.close() for widget in panel._owned])
        self.addCleanup(panel.ui.close)
        panel.refresh()
        button = next((widget for widget in panel._owned if isinstance(widget, w.Button)), None)
        return store, panel, button, applied

    def test_ui_requires_ok_for_partial_evidence(self):
        self.remember()
        self.project['data_move_tracking']['groups']['Alloy']['complete'] = False
        new = self.move()
        store, panel, button, applied = self.review_panel()
        self.assertEqual(store.data['graphs'][0]['settings']['groups'], ['Alloy'])
        self.assertFalse(applied)
        button.click()
        self.assertEqual(store.data['graphs'][0]['settings']['groups'], [new])
        self.assertEqual(applied, [True])
        self.assertIn('Approved:', panel.message.value)

    def test_ui_rechecks_changed_destination_when_ok_is_clicked(self):
        self.remember()
        self.project['data_move_tracking']['groups']['Alloy']['complete'] = False
        new = self.move()
        store, panel, button, applied = self.review_panel()
        (self.root / new / 'b.csv').write_text('Changed after proposal was displayed')
        button.click()
        self.assertEqual(store.data['graphs'][0]['settings']['groups'], ['Alloy'])
        self.assertFalse(applied)
        self.assertIn('Move not applied', panel.message.value)

    def test_forget_requires_confirmation_and_removes_missing_group_reference(self):
        self.project['display_names']['B12'] = 'Removed group'
        store, panel, button, _ = self.review_panel()
        button.click()
        self.assertEqual(store.data['display_names']['B12'], 'Removed group')
        self.assertEqual(button.layout.align_self, 'flex-start')
        panel.cancel_forget.click()
        self.assertIn('B12', store.data['display_names'])
        button.click()
        panel.confirm_forget.click()
        self.assertNotIn('B12', store.data['display_names'])
        self.assertNotIn('data_move_dismissed_groups', store.data)
        panel.refresh()
        self.assertNotIn('review needed', panel.summary.value)

    def test_forget_refuses_group_that_returns_before_confirmation(self):
        self.project['display_names']['B12'] = 'Removed group'
        store, panel, button, _ = self.review_panel()
        button.click()
        (self.root / 'B12').mkdir()
        (self.root / 'B12' / 'one.csv').write_text('Synthetic returning specimen')
        panel.confirm_forget.click()
        self.assertIn('B12', store.data['display_names'])
        self.assertIn('Group not forgotten', panel.message.value)


if __name__ == '__main__':
    unittest.main()
