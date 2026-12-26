"""Old projects load into one explicit, shared processing policy."""
from copy import deepcopy
import unittest
from tests.widget_fixture import WidgetTestCase

from tensile.storage.settings import UTS_DEFAULTS, UTS_GROUP_OVERRIDES, uts_processing, uts_processing_group_overrides


class SharedProcessingSettingsTests(WidgetTestCase):
    def test_legacy_domain_and_window_are_not_spline_controls(self):
        original = {'uts_processing': {'domain': 'plastic', 'window_pct': 1.4, 'poly_order': 4,
                    'smooth': False, 'despike': True, 'despike_window': .5, 'modulus_gpa': 110.}}
        project = deepcopy(original)
        settings = uts_processing(project)
        self.assertEqual(project, original)
        self.assertFalse(settings['smooth'])
        self.assertTrue(settings['despike'])
        self.assertEqual(settings['modulus_gpa'], 110.)
        self.assertEqual(settings['smoothing_strength'], UTS_DEFAULTS['smoothing_strength'])
        self.assertFalse({'domain', 'window_pct', 'poly_order'} & set(settings))
        project['uts_processing']['domain'] = 'engineering'
        self.assertEqual(uts_processing(project), settings)

    def test_group_policy_inherits_canonical_defaults_and_preserves_original_file(self):
        project = {'uts_processing': {'smoothing_strength': 1.5},
                   UTS_GROUP_OVERRIDES: {'Alloy A': {'domain': 'plastic', 'window_pct': .8,
                                                    'poly_order': 2, 'modulus_gpa': 105.}}}
        original = deepcopy(project)
        uts_processing_group_overrides(project)
        self.assertEqual(uts_processing(project, 'Alloy A')['smoothing_strength'], 1.5)
        self.assertEqual(uts_processing(project, 'Alloy A')['modulus_gpa'], 105.)
        self.assertEqual(project, original)

    def test_invalid_strength_is_rejected_before_calculating(self):
        for value in (0, -1, float('nan'), float('inf'), 101, True, '1.05'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                uts_processing({'uts_processing': {'smoothing_strength': value}})


if __name__ == '__main__':
    unittest.main()
