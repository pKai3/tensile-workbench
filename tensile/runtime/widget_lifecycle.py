"""Release owned display widgets and their separately registered auxiliaries."""


def close_owned_widget(widget):
    # Closing a DOMWidget alone leaves its Layout/Style comms in ipywidgets'
    # strong global registry (and therefore in the browser's widget manager).
    # Children have separate owners; do not recursively close shared controls.
    from ipywidgets import Widget
    auxiliaries = [getattr(widget, name, None) for name in ('layout', 'style')]
    widget.close()
    for auxiliary in auxiliaries:
        if isinstance(auxiliary, Widget):
            auxiliary.close()
