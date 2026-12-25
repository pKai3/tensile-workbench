"""A rejected settings save must explain why selected plots cannot update."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from selection_fixture import make_fixture
from tensile_workbench import TensileWorkbench
from workbench_project import ProjectStore


class PlotSaveConflictTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        make_fixture(self.root)
        with redirect_stdout(io.StringIO()):
            self.app = TensileWorkbench(self.root)
        self.addCleanup(self.app.close)
        self.app._paused = True
        for family in ('representative', 'uts_vs_el'):
            self.app.family_boxes[family].value = True
        self.app._paused = False
        self.assertTrue(self.app.save_current())

    def external_edit(self):
        store = ProjectStore(self.app.store.path, self.app.store.defaults_path)
        project = deepcopy(store.data)
        project['graphs'][0]['name'] = 'Newer saved analysis'
        store.save(project)
        return store.path.read_bytes()

    def assert_blocker(self, contents):
        self.assertIn('Plots not updated:', self.app.status.value)
        self.assertIn('Saved definitions changed', self.app.status.value)
        self.assertIn('Saved definitions changed', self.app.viewer.static.empty.value)
        self.assertNotIn('No plot types selected', self.app.viewer.static.empty.value)
        self.assertTrue(self.app.export_button.disabled)
        self.assertEqual(self.app.store.path.read_bytes(), contents)

    def test_update_button_explains_conflict_without_overwriting_or_calculating(self):
        contents = self.external_edit()
        self.app._paused = True
        self.app.family_boxes['landmark'].value = True
        self.app._paused = False
        with patch.object(self.app, '_refresh_properties', side_effect=AssertionError('Calculated tables')), \
             patch.object(self.app.session, 'render', side_effect=AssertionError('Calculated plots')):
            self.app.update_button.click()
        self.assert_blocker(contents)
        self.assertEqual(len(self.app.state()['families']), 3)

    def test_plot_selection_and_removal_keep_conflict_visible(self):
        contents = self.external_edit()
        self.app.family_boxes['landmark'].value = True
        self.assert_blocker(contents)
        self.app.family_boxes['representative'].value = False
        self.assert_blocker(contents)
        self.assertEqual(len(self.app.state()['families']), 2)

    def test_empty_gallery_after_removal_does_not_deny_remaining_selection(self):
        with patch.object(self.app.session, 'render', side_effect=AssertionError('Calculated plots')):
            self.app.family_boxes['representative'].value = False
        self.assertEqual(self.app.state()['families'], ['uts_vs_el'])
        self.assertIn('Selected plots have not been calculated', self.app.viewer.static.empty.value)
        self.assertNotIn('No plot types selected', self.app.status.value)


if __name__ == '__main__':
    unittest.main()
