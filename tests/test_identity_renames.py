"""Rename wrong ST/STA export names on synthetic data; preserve saved science."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import json
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase

import ipywidgets as widgets

from selection_fixture import make_fixture
from test_reduction_area import photo, rectangle
from tensile.ui.move_review import MoveReview
from tensile.data.moves import scan_moves
from tensile.analysis.properties import specimen_properties
from tensile.analysis.reduction_area import ReductionAreaStore, result_for
from tensile.data.selection import selection_state
from tensile.app.workbench import PreviewSession
from tensile.storage.project import ProjectStore


class IdentityRenameIntegrationTests(WidgetTestCase):
    def test_workbench_reload_applies_local_rename_without_losing_current_analysis(self):
        with tempfile.TemporaryDirectory(prefix='tensile-rename-ui-') as temp, redirect_stdout(io.StringIO()):
            root = Path(temp)
            project = make_fixture(root)
            project['specimen_exclusions'] = {'Alloy A/coupon_1.csv': 'Grip slip'}
            (root / 'tensile_workbench.project.json').write_text(json.dumps(project))
            app = self.make_workbench(root)
            self.addCleanup(app.close)
            (root / 'data/Alloy A/coupon_1.csv').rename(root / 'data/Alloy A/corrected.csv')
            app._reload_data(plots=False)
            self.assertIn('Alloy A/corrected.csv', app.store.data['specimen_exclusions'])
            self.assertNotIn('Alloy A/coupon_1.csv', app.store.data['specimen_exclusions'])
            self.assertEqual(app.state()['groups'], ['Alloy A'])
            self.assertFalse(app.store.data['data_move_tracking']['review'])
            self.assertIn('Data reloaded', app.status.value)
            self.assertTrue(app.store.data['data_move_history'])

    def test_st_sta_export_renames_and_summary_corrections_preserve_saved_results(self):
        with tempfile.TemporaryDirectory(prefix='tensile-rename-integration-') as temp:
            root = Path(temp)
            project = make_fixture(root)
            raw = [(root / f'data/Alloy A/coupon_{i}.csv').read_text() for i in range(1, 4)]
            for source in (root / 'data/Alloy A').iterdir():
                source.unlink()
            (root / 'data/Alloy A').rmdir()
            old_names = {'ST': 'wrong_STA', 'STA': 'wrong_ST'}
            for group, old in old_names.items():
                folder = root / 'data' / group
                exports = folder / (old + '.is_tens_Exports')
                exports.mkdir(parents=True)
                summary = 'Specimen,Specimen text input 1,Tensile stress at Maximum Force\n,,(MPa)\n'
                for i, content in enumerate(raw, 1):
                    (exports / f'{old}_{i}.csv').write_text(content + ('\n' if group == 'STA' else ''))
                    uts = max(float(line.split(',')[-1]) for line in content.splitlines()[2:])
                    summary += f'{i},{old}_{i},{uts:.6f}\n'
                (folder / (old + '.csv')).write_text(summary + '\n')
            for graph in project['graphs']:
                graph['settings']['groups'] = ['ST', 'STA']
            path = root / 'tensile_workbench.project.json'
            path.write_text(json.dumps(project))
            store = ProjectStore(path, root / 'tensile_workbench_defaults.json', backup_root=root / 'backups')
            session = PreviewSession(root, store.data)
            records = {g: session._load(g) for g in old_names}
            first, fitted = records['ST'][:2]
            area_record = records['STA'][2]
            project = deepcopy(store.data)
            project['specimen_exclusions'] = {first['specimen_id']: 'Original exclusion reason'}
            project['specimen_fit_overrides'] = {fitted['specimen_id']: {
                'mode': 'range', 'strain_bounds': [.1, .3], 'source_sha256': fitted['source_sha256'],
                'reason': 'Synthetic selected elastic region', 'saved_at': '2026-12-15', 'automatic_snapshot': {}}}
            store.save(project)
            session.set_project(store.data)
            before_fit = specimen_properties(session._load('ST')[1])['Yield (MPa)']
            area = ReductionAreaStore(store, lambda: [dict(id=area_record['specimen_id'], label='STA 3', number=3)])
            cal = area.import_bytes('cal.png', photo())
            area.update(cal, role='calibration', shape=rectangle(908.51, 492.01))
            image = area.import_bytes('STA-3.png', photo('silver'))
            area.update(image, specimen_id=area_record['specimen_id'], sample_group='STA',
                        shape=rectangle(285, 305), calibration_id=cal)
            before_ra = result_for(area.state['images'][image], area.state)['ra_pct']
            panel = MoveReview(widgets, store, session, before_apply=lambda: True,
                               after_apply=lambda: None, reload_data=session.reload_data)
            self.addCleanup(panel.ui.close)
            self.addCleanup(lambda: [w.close() for w in panel._owned])
            panel.refresh()
            self.assertEqual(sum(len(entry['files']) for entry in store.data['data_move_tracking']['groups'].values()), 6)
            self.assertEqual(len(session.non_specimen_ids), 2)
            # Rename every export file/subfolder and correct separate summary labels.
            for group, old in old_names.items():
                folder = root / 'data' / group
                old_folder = folder / (old + '.is_tens_Exports')
                new_folder = folder / (group + '.is_tens_Exports')
                old_folder.rename(new_folder)
                for source in list(new_folder.iterdir()):
                    source.rename(source.with_name(source.name.replace(old, group)))
                report = folder / (old + '.csv')
                corrected = report.read_text().replace(old, group)
                report.rename(folder / (group + '.csv'))
                (folder / (group + '.csv')).write_text(corrected)
            session.reload_data()
            panel.refresh()
            self.assertIn('Reconnected 6', panel.message.value)
            self.assertFalse(store.data['data_move_tracking']['review'])
            for graph in store.data['graphs']:
                self.assertEqual(graph['settings']['groups'], ['ST', 'STA'])
            renamed = session._load('ST')
            self.assertFalse(selection_state(renamed[0], {}, store.data)['included'])
            self.assertEqual(selection_state(renamed[0], {}, store.data)['reason'], 'Original exclusion reason')
            self.assertAlmostEqual(specimen_properties(renamed[1])['Yield (MPa)'], before_fit)
            self.assertEqual(renamed[1]['_fit_override']['source_sha256'], renamed[1]['source_sha256'])
            self.assertEqual(renamed[1]['specimen_label'], 'ST_2')
            entry = store.data['reduction_in_area']['images'][image]
            self.assertEqual(entry['specimen_id'], 'STA/STA.is_tens_Exports/STA_3.csv')
            self.assertAlmostEqual(result_for(entry, store.data['reduction_in_area'])['ra_pct'], before_ra)
            reopened = ProjectStore(path, root / 'tensile_workbench_defaults.json', backup_root=root / 'backups')
            self.assertEqual(reopened.data['specimen_fit_overrides'], store.data['specimen_fit_overrides'])
            tracking, proposals, warnings = scan_moves(store.data, session.data_dir, session.identity_files,
                source_id=session.source_id, source_path=session.source_path, non_specimen_ids=session.non_specimen_ids)
            self.assertFalse(proposals)
            self.assertFalse(warnings)
            self.assertFalse(tracking['review'])


if __name__ == '__main__':
    unittest.main()
