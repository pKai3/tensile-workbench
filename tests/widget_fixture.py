"""Isolate test-owned widgets, figures and workbenches between test cases.

Lazy imports keep standalone launcher tests independent of analysis packages.
Class-scoped fixtures and objects that existed before a test are not closed.
"""
import sys
import unittest


class WidgetCleanup:
    def run(self, result=None):
        module = sys.modules.get('ipywidgets.widgets.widget')
        existing = set(module._instances) if module is not None else set()
        pyplot = sys.modules.get('matplotlib.pyplot')
        figures = set(pyplot.get_fignums()) if pyplot is not None else set()
        # Registered first, so explicit app/worker cleanup runs before widgets.
        self.addCleanup(self._close_test_resources, existing, figures)
        return super().run(result)

    @staticmethod
    def _close_test_resources(existing, figures):
        module = sys.modules.get('ipywidgets.widgets.widget')
        if module is not None:
            for ident in set(module._instances) - existing:
                widget = module._instances.get(ident)
                if widget is not None:
                    widget.close()
        pyplot = sys.modules.get('matplotlib.pyplot')
        if pyplot is not None:
            for number in set(pyplot.get_fignums()) - figures:
                pyplot.close(number)

    def make_workbench(self, *args, **kwargs):
        from tensile.app.workbench import TensileWorkbench
        app = TensileWorkbench(*args, **kwargs)
        self.addCleanup(app.close)
        return app


class WidgetTestCase(WidgetCleanup, unittest.TestCase):
    pass


class WidgetAsyncTestCase(WidgetCleanup, unittest.IsolatedAsyncioTestCase):
    pass
