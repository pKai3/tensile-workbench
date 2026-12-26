"""Operation state and component-local progress without page lockout."""
from tensile.paths import APP_ROOT
from contextlib import contextmanager, nullcontext
from functools import wraps
from pathlib import Path

import anywidget
import traitlets


def busy(message):
    """UI methods opt in; headless callers need no activity widget."""
    def decorate(function):
        @wraps(function)
        def wrapped(self, *args, **kwargs):
            indicator = getattr(self, 'activity', None)
            scope = indicator.operation(message) if indicator is not None and not getattr(self, '_paused', False) else nullcontext()
            with scope:
                return function(self, *args, **kwargs)
        return wrapped
    return decorate


class BusyOverlay(anywidget.AnyWidget):
    state = traitlets.Dict({'busy': False, 'message': ''}).tag(sync=True)
    # Trusted bundled artwork, also included by the initial Voilà page loader.
    # Inline it so the overlay works in notebook mode without a static endpoint.
    loader_svg = traitlets.Unicode((APP_ROOT / 'web/static/tensile-loading.svg')
                                  .read_text(encoding='utf-8')).tag(sync=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._operations = []

    @contextmanager
    def operation(self, message):
        self._operations.append(message)
        self.state = {'busy': True, 'message': message}
        try:
            yield
        finally:
            self._operations.pop()
            self.state = {'busy': bool(self._operations),
                          'message': self._operations[-1] if self._operations else ''}

    # Kept as an operation-state compatibility API. Progress belongs to the
    # affected component, never a page overlay or focus/input trap.
    _css = ".tw-operation-state {display:none;}"
    _esm = """
    export default {render({el}) {
      el.classList.add('tw-operation-state');
      return ()=>el.classList.remove('tw-operation-state');
    }};
    """


def loading_html(message='Calculating…'):
    """Compact progress for a specific row, plot or panel."""
    from html import escape
    return ('<style>@keyframes tw-local-spin{to{transform:rotate(360deg)}}'
            '.tw-local-spinner{display:inline-block;width:.8em;height:.8em;margin-right:.45em;'
            'border:2px solid currentColor;border-right-color:transparent;border-radius:50%;'
            'animation:tw-local-spin .8s linear infinite;vertical-align:-.1em}'
            '@media(prefers-reduced-motion:reduce){.tw-local-spinner{animation:none}}</style>'
            '<span role="status" aria-live="polite"><span class="tw-local-spinner" aria-hidden="true"></span>'
            + escape(message) + '</span>')
