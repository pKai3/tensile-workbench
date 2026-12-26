"""UI request keys stay lightweight; worker render signatures keep resolution."""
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
from tensile.storage.locations import LOCATION, SPECIMEN_COUNT
from tensile.app.workbench import PreviewSession, SPECIMEN_FAMILY


class BackgroundRequestKeyTests(WidgetTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='tensile-request-keys-')
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        project = make_fixture(root)
        self.session = PreviewSession(root, project)
        self.output = redirect_stdout(io.StringIO())
        self.output.__enter__()
        self.addCleanup(self.output.__exit__, None, None, None)

    def state(self):
        return {**self.session.defaults(), 'family': SPECIMEN_FAMILY, 'families': [SPECIMEN_FAMILY],
                'properties_by_group_level': 'specimen', 'properties_by_group_x_variable': LOCATION,
                'properties_by_group_line_style': 'none'}

    def test_request_key_never_loads_records_or_resolves_default_locations(self):
        state = self.state()
        self.assertEqual(self.session._records, {})
        with patch.object(self.session, '_load', side_effect=AssertionError('UI loaded records')), \
                patch.object(self.session, 'variables_for', side_effect=AssertionError('UI resolved defaults')):
            first = self.session.preview_key(state)
            self.assertEqual(self.session.preview_key(state), first)
        self.assertEqual(self.session._records, {})

    def test_saved_location_and_planned_count_changes_invalidate_request_key(self):
        state = self.state()
        first = self.session.preview_key(state)
        project = deepcopy(self.session.project)
        project['specimen_variables'][LOCATION]['values']['Alloy A/coupon_1.csv'] = 5
        self.session.set_project(project)
        with patch.object(self.session, '_load', side_effect=AssertionError('UI loaded records')):
            second = self.session.preview_key(state)
            self.assertNotEqual(second, first)
            project = deepcopy(self.session.project)
            project['group_variables'][SPECIMEN_COUNT]['values']['Alloy A'] = 9
            self.session.set_project(project)
            self.assertNotEqual(self.session.preview_key(state), second)

    def test_render_cache_still_uses_resolved_numbers_and_saved_location_edits(self):
        state = self.state()
        request_key = self.session.preview_key(state)
        records = self.session._load('Alloy A')
        for record, number in zip(records, (1, 4, 7)):
            record['specimen_label'] = f'Wall_{number:02d}'
            record['_identity_verified'] = True  # Trusted synthetic operator metadata.
        self.assertEqual(self.session.preview_key(state), request_key)
        resolved = json.loads(self.session.variable_signature(state))[0]['values']
        self.assertEqual([resolved[record['specimen_id']] for record in records], [1, 4, 7])
        with patch.object(self.session, '_render_uncached', wraps=self.session._render_uncached) as render:
            first = self.session.render(state)
            second = self.session.render(state)
            self.assertEqual(render.call_count, 1)
            self.assertIs(first['figure'], second['figure'])
            self.assertEqual(first['variable_signature'], self.session.variable_signature(state))
            bars = next(bars for axis in first['figure'].axes for bars in axis.containers
                        if hasattr(bars, '_tensile_locations'))
            np.testing.assert_array_equal(bars._tensile_locations, [1, 4, 7])
            project = deepcopy(self.session.project)
            project['specimen_variables'][LOCATION]['values'][records[-1]['specimen_id']] = 20
            self.session.set_project(project)
            third = self.session.render(state)
            self.assertEqual(render.call_count, 2)
            self.assertIsNot(first['figure'], third['figure'])
            self.assertNotEqual(first['variable_signature'], third['variable_signature'])
            bars = next(bars for axis in third['figure'].axes for bars in axis.containers
                        if hasattr(bars, '_tensile_locations'))
            np.testing.assert_array_equal(bars._tensile_locations, [1, 4, 20])


if __name__ == '__main__':
    unittest.main()
