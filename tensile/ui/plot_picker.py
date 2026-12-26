"""Lightweight, schematic plot choices; never load data or render real figures."""
from html import escape
from base64 import b64encode
import anywidget
from tensile.ui.help import help_html
from tensile.ui.popup import SettingsPopup
from tensile.plotting.considere import (FAMILY as CONSIDERE, SPECIMEN_FAMILY as CONSIDERE_SPECIMEN,
                               REPRESENTATIVE_FAMILY as CONSIDERE_REPRESENTATIVE, OVERLAY_FAMILY as CONSIDERE_OVERLAY,
                               FAMILIES as CONSIDERE_CHOICES, SPECIMEN_LABEL, OVERLAY_LABEL)


class CardClicks(anywidget.AnyWidget):
    """Forward card-body clicks to the existing checkbox; keep one selection state."""
    _esm = """
    export default {render({el}) {
      const click = event => {
        const card = event.target.closest('.tw-plot-card');
        if (!card || card.classList.contains('tw-plot-card-multiple') ||
            card.closest('.tw-plot-picker') !== el.closest('.tw-plot-picker')) return;
        if (event.defaultPrevented || event.button !== 0 ||
            event.target.closest('.tw-plot-card-settings,input,label,button,a,select,textarea') ||
            window.getSelection()?.type === 'Range') return;
        const checkbox = card.querySelector('.tw-plot-choice input[type="checkbox"]');
        if (checkbox && !checkbox.disabled) checkbox.click();
      };
      document.addEventListener('click', click);
      return () => document.removeEventListener('click',click);
    }};
    """


SECTIONS = (
    ('Tensile response', ('landmark', 'pointwise', 'comparison', 'representative')),
    ('Work hardening', ('work_hardening_landmark', 'work_hardening', 'work_hardening_comparison', 'work_hardening_representative', *CONSIDERE_CHOICES)),
    ('Properties & trends', ('ys_vs_el', 'uts_vs_el', 'properties_by_group', 'properties_by_specimen')),
)

PLOT_OUTPUT_ORDER = tuple(family for _, families in SECTIONS for family in families)
PLOT_CATEGORIES = {family: category for category, families in SECTIONS for family in families}


def gallery_location(family, label):
    if family in CONSIDERE_CHOICES:
        return PLOT_CATEGORIES[family], CONSIDERE, 'Considère criterion'
    return PLOT_CATEGORIES[family], family, label


DESCRIPTIONS = {
    'landmark': ('Align curve stages to group landmarks.',
                 'Average specimen shapes after aligning yield, UTS and failure landmarks. The curve passes through the eligible group means.'),
    'pointwise': ('Average stress at each strain value.',
                  'Average the available specimen stresses on a common strain grid. Specimens contribute only where their curves have data.'),
    'comparison': ('Overlay landmark and pointwise averages.',
                   'Compare the two tensile averaging methods on the same axes. Averaging and axis settings stay linked to their individual plots.'),
    'representative': ('Show one chosen curve per group.',
                       'Compare representative specimens instead of averaging their shapes. Choose each specimen in Settings.'),
    'work_hardening_landmark': ('Differentiate the landmark average.',
                               'Fit the landmark-aligned engineering-stress mean once, then evaluate its work-hardening derivative over supported uniform deformation.'),
    'work_hardening': ('Average specimen work-hardening curves.',
                       'Calculate each specimen’s work-hardening rate, then average on a common true plastic-strain grid.'),
    'work_hardening_comparison': ('Compare two work-hardening averages.',
                                 'Overlay the mean of individual fitted derivatives and the derivative of the fitted landmark mean. Both use the same stress-fitting workflow; averaging happens at different stages.'),
    'work_hardening_representative': ('Differentiate one representative per group.',
                                      'Uses the same specimens as Representative tensile curves, through UTS.'),
    CONSIDERE_REPRESENTATIVE: ('Compare the representative specimens through UTS.',
                            'Uses the same specimens as Representative tensile curves, one per group.'),
    CONSIDERE: ('Compare flow stress and hardening at necking.',
                'Overlay true stress and hardening through UTS, with full, necking-only and inset layouts, plus predicted necking strains.'),
    CONSIDERE_OVERLAY: ('Overlay every eligible specimen on one plot.',
                        'One colour per group, no averages. Each specimen ends at its measured UTS.'),
    CONSIDERE_SPECIMEN: ('Compare individual specimens through UTS.',
                         'One plot per group, using each specimen’s own loading curve and measured UTS.'),
    'ys_vs_el': ('Compare yield strength and failure EL.',
                 'Plot group mean 0.2% yield strength against failure elongation, with optional specimen points and sample SD bars. Choose the mean population in Settings.'),
    'uts_vs_el': ('Compare ultimate strength and failure EL.',
                  'Plot group mean UTS against failure elongation, with optional specimen points and sample SD bars. Choose the mean population in Settings.'),
    'properties_by_group': ('Track group means against names or a variable.',
                            'Plot YS, UTS, EL and measured reduction in area (RA) against sample group names or a numeric custom variable. Add separate plot variants and choose the properties shown in Settings.'),
    'properties_by_specimen': ('Inspect specimen locations, one group per plot.',
                               'Show individual properties as grouped bars with optional trendlines. Choose sample groups and variants in Settings; untested locations remain visible.'),
}


def thumbnail(family):
    """Small inline vectors: a stable visual vocabulary, independent of data."""
    axes = '<path class="tw-sketch-axis" d="M14 8V68H116"/>'
    if family == 'workspace_order':
        axes = ''
        marks = ('<path class="tw-sketch-blue" d="M28 24h56M28 42h42M28 60h56"/>'
                 '<path class="tw-sketch-orange" d="M105 18v48m-7-40 7-8 7 8m-14 32 7 8 7-8"/>'
                 '<g class="tw-sketch-green" fill="currentColor"><circle cx="16" cy="24" r="3"/>'
                 '<circle cx="16" cy="42" r="3"/><circle cx="16" cy="60" r="3"/></g>')
    elif family == 'workspace_colours':
        axes = ''
        marks = ('<path class="tw-sketch-blue" d="M16 15h64l30 27-30 27H16Z"/>'
                 '<circle class="tw-sketch-blue" cx="94" cy="42" r="3"/>'
                 '<path class="tw-sketch-blue" d="M28 28h39"/>'
                 '<rect class="tw-sketch-blue" x="27" y="39" width="12" height="15" rx="3" fill="currentColor"/>'
                 '<rect class="tw-sketch-orange" x="47" y="39" width="12" height="15" rx="3" fill="currentColor"/>'
                 '<rect class="tw-sketch-green" x="67" y="39" width="12" height="15" rx="3" fill="currentColor"/>')
    elif family == 'workspace_variables':
        axes = ''
        marks = ('<path class="tw-sketch-blue" d="M14 12h100v60H14Zm0 18h100m-100 14h100m-100 14h100M48 12v60m33-60v60"/>'
                 '<path class="tw-sketch-orange" stroke-width="5" d="M23 21h16m18 0h15m18 0h15"/>')
    elif family == 'workspace_gauge':
        axes = ''
        marks = ('<path class="tw-sketch-blue" d="M12 26h22q10 0 15 10h30q5-10 15-10h22v32H94q-10 0-15-10H49q-5 10-15 10H12Z"/>'
                 '<path class="tw-sketch-green" d="M49 16v11m30-11v11M49 20h30m-24-4-6 4 6 4m18-8 6 4-6 4"/>'
                 '<path class="tw-sketch-orange" d="M37 65v12m54-12v12M37 72h54m-48-4-6 4 6 4m42-8 6 4-6 4"/>')
    elif family == 'workspace_area':
        axes = ''
        marks = ('<path class="tw-sketch-blue" d="M18 14h92v54H18Z"/>'
                 '<path class="tw-sketch-orange" stroke-dasharray="4 3" d="m42 26 44-5 5 30-44 5Z"/>'
                 '<g class="tw-sketch-green" fill="currentColor"><circle cx="36" cy="20" r="3"/>'
                 '<circle cx="91" cy="15" r="3"/><circle cx="97" cy="57" r="3"/>'
                 '<circle cx="41" cy="62" r="3"/></g>')
    elif family in ('display_static', 'display_interactive'):
        marks = ('<path class="tw-sketch-blue" d="M18 64Q24 27 36 24Q70 12 105 40"/>'
                 '<path class="tw-sketch-orange" stroke-dasharray="4 3" d="M18 64Q30 33 42 30Q75 21 109 49"/>')
        if family == 'display_static':
            marks += '<path class="tw-sketch-axis" d="M7 3H121V77H7Z"/>'
        else:
            marks += ('<path class="tw-sketch-green" fill="currentColor" d="M62 35l3 25 7-8 10 2Z"/>'
                      '<circle class="tw-sketch-orange" cx="102" cy="20" r="8"/>'
                      '<path class="tw-sketch-orange" d="M108 26l9 9M98 20h8m-4-4v8"/>')
    elif family == 'display_both':
        axes = '<path class="tw-sketch-axis" d="M9 11V68H57M70 11V68H119"/>'
        marks = ('<path class="tw-sketch-blue" d="M12 65Q16 23 25 25Q43 19 53 47"/>'
                 '<g class="tw-sketch-blue" opacity=".35"><path d="M73 65Q76 19 85 21Q102 15 115 44"/>'
                 '<path d="M73 65Q79 32 88 32Q105 25 117 54"/></g>'
                 '<path class="tw-sketch-blue" d="M73 65Q77 25 86 27Q104 21 116 49"/>')
    elif family == 'display_mean':
        marks = '<path class="tw-sketch-blue" d="M18 65Q23 29 33 24Q66 9 92 30L108 55"/>'
    elif family == 'display_individuals':
        marks = ('<g class="tw-sketch-blue" opacity=".5"><path d="M18 65Q20 21 31 19Q65 2 91 25L107 49"/>'
                 '<path d="M18 65Q26 38 39 35Q71 22 96 40L111 63"/></g>'
                 '<path class="tw-sketch-blue" stroke-width="3" d="M18 65Q23 29 33 24Q66 9 92 30L108 55"/>')
    elif family == 'detail_yield':
        marks = ('<path class="tw-sketch-blue" d="M18 65L65 24Q79 15 112 15"/>'
                 '<path class="tw-sketch-green" stroke-dasharray="4 3" d="M18 65L80 10"/>'
                 '<path class="tw-sketch-orange" stroke-dasharray="4 3" d="M43 65L99 15"/>'
                 '<circle class="tw-sketch-orange" cx="94" cy="16" r="3"/>')
    elif family == 'detail_failure':
        marks = ('<path class="tw-sketch-blue" d="M18 20Q62 21 81 30L86 61"/>'
                 '<path class="tw-sketch-orange" d="M77 26l8 8m0-8-8 8"/>')
    elif family == 'detail_full':
        marks = ('<path class="tw-sketch-blue" d="M18 65Q23 29 33 24Q66 9 92 30L98 63"/>'
                 '<circle class="tw-sketch-green" cx="33" cy="24" r="3"/>'
                 '<path class="tw-sketch-orange" d="M88 26l8 8m0-8-8 8"/>')
    elif family == 'review_aligned':
        marks = ('<path class="tw-sketch-blue" d="M17 66Q22 26 32 24Q62 2 86 26L107 43"/>'
                 '<path class="tw-sketch-orange" d="M17 66Q26 30 32 24Q62 10 86 26L107 43"/>'
                 '<path class="tw-sketch-green" d="M17 66Q19 25 32 24Q62 6 86 26L107 43"/>'
                 '<g class="tw-sketch-blue"><circle cx="32" cy="24" r="3"/>'
                 '<path d="M103 39l8 8m0-8-8 8"/></g>')
    elif family in CONSIDERE_CHOICES:
        marks = ('<path class="tw-sketch-blue" d="M18 66Q23 34 38 33L103 25"/>'
                 '<path class="tw-sketch-blue" stroke-dasharray="4 3" d="M27 9Q43 19 62 25L103 39"/>'
                 '<path class="tw-sketch-blue" d="M103 20l4 8h-8Z" fill="currentColor"/>')
    elif family.startswith('work_hardening'):
        smooth = '<path class="tw-sketch-blue" d="M20 11C23 42 37 49 56 54S92 60 111 62"/>'
        original = '<path class="tw-sketch-orange" d="M20 11L24 30 28 37 32 34 36 46 41 43 47 51 53 49 60 56 67 54 75 59 83 57 93 62 104 60 112 63"/>'
        marks = smooth if family.endswith('landmark') else original
        if family.endswith('comparison'):
            marks = smooth + '<g stroke-dasharray="4 3">' + original + '</g>'
    elif family in ('ys_vs_el', 'uts_vs_el'):
        marks = '<text x="20" y="18" class="tw-sketch-label">' + ('YS' if family == 'ys_vs_el' else 'UTS') + '</text>'
        for x, y, color in ((37, 34, 'blue'), (64, 44, 'orange'), (96, 29, 'green')):
            marks += (f'<g class="tw-sketch-{color}"><path opacity=".55" d="M{x-12} {y}h24M{x} {y-10}v20"/>'
                      f'<path fill="currentColor" d="M{x} {y-4}l4 4-4 4-4-4Z"/></g>')
        marks += '<text x="102" y="81" class="tw-sketch-label">EL</text>'
    elif family == 'properties_by_group':
        axes += '<path class="tw-sketch-axis" d="M116 8V68"/>'
        marks = ''
        for color, points in (('blue', ((24, 55), (51, 46), (79, 42), (106, 24))),
                              ('orange', ((24, 40), (51, 34), (79, 24), (106, 15))),
                              ('green', ((24, 18), (51, 29), (79, 40), (106, 51)))):
            marks += f'<g class="tw-sketch-{color}"><polyline points="' + ' '.join(f'{x},{y}' for x, y in points) + '"/>'
            marks += ''.join(f'<circle cx="{x}" cy="{y}" r="2.4" fill="currentColor"/>' for x, y in points) + '</g>'
    elif family == 'properties_by_specimen':
        marks = ''
        for x, heights in ((26, (32, 42, 24)), (54, (38, 48, 31)), (82, (30, 40, 22))):
            for offset, color, height in zip((0, 7, 14), ('blue', 'orange', 'green'), heights):
                marks += f'<rect class="tw-sketch-{color}" x="{x+offset}" y="{68-height}" width="5" height="{height}" fill="currentColor" stroke="none"/>'
        marks += '<path class="tw-sketch-orange" stroke-dasharray="3 3" d="M22 30Q65 4 114 39"/>'
    else:
        mean = '<path class="tw-sketch-blue" d="M17 66C20 36 23 27 32 24C50 14 73 16 88 28L107 43"/>'
        alternate = '<path class="tw-sketch-orange" d="M17 66C21 36 24 30 34 27C55 17 76 20 92 35L112 48"/>'
        if family == 'comparison':
            marks = mean + '<g stroke-dasharray="4 3">' + alternate + '</g>'
        elif family in ('representative', 'review_measured'):
            marks = mean + alternate + '<path class="tw-sketch-green" d="M17 66C21 40 26 32 38 31C62 25 89 34 104 55"/>'
        else:
            marks = ('<g opacity=".2">' + alternate +
                     '<path class="tw-sketch-blue" d="M17 66C20 30 22 23 31 20C48 10 76 13 90 24L111 40"/></g>' + mean)
            if family == 'landmark':
                marks += ('<g class="tw-sketch-blue"><circle cx="32" cy="24" r="3" fill="var(--tw-panel-bg,white)"/>'
                          '<path d="M62 13l4 7h-8Z" fill="var(--tw-panel-bg,white)"/>'
                          '<path d="M103 39l8 8m0-8-8 8"/></g>')
    return ('<svg class="tw-plot-sketch" viewBox="0 0 128 84" aria-hidden="true" focusable="false" '
            'xmlns="http://www.w3.org/2000/svg"><g fill="none" stroke="currentColor" stroke-width="2" '
            'stroke-linecap="round" stroke-linejoin="round">' + axes + marks + '</g></svg>')


def _thumbnail_uri(family):
    svg = thumbnail(family).replace('<g fill=', '<style>.tw-sketch-axis{color:#8394a6;stroke-width:1}'
        '.tw-sketch-blue{color:#4295cf}.tw-sketch-orange{color:#db963e}'
        '.tw-sketch-green{color:#24ad8c}</style><g fill=', 1)
    return 'data:image/svg+xml;base64,' + b64encode(svg.encode()).decode()


def compact_button_css(scope, family):
    """Reuse the illustrated artwork at the ordinary toolbar button size."""
    return (f'<style>.{scope}.jupyter-button {{background-image:url("{_thumbnail_uri(family)}");'
            'background-repeat:no-repeat;background-position:6px center;'
            'background-size:32px 24px;padding-left:44px;}</style>')


def review_selector_css(scope='tw-group-view-switch', families=('review_measured', 'review_aligned')):
    """Illustrate native toggle buttons without replacing their keyboard handling."""
    css = (f'.{scope} .jupyter-button {{min-height:60px;width:auto !important;flex:1 1 auto;margin:0;'
           'padding:8px 12px 8px 74px;background-position:6px center;background-repeat:no-repeat;'
           'background-size:62px 44px;white-space:normal;}'
           f'.{scope}>div {{display:flex;flex-wrap:wrap;gap:6px;}}'
           f'.{scope} {{height:auto;min-height:66px;max-width:100%;width:auto;}}')
    for index, family in enumerate(families, 1):
        css += f'.{scope} .jupyter-button:nth-child({index}) {{background-image:url("{_thumbnail_uri(family)}");}}'
    return '<style>' + css + '</style>'


class PlotPicker:
    def __init__(self, w, boxes, settings, on_settings_open=None, on_settings_close=None):
        self.boxes, self.settings, self.cards = boxes, settings, {}
        self.on_settings_open = on_settings_open
        self.on_settings_close = on_settings_close
        self.status = w.HTML()
        self.clicks = CardClicks(layout=w.Layout(display='none'))
        self.popup = SettingsPopup(w, on_close=self._settings_closed, width='960px')
        self.settings_title, self.settings_close = self.popup.title, self.popup.done
        self.settings_close.tooltip = 'Close settings. Automatic updates run in the background; when paused, closing starts one update.'
        self.settings_body, self.settings_overlay = self.popup.body, self.popup.overlay
        self.settings_buttons = {}
        self._settings_family = None
        sections = [self.clicks]
        for heading, families in SECTIONS:
            cards = []
            for family in families:
                if family in CONSIDERE_CHOICES and family != CONSIDERE:
                    continue
                _, help_text = DESCRIPTIONS[family]
                checkbox = boxes[family]
                grouped = family == CONSIDERE
                choices = CONSIDERE_CHOICES if grouped else (family,)
                controls = [w.HTML('<b>Considère criterion</b>', layout=w.Layout(margin='0'))] if grouped else []
                for choice in choices:
                    box = boxes[choice]
                    box.tooltip = DESCRIPTIONS[choice][1]
                    box.add_class('tw-plot-choice')
                    if grouped:
                        box.description = {CONSIDERE: 'Group average', CONSIDERE_SPECIMEN: SPECIMEN_LABEL,
                                           CONSIDERE_REPRESENTATIVE: 'Representative',
                                           CONSIDERE_OVERLAY: OVERLAY_LABEL}[choice]
                    controls.append(box)
                sketch = w.HTML('<div title="' + escape(help_text, quote=True) + '">' + thumbnail(family) + '</div>', layout=w.Layout(width='112px', flex='0 0 112px', margin='0'))
                heading_row = w.HBox([sketch, w.VBox(controls,
                    layout=w.Layout(min_width='0', flex='1 1 0'))],
                    layout=w.Layout(width='100%', min_width='0', align_items='center', grid_gap='12px'))
                settings[family].add_class('tw-plot-card-settings')
                name = 'Considère criterion' if grouped else checkbox.description
                settings_button = w.Button(description='Settings', icon='cog', tooltip='Open settings for ' + name,
                                           layout=w.Layout(width='auto', align_self='flex-end'))
                settings_button.add_class('tw-plot-settings-button')
                settings_button.on_click(lambda _, key=family: self.open_settings(key))
                card = w.VBox([heading_row, settings_button], layout=w.Layout(
                    min_width='0', width='100%', height='100%', justify_content='space-between'))
                card.add_class('tw-plot-card')
                if grouped:
                    card.add_class('tw-plot-card-multiple')
                for choice in choices:
                    self.cards[choice] = card
                    self.settings_buttons[choice] = settings_button
                    boxes[choice].observe(lambda change, key=choice: self._selected(key), names='value')
                cards.append(card)
            # Every section uses the same column widths, including empty slots.
            # Cap at four columns, reducing the count below 350 px per card.
            grid = w.GridBox(cards, layout=w.Layout(width='100%', min_width='0', grid_gap='12px',
                grid_template_columns='repeat(auto-fill, minmax(min(100%, max(350px, calc((100% - 36px) / 4))), 1fr))',
                align_items='stretch'))
            sections.extend([w.HTML('<h4 class="tw-plot-section-title">' + escape(heading) + '</h4>'), grid])
        self.ui = w.VBox([*sections, self.status, self.popup.ui], layout=w.Layout(width='100%', min_width='0'))
        self.ui.add_class('tw-plot-picker')
        for family in self.cards:
            self._selected(family)

    def _selected(self, family):
        card = self.cards[family]
        grouped = family in CONSIDERE_CHOICES
        choices = CONSIDERE_CHOICES if grouped else (family,)
        selected = any(self.boxes[key].value for key in choices)
        (card.add_class if selected else card.remove_class)('tw-plot-selected')
        if not selected:
            self.settings[family].selected_index = 0 if grouped else None
            if self._settings_family in choices:
                self.close_settings()
        self.settings_buttons[family].disabled = not selected
        count = sum(box.value for box in self.boxes.values())
        self.status.value = (f'<span class="tw-plot-count">{count} plot type' + ('s' if count != 1 else '') +
                             ' selected</span>' + help_html('Selecting plots',
                             'Click a card to select or deselect it. Use its Settings gear to customise that plot. '
                             'Plots update automatically; related plots share averaging and axis settings.', compact=True))

    def open_settings(self, family):
        grouped = family in CONSIDERE_CHOICES
        if not self.boxes[family].value:
            selected = next((key for key in CONSIDERE_CHOICES if self.boxes[key].value), None) if grouped else None
            if selected is None:
                return
            family = selected
        self._settings_family = family
        if self.on_settings_open:
            self.on_settings_open(family)
        settings = self.settings[family]
        if grouped:
            self.popup.open('Considère criterion', [settings], height='min(640px, 88vh)')
        else:
            self.popup.open(self.boxes[family].description, settings.children)

    def close_settings(self):
        self.popup.close()

    @property
    def settings_open(self):
        return self._settings_family is not None

    def _settings_closed(self):
        was_open = self.settings_open
        self._settings_family = None
        if was_open and self.on_settings_close:
            self.on_settings_close()
