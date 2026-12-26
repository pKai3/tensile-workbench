"""Standalone, persistent multi-plot Tensile Workbench.

Importing this module does not read data or write outputs. Launch with the
companion notebook. Export is a separate, explicit button action.
"""

from collections import OrderedDict
import csv
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from datetime import datetime
from html import escape
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from time import perf_counter
from workbench_project import ProjectStore, ProjectConflict, validate_project
from tensile_plot_view import DualPlotView, GroupCheckboxes
from tensile_considere import (FAMILY as CONSIDERE, SPECIMEN_FAMILY as CONSIDERE_SPECIMEN,
    REPRESENTATIVE_FAMILY as CONSIDERE_REPRESENTATIVE, OVERLAY_FAMILY as CONSIDERE_OVERLAY, SPECIMEN_LABEL, OVERLAY_LABEL, prepeak_specimen_curve, FAMILIES as CONSIDERE_FAMILIES, LAYOUTS as CONSIDERE_LAYOUTS, LAYOUT_LABELS as CONSIDERE_LABELS, NECKING_DEFAULTS, metric_columns as considere_columns, render_considere, selected_layouts, specimen_models, automatic_necking_window, window_y_limits)
from tensile_plot_picker import PlotPicker, PLOT_OUTPUT_ORDER, gallery_location, review_selector_css, compact_button_css
from tensile_popup import SettingsPopup
from tensile_help import help_html, help_widget, control_row, notice_widget, HelpTooltips
from tensile_move_review import MoveReview
from tensile_overrides import clear_disabled
from tensile_override_view import SavedOverridesView
from tensile_activity import BusyOverlay, busy
from tensile_cache import BoundedCache
from tensile_instron import InstronSummaries
from tensile_tables import property_tables, PropertyTablesView, specimen_review_mask
from tensile_properties import specimen_calculation, specimen_uts
from tensile_fracture import (endpoint_available, validate_failure_override, manual_failure_endpoint,
                              automatic_fracture_endpoint, fracture_curve)
from tensile_gauge import gauge_record, group_policy, group_basis_label, migrate_group_gauges, validate_group_policy
from tensile_exports import export_results, export_curves
from tensile_group_plot import GROUP_FAMILY, GROUP_DEFAULTS, ordered_groups, render_group_properties, validate_group_display
from tensile_group_appearance import GroupAppearanceEditor
from tensile_specimen_plot import render_specimen_properties, specimen_sort_key, specimen_number
from tensile_variables import GroupVariablesView, variable_label, property_chart_title, validate_variables, variable_usage
from tensile_property_variants import (PropertyVariantsView, VARIANTS_KEY, TITLE_KEY,
    SPECIMEN_FAMILY, SPECIMEN_VARIANTS_KEY, split_property_charts)
from tensile_specimen_charts import SpecimenChartsView
from tensile_locations import (LOCATION, SPECIMEN_COUNT, REQUIRED_VARIABLES,
    ensure_required_variables, reconcile_specimen_counts)
from tensile_order import sort_group_frame, validate_group_order
from tensile_colors import (DEFAULT_PALETTE, PALETTE_OPTIONS, COLOR_SLOTS, group_color_map,
    palette_colors, palette_preview, reconcile_color_slots, validate_color_slots, validate_palette)
from tensile_fit import fit_policy, validate_override, validate_threshold
from tensile_selection import (is_included, selection_state, migrate_specimen_selections,
                               specimen_id, SAMPLE_GROUP_PREFIX, SAMPLE_ID_PREFIX,
                               DATA_MODES, record_mode, property_allowed, curve_allowed, validate_data_mode)
from tensile_startup import sample_data_settings, save_sample_data_visibility, resolve_folder
import hashlib
import io
import json
import platform
import re
import uuid

NEW_GRAPH_ACTION = '__create_new_graph__'


def upgrade_legacy_demo_graph(project, data_dir, sample_data_dir):
    """Upgrade only the shipped demo analysis; never reinterpret personal groups."""
    project = deepcopy(project)
    demo_names = {'Demo_Ductile', 'Demo_Balanced', 'Demo_Strong'}
    for graph in project['graphs']:
        groups = graph['settings']['groups']
        if graph['id'] != 'demo-comparison' or not groups or not set(groups) <= demo_names:
            continue
        if any((data_dir / group).is_dir() for group in groups) and data_dir != sample_data_dir:
            continue  # An actual research group always keeps its own identity.
        rename = {group: SAMPLE_GROUP_PREFIX + group for group in groups}
        graph['settings']['groups'] = [rename[group] for group in groups]
        if 'group_order' in graph['settings']:
            graph['settings']['group_order'] = [rename.get(group, group) for group in graph['settings']['group_order']]
        if COLOR_SLOTS in graph['settings']:
            graph['settings'][COLOR_SLOTS] = {rename.get(group, group): slot
                                            for group, slot in graph['settings'][COLOR_SLOTS].items()}
        for variable in project.get('group_variables', {}).values():
            variable['values'] = {rename.get(k, k): v for k, v in variable.get('values', {}).items()}
            if 'minimums' in variable:
                variable['minimums'] = {rename.get(k, k): v for k, v in variable['minimums'].items()}
        for settings in [graph['settings'], *(v['settings'] for key in (VARIANTS_KEY, SPECIMEN_VARIANTS_KEY)
                                              for v in graph['settings'].get(key, []))]:
            if 'properties_by_group_labels' in settings:
                settings['properties_by_group_labels'] = {rename.get(k, k): v for k, v in settings['properties_by_group_labels'].items()}
            if settings.get('properties_by_specimen_groups') is not None:
                settings['properties_by_specimen_groups'] = [rename.get(g, g) for g in settings['properties_by_specimen_groups']]
        for key in ('name_overrides', 'nickname_overrides', 'color_overrides', 'youngs_modulus_overrides', 'representative_overrides', 'gauge_reconstruction'):
            if key in graph['definition']:
                graph['definition'][key] = {rename.get(k, k): v for k, v in graph['definition'][key].items()}
        exclusions = graph['definition'].get('specimen_exclusions')
        if exclusions is not None:
            graph['definition']['specimen_exclusions'] = {
                SAMPLE_ID_PREFIX + k if k.split('/')[0] in rename else k: v for k, v in exclusions.items()}
        for mapping in (project.get('specimen_exclusions', {}), project.get('specimen_data_modes', {}),
                        graph['definition'].get('specimen_inclusion_overrides', {}),
                        *(v.get('values', {}) for v in project.get('specimen_variables', {}).values())):
            for ident in list(mapping):
                if ident.split('/')[0] in rename:
                    mapping[SAMPLE_ID_PREFIX + ident] = mapping.pop(ident)
        for group, replacement in rename.items():
            if group in project.get('display_names', {}):
                project['display_names'][replacement] = project['display_names'][group]
    return project


def _export_run_id():
    return datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '_' + uuid.uuid4().hex[:6]


def graph_menu_options(graphs):
    """Keep saved order, distinguish unnamed drafts, and put creation last."""
    named, drafts = [], []
    for graph in graphs:
        # Recognise legacy draft names without rewriting saved names or IDs.
        match = re.fullmatch(r'New (?:graph|analysis)( \d+)?', graph['name'], re.IGNORECASE)
        if match and not graph['settings'].get('groups'):
            drafts.append(('Untitled analysis' + (match.group(1) or '') + ' (draft)', graph['id']))
        else:
            named.append((graph['name'], graph['id']))
    return named + drafts + [('＋ Create new analysis…', NEW_GRAPH_ACTION)]


FAMILIES = [
    ("Landmark-derived work hardening", "work_hardening_landmark"),
    ("Mean specimen work hardening", "work_hardening"),
    ("Compare work-hardening averages", "work_hardening_comparison"),
    ("Considère criterion", CONSIDERE),
    (SPECIMEN_LABEL, CONSIDERE_SPECIMEN),
    (OVERLAY_LABEL, CONSIDERE_OVERLAY),
    ("Representative work hardening", "work_hardening_representative"),
    ("Representative Considère", CONSIDERE_REPRESENTATIVE),
    ("Landmark tensile average", "landmark"),
    ("Pointwise tensile average", "pointwise"),
    ("Compare both tensile averages", "comparison"),
    ("Representative tensile curves", "representative"),
    ("0.2% YS vs elongation", "ys_vs_el"),
    ("UTS vs elongation", "uts_vs_el"),
    ("YS & UTS & EL & RA by sample group & custom variable", GROUP_FAMILY),
    ("YS & UTS & EL & RA by specimen", SPECIMEN_FAMILY),
]

INDIVIDUAL_PLOT_FAMILIES = ('landmark', 'work_hardening_landmark')
INDIVIDUAL_PLOT_OPTIONS = (
    ('Follow Plot views', 'default'), ('Groups only', 'groups'),
    ('With specimens', 'individuals'), ('Both versions', 'both'),
)
INDIVIDUAL_PLOT_VARIANTS = {'groups': (False,), 'individuals': (True,), 'both': (False, True)}
INDIVIDUAL_PLOT_DEFAULTS = {f'{family}_specimen_display': 'default' for family in INDIVIDUAL_PLOT_FAMILIES}
PLOT_DISPLAY_DEFAULTS = {**INDIVIDUAL_PLOT_DEFAULTS, 'landmark_wh_log_y': False,
                         'considere_specimen_context': 'off', 'considere_log_y': False,
                         'considere_uts_bars': False, 'landmark_wh_uts_bars': False}

PROPERTY_FAMILIES = ('ys_vs_el', 'uts_vs_el')
PROPERTY_DEFAULTS = {'property_error_bars': True,
                     **{family + '_mean_population': 'independent' for family in PROPERTY_FAMILIES},
                     **{family + suffix: None for family in PROPERTY_FAMILIES
                        for suffix in ('_xlim', '_ylim')}}
AXIS_DEFAULTS = {'tensile_xlim': [0, 30], 'tensile_ylim': [0, 1000],
                 'properties_by_group_xlim': [0, 100],
                 'properties_by_group_ylim': [0, 1000], 'properties_by_group_el_ylim': [0, 30],
                 'wh_xlim': [0, 7], 'wh_ylim': [0, 4500],
                 'considere_overview_ylim': [0, 5000], 'considere_necking_ylim': [500, 2500],
                 **{family + suffix: limits for family in PROPERTY_FAMILIES
                    for suffix, limits in (('_xlim', [0, 30]), ('_ylim', [0, 1000]))}}

# These settings change the viewer, not the calculations or figure contents.
VIEW_ONLY_SETTINGS = ('columns', 'plot_width', 'renderer', 'live_update', 'export_tables', 'gallery_alignment', 'gallery_sizing')


class PreviewSession:
    """Headless calculation layer, also usable without Jupyter widgets."""

    def __init__(self, project_dir=None, project=None, data_dir=None, output_dir=None, sources=None):
        self.project_dir = Path(project_dir or Path(__file__).parent).expanduser().resolve()
        self._output_override = output_dir
        engine_path = self.project_dir / "tensile_core.py"
        if not engine_path.is_file():
            raise FileNotFoundError(f"The standalone calculation library is missing: {engine_path}")
        spec = spec_from_file_location("_tensile_preview_" + uuid.uuid4().hex, engine_path)
        self.engine = module_from_spec(spec)
        spec.loader.exec_module(self.engine)
        self.engine_path = engine_path
        self.engine_sha256 = hashlib.sha256(engine_path.read_bytes()).hexdigest()
        self.project = deepcopy(project) if project is not None else json.loads((self.project_dir / "tensile_workbench_defaults.json").read_text())
        validate_project(self.project)
        configured = Path(data_dir or self.project.get("data_directory", "data")).expanduser()
        self.data_dir = (configured if configured.is_absolute() else self.project_dir / configured).resolve()
        from tensile_sources import default_source, resolve_sources
        self._explicit_sources = sources is not None
        self.sources = resolve_sources(sources if sources is not None else [default_source(self.data_dir)], self.project_dir,
                                       output=self.output_root())
        sample_settings = sample_data_settings(self.project_dir)
        self.sample_data_dir = resolve_folder(sample_settings['sample_data_directory'], self.project_dir)
        self.show_sample_data = sample_settings['show_sample_data']
        self.set_project(self.project)
        self._records = {}
        self._models = BoundedCache(96*1024**2, 8)
        self._previews = BoundedCache(128*1024**2, 12)
        self.reload_data()

    def reload_data(self, *, preserve_groups=(), sample_visibility_only=False):
        self.data_generation = uuid.uuid4().hex
        if not sample_visibility_only and not self.data_dir.is_dir() and not self._explicit_sources:
            raise FileNotFoundError(f"Tensile data directory not found: {self.data_dir}")
        # This is the existing script's scoped data-folder discovery, not a
        # search of the user's home or thesis directories.
        # Relative paths keep groups in different organisational folders separate.
        # Preserve the reserved bundled-data namespace used by saved definitions.
        from tensile_sources import prefix
        research, roots, directories, owners, issues = {}, {}, {}, {}, []
        namespaces = {}
        if sample_visibility_only:
            # Revealing bundled examples is not a reload of experimental data.
            # Reuse its inventory and results, including temporarily offline roots.
            research = {g: paths for g, paths in self.files.items() if not g.startswith(SAMPLE_GROUP_PREFIX)}
            roots = {g: self.source_roots[g] for g in research}
            directories = {g: self.source_directories[g] for g in research}
            owners = {g: self.group_sources[g] for g in research}
            namespaces = {g: self.source_prefixes[g] for g in research}
            issues = list(self._research_discovery_issues)
            preserve_groups = set(research)
        for source in (() if sample_visibility_only else self.sources):
            root = Path(source['path'])
            if not root.is_dir():
                issues.append(f'{source["name"]}: source folder unavailable. Saved work is retained; reconnect it in Projects.')
                continue
            found = self.engine.find_sample_groups(root) if root != self.sample_data_dir else {}
            issues.extend(getattr(found, 'warnings', []))
            for relative, paths in found.items():
                group = prefix(source) + relative
                if group in research:
                    raise ValueError(f'Project group name collision: {group}. Give the added project another name.')
                research[group], roots[group], directories[group] = paths, root, root / relative
                owners[group] = source['id']
                namespaces[group] = prefix(source)
        if any(group.startswith(SAMPLE_GROUP_PREFIX) for group in research):
            raise ValueError('The group prefix "Sample data / " is reserved for bundled examples. '
                             'Rename that organisational folder (remove its trailing space).')
        samples = (self.engine.find_sample_groups(self.sample_data_dir)
                   if self.show_sample_data and self.sample_data_dir.is_dir() else {})
        files = {**research, **{SAMPLE_GROUP_PREFIX + group: paths for group, paths in samples.items()}}
        roots.update({SAMPLE_GROUP_PREFIX + group: self.sample_data_dir for group in samples})
        directories.update({SAMPLE_GROUP_PREFIX + group: self.sample_data_dir / group for group in samples})
        instron = InstronSummaries(self.data_dir, directories)
        # Finish discovery before replacing a usable catalogue. An interrupted
        # network read must not leave half the session pointing at new sources.
        counts = {g: self.imported_counts[g] for g in research} if sample_visibility_only else {}
        counts.update({group: len({row['_export_test_key'] for row in instron.catalogue(group, paths,
            self.engine.STRAIN_COLS, self.engine.STRESS_COLS + self.engine.FORCE_COLS)})
            for group, paths in files.items() if group not in counts})
        project = reconcile_specimen_counts(self.project, counts)
        self.files, self.source_roots = files, roots
        self.source_prefixes = namespaces
        self.source_directories = directories
        self.group_sources = owners
        self._research_discovery_issues = issues
        self.discovery_issues = issues + list(getattr(samples, 'warnings', []))
        preserved = set(preserve_groups) & set(files)
        self.import_issues = {g: rows for g, rows in getattr(self, 'import_issues', {}).items() if g in preserved}
        if preserved:
            self._invalidate_groups(set(self._records) - preserved)
            self._records = {g: records for g, records in self._records.items() if g in preserved}
        else:
            self._records.clear()
            self._models.clear()
            self._previews.clear()
            self._property_frames = BoundedCache(32*1024**2, 8)
        self.instron = instron
        # Inventory only: no numerical curves, fits or fracture detection. Count
        # all imported specimens, including globally/partially excluded ones.
        self.imported_counts = counts
        identity_files = ({g: self.identity_files[g] for g in research} if sample_visibility_only else {})
        identity_files.update({group: [Path(row['source_file']) for row in instron.catalogue(
            group, paths, self.engine.STRAIN_COLS, self.engine.STRESS_COLS + self.engine.FORCE_COLS)]
            for group, paths in files.items() if group not in identity_files})
        non_specimen_ids = ({ident for ident in self.non_specimen_ids if not ident.startswith(SAMPLE_ID_PREFIX)}
                            if sample_visibility_only else set())
        non_specimen_ids.update(self.source_id(group, path) for group, paths in files.items()
                               if not sample_visibility_only or group not in research
                               for path in set(paths) - set(identity_files[group]) if instron.read(path))
        self.identity_files, self.non_specimen_ids = identity_files, non_specimen_ids
        self.project = project
        # Stable allocation order, independent of the display order. Unselected
        # groups never reserve a colour; bundled samples come after research.
        self.color_order = [*sorted(research), *sorted(set(files) - set(research))]

    def color_slots(self, state):
        selected = set(self.visible_groups(state['groups']))
        groups = [group for group in self.color_order if group in selected]
        swatches = palette_colors(state.get('color_palette', DEFAULT_PALETTE),
                                  self.engine.plt.rcParams['axes.prop_cycle'].by_key()['color'])
        return reconcile_color_slots(groups, state.get(COLOR_SLOTS, {}), len(swatches))

    def color_map(self, state, spec):
        slots = self.color_slots(state)
        return group_color_map(slots, state.get('color_palette', DEFAULT_PALETTE),
            spec.get('color_overrides', {}), slots=slots,
            classic_colors=self.engine.plt.rcParams['axes.prop_cycle'].by_key()['color'])

    def hidden_sample_group(self, group):
        return group.startswith(SAMPLE_GROUP_PREFIX) and not self.show_sample_data

    def visible_groups(self, groups):
        return [group for group in groups if not self.hidden_sample_group(group)]

    def set_project(self, project):
        from tensile_settings import uts_processing
        previous_project = self.project
        previous_policy = fit_policy(self.project)
        previous_selections = self.selection_signature()
        project = split_property_charts(ensure_required_variables(
            migrate_specimen_selections(migrate_group_gauges(project))))
        if hasattr(self, 'imported_counts'):
            project = reconcile_specimen_counts(project, self.imported_counts)
        self.project = deepcopy(project)
        self.graphs = [{**g["definition"], "name": g["name"]} for g in project["graphs"]]
        self.engine.NAME_LOOKUP = deepcopy(project.get("display_names", {}))
        policy = fit_policy(project)
        if hasattr(self, '_records'):
            affected = set()
            threshold_changed = previous_policy['yield_r2_warning'] != policy['yield_r2_warning']
            for group, records in self._records.items():
                uts_changed = uts_processing(previous_project, group) != uts_processing(project, group)
                if not uts_changed and previous_policy == policy:
                    continue
                for record in records:
                    ident = specimen_id(record)
                    if uts_changed or threshold_changed or any(previous_policy[key].get(ident) != policy[key].get(ident)
                            for key in ('specimen_fit_overrides', 'specimen_failure_overrides')):
                        self._bind_fit_context(record, group)
                        record.pop('_property_cache', None)
                        affected.add(group)
            self._invalidate_groups(affected)
        if previous_selections != self.selection_signature() and hasattr(self, '_records'):
            self._property_frames.clear()
            self._models.clear()
            self._previews.clear()

    def _invalidate_groups(self, groups):
        """Drop derived results that use changed groups; retain unrelated work."""
        for cache in (self._property_frames, self._models, self._previews):
            for key in list(cache):
                try:
                    scope = json.loads(key)
                    scope = scope[0] if isinstance(scope, list) else scope
                    touched = set(scope['groups']) & groups
                except (ValueError, TypeError, KeyError, IndexError):
                    touched = True  # Unknown/legacy cache entry: rebuild safely.
                if touched:
                    del cache[key]

    def _bind_fit_context(self, record, group):
        record['_uts_processing'] = self.uts_settings(group)
        record['_fit_override'] = deepcopy(self.project.get('specimen_fit_overrides', {}).get(specimen_id(record)))
        record['_failure_override'] = deepcopy(self.project.get('specimen_failure_overrides', {}).get(specimen_id(record)))
        record['_fit_r2_threshold'] = self.project.get('yield_r2_warning', .98)

    def _group_specimen_ids(self, groups):
        return {self.source_id(group, source)
                for group in groups for source in self.files.get(group, [])}

    def source_id(self, group, path):
        namespace = SAMPLE_ID_PREFIX if group.startswith(SAMPLE_GROUP_PREFIX) else self.source_prefixes.get(group, '')
        return namespace + Path(path).relative_to(self.source_roots[group]).as_posix()

    def source_path(self, ident):
        """Resolve saved identities only inside configured sources; missing sources stay missing."""
        from tensile_sources import prefix
        for source in sorted(self.sources, key=lambda s: len(prefix(s)), reverse=True):
            namespace = prefix(source)
            if namespace and not ident.startswith(namespace):
                continue
            root = Path(source['path'])
            target = (root / ident[len(namespace):]).resolve()
            if target.is_relative_to(root):
                return target
        return None

    def source_available(self, ident):
        """An offline source is not evidence that its specimens were moved."""
        from tensile_sources import prefix
        for source in sorted(self.sources, key=lambda s: len(prefix(s)), reverse=True):
            namespace = prefix(source)
            if not namespace or ident.startswith(namespace):
                return Path(source['path']).is_dir()
        return False

    def fit_signature(self, groups=None):
        from tensile_settings import UTS_GROUP_OVERRIDES
        from tensile_uts import UTS_METHOD
        policy = {**fit_policy(self.project), 'stress_fit_method': UTS_METHOD}
        if groups is None:
            policy['uts_processing'] = self.uts_settings()
            policy[UTS_GROUP_OVERRIDES] = self.project.get(UTS_GROUP_OVERRIDES, {})
        else:
            policy['uts_processing_by_group'] = {g: self.uts_settings(g) for g in groups}
            ids = self._group_specimen_ids(groups)
            policy = {**policy, **{key: {ident: value for ident, value in policy[key].items() if ident in ids}
                      for key in ('specimen_fit_overrides', 'specimen_failure_overrides')}}
        return json.dumps(policy, sort_keys=True)

    def selection_signature(self, groups=None, spec=None):
        if groups is not None:
            ids = self._group_specimen_ids(groups)
            return json.dumps([{ident: value for ident, value in mapping.items() if ident in ids}
                for mapping in (self.project.get('specimen_exclusions', {}),
                                self.project.get('specimen_data_modes', {}),
                                self.project.get('data_move_tracking', {}).get('review', {}),
                                (spec or {}).get('specimen_inclusion_overrides', {}),
                                (spec or {}).get('specimen_exclusions', {}))], sort_keys=True)
        return json.dumps([self.project.get('specimen_exclusions', {}),
            self.project.get('specimen_data_modes', {}),
            self.project.get('data_move_tracking', {}).get('review', {}),
            {g['id']: g['definition'].get('specimen_inclusion_overrides', {})
             for g in self.project['graphs']}], sort_keys=True)

    def selection_provenance(self, state, spec):
        ids = {specimen_id(r) for group in self.visible_groups(state['groups']) for r in self._load(group)}
        return {'global_exclusions': {k: v for k, v in self.project.get('specimen_exclusions', {}).items() if k in ids},
                'global_data_modes': {k: v for k, v in self.project.get('specimen_data_modes', {}).items() if k in ids},
                'graph_overrides': {k: v for k, v in spec.get('specimen_inclusion_overrides', {}).items() if k in ids}}

    def fit_provenance(self, state):
        ids = {specimen_id(r) for group in self.visible_groups(state['groups']) for r in self._load(group)}
        from tensile_settings import UTS_GROUP_OVERRIDES
        from tensile_uts import UTS_METHOD
        return {'yield_r2_warning': self.project.get('yield_r2_warning', .98),
                'stress_fit_method': UTS_METHOD,
                'uts_processing': self.uts_settings(),
                UTS_GROUP_OVERRIDES: {g: self.uts_settings(g) for g in self.project.get(UTS_GROUP_OVERRIDES, {})
                                      if g in self.visible_groups(state['groups'])},
                'specimen_fit_overrides': {k: v for k, v in self.project.get('specimen_fit_overrides', {}).items() if k in ids},
                'specimen_fit_history': [event for event in self.project.get('specimen_fit_history', []) if event['specimen_id'] in ids],
                'specimen_failure_overrides': {k: v for k, v in self.project.get('specimen_failure_overrides', {}).items() if k in ids},
                'specimen_failure_history': [event for event in self.project.get('specimen_failure_history', []) if event['specimen_id'] in ids]}

    def output_root(self, groups=None):
        """Local folder choice overrides the analysis template without changing it."""
        from tensile_startup import resolve_folder
        configured = self._output_override if self._output_override is not None else self.project.get('output_directory', './output')
        owners = {self.group_sources.get(group) for group in groups or []}
        if len(owners) == 1 and None not in owners:
            source = next((s for s in self.sources if s['id'] in owners), None)
            if source and source.get('output'):
                configured = source['output']
        return resolve_folder(configured, self.project_dir)

    def uts_settings(self, group=None):
        from tensile_settings import uts_processing
        return uts_processing(self.project, group)

    def defaults(self, graph_index=0):
        result = deepcopy(self.project["graphs"][graph_index]["settings"])
        result.pop('poly_order', None)
        for key, value in {**PROPERTY_DEFAULTS, **GROUP_DEFAULTS, **NECKING_DEFAULTS, **PLOT_DISPLAY_DEFAULTS}.items():
            result.setdefault(key, deepcopy(value))
        result.setdefault("considere_min_true_strain", 0.0)
        result.setdefault("considere_max_true_strain", 0.0)
        result["considere_layouts"] = selected_layouts(result)
        result["graph_index"] = graph_index
        result["family"] = result["families"][0] if result["families"] else "landmark"
        return result

    def _load(self, group):
        if group not in self._records:
            if group not in self.files:
                raise ValueError(f"Unknown group: {group}")
            records = []
            issues = []
            from tensile_units import CurveImportError
            catalogue = {Path(item['source_file']): item for item in self.instron.catalogue(group, self.files[group],
                self.engine.STRAIN_COLS, self.engine.STRESS_COLS + self.engine.FORCE_COLS)}
            for source in self.files[group]:
                reason = 'No usable engineering stress/strain measurements; check the column headings, units and numbers.'
                try:
                    result = self.engine.load_and_prepare_curve(source, return_metadata=True, strict=True)
                except (CurveImportError, OSError, UnicodeError) as error:
                    result, reason = None, str(error)
                if result is None:
                    if source in catalogue or not self.instron.read(source):
                        issues.append({'Group': group, 'File': source.name, 'Source File': str(source),
                                       'Status': 'Import failed', 'Reason': reason})
                    continue
                strain, stress, acquisition, indices = result
                records.append({
                    "sample": source.stem, "source_file": str(source),
                    "specimen_id": self.source_id(group, source),
                    "strain_pct": strain, "stress_mpa": stress,
                    "raw_strain_pct": strain, "raw_stress_mpa": stress,
                    "_acquisition": acquisition, "_measurement_indices": indices,
                    "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                    "_export_test_key": catalogue.get(source, {}).get('_export_test_key', (str(source),)),
                })
            for record in records:
                # Operator/location label is not the Instron export-row suffix.
                # Preserve sample/source IDs for matching, settings and audit.
                reference = self.instron.match(group, record)
                record['specimen_label'] = reference['label'] if reference.get('identity_verified') else ''
                record['_identity_verified'] = reference.get('identity_verified', False)
                self._bind_fit_context(record, group)
                properties = self.engine.specimen_properties(record)
                record['failure_elongation_pct'] = properties['Failure elongation (%)']
            # Neither identical content nor two curves claiming one summary row
            # may silently count twice. The existing exclusion controls resolve
            # the conflict by leaving at most one candidate included.
            identities = {}
            for record in records:
                reference = self.instron.match(group, record)
                keys = [('content', record['source_sha256']), ('export', record['_export_test_key'])]
                if reference.get('source') and reference.get('index') is not None:
                    keys.append(('row', reference['source'], reference['index']))
                for identity in keys:
                    identities.setdefault(identity, []).append(record)
            # Connected components: A==B by contents and B==C by assigned row
            # means A and C cannot evade quarantine by excluding only B.
            components = {specimen_id(r): {specimen_id(r)} for r in records}
            for candidates in identities.values():
                merged = set().union(*(components[specimen_id(r)] for r in candidates))
                for ident in merged:
                    components[ident] = merged
            for record in records:
                component = components[specimen_id(record)]
                if len(component) > 1:
                    record['_duplicate_ids'] = sorted(component)
            self._records[group] = records
            self.import_issues[group] = issues
        return self._records[group]

    def included_records(self, groups, spec):
        """The single selection gate for every plot family and average export."""
        return {group: selected for group in self.visible_groups(groups)
                if (selected := [self.selected_record(row, spec) for row in self._load(group)
                                 if is_included(row, spec, self.project)])}

    def selected_record(self, row, spec):
        selection = selection_state(row, spec, self.project)
        return {**row, '_data_mode': selection['mode'], '_selection': selection}

    def group_review_records(self, group, spec):
        fractions = spec.get('landmark_yield_fit_fractions', self.engine.LANDMARK_YIELD_FIT_FRACTIONS)
        return [{**self.selected_record(row, spec),
                 '_review_fit_fractions': tuple(fractions),
                 '_review_reference': self.instron.match(group, row),
                 '_review_properties': self.engine.specimen_properties(row, fractions,
                     self.engine.LANDMARK_YIELD_R2_WARNING, apply_policy=False)} for row in self._load(group)]

    def uts_review_records(self, group):
        """Attach verified report values without running other review calculations."""
        return [{**row, '_review_reference': self.instron.match(group, row)}
                for row in self._load(group)]

    def group_review_landmark(self, group, state, spec):
        """Only the selected group's diagnostic arrays; no figures or exports."""
        if group not in self.visible_groups(state['groups']):
            raise ValueError('This group is not selected in the current analysis.')
        key = json.dumps({'groups': [group], 'kind': 'group-review-landmark',
            'fractions': spec.get('landmark_yield_fit_fractions', self.engine.LANDMARK_YIELD_FIT_FRACTIONS),
            'points': state['landmark_points'], 'gauge': group_policy(state, spec, group),
            'selection': self.selection_signature([group], spec), 'fit': self.fit_signature([group])}, sort_keys=True)
        if key not in self._models:
            stream = io.StringIO()
            with redirect_stdout(stream):
                records = self.analysis_records({**state, 'groups': [group]}, spec)
                result = self.engine.prepare_average_curves(spec, records,
                    landmark_points_per_stage=state['landmark_points'], landmark_only=True,
                    include_landmark_contributions=True)
            self._models[key] = (result, stream.getvalue())
            if len(self._models) > 8:
                self._models.popitem(last=False)
        self._models.move_to_end(key)
        model = self._models[key][0][0].get(group, {})
        return {'model': model.get('landmark'),
                'diagnostic': model.get('landmark_diagnostic') or 'No eligible curve shapes.',
                'basis': group_basis_label(state, spec, group)}

    def scatter_omission_warning(self, state, spec, family=None):
        omitted = [f"{group} / {r.get('specimen_label') or r['sample']}"
                   for group, rows in self.included_records(state['groups'], spec).items() for r in rows
                   if not property_allowed(record_mode(r), 'el')]
        if not omitted:
            return ''
        family = family or state.get('family', 'ys_vs_el')
        population = state.get(family + '_mean_population', 'independent')
        explanation = ('Scatter means use paired specimens only, so they may differ from the summary means.'
                       if population == 'paired' else
                       'Scatter means and SDs use all eligible values separately for each property, as in the summary. '
                       'Only individual dots require both values; the group marker need not be the centre of those dots.')
        return ('Omitted from strength–EL pairs because elongation is excluded: ' + '; '.join(omitted) +
                '. Eligible strength results still contribute to the group statistics and landmark anchors. '
                + explanation)

    def property_table_key(self, state, spec):
        """Only inputs to table values/checks; plot presentation is independent."""
        groups = state['groups']
        ids = self._group_specimen_ids(groups)
        from tensile_measured_properties import reduction_area_values
        ra = reduction_area_values(self.project)
        locations = self.project.get('specimen_variables', {}).get(LOCATION, {}).get('values', {})
        counts = self.project.get('group_variables', {}).get(SPECIMEN_COUNT, {}).get('values', {})
        return json.dumps({'groups': groups,
            'fractions': spec.get('landmark_yield_fit_fractions', self.engine.LANDMARK_YIELD_FIT_FRACTIONS),
            'selection': self.selection_signature(groups, spec), 'fit': self.fit_signature(groups),
            'gauge': {g: group_policy(state, spec, g) for g in groups},
            'locations': {ident: value for ident, value in locations.items() if ident in ids},
            'reduction_area': {ident: value for ident, value in ra.items() if ident in ids},
            'reviewed': {ident: value for ident, value in self.project.get('specimen_review_acknowledgements', {}).items() if ident in ids},
            'counts': {g: counts.get(g) for g in groups}}, sort_keys=True)

    def property_tables(self, state, spec):
        """Available without selecting, rendering or successfully fitting a plot."""
        key = self.property_table_key(state, spec)
        if key not in self._property_frames:
            records = self.analysis_records(state, spec, include_excluded=True)
            self._property_frames[key] = property_tables(records, spec, self.engine, self.instron, self.project)
            import pandas as pd
            self._property_frames[key]['import_diagnostics'] = pd.DataFrame(
                [issue for group in state['groups'] for issue in self.import_issues.get(group, [])]
                + [{'Group': '', 'File': '', 'Status': 'Group boundary review', 'Reason': message}
                   for message in self.discovery_issues],
                columns=['Group', 'File', 'Status', 'Reason', 'Source File'])
            self._property_frames[key]['import_summary'] = pd.DataFrame([
                {'Group': group, 'Tests found': self.imported_counts.get(group, 0),
                 'Curves loaded': len(self._records.get(group, [])),
                 'Duplicate candidates': sum(bool(r.get('_duplicate_ids')) for r in self._records.get(group, [])),
                 'Imports needing attention': len(self.import_issues.get(group, []))}
                for group in state['groups'] if group in self.files])
            if len(self._property_frames) > 16:
                self._property_frames.pop(next(iter(self._property_frames)))
        # Reorder cached results without recalculating properties or mutating
        # another analysis's cached frames. Export and the viewer share this order.
        return {name: sort_group_frame(frame, state.get('group_order', []))
                for name, frame in self._property_frames[key].items()}

    def analysis_records(self, state, spec, include_excluded=False, measured=False, require_curves=True):
        records = ({g: [self.selected_record(row, spec) for row in self._load(g)] for g in self.visible_groups(state['groups'])}
                   if include_excluded else self.included_records(state['groups'], spec))
        if measured:
            return records
        result = {}
        for g, rows in records.items():
            policy = group_policy(state, spec, g)
            # Shape exclusion must not disable reconstructed EL/toughness.
            result[g] = [gauge_record(r, self.instron.match(g, r), policy['enabled'] and property_allowed(record_mode(r), 'el'),
                                      policy['target_gauge_mm']) for r in rows]
        if not include_excluded and require_curves:
            errors = [f"{g}/{r['sample']}: {r['_gauge']['Gauge correction status']}"
                      for g, rows in result.items() for r in rows
                      if curve_allowed(r) and group_policy(state, spec, g)['enabled'] and r['_gauge']['Gauge correction status'] != 'Applied']
            errors.extend(f"{g}/{r['sample']}: CSV fracture not detected — {r['_fracture']['reason']}"
                          for g, rows in result.items() for r in rows
                          if curve_allowed(r) and not group_policy(state, spec, g)['enabled'] and not endpoint_available(r['_fracture']))
            if errors:
                raise ValueError('Specimen review required; none have been automatically excluded. ' + '; '.join(errors))
            for g, rows in result.items():
                if group_policy(state, spec, g)['enabled']:
                    target = group_policy(state, spec, g)['target_gauge_mm']
                    print(f'[GAUGE] {g}: reconstructed post-peak strain at target gauge {target:.2f} mm; '
                          f'{sum(curve_allowed(r) for r in rows)} eligible specimens, each using its own AVE dot spacing.')
                    for r in rows:
                        if r['_gauge']['Gauge model note']:
                            print(f"[GAUGE NOTE] {g}/{r['sample']}: {r['_gauge']['Gauge model note']}")
        return result

    def export_properties(self, state, spec, *, significance_alpha=None):
        """Explicit table-only export; does not calculate average curves."""
        frames = self.property_tables(state, spec)
        if frames['tensile_samples'].empty and frames['import_diagnostics'].empty:
            raise ValueError('No specimen data to export.')
        base = self.output_root(state['groups'])
        graph = self.engine.safe_filename(spec['name'])
        run_id = _export_run_id()
        destination = base / graph / f'{run_id}_tables'
        destination.mkdir(parents=True, exist_ok=False)
        export_results(frames, destination / f'{graph}_{run_id}_results.xlsx',
                       {'analysis': spec, 'settings': state, 'fit_policy': self.fit_provenance(state),
                        'group_variables': self.variable_provenance(state),
                        'specimen_variables': self.variable_provenance(state, scope='specimen'),
                        'specimen_selection': self.selection_provenance(state, spec),
                        'engine_sha256': self.engine_sha256}, significance_alpha=significance_alpha,
                       group_order=state.get('group_order', ()))
        (destination / 'settings.json').write_text(json.dumps({'graph_definition': spec, 'settings': state,
            'group_variables': self.variable_provenance(state),
            'specimen_variables': self.variable_provenance(state, scope='specimen'),
            'specimen_fit_policy': self.fit_provenance(state),
            'specimen_selection': self.selection_provenance(state, spec),
            'engine_sha256_at_load': self.engine_sha256,
            'group_significance_alpha': .05 if significance_alpha is None else significance_alpha,
            'note': 'Specimen properties, group summaries and pairwise significance. Instron comparisons prefer CSV summaries, with PDF fallback; see Audit for source files, format, PDF pages and hashes.'}, indent=2))
        return destination

    def variables_for(self, state):
        scope = 'specimen' if state.get('family') == SPECIMEN_FAMILY else state.get('properties_by_group_level', 'group')
        variables = deepcopy(self.project.get(scope + '_variables', {}))
        if scope == 'specimen':
            # Calculated/exported locations require verified identities. The
            # lightweight editor catalogue intentionally does not load curves.
            for group in self.visible_groups(state['groups']):
                if group in self.files:
                    self._load(group)
            defaults = {row['id']: row['number'] for row in self.specimen_variable_catalogue(state['groups'])
                        if row['number'] is not None}
            variable = variables[LOCATION]
            variable['values'] = {**defaults, **variable['values']}
        return variables

    def specimen_variable_catalogue(self, groups):
        """Lazy catalogue includes excluded specimens, with stable identities and operator names."""
        result = []
        for group in self.visible_groups(groups):
            if group not in self.files:
                continue
            if group in self._records:
                rows = self._records[group]
            else:
                rows = self.instron.catalogue(group, self.files[group], self.engine.STRAIN_COLS,
                                              self.engine.STRESS_COLS + self.engine.FORCE_COLS)
                rows = [{**row, 'specimen_id': self.source_id(group, row['source_file'])} for row in rows]
            rows = sorted(rows, key=specimen_sort_key)
            for record, label in zip(rows, self.engine.scatter_specimen_labels(rows)):
                result.append({'id': specimen_id(record), 'label': group + ' · ' + label,
                               'number': specimen_number(record), 'group': group,
                               'operator_label': str(record.get('specimen_label') or ''),
                               'export_number': record['_export_test_key'][2] if len(record.get('_export_test_key',()))==3 else None})
        return result

    def variable_provenance(self, state, *, scope='group'):
        identities = (set(state['groups']) if scope == 'group' else
                      {row['id'] for row in self.specimen_variable_catalogue(state['groups'])}
                      if self.project.get('specimen_variables') else set())
        variables = self.variables_for({**state, 'family': SPECIMEN_FAMILY}) if scope == 'specimen' else self.project.get('group_variables', {})
        return {ident: {**variable, 'values': {group: value for group, value in variable.get('values', {}).items()
                                             if group in identities}}
                for ident, variable in variables.items()}

    def specimen_inspection(self, state, spec, ident):
        """Inspect only a currently selected group's loaded record; no file-path lookup.

        Excluded records remain reviewable. Hard-ignored files and hidden sample
        groups never reach this method's candidate list.
        """
        fractions = spec.get('landmark_yield_fit_fractions', self.engine.LANDMARK_YIELD_FIT_FRACTIONS)
        for group in self.visible_groups(state['groups']):
            if ident not in self._group_specimen_ids([group]):
                continue
            for record in self._load(group):
                if specimen_id(record) == ident:
                    reference = self.instron.match(group, record)
                    policy = group_policy(state, spec, group)
                    selection = selection_state(record, spec, self.project)
                    from tensile_locations import location_details
                    extra_checks = [selection.get('duplicate_review', ''), selection.get('identity_review', ''),
                        *record.get('_acquisition', {}).get('import_warnings', []),
                        location_details(record, self.project, group)['Location review']]
                    return {'group': group, 'sample': record['sample'], 'specimen_id': ident,
                            'source_file': record['source_file'], 'source_sha256': record.get('source_sha256', ''),
                            'included': selection['included'], 'selection_scope': selection['scope'],
                            'withheld': bool(selection.get('duplicate_review') or selection.get('identity_review')), 'additional_checks': extra_checks,
                            'data_use': DATA_MODES[selection['mode']], 'data_mode': selection['mode'],
                            'exclusion_reason': selection['reason'],
                            'record': record,
                            'calculation': specimen_calculation(record, fractions, self.engine.LANDMARK_YIELD_R2_WARNING),
                            'reference': reference, 'gauge_policy': policy,
                            'gauge_preview': gauge_record(record, reference, True, policy['target_gauge_mm'])}
        raise ValueError('Specimen is no longer available in this analysis. Refresh the tables.')

    def _wh_settings(self, state, spec):
        defaults = self.uts_settings()
        def filters(uts):
            return {'processing': uts}
        return {
            'youngs_modulus_mpa': defaults['modulus_gpa'] * 1000,
            'youngs_modulus_overrides': {g: self.uts_settings(g)['modulus_gpa'] * 1000
                                        for g in state['groups']
                                        if self.uts_settings(g)['modulus_gpa'] != defaults['modulus_gpa']},
            'min_plastic_strain_percent': state['min_plastic_strain'],
            'num_points': state['wh_points'],
            'wh_filter_settings': filters(self.uts_settings()),
            'wh_filter_overrides': {g: filters(self.uts_settings(g)) for g in state['groups']
                                    if self.uts_settings(g) != self.uts_settings()},
        }

    @staticmethod
    def _validate(state):
        validate_palette(state.get('color_palette', DEFAULT_PALETTE))
        validate_color_slots(state.get(COLOR_SLOTS, {}))
        validate_group_display(state)
        validate_group_order(state.get('group_order', []))
        for family in PROPERTY_FAMILIES:
            if state.get(family + '_mean_population', 'independent') not in ('paired', 'independent'):
                raise ValueError(f'{family}: mean population must be paired or independent.')
        if not state["groups"]:
            raise ValueError("Select at least one sample group.")
        if state["family"] not in dict((value, label) for label, value in FAMILIES):
            raise ValueError("Unknown plot family.")
        for key, minimum in (("landmark_points", 3), ("pointwise_points", 10), ("wh_points", 10)):
            value = state[key]
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise ValueError(f"{key} must be an integer of at least {minimum}.")
        import math
        for key in ("modulus_gpa", "tail_window"):
            if not math.isfinite(state[key]) or state[key] <= 0:
                raise ValueError(f"{key} must be finite and positive.")
        for key in ("min_plastic_strain", "tail_setback"):
            if not math.isfinite(state[key]) or state[key] < 0:
                raise ValueError(f"{key} must be finite and nonnegative.")
        if state["family"] in CONSIDERE_FAMILIES:
            selected_layouts(state)
            if not state.get('considere_necking_auto', True):
                low, high = (state.get(k, NECKING_DEFAULTS[k]) for k in ('considere_necking_min', 'considere_necking_max'))
                if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (low, high)) or low >= high:
                    raise ValueError('Necking window: the lower true-strain bound must be smaller than the upper bound.')
        display_min = state.get("considere_min_true_strain", 0.0)
        if isinstance(display_min, bool) or not isinstance(display_min, (int, float)) or not math.isfinite(display_min) or display_min < 0:
            raise ValueError("Minimum total true strain must be finite and nonnegative.")
        if state["family"] in CONSIDERE_FAMILIES:
            display_max = state.get("considere_max_true_strain", 0.0)
            if (isinstance(display_max, bool) or not isinstance(display_max, (int, float))
                    or not math.isfinite(display_max) or (display_max != 0 and display_max <= display_min)):
                raise ValueError("Maximum total true strain must exceed the minimum.")
        for key in AXIS_DEFAULTS:
            pair = state.get(key)
            if pair is not None and (len(pair) != 2 or not all(math.isfinite(v) for v in pair) or pair[0] >= pair[1]):
                raise ValueError(f"{key}: lower limit must be smaller than upper limit.")

    def _preview_context(self, state, *, resolve_variables=True):
        """Normalize a plot request and identify its numerical inputs."""
        state = {**state, 'group_order': state.get('group_order', [])}
        state.pop('poly_order', None)
        state.pop('properties_by_group_order', None)
        self._validate(state)
        if state['family'] in CONSIDERE_FAMILIES and 'considere_region' not in state:
            state = {**state, 'considere_region': selected_layouts(state)[0]}
        key_state = deepcopy(state)
        key_state.pop('considere_manual_max_true_strain', None)
        key_state.pop('considere_manual_min_true_strain', None)
        for key in ("families", "show_both_versions", "graph_index", VARIANTS_KEY, SPECIMEN_VARIANTS_KEY, *VIEW_ONLY_SETTINGS):
            key_state.pop(key, None)
        family = state["family"]
        for setting in INDIVIDUAL_PLOT_DEFAULTS:
            key_state.pop(setting, None)  # show_individuals selects the rendered variant.
        if family != 'work_hardening_landmark':
            key_state.pop('landmark_wh_log_y', None)
            key_state.pop('landmark_wh_uts_bars', None)
        if family != CONSIDERE:
            key_state.pop('considere_specimen_context', None)
            key_state.pop('considere_uts_bars', None)
        if family not in CONSIDERE_FAMILIES:
            key_state.pop('considere_log_y', None)
        for setting in ("considere_layout", "considere_layouts"):
            key_state.pop(setting, None)  # Region already selects the actual figure.
        if family not in CONSIDERE_FAMILIES or state.get('considere_region') == 'necking':
            for key in ('considere_min_true_strain', 'considere_max_true_strain', 'considere_overview_ylim', 'considere_overview_x_min_auto'):
                key_state.pop(key, None)
        if family not in CONSIDERE_FAMILIES or state.get('considere_region') == 'full':
            for key in (*NECKING_DEFAULTS, 'considere_necking_ylim'):
                key_state.pop(key, None)
        for key in PROPERTY_DEFAULTS:
            if family not in PROPERTY_FAMILIES or (key != 'property_error_bars' and not key.startswith(family + '_')):
                key_state.pop(key, None)
        if family not in (GROUP_FAMILY, SPECIMEN_FAMILY):
            key_state.pop(TITLE_KEY, None)
            for key in GROUP_DEFAULTS:
                key_state.pop(key, None)
        if family in (*PROPERTY_FAMILIES, GROUP_FAMILY, SPECIMEN_FAMILY):
            for key in ('landmark_points', 'pointwise_points', 'landmark_error_bars',
                        'tail_enabled', 'tail_window', 'tail_setback', 'tensile_xlim', 'tensile_ylim'):
                key_state.pop(key, None)
        if not family.startswith("work_hardening"):
            for key in ("wh_points", "modulus_gpa", "respect_modulus_overrides", "min_plastic_strain", "despike", "despike_window", "despike_sigma", "median", "median_window", "smooth", "smooth_window", "poly_order", "wh_xlim", "wh_ylim"):
                key_state.pop(key, None)
        else:
            for key in ("pointwise_points", "tail_enabled", "tail_window", "tail_setback", "landmark_error_bars", "tensile_xlim", "tensile_ylim"):
                key_state.pop(key, None)
            if family in ("work_hardening", "work_hardening_representative", CONSIDERE_SPECIMEN, CONSIDERE_OVERLAY, CONSIDERE_REPRESENTATIVE):
                key_state.pop("landmark_points", None)
            if family == 'work_hardening_representative':
                key_state.pop('show_individuals', None)
            if family in CONSIDERE_FAMILIES:
                for setting in ("wh_xlim", "wh_ylim", "show_individuals"):
                    key_state.pop(setting, None)
        key = json.dumps([key_state, self.graphs[state["graph_index"]], self.project.get("display_names", {}),
                          self.selection_signature(state['groups'], self.graphs[state['graph_index']]),
                          self.fit_signature(state['groups']),
                          self.variable_signature(state, resolve_defaults=resolve_variables)], sort_keys=True)
        return state, key

    def preview_key(self, state):
        # UI requests identify saved inputs without loading curves to resolve
        # default specimen locations. Their caller also includes data_generation;
        # the worker's render/cache/export signatures retain verified defaults.
        return self._preview_context(state, resolve_variables=False)[1]

    def render(self, state):
        """Cache unaffected plots when another control or panel changes."""
        state, key = self._preview_context(state)
        if key not in self._previews:
            self._previews[key] = self._render_uncached(state)
            if len(self._previews) > 12:
                self._previews.popitem(last=False)
        self._previews.move_to_end(key)
        spec = deepcopy(self.graphs[state["graph_index"]])
        spec["tensile_mean_tail"] = {**self.engine.TENSILE_MEAN_TAIL, **spec.get("tensile_mean_tail", {}),
            "enabled": state["tail_enabled"], "fit_window_percent": state["tail_window"], "setback_percent": state["tail_setback"]}
        return {**self._previews[key], "state": deepcopy(state), "graph_spec": spec,
                'variable_signature': self.variable_signature(state),
                'selection_signature': self.selection_signature(),
                'fit_signature': self.fit_signature(), 'specimen_fit_policy': self.fit_provenance(state)}

    def variable_signature(self, state, *, resolve_defaults=True):
        if state.get('family') not in (GROUP_FAMILY, SPECIMEN_FAMILY):
            return None
        ident = state.get('properties_by_group_x_variable')
        scope = 'specimen' if state.get('family') == SPECIMEN_FAMILY else state.get('properties_by_group_level', 'group')
        counts = self.project.get('group_variables', {}).get(SPECIMEN_COUNT, {}).get('values', {})
        from tensile_measured_properties import reduction_area_values
        ids = self._group_specimen_ids(state['groups'])
        ra = {key: value for key, value in reduction_area_values(self.project).items() if key in ids}
        variables = (self.variables_for(state) if resolve_defaults
                     else self.project.get(scope + '_variables', {}))
        return json.dumps([variables.get(ident),
            ra if state.get('properties_by_group_show_ra') else None,
            {g: counts.get(g) for g in state['groups']} if scope == 'specimen' else None], sort_keys=True)

    def _render_uncached(self, state):
        """Compute one preview in memory. Never invoke main() or any exporters."""
        self._validate(state)
        e = self.engine
        spec = deepcopy(self.graphs[state["graph_index"]])
        spec["tensile_mean_tail"] = {
            **e.TENSILE_MEAN_TAIL, **spec.get("tensile_mean_tail", {}),
            "enabled": state["tail_enabled"], "fit_window_percent": state["tail_window"],
            "setback_percent": state["tail_setback"],
        }
        stream = io.StringIO()
        start = perf_counter()
        before = set(e.plt.get_fignums())
        with redirect_stdout(stream), redirect_stderr(stream):
            try:
                family = state['family']
                representative_view = family in ('work_hardening_representative', CONSIDERE_REPRESENTATIVE)
                records = self.analysis_records(state, spec, measured=family.startswith('work_hardening') and not representative_view,
                    require_curves=family not in (*PROPERTY_FAMILIES, GROUP_FAMILY, SPECIMEN_FAMILY))
                if not records:
                    raise ValueError('No included usable specimens. Change Data use on the Specimens tab.')
                empty = [g for g in state['groups'] if g not in records]
                if empty:
                    print('[SELECTION] No included usable specimens; omitted groups: ' + ', '.join(empty))
                shape_records = {g: eligible for g, rows in records.items()
                    if (eligible := [r for r in rows if curve_allowed(
                        r, prepeak=family.startswith('work_hardening') and not representative_view)])}
                representatives = {}
                if representative_view:
                    for group in state['groups']:
                        rows = shape_records.get(group, [])
                        record = e.choose_representative_curve(group, rows, spec.get('representative_overrides', {}).get(group))
                        if record is not None:
                            label = e.scatter_specimen_labels(rows)[next(i for i, item in enumerate(rows) if item is record)]
                            representatives[group] = {'record': record, 'label': label}
                            print(f"[REP] {group} → {label}")
                        else:
                            print(f"[REP] {group}: no eligible representative specimen")
                    if not representatives:
                        raise ValueError('No eligible specimens for Representative tensile curves or the representative work-hardening plots.')
                curves = {g: [e.uniform_curve(r) if family.startswith('work_hardening')
                              else (r["strain_pct"], r["stress_mpa"]) for r in rows]
                          for g, rows in shape_records.items()}
                if family in (*PROPERTY_FAMILIES, GROUP_FAMILY, SPECIMEN_FAMILY):
                    axis_family = GROUP_FAMILY if family == SPECIMEN_FAMILY else family
                    xlim, ylim = state.get(axis_family + '_xlim'), state.get(axis_family + '_ylim')
                else:
                    auto_x, auto_y = e.compute_axes(curves)
                    is_wh = family.startswith('work_hardening')
                    xlim = state['wh_xlim'] if is_wh else state['tensile_xlim'] or auto_x
                    ylim = state['wh_ylim'] if is_wh else state['tensile_ylim'] or auto_y
                models = None
                if not representative_view and family not in ("work_hardening", "representative", CONSIDERE_SPECIMEN, CONSIDERE_OVERLAY, *PROPERTY_FAMILIES, GROUP_FAMILY, SPECIMEN_FAMILY):
                    key = json.dumps({'groups': list(records),
                        'specimens': {g: [specimen_id(r) for r in rows] for g, rows in records.items()},
                        'fractions': spec.get('landmark_yield_fit_fractions', e.LANDMARK_YIELD_FIT_FRACTIONS),
                        'tail': spec['tensile_mean_tail'],
                        'gauge': {g: group_policy(state, spec, g) for g in records},
                        'selection': self.selection_signature(list(records), spec),
                        'fit': self.fit_signature(list(records)),
                        'landmark_points': state['landmark_points'], 'pointwise_points': state['pointwise_points'],
                        'prepeak': family.startswith('work_hardening')}, sort_keys=True)
                    if key not in self._models:
                        model_log = io.StringIO()
                        with redirect_stdout(model_log):
                            result = e.prepare_average_curves(spec, records,
                                landmark_points_per_stage=state["landmark_points"],
                                pointwise_points=state["pointwise_points"],
                                prepeak_only=family.startswith('work_hardening'))
                        self._models[key] = (result, model_log.getvalue())
                        if len(self._models) > 8:
                            self._models.popitem(last=False)
                    self._models.move_to_end(key)
                    result, model_log = self._models[key]
                    models = result[0]
                    print(model_log, end="")
                if family in ('landmark', 'comparison') and models:
                    # Property-only specimens can move the mean landmarks beyond
                    # the shape cohort. Automatic axes must still show the mean.
                    mean_curves = [(model[kind]['x'], model[kind]['y'])
                                   for model in models.values() for kind in ('landmark', 'pointwise')
                                   if model.get(kind) is not None]
                    auto_x, auto_y = e.compute_axes({'curves': [curve for group in curves.values() for curve in group],
                                                   'means': mean_curves})
                    if state['tensile_xlim'] is None:
                        xlim = auto_x
                    if state['tensile_ylim'] is None:
                        ylim = auto_y
                variant = "with_individuals" if state["show_individuals"] else "without_individuals"
                title_keys = {
                    "landmark": (f"tensile_landmark_{variant}", "tensile_landmark_aligned"),
                    "pointwise": (f"tensile_pointwise_{variant}", "tensile_with_individuals" if state["show_individuals"] else "tensile_averages_only"),
                    "comparison": (f"tensile_comparison_{variant}", "tensile_comparison"),
                    "representative": (f"tensile_representative_{variant}", "tensile_representative"),
                    "work_hardening": (f"work_hardening_{variant}", "work_hardening_with_individuals" if state["show_individuals"] else "work_hardening_averages_only"),
                    "work_hardening_landmark": (f"work_hardening_landmark_{variant}", "work_hardening_landmark"),
                    "work_hardening_representative": ("work_hardening_representative", "work_hardening_representative"),
                    **{kind: (f'{kind}_{variant}', kind) for kind in (*PROPERTY_FAMILIES, GROUP_FAMILY, SPECIMEN_FAMILY)},
                }
                titles = spec.get("titles", {})
                title = next((titles[k] for k in title_keys.get(family, ()) if k in titles),
                             dict((value, label) for label, value in FAMILIES)[family])
                title = spec.get("workbench_titles", {}).get(family) or title
                if family in (GROUP_FAMILY, SPECIMEN_FAMILY):
                    # An empty variant title requests an automatic property/variable title.
                    title = state.get(TITLE_KEY, spec.get('workbench_titles', {}).get(family, ''))
                common = dict(out_path=Path("preview.png"), color_map=self.color_map(state, spec),
                              show_individual=state["show_individuals"], xlim=xlim, ylim=ylim,
                              title=title, name_overrides=spec.get('name_overrides', {}), preview=True,
                              group_order=state.get('group_order', []))
                wh = {**self._wh_settings(state, spec),
                      'specimen_labels': {g: e.scatter_specimen_labels(rows) for g, rows in shape_records.items()}}
                if family.startswith('work_hardening') and family not in CONSIDERE_FAMILIES:
                    wh['specimen_fits'] = {g: [specimen_uts(record, include_curve=True) for record in rows]
                                          for g, rows in shape_records.items()}
                if family in (GROUP_FAMILY, SPECIMEN_FAMILY):
                    renderer = render_specimen_properties if family == SPECIMEN_FAMILY or state.get('properties_by_group_level') == 'specimen' else render_group_properties
                    from tensile_measured_properties import reduction_area_values
                    fig = renderer(e, records, state,
                        reduction_area_values=reduction_area_values(self.project),
                        variables=self.variables_for(state),
                        specimen_counts=self.project.get('group_variables', {}).get(SPECIMEN_COUNT, {}).get('values', {}),
                        fit_fractions=spec.get('landmark_yield_fit_fractions', e.LANDMARK_YIELD_FIT_FRACTIONS),
                        **common)
                elif family in PROPERTY_FAMILIES:
                    fig = e.render_strength_elongation_plot(records, family=family,
                        error_bars=state.get('property_error_bars', True),
                        mean_population=state.get(family + '_mean_population', 'independent'),
                        fit_fractions=spec.get('landmark_yield_fit_fractions', e.LANDMARK_YIELD_FIT_FRACTIONS),
                        **common)
                elif family in ("landmark", "pointwise", "comparison"):
                    fig = e.render_average_plot(models, shape_records, family=family,
                        landmark_error_bars=state["landmark_error_bars"], **common)
                elif family == "representative":
                    fig = e.render_representative_tensile_plot(shape_records,
                        representative_overrides=spec.get("representative_overrides", {}), **common)
                elif family == "work_hardening":
                    fig = e.render_work_hardening_plot(curves, use_supplied_endpoint=True, **common, **wh)
                elif family == "work_hardening_representative":
                    loading = {g: [e.uniform_curve(item['record'])] for g, item in representatives.items()}
                    wh['specimen_fits'] = {g: [specimen_uts(item['record'], include_curve=True)]
                                          for g, item in representatives.items()}
                    fig = e.render_work_hardening_plot(loading, **{**common, 'show_individual': False}, **wh,
                        representative_labels={g: item['label'] for g, item in representatives.items()},
                        use_supplied_endpoint=True)
                elif family == "work_hardening_landmark":
                    fig = e.render_landmark_work_hardening_plot(models, curves, use_supplied_endpoint=True,
                        log_y=state.get('landmark_wh_log_y', False), uts_error_bars=state.get('landmark_wh_uts_bars', False),
                        **common, **wh)
                elif family in CONSIDERE_FAMILIES:
                    region = state['considere_region']
                    specimen_group = None
                    colors, order = common['color_map'], common['group_order']
                    if family == CONSIDERE_SPECIMEN:
                        specimen_group, = state['groups']
                        label = e.get_display_name(specimen_group, common['name_overrides'])
                        title += ' · ' + label
                        swatches = palette_colors(state.get('color_palette', DEFAULT_PALETTE),
                            e.plt.rcParams['axes.prop_cycle'].by_key()['color'])
                        selected_models, colors = specimen_models(e, shape_records.get(specimen_group, []), label, swatches)
                        order = list(selected_models)
                    elif family == CONSIDERE_OVERLAY:
                        selected_models, colors = {}, {}
                        for group in ordered_groups(self.visible_groups(state['groups']), order):
                            label = e.get_display_name(group, common['name_overrides'])
                            rows = shape_records.get(group, [])
                            group_models, group_colors = specimen_models(e, rows, label, [common['color_map'][group]])
                            selected_models.update({key: {**model, 'overlay_group': group}
                                                    for key, model in group_models.items()})
                            colors.update(group_colors)
                        order = list(selected_models)
                    elif family == CONSIDERE_REPRESENTATIVE:
                        selected_models = {}
                        for group in self.visible_groups(state['groups']):
                            item = representatives.get(group)
                            if item:
                                record = item['record']
                                selected_models[group] = {'landmark': prepeak_specimen_curve(e, record, include_fit=True),
                                    'representative': item['label'], 'representative_id': record['specimen_id']}
                            else:
                                selected_models[group] = {'landmark_diagnostic': 'No eligible representative specimen'}
                    else:
                        selected_models = {group: models.get(group, {'landmark_diagnostic': 'No included usable specimens'})
                                           for group in self.visible_groups(state['groups'])}
                    context_mode = state.get('considere_specimen_context', 'off') if family == CONSIDERE else 'off'
                    context = {}
                    uts_bars = family == CONSIDERE and state.get('considere_uts_bars', False)
                    if context_mode != 'off' or uts_bars:
                        for group, model in selected_models.items():
                            if not (landmark := model.get('landmark')):
                                continue
                            cohort = set(landmark['shape_specimens'])
                            rows = [r for r in shape_records.get(group, []) if specimen_id(r) in cohort]
                            items, _ = specimen_models(e, rows, e.get_display_name(group, common['name_overrides']),
                                                        [colors[group]])
                            context.update({key: {**item, 'overlay_group': group} for key, item in items.items()})
                    fig = render_considere(e, selected_models, title=title, region=region,
                        specimen_overlay=context, show_specimens=context_mode != 'off',
                        show_specimen_stress=context_mode == 'both', uts_error_bars=uts_bars,
                        log_y=state.get('considere_log_y', False),
                        color_map=colors, name_overrides=common['name_overrides'], group_order=order,
                        specimen_group=specimen_group, overlay=family == CONSIDERE_OVERLAY, display_min=state.get('considere_min_true_strain', 0.0),
                        display_max=state.get('considere_max_true_strain', 0.0),
                        overview_min_auto=state.get('considere_overview_x_min_auto'),
                        overview_ylim=state.get('considere_overview_ylim'), necking_ylim=state.get('considere_necking_ylim'),
                        necking_window=None if state.get('considere_necking_auto', True) else tuple(
                            state.get(k, NECKING_DEFAULTS[k]) for k in ('considere_necking_min', 'considere_necking_max')),
                        **{k: v for k, v in wh.items() if k != 'specimen_labels'})
                else:
                    fig = self._compare_wh(models, curves, common, wh)
                if fig is None:
                    if family in ('landmark', 'work_hardening_landmark') and models:
                        reasons = '; '.join(f"{e.group_display_name(group)}: {model['landmark_diagnostic']}"
                            for group, model in models.items() if model.get('landmark_diagnostic'))
                        if reasons:
                            raise ValueError('No valid landmark curves. ' + reasons)
                    raise ValueError("No valid curves for this preview. " + stream.getvalue())
                # Vector previews remain sharp at gallery and enlarged sizes.
                # PNG exports retain the independent 600-DPI setting.
                buffer = io.BytesIO()
                fig.savefig(buffer, format="svg")
                # Keep workbook data separate from the plot/mean population.
                # Reuse corrected records where the analysis already prepared
                # them; fully excluded specimens retain their acquired data.
                analysed = {specimen_id(r): r for rows in records.values() for r in rows}
                individuals = {g: [analysed.get(specimen_id(r)) or self.selected_record(r, spec)
                                   for r in self._load(g)] for g in self.visible_groups(state['groups'])}
                source_rows = [{"group": g, "sample": r["sample"], "file": r["source_file"],
                                "sha256_at_load": r["source_sha256"]} for g, rows in records.items() for r in rows]
                return {"figure": fig, "svg": buffer.getvalue(), "state": deepcopy(state),
                        "graph_spec": spec, "sources": source_rows, "log": stream.getvalue(),
                        "seconds": perf_counter() - start, "n_samples": len(source_rows),
                        "export_records": records if family in (*PROPERTY_FAMILIES, GROUP_FAMILY, SPECIMEN_FAMILY) else shape_records,
                        "export_models": models, "individual_export_records": individuals,
                        "representatives": representatives,
                        "individual_wh_settings": wh if family.startswith('work_hardening') else None}
            finally:
                # Avoid duplicate notebook displays and accumulating open figures.
                # Figure objects remain usable for an explicit later PNG export.
                for number in set(e.plt.get_fignums()) - before:
                    e.plt.close(number)

    def _compare_wh(self, models, curves, common, wh):
        e = self.engine
        first = e.render_work_hardening_plot(curves, **common, **wh)
        second = e.render_landmark_work_hardening_plot(models, curves,
            **{**common, "show_individual": False}, **wh)
        if first is None or second is None:
            raise ValueError("WH comparison needs valid curves from both methods.")
        ax = first.axes[0]
        for line in ax.lines:
            if not line.get_label().startswith("_"):
                line.set_label(line.get_label() + " · original")
        for line in second.axes[0].lines:
            if not line.get_label().startswith("_"):
                copied, = ax.plot(line.get_xdata(), line.get_ydata(), color=line.get_color(),
                        lw=line.get_linewidth(), ls="--", label=line.get_label() + " · landmark")
                copied._tensile_group = line._tensile_group
        if common["xlim"] is None:
            ax.set_xlim(min(ax.get_xlim()[0], second.axes[0].get_xlim()[0]),
                        max(ax.get_xlim()[1], second.axes[0].get_xlim()[1]))
        if common["ylim"] is None:
            ax.set_ylim(min(ax.get_ylim()[0], second.axes[0].get_ylim()[0]),
                        max(ax.get_ylim()[1], second.axes[0].get_ylim()[1]))
        handles, labels = ax.get_legend_handles_labels()
        if common.get('group_order'):
            groups = ordered_groups(sorted(curves), common['group_order'])
            ranks = {group: i for i, group in enumerate(groups)}
            for handle in handles:
                handle._tensile_legend_rank = ranks[handle._tensile_group]
            entries = sorted(zip(handles, labels), key=lambda item: item[0]._tensile_legend_rank)
            handles, labels = zip(*entries)
        ax.legend(handles, labels)
        print('[PLOT INFO] Solid: mean specimen WH; dashed: derivative of landmark mean. '
              'Faint lines, if enabled: original specimen WH.')
        first.tight_layout()
        first._export_wh = getattr(first, '_export_wh', []) + getattr(second, '_export_wh', [])
        return first

    def export(self, results, include_tables=False, *, significance_alpha=None):
        """Explicit multi-plot snapshot; no original batch directories touched."""
        if not results:
            raise ValueError("There are no valid previews to export.")
        if any(r.get('fit_signature') != self.fit_signature() for r in results):
            raise ValueError('Specimen fit or EL settings changed. Update plots before exporting.')
        if any(r.get('selection_signature') != self.selection_signature() for r in results):
            raise ValueError('Specimen inclusion changed. Update plots before exporting.')
        if any(r.get('variable_signature') != self.variable_signature(r['state']) for r in results):
            raise ValueError('Custom variables changed. Update plots before exporting.')
        result = results[0]
        graph = self.engine.safe_filename(result["graph_spec"]["name"])
        stamp = _export_run_id()
        destination = self.output_root(self._export_groups(results)) / graph / stamp
        destination.mkdir(parents=True, exist_ok=False)
        state = {**result['state'], 'groups': self._export_groups(results)}
        sources = {r['file']: r for view in results for r in view['sources']}
        if include_tables:
            for view in results:
                for group, rows in view.get('individual_export_records', {}).items():
                    for row in rows:
                        file = row['source_file']
                        sources.setdefault(file, {'group': group, 'sample': row['sample'],
                                                  'file': file, 'sha256_at_load': row['source_sha256']})
        metadata = {
            'specimen_fit_policy': self.fit_provenance(state),
            "format": "tensile-workbench-v18", "created": datetime.now().astimezone().isoformat(),
            "settings": state, "graph_definition": result["graph_spec"],
            "effective_wh_settings": self._wh_settings(state, result["graph_spec"]),
            "sources": list(sources.values()), "python": platform.python_version(),
            "engine": self.engine_path.name,
            "engine_sha256_at_load": self.engine_sha256,
            "project": self.project,
            "views": [r["state"] for r in results],
            "note": "Interactive preview snapshot. No batch outputs were regenerated. Source hashes describe data cached at load time.",
        }
        try:
            chart_numbers = {}
            considere_rows = {family: {} for family in CONSIDERE_FAMILIES}
            for view in results:
                view_state = view["state"]
                variant = "with_individuals" if view_state["show_individuals"] else "without_individuals"
                family_number = {"pointwise": "01", "landmark": "02", "comparison": "03", "representative": "04", "work_hardening": "05", "work_hardening_landmark": "06", "work_hardening_comparison": "07", "ys_vs_el": "08", "uts_vs_el": "09", GROUP_FAMILY: "10", SPECIMEN_FAMILY: "11", CONSIDERE: "12", CONSIDERE_SPECIMEN: "13", "work_hardening_representative": "14", CONSIDERE_REPRESENTATIVE: "15", CONSIDERE_OVERLAY: "16"}[view_state["family"]]
                chart_id = view_state.get('property_chart_id')
                chart_suffix = ''
                if chart_id:
                    number = chart_numbers.setdefault(chart_id, len(chart_numbers) + 1)
                    chart_name = self.engine.safe_filename(view_state.get('property_chart_name', 'Plot'))
                    chart_suffix = f'_chart{number:02d}_{chart_name}'
                if view_state['family'] == SPECIMEN_FAMILY:
                    group = view_state['groups'][0]
                    chart_suffix += '_' + self.engine.safe_filename(group.split('/')[-1]) + '_' + hashlib.sha256(group.encode()).hexdigest()[:8]
                if view_state['family'] in CONSIDERE_FAMILIES:
                    variant = view_state.get('considere_region', 'full')
                    group_key = tuple(view_state['groups'])
                    if view_state['family'] == CONSIDERE_SPECIMEN:
                        group, = group_key
                        chart_suffix += '_' + self.engine.safe_filename(group.split('/')[-1]) + '_' + hashlib.sha256(group.encode()).hexdigest()[:8]
                    rows_by_group = considere_rows[view_state['family']]
                    if variant == 'full' or group_key not in rows_by_group:
                        rows_by_group[group_key] = view['figure']._considere_rows
                plot = destination / f"{graph}_{family_number}_{view_state['family']}{chart_suffix}_{variant}.png"
                view["figure"].savefig(plot, dpi=self.engine.PLOT_DPI)
            def spreadsheet_value(value):
                return "'" + value if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')) else value
            metric_sections = []
            for family, rows_by_group in considere_rows.items():
                if not rows_by_group:
                    continue
                by_specimen = family in (CONSIDERE_SPECIMEN, CONSIDERE_OVERLAY)
                representative = family == CONSIDERE_REPRESENTATIVE
                columns = considere_columns(by_specimen or representative)
                suffix = {CONSIDERE_SPECIMEN: '_specimens', CONSIDERE_OVERLAY: '_overlay',
                          CONSIDERE_REPRESENTATIVE: '_representatives'}.get(family, '')
                headers = [label for _, label in columns]
                values = [[row.get(key) for key, _ in columns]
                          for rows in rows_by_group.values() for row in rows]
                with (destination / f'{graph}_considere{suffix}.csv').open('w', encoding='utf-8-sig', newline='') as file:
                    writer = csv.writer(file)
                    writer.writerow(headers)
                    writer.writerows([spreadsheet_value(value) for value in row] for row in values)
                table = io.StringIO()
                writer = csv.writer(table, delimiter='\t', lineterminator='\n')
                writer.writerow(headers)
                writer.writerows(values)
                title = dict((key, label) for label, key in FAMILIES)[family]
                metric_sections.append(f'Considère results: {title}\n' + table.getvalue().rstrip())
            (destination / "settings.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
            (destination / "calculation_log.txt").write_text("\n\n".join(
                [r["log"] for r in results] + metric_sections), encoding="utf-8")
            if include_tables:
                self._export_tables(destination, results, significance_alpha=significance_alpha, run_id=stamp)
        except Exception as error:
            raise RuntimeError(f"Export incomplete in {destination}: {error}") from error
        return destination

    def _export_tables(self, destination, results, *, significance_alpha=None, run_id=None):
        """Consolidated properties plus only the datasets in exported views."""
        result = results[0]
        state, spec = {**result['state'], 'groups': self._export_groups(results)}, result['graph_spec']
        graph = self.engine.safe_filename(spec['name'])
        basename = f'{graph}_{run_id or _export_run_id()}'
        export_results(self.property_tables(state, spec), destination / f'{basename}_results.xlsx',
                       {'analysis': spec, 'views': [r['state'] for r in results],
                        'group_variables': self.variable_provenance(state),
                        'specimen_variables': self.variable_provenance(state, scope='specimen'),
                        'specimen_selection': self.selection_provenance(state, spec),
                        'fit_policy': self.fit_provenance(state), 'engine_sha256': self.engine_sha256},
                       significance_alpha=significance_alpha, group_order=state.get('group_order', ()))
        export_curves(results, self.engine, destination / f'{basename}_curves.xlsx')

    @staticmethod
    def _export_groups(results):
        return ordered_groups(list(dict.fromkeys(g for r in results for g in r['state']['groups'])),
                              results[0]['state'].get('group_order', []))


class TensileWorkbench:
    """Analysis editor and multi-plot board. Definitions autosave independently of previews."""

    def __init__(self, project_dir=None, project_path=None, data_dir=None, output_dir=None, activity=None, sources=None):
        import ipywidgets as w
        self.w = w
        self.activity = activity if activity is not None else BusyOverlay()
        self.project_dir = Path(project_dir or Path(__file__).parent).expanduser().resolve()
        self.store = ProjectStore(project_path or self.project_dir / "tensile_workbench.project.json",
                                  self.project_dir / "tensile_workbench_defaults.json")
        self.session = PreviewSession(self.project_dir, self.store.data, data_dir, output_dir, sources=sources)
        upgraded = migrate_specimen_selections(migrate_group_gauges(
            upgrade_legacy_demo_graph(self.session.project, self.session.data_dir, self.session.sample_data_dir)))
        if upgraded != self.store.data:
            self.store.save(upgraded, reason='pre-migration')
            self.session.set_project(self.store.data)
        self._paused, self._busy = True, False
        self._results, self._signature = [], None
        self._live_scheduler = self._live_context = self._live_snapshot = None
        self._pending_delete = None
        self._plot_settings_pending = False
        self.controls, self.axes, self.title_inputs = {}, {}, {}
        self.graph = w.Dropdown(description="Analysis:", style={'description_width': '65px'},
                                layout=w.Layout(width='460px', max_width='100%'))
        self.name = w.Text(description="Name:", style={'description_width': '65px'},
                           continuous_update=False, layout=w.Layout(width='460px', max_width='100%'))
        self.new_button = w.Button(description="New analysis", layout=w.Layout(width='auto'))
        self.duplicate_button = w.Button(description="Duplicate", layout=w.Layout(width='auto'))
        self.delete_button = w.Button(description='Delete', button_style='danger', layout=w.Layout(width='auto'))
        self.undo_delete_button = w.Button(description='Undo delete', disabled=True, layout=w.Layout(width='auto'))
        self.delete_message = w.HTML()
        self.confirm_delete_button = w.Button(description='Confirm delete', button_style='danger')
        self.cancel_delete_button = w.Button(description='Cancel')
        self.delete_confirmation = w.VBox([self.delete_message,
            self._row([self.confirm_delete_button, self.cancel_delete_button])], layout=w.Layout(display='none'))
        self.saved_button = w.Button(description="Reload analyses", layout=w.Layout(width='auto'))
        self.save_status = notice_widget(w)
        self.status = w.HTML()
        self.controls["groups"] = w.SelectMultiple(description="Groups:", rows=6, layout=w.Layout(width="98%"))
        self.group_picker = GroupCheckboxes(w, self.controls["groups"], self.store.data.get('display_names', {}))
        self.group_picker.ui.children[0].value = '<b>Sample groups</b> ' + help_html('Selecting sample groups',
            'Expand folders to choose individual groups, or tick a folder to select everything below it. '
            'A mixed tick means only some groups are selected. Groups are still analysed separately.', compact=True)
        self.move_review = MoveReview(w, self.store, self.session, before_apply=self.save_current,
            after_apply=self._move_applied, reload_data=lambda: self._reload_data(plots=False),
            after_forget=lambda: self._move_applied('Removed group forgotten'))
        self.sample_data_toggle = w.Checkbox(value=self.session.show_sample_data, description='Show sample data',
            indent=False, tooltip='Show bundled synthetic examples alongside your data. Hiding them keeps their saved selections. These are not experimental measurements.',
            layout=w.Layout(width='auto'))
        self.sample_data_note = notice_widget(w)
        self.project_filter = w.Dropdown(description='Project:', options=[('All projects', ''),
            *((source['name'], source['id']) for source in self.session.sources)],
            style={'description_width': 'initial'}, layout=w.Layout(width='280px', max_width='100%', margin='0'))
        self.group_search = w.Text(placeholder='Find sample group…', continuous_update=False,
            tooltip='Filter by group name or folder. Hidden selections remain selected.',
            layout=w.Layout(width='260px', max_width='100%', margin='0'))
        self.folder_status = notice_widget(w)
        self.group_toolbar = control_row(w, [self.project_filter, self.group_search,
            self.sample_data_toggle, self.move_review.check])
        self.group_toolbar.add_class('tw-group-toolbar')
        self.group_picker.ui.children = (self.group_picker.ui.children[0], self.group_toolbar,
            self.sample_data_note, self.folder_status, *self.group_picker.ui.children[1:])
        self.project_filter.observe(self._filter_groups, names='value')
        self.group_search.observe(self._filter_groups, names='value')
        self.family_boxes = {family: w.Checkbox(description=label, indent=False, layout=w.Layout(width="auto")) for label, family in FAMILIES}
        # Handle removal before PlotPicker closes a deselected settings popup:
        # closing that popup must not trigger a calculation of the other plots.
        for widget in self.family_boxes.values():
            widget.observe(self._family_changed, names='value')
        self._check("show_individuals", "Show individual specimens")
        self._check("show_both_versions", "Display both with/without-individuals versions")
        self._check("landmark_error_bars", "Landmark ±1 SD bars")
        self._check("landmark_wh_log_y", "Log Y scale")
        self._check("considere_log_y", "Log Y scale")
        self._check("considere_uts_bars", "Landmark UTS error bars (±1 SD)")
        self._check("landmark_wh_uts_bars", "Landmark UTS error bars (±1 SD)")
        self.controls['considere_uts_bars'].tooltip = 'Spread in individual UTS true strain and true stress among included shape specimens.'
        self.controls['landmark_wh_uts_bars'].tooltip = 'Spread in individual UTS true plastic strain and true stress among included shape specimens.'
        self.controls['considere_log_y'].tooltip = 'Nonpositive values are hidden on log scale; data are unchanged.'
        self.controls['considere_specimen_context'] = w.Dropdown(
            options=[('Off', 'off'), ('Hardening only', 'rate'), ('Stress and hardening', 'both')],
            description='Faint specimens on group plot:', style={'description_width': 'initial'},
            layout=w.Layout(width='min(100%, 460px)'))
        self.controls['landmark_wh_log_y'].tooltip = 'Shows positive rates only. Does not change calculations or exported data.'
        for family in INDIVIDUAL_PLOT_FAMILIES:
            self.controls[f'{family}_specimen_display'] = w.Dropdown(
                options=INDIVIDUAL_PLOT_OPTIONS, description='Specimens:', value='default',
                style={'description_width': 'initial'}, layout=w.Layout(width='min(100%, 350px)'))
        self._check("property_error_bars", "Group mean ±1 SD bars · strength–EL plots")
        for family in PROPERTY_FAMILIES:
            self.controls[family + '_mean_population'] = w.Dropdown(
                description='Group means:',
                options=[('All eligible values per property', 'independent'),
                         ('Paired specimens only', 'paired')],
                value='independent', style={'description_width': 'initial'},
                layout=w.Layout(width='450px', max_width='100%'))
        self._check('properties_by_group_error_bars', 'Group mean ±1 SD bars')
        self.controls['properties_by_group_x_variable'] = w.Dropdown(
            description='X-axis:', options=[('Sample names', '')],
            layout=w.Layout(width='500px', max_width='100%'))
        for key, label in (('ys', 'YS'), ('uts', 'UTS'), ('el', 'EL'), ('ra', 'RA')):
            self._check('properties_by_group_show_' + key, label)
        self.controls['properties_by_group_show_ra'].tooltip = 'Reduction in area (%) from saved microscope measurements.'
        self.controls['properties_by_group_line_style'] = w.Dropdown(
            description='Connecting lines:', options=[('Straight / solid', 'solid'), ('Dash', 'dash'),
                                                       ('Dot', 'dot'), ('None · markers only', 'none')],
            value='solid', style={'description_width': 'initial'}, layout=w.Layout(width='330px'))
        for key, label in (('ys', 'YS colour'), ('uts', 'UTS colour'), ('el', 'EL colour'), ('ra', 'RA colour')):
            name = f'properties_by_group_{key}_color'
            self.controls[name] = w.ColorPicker(description=label, value=GROUP_DEFAULTS[name])
        self._group_labels, self.group_label_fields = {}, {}
        self.group_labels_box = w.VBox(layout=w.Layout(width='100%'))
        self._display_order = []
        self.display_order_select = w.Select(options=[], rows=6,
            layout=w.Layout(width='600px', max_width='100%'))
        self.display_order_up = w.Button(description='Move up ↑', layout=w.Layout(width='auto'))
        self.display_order_down = w.Button(description='Move down ↓', layout=w.Layout(width='auto'))
        self.display_order_up.on_click(lambda _: self._move_display_order(-1))
        self.display_order_down.on_click(lambda _: self._move_display_order(1))
        self.display_order_select.observe(lambda _: self._sync_display_order_buttons(), names='value')
        order_help = help_widget(w, 'Group order', 'Top to bottom in group legends and tables, and left to right on categorical plots. '
                   'Select a group, then move it. Saved for this analysis; colours stay unchanged.')
        self.display_order_panel = w.Accordion(children=[w.VBox([
            self.display_order_select,
            control_row(w, [self.display_order_up, self.display_order_down, order_help])
        ])], selected_index=None, layout=w.Layout(width='100%', min_width='0'))
        self.display_order_panel.set_title(0, 'Sample group order · tables and plots')
        self._check("live_update", "Auto-update plots")
        self.controls["live_update"].tooltip = "Update plots in the background when settings change. Controls stay available; turn off to pause automatic updates."
        self._check("export_tables", "Include Excel tables when exporting")
        self.controls["columns"] = w.Dropdown(options=[("Stacked", 1), ("Up to 2 columns", 2), ("Up to 3 columns", 3), ("Automatic grid", 0)],
                                              description="Layout:", layout=w.Layout(width="270px"))
        self.controls["plot_width"] = w.IntSlider(value=640, min=320, max=1600, step=40,
            description="Plot width (px)", continuous_update=False, style={"description_width": "initial"}, layout=w.Layout(width="360px"))
        self.controls["renderer"] = w.ToggleButtons(options=[("Static", "static"), ("Interactive", "plotly")],
            value="static", tooltips=['Publication-style image previews.', 'Interactive plots: zoom, pan and inspect values.'])
        self.controls['renderer'].add_class('tw-renderer-switch')
        self.individual_display = w.ToggleButtons(options=[('Groups only', 'groups'),
            ('With specimens', 'individuals'), ('Both versions', 'both')], value='groups',
            tooltips=['Show group results without individual specimen curves or points.',
                      'Overlay individual specimens on the group results.',
                      'Generate both versions: group results alone, and with individual specimens.'])
        self.individual_display.add_class('tw-individuals-switch')
        display_rows = []
        for label, control in (('Display', self.controls['renderer']), ('Specimens', self.individual_display)):
            row = self._row([w.HTML('<b>' + label + '</b>',
                layout=w.Layout(width='90px', flex='0 0 90px')), control])
            row.layout.align_items = 'center'
            display_rows.append(row)
        self.plot_display_options = w.VBox(display_rows,
            layout=w.Layout(width='100%', min_width='0', grid_gap='10px'))
        self.plot_display_options.add_class('tw-plot-display-options')
        self.plot_display_css = w.HTML(review_selector_css('tw-renderer-switch', ('display_static', 'display_interactive'))
            + review_selector_css('tw-individuals-switch', ('display_mean', 'display_individuals', 'display_both')))
        sliders = (
            ("landmark_points", "Landmark points/stage", 50, 2000, 50, True),
            ("pointwise_points", "Pointwise tensile points", 100, 2000, 100, True),
            ("wh_points", "WH grid points", 100, 4000, 100, True),
            ("modulus_gpa", "WH modulus (GPa)", 20, 250, 1, False),
            ("min_plastic_strain", "Minimum plastic strain (%) (for calculation)", 0, 2, .01, False),
            ("tail_window", "Tail fit window (pp)", .1, 10, .1, False),
            ("tail_setback", "Tail setback (pp)", 0, 2, .01, False),
        )
        overview_max = self.controls['considere_max_true_strain'] = w.BoundedFloatText(
            value=10, min=0.000001, max=1000, step=.1, continuous_update=False, disabled=True,
            description='Max:', style={'description_width': 'initial'})
        overview_min = self.controls['considere_min_true_strain'] = w.BoundedFloatText(
            value=1, min=0, max=1000, step=.1, continuous_update=False, disabled=True,
            description='Min:', style={'description_width': 'initial'})
        min_auto = self.considere_overview_x_min_auto = w.Checkbox(
            description='Auto min', value=True, indent=False)
        max_auto = self.considere_overview_x_auto = w.Checkbox(
            description='Auto max', value=True, indent=False)
        self._considere_axis_readouts = {}
        def sync_overview_bound(change, field):
            field.disabled = change['new']
            self._changed(change)
        for auto, field in ((min_auto, overview_min), (max_auto, overview_max)):
            auto.observe(lambda change, field=field: sync_overview_bound(change, field), names='value')
        switches = w.Box([min_auto, max_auto])
        switches.add_class('tw-considere-axis-fields')
        self.considere_overview_x_options = w.VBox([
            w.HTML('<b>X-axis · true strain (%)</b>'), switches,
            self._considere_axis_fields('overview_x', [min_auto, max_auto], [overview_min, overview_max])])
        neck_auto = self.controls['considere_necking_auto'] = w.Checkbox(
            description='Automatic necking window', value=True, indent=False)
        neck_controls = []
        for key, label in [('considere_necking_min', 'Min:'), ('considere_necking_max', 'Max:')]:
            control = self.controls[key] = w.FloatText(description=label, value=NECKING_DEFAULTS[key], disabled=True,
                style={'description_width': 'initial'})
            neck_controls.append(control)
        def sync_necking_controls(change):
            for control in neck_controls:
                control.disabled = change['new']
        neck_auto.observe(sync_necking_controls, names='value')
        self.considere_necking_options = w.VBox([w.HTML('<b>X-axis · true strain (%)</b>'), neck_auto,
            self._considere_axis_fields('necking_x', neck_auto, neck_controls)])
        layouts = self.controls['considere_layouts'] = w.SelectMultiple(options=CONSIDERE_LAYOUTS, value=('full',))
        layout_boxes = {key: w.Checkbox(description=label, value=key in layouts.value,
                                        indent=False, layout=w.Layout(width='auto'))
                        for label, key in CONSIDERE_LAYOUTS}
        def sync_layout_boxes(change):
            for key, box in layout_boxes.items():
                box.value = key in change['new']
                box.disabled = box.value and len(change['new']) == 1
        def select_layout(change, key):
            if syncing_layouts:
                return
            selected = set(layouts.value)
            (selected.add if change['new'] else selected.discard)(key)
            if selected:
                layouts.value = tuple(value for value in CONSIDERE_LABELS if value in selected)
        for key, box in layout_boxes.items():
            box.observe(lambda change, key=key: select_layout(change, key), names='value')
        syncing_layouts = False
        def restore_all(change):
            nonlocal syncing_layouts
            syncing_layouts = True
            try:
                sync_layout_boxes(change)
            finally:
                syncing_layouts = False
        layouts.observe(restore_all, names='value')
        restore_all({'new': layouts.value})
        self.considere_layout_boxes = layout_boxes
        self.considere_layout_options = w.VBox([w.HTML('<b>Plot layouts</b>'), *layout_boxes.values()])
        for key, label, low, high, step, integer in sliders:
            cls = w.IntSlider if integer else w.FloatSlider
            kwargs = {} if integer else {"readout_format": ".2f"}
            self.controls[key] = cls(description=label, min=low, max=high, step=step, value=low,
                continuous_update=False, style={"description_width": "initial"}, layout=w.Layout(width="98%"), **kwargs)
        for key, label in (("respect_modulus_overrides", "Respect per-group modulus overrides"),
                           ("tail_enabled", "Pointwise fitted tail (tensile only)")):
            self._check(key, label)
        for key, title in (("tensile_xlim", "Tensile strain (%)"), ("tensile_ylim", "Tensile stress (MPa)"),
                           ("wh_xlim", "WH plastic strain (%)"), ("wh_ylim", "WH rate (MPa)"),
                           ("considere_overview_ylim", "Y-axis · MPa"),
                           ("considere_necking_ylim", "Y-axis · MPa"),
                           ("ys_vs_el_xlim", "Elongation at failure (%)"), ("ys_vs_el_ylim", "0.2% YS (MPa)"),
                           ("uts_vs_el_xlim", "Elongation at failure (%)"), ("uts_vs_el_ylim", "UTS (MPa)"),
                           ('properties_by_group_xlim', 'X-axis · numeric variables only'),
                           ('properties_by_group_ylim', 'Left axis · strength (MPa)'),
                           ('properties_by_group_el_ylim', 'Elongation & reduction in area (%) · right axis when strength is shown')):
            auto = w.Checkbox(description="Automatic", indent=False)
            lo, hi = w.FloatText(description="Min:", continuous_update=False), w.FloatText(description="Max:", continuous_update=False)
            row = w.VBox([w.HTML("<b>" + title + "</b>"), auto, self._row([lo, hi])])
            if key.startswith('considere_'):
                row.children = (*row.children[:2], self._considere_axis_fields(key, auto, [lo, hi]))
            self.axes[key] = (auto, lo, hi, row)
        for label, family in FAMILIES:
            self.title_inputs[family] = w.Text(description=label, continuous_update=False,
                style={"description_width": "65px"}, layout=w.Layout(width='700px', max_width='100%'))
        self.override_group = w.Dropdown(description="Group:", style={'description_width': '90px'}, layout=w.Layout(width='560px', max_width='100%'))
        self.controls['color_palette'] = w.Dropdown(description='Palette:', options=PALETTE_OPTIONS,
            value=DEFAULT_PALETTE, style={'description_width': '90px'}, layout=w.Layout(width='420px', max_width='100%'))
        self.palette_swatches = w.HTML()
        self.override_name = w.Text(description="Legend label:", continuous_update=False,
                                    style={"description_width": "90px"}, layout=w.Layout(width='700px', max_width='100%'))
        self.override_color_enabled = w.Checkbox(description='Override colour for this analysis', indent=False)
        self.override_color = w.ColorPicker(description='Colour:', value='#1f77b4', concise=False)
        self.override_e_enabled = w.Checkbox(description="Use a group-specific WH modulus", indent=False)
        self.override_e = w.BoundedFloatText(value=115, min=1, max=1000, description="E (GPa):")
        self.override_rep = w.Dropdown(description="Representative:", style={"description_width": "initial"}, layout=w.Layout(width='560px', max_width='100%'))
        self.override_button = w.Button(description="Apply group overrides")
        self._gauge_rows, self._gauge_graph_id, self._gauge_sync = {}, None, False
        self.gauge_grid = w.GridBox(layout=w.Layout(
            grid_template_columns='minmax(140px, 1fr) 140px 110px', grid_gap='2px 12px',
            align_items='center', width='100%', min_width='420px', max_width='700px'))
        self.gauge_message = w.HTML()
        self.gauge_help = ('Changes save automatically. Enter a target, then tick Reconstruct to apply it to that group. '
            'Each specimen uses its own AVE Strain 1 gauge length. Leave Reconstruct unticked to preview the '
            'overlay in the specimen inspector. Longer targets are allowed and reduce reconstructed EL; '
            'all reconstructed results remain derived estimates.')
        from tensile_inspector import gauge_model_help
        self.gauge_panel = w.Accordion(children=[w.VBox([
            w.Box([self.gauge_grid], layout=w.Layout(width='100%', overflow='auto')),
            self.gauge_message,
            w.HTML(gauge_model_help(expanded=False))])], selected_index=None)
        self.gauge_panel.set_title(0, 'Gauge reconstruction · per sample group')
        self.update_button = w.Button(description="Update plots", button_style="primary")
        self.reload_button = w.Button(description="Reload data")
        self.export_button = w.Button(description="Export plot set", tooltip="Export all generated plots in this set, including when one is enlarged.", disabled=True)
        self.controls['gallery_alignment'] = w.Dropdown(description='Align:',
            options=[('Left', 'left'), ('Centre', 'centre')], value='left', layout=w.Layout(width='155px'))
        self.controls['gallery_sizing'] = w.Dropdown(description='Plots:',
            options=[('Same size', 'same'), ('Fill space', 'fill')], value='same', layout=w.Layout(width='180px'))
        self.viewer = DualPlotView(w, self.controls["columns"], self.controls["plot_width"], self.controls["renderer"],
                                   alignment=self.controls['gallery_alignment'], sizing=self.controls['gallery_sizing'])
        self.viewer.on_unfold = self._refresh_open_plots
        self.viewer.on_clear = self._cancel_background
        self.board = self.viewer.board
        self.details = w.Textarea(disabled=True, layout=w.Layout(width="98%", height="180px"))
        self.tables = PropertyTablesView(w, on_selection=self._specimen_changed,
                                        uts_group_loader=lambda group: self.session.uts_review_records(group),
                                        get_uts_settings=self._get_uts_settings,
                                        apply_uts_settings=self._apply_uts_settings,
                                        on_review=self._review_specimen_checks,
                                        inspect_loader=self._inspect_specimen, on_fit_apply=self._apply_specimen_fit,
                                        on_threshold=self._change_fit_threshold, on_failure_apply=self._apply_specimen_failure,
                                        group_loader=lambda group: self.session.group_review_records(group, self._current()['definition']),
                                        aligned_group_loader=lambda group: self.session.group_review_landmark(
                                            group, self.state(), self._current()['definition']))
        self.fit_warning = notice_widget(w)
        for review in (self.tables.uts_review, self.tables.yield_review):
            review.input_key = lambda group: (self.session.data_generation,
                self.session.fit_signature([group]),
                self._current()['definition'].get('landmark_yield_fit_fractions'))
        self.fit_warning.layout.flex = '1 1 auto'
        self.review_fits = w.Button(description='Review specimens', layout=w.Layout(width='145px', flex='0 0 145px'), disabled=True)
        self.review_fits.on_click(self._review_fits)
        self.fit_review_bar = control_row(w, [self.fit_warning, self.review_fits])
        self.fit_review_bar.add_class('tw-review-notice')
        self.fit_review_bar.layout.display = 'none'
        self.review_fits.layout.display = 'none'
        self.tables_update_button = w.Button(description='Update tables')
        self.tables_reload_button = w.Button(description='Reload data',
            tooltip='Reread CSVs and summary files, refresh tables, and clear old plots. No page refresh needed.')
        self.table_export_button = w.Button(description='Export tables only', disabled=True)
        self.properties_panel = w.Accordion(children=[w.VBox([
            control_row(w, [self.tables_reload_button, self.tables_update_button, self.table_export_button,
                            self.tables.review_settings]), self.fit_review_bar, self.tables.ui
        ], layout=w.Layout(width='100%', min_width='0', grid_gap='14px'))], selected_index=0,
            layout=w.Layout(width='100%', min_width='0'))
        self.properties_panel.set_title(0, 'Specimen properties · tables and calculation inspector')
        self.labels_editor = GroupAppearanceEditor(w, self._apply_group_appearance,
                                                   on_applied=self._close_applied_appearance)
        self.labels_panel = w.Accordion(children=[w.VBox([
                             w.HTML('Group edits are saved when you close this window. Use <b>Discard edits</b> to undo pending changes. '
                                    'Palette changes save immediately. Use ↶ beside a colour to return to the palette.'),
                             self.controls['color_palette'], self.palette_swatches,
                             self.labels_editor.ui], layout=w.Layout(width='100%', min_width='0'))], selected_index=None)
        self.labels_panel.set_title(0, 'Labels and colours · this analysis')
        self.plot_settings = {}
        self.plot_selectors = {}
        self.property_variants = PropertyVariantsView(w, self._capture_property_chart,
                                                       self._apply_property_chart, self._changed)
        self.specimen_charts = SpecimenChartsView(w, lambda: self.store.data.get('specimen_variables', {}),
                                                  self._changed, self.title_inputs[SPECIMEN_FAMILY])
        self.group_variables = GroupVariablesView(w, lambda: self.store.data.get('group_variables', {}),
                                                   lambda: list(self.session.files),
                                                   self._save_group_variables, lambda ident: variable_usage(self.store.data, ident),
            required=REQUIRED_VARIABLES['group'],
            get_defaults=lambda: {SPECIMEN_COUNT: self.session.imported_counts})
        self._specimen_variable_labels, self._specimen_numbers = {}, {}
        self._specimen_variables_force = True
        self.specimen_variables = GroupVariablesView(w, lambda: self.store.data.get('specimen_variables', {}),
            self._all_specimen_variable_ids, self._save_specimen_variables,
            lambda ident: variable_usage(self.store.data, ident, scope='specimen'), scope='specimen',
            row_label=lambda ident: self._specimen_variable_labels.get(ident, ident + ' (unavailable)'),
            required=REQUIRED_VARIABLES['specimen'],
            get_defaults=lambda: {LOCATION: self._specimen_numbers},
            on_scope_change=lambda: self._refresh_specimen_variables(redraw=True))
        self.group_variables.scope_row.children += (
            help_widget(w, 'Specimen count', '<b>Specimen count</b> shows <span style="color:var(--tw-muted,#667085)">X tested of</span> an editable total. '
                   'Enter the whole-number total tested + untested. The grey count comes from imported specimens, including excluded ones. '
                   'Startup and Reload data keep the total at least this count, preserving larger totals for untested locations.'),)
        self.custom_variable_tabs = w.Tab(children=[self.group_variables.ui.children[0], self.specimen_variables.ui.children[0]])
        self.custom_variable_tabs.set_title(0, 'Sample groups')
        self.custom_variable_tabs.set_title(1, 'Individual specimens')
        self.custom_variables_panel = w.Accordion(children=[self.custom_variable_tabs], selected_index=None,
            layout=w.Layout(width='100%', min_width='0'))
        self.custom_variables_panel.set_title(0, 'Custom variables · shared by all analyses')
        self.custom_variables_panel.observe(lambda _: self._refresh_specimen_variables(), names='selected_index')
        self.custom_variable_tabs.observe(lambda _: self._refresh_specimen_variables(), names='selected_index')
        self.workspace_panels = {'order': self.display_order_panel, 'colours': self.labels_panel,
                                 'variables': self.custom_variables_panel, 'gauge': self.gauge_panel}
        self._workspace_panel_open = None
        self.workspace_popup = SettingsPopup(w, on_close=self._close_workspace_settings,
                                              before_close=self._save_workspace_settings_on_close)
        self.workspace_tool_buttons = {}
        for key, label, tooltip in (
            ('order', 'Group order', 'Set the sample-group order used by this analysis’s tables and plots.'),
            ('colours', 'Labels and colours', 'Set group labels, palette and custom colours for this analysis’s data and plots.'),
            ('variables', 'Custom variables', 'Edit group and specimen variables, shared by all analyses.'),
            ('gauge', 'Gauge reconstruction', 'Set target gauge lengths and enable reconstruction per sample group.')):
            button = w.Button(description=label, tooltip=tooltip, layout=w.Layout(width='auto', flex='0 1 auto'))
            button.on_click(lambda _, key=key: self._open_workspace_settings(key))
            self.workspace_tool_buttons[key] = button
        self.reduction_area = None
        self.reduction_area_host = w.VBox()
        area_button = w.Button(description='Reduction in area', tooltip='Measure microscope images and calculate calibrated fracture areas.', layout=w.Layout(width='auto', flex='0 1 auto'))
        area_button.on_click(lambda _: self._open_reduction_area())
        self.workspace_tool_buttons['area'] = area_button
        actions = self._row(list(self.workspace_tool_buttons.values()))
        actions.add_class('tw-workspace-actions')
        self.workspace_tools = w.VBox([w.HTML(review_selector_css('tw-workspace-actions',
            ('workspace_order', 'workspace_colours', 'workspace_variables', 'workspace_gauge', 'workspace_area'))
            + compact_button_css('tw-labels-shortcut', 'workspace_colours')), actions, self.workspace_popup.ui, self.reduction_area_host],
            layout=w.Layout(width='100%', min_width='0', margin='8px 0 12px'))
        self.plot_labels_button = w.Button(description='Labels and colours',
            tooltip=self.workspace_tool_buttons['colours'].tooltip, layout=w.Layout(width='auto', flex='0 1 auto'))
        self.plot_labels_button.add_class('tw-labels-shortcut')
        self.plot_labels_button.on_click(lambda _: self._open_workspace_settings('colours'))
        self.viewer.set_toolbar_actions([self.plot_labels_button])
        for label, family in FAMILIES:
            self.title_inputs[family].description = "Title:"
            if family in (CONSIDERE_SPECIMEN, CONSIDERE_OVERLAY, CONSIDERE_REPRESENTATIVE):
                # All Considère choices use the same settings view.
                self.title_inputs[family].description = {CONSIDERE_SPECIMEN: f'{SPECIMEN_LABEL} title:',
                    CONSIDERE_OVERLAY: f'{OVERLAY_LABEL} title:', CONSIDERE_REPRESENTATIVE: 'Representative plot title:'}[family]
                self.title_inputs[family].style.description_width = 'initial'
                self.plot_settings[family] = self.plot_settings[CONSIDERE]
                continue
            if family == SPECIMEN_FAMILY:
                settings = w.Accordion(children=[self.specimen_charts.ui], selected_index=None)
                settings.set_title(0, 'Settings')
                self.plot_settings[family] = settings
                continue
            local = [self.title_inputs[family]]
            if family in INDIVIDUAL_PLOT_FAMILIES:
                local.append(self.controls[f'{family}_specimen_display'])
            if family == 'work_hardening_landmark':
                local += [self.controls['landmark_wh_log_y'], self.controls['landmark_wh_uts_bars']]
            wh = family.startswith("work_hardening")
            property_plot = family in PROPERTY_FAMILIES
            axes_prefix = family if property_plot else ("wh" if wh else "tensile")
            axis_keys = ([GROUP_FAMILY + suffix for suffix in ('_xlim', '_ylim', '_el_ylim')] if family == GROUP_FAMILY
                         else [axes_prefix + suffix for suffix in ('_xlim', '_ylim')])
            axes = w.Accordion(children=[w.VBox([self.axes[key][3] for key in axis_keys])], selected_index=None)
            axes.set_title(0, 'Axes · this plot' if property_plot or family == GROUP_FAMILY else "Axes · linked across " + ("WH plots" if wh else "tensile plots"))
            if family in CONSIDERE_FAMILIES:
                overview = w.VBox([w.HTML('<h4>Overview</h4>'), self.considere_overview_x_options,
                                   self.axes['considere_overview_ylim'][3]])
                necking = w.VBox([w.HTML('<h4>Necking region</h4>'), self.considere_necking_options,
                                  self.axes['considere_necking_ylim'][3]])
                for column in (overview, necking):
                    column.add_class('tw-considere-axis-column')
                limits = w.Box([overview, necking])
                limits.add_class('tw-considere-axis-grid')
                self.title_inputs[family].description = 'Group plot title:'
                self.title_inputs[family].style.description_width = 'initial'
                local += [self.title_inputs[CONSIDERE_SPECIMEN], self.title_inputs[CONSIDERE_REPRESENTATIVE],
                          self.title_inputs[CONSIDERE_OVERLAY], self.controls['considere_specimen_context'],
                          self.controls['considere_log_y'], self.controls['considere_uts_bars'], self.considere_layout_options]
            else:
                local.append(axes)
            if family == GROUP_FAMILY:
                local.insert(0, self.property_variants.ui)
                local.insert(1, control_row(w, [self.controls['properties_by_group_x_variable'],
                    help_widget(w, 'X-axis values', 'Sample names follow the shared <b>Sample group order</b>. Numeric variables use increasing X values '
                        'with their actual spacing. Missing values omit that group from this plot only. '
                        'Edit values in <b>Custom variables</b> below the sample selector.')]))
                local.insert(2, control_row(w, [*[self.controls['properties_by_group_show_' + key] for key in ('ys', 'uts', 'el', 'ra')],
                    help_widget(w, 'Properties and axes', 'Connecting lines join values, not a fitted trend. YS and UTS use the left axis; EL and RA use the right '
                        '(or the only axis when shown alone). Each property uses its available included specimens. '
                        'EL follows the group’s gauge reconstruction setting. RA uses available microscope measurements. '
                        'Show individuals adds faint specimen points. '
                        'For individual locations, use the separate YS & UTS & EL & RA by specimen section.')]))
                label_settings = w.Accordion(children=[w.VBox([
                    w.HTML(help_html('Short labels', 'Short x-axis labels for this plot only. Leave blank to use the usual display name. '
                           'Line breaks are allowed. Other plots and tables keep their existing names.')),
                    self.group_labels_box])], selected_index=None)
                label_settings.set_title(0, 'X-axis labels · this plot only')
                self.group_plot_label_settings = label_settings
                local += [self.controls['properties_by_group_line_style'], label_settings,
                          self.controls['properties_by_group_error_bars'],
                          self._row([self.controls[f'properties_by_group_{key}_color'] for key in ('ys', 'uts', 'el', 'ra')])]
            if property_plot:
                local += [self.controls[family + '_mean_population'], control_row(w, [self.controls['property_error_bars'],
                          help_widget(w, 'Means and error bars', 'EL uses Calc (CSV-detected fracture) or Reconstruct when gauge reconstruction is enabled. '
                                 'Group means use calculated specimen properties, not an average curve. '
                                 'Paired specimens uses the same specimens for both means and SDs. All eligible values '
                                 'uses each property’s own eligible values, matching the summary, with separate counts. '
                                 'Individual dots always require both values; independent means need not centre on those dots. '
                                 'Show individuals adds specimen points; SD bars show specimen scatter, not confidence intervals.')])]
            if family in ("landmark", "comparison", "work_hardening_landmark", "work_hardening_comparison"):
                local.append(self.controls["landmark_points"])
            if family in ("landmark", "comparison"):
                local.append(self.controls["landmark_error_bars"])
            if family in ("pointwise", "comparison"):
                local.append(self.controls["pointwise_points"])
                tail = w.Accordion(children=[self._controls_box("tail_enabled", "tail_window", "tail_setback")], selected_index=None)
                tail.set_title(0, "Pointwise fitted tail")
                local.append(tail)
            if wh:
                local += [self.controls[k] for k in ("wh_points", "min_plastic_strain")]
                processing = w.HTML('Stress and its derivative share one engineering-stress fit. Edit the defaults or a group override '
                                    'under <b>Group UTS fits</b>, including the shared modulus for plastic-strain conversion.')
                if family == CONSIDERE:
                    local += [w.HTML("The group curve averages the aligned specimen fits; its derivative comes from that same curve. "
                                     "The crossing follows the aligned, supported specimen maxima. "
                                     "Faint specimen traces reuse their individual fits at their original strains."),
                              processing]
                elif family in CONSIDERE_FAMILIES:
                    local += [w.HTML("Stress and slope reuse the same engineering-stress curve as Calc UTS. "
                                     "The shared modulus and minimum plastic strain control where the dashed line starts."), processing]
                else:
                    local += [processing]
            if family in ("work_hardening_representative", CONSIDERE):
                local.append(w.HTML('Representative plots use the specimen selected in '
                                    '<b>Representative tensile curves → Settings</b>.'))
            if family == "representative":
                local += [self.override_group, self.override_rep, self.override_button]
            if family in CONSIDERE_FAMILIES:
                settings = w.Tab(children=[w.VBox(local), limits], selected_index=0)
                settings.set_title(0, 'General')
                settings.set_title(1, 'Axis limits')
                settings.add_class('tw-considere-settings-tabs')
                self.plot_settings[family] = settings
                continue
            settings = w.Accordion(children=[w.VBox(local)], selected_index=None)
            settings.set_title(0, "Settings")
            self.plot_settings[family] = settings
        self.plot_picker = PlotPicker(w, self.family_boxes, self.plot_settings,
            on_settings_open=self._refresh_considere_axis_readouts,
            on_settings_close=self._apply_closed_plot_settings)
        self.plot_selectors = self.plot_picker.cards
        self.plot_options = self.plot_picker.ui
        self._add_control_help()
        plot_actions = self._row([self.update_button, self.reload_button, self.controls['live_update']])
        plot_actions.add_class('tw-plot-actions')
        self.status.add_class('tw-plot-status')
        log = w.Accordion(children=[self.details], selected_index=None)
        log.set_title(0, "Calculation details and warnings")
        self.analysis_ui = w.VBox([
            control_row(w, [w.HTML('<h2>Analysis workspace</h2>', layout=w.Layout(width='auto')),
                help_widget(w, 'Using the workspace', 'Choose an analysis and its sample groups. Settings save automatically. '
                    'Update plots to generate results; Export saves them to your output folder.')]),
            control_row(w, [self.graph, self.duplicate_button, self.delete_button, self.undo_delete_button, self.saved_button]),
            self.delete_confirmation, control_row(w, [self.name, self.save_status]),
            self.group_picker.ui,
            self.move_review.ui,
            self.workspace_tools,
            self.properties_panel,
            self.plot_options,
            w.HTML("<h3>Plot views</h3>"), self.plot_display_css, self.plot_display_options,
            plot_actions,
        ], layout=w.Layout(width="100%", min_width="0"))
        # Results are a sibling of the width-limited tabs. A CSS breakout
        # inside the tab would be clipped by the notebook widget container.
        self.results_ui = w.VBox([self.status, self.viewer.ui,
            self._row([self.export_button, self.controls["export_tables"]]), log],
            layout=w.Layout(width="100%", min_width="0"))
        self.results_ui.add_class('tw-wide-plot-results')
        self.saved_overrides = SavedOverridesView(w, self.store, self.session,
            before_apply=self.save_current, after_apply=self._saved_overrides_applied)
        for component in (self.move_review, self.saved_overrides, self.tables.inspector,
                          self.tables.group_review, self.tables.yield_review, self.tables.uts_review,
                          self.tables.comparison, self.viewer):
            component.activity = self.activity
        from tensile_page_layout import preferred_width
        self.pages = w.Tab(children=[self.analysis_ui, self.saved_overrides.ui], layout=preferred_width(w))
        self.pages.add_class('tw-page-tabs')
        self.pages.set_title(0, 'Analysis')
        self.pages.set_title(1, 'Saved specimen overrides')
        def switch_page(change):
            self.results_ui.layout.display = '' if change['new'] == 0 else 'none'
            if change['new'] == 1:
                self.saved_overrides.refresh()
        self.pages.observe(switch_page, names='selected_index')
        # The launcher owns the shared overlay when embedded; standalone
        # notebook use gets its own indicator and width control.
        if activity is None:
            from tensile_page_layout import ContentWidth
            contents = [self.activity, w.VBox([ContentWidth()], layout=preferred_width(w)),
                        self.pages, self.results_ui]
        else:
            contents = [self.pages, self.results_ui]
        self.help_tooltips = HelpTooltips(layout=w.Layout(display='none'))
        self.ui = w.VBox([self.help_tooltips, *contents], layout=w.Layout(
            width='100%', min_width='0', max_width='100%'))
        self.ui.add_class('tw-workbench')
        self._refresh_graph_options()
        self._apply_graph(self.store.data["selected_graph"])
        self.sample_data_toggle.observe(self._sample_data_changed, names='value')
        self.individual_display.observe(self._individual_display_changed, names='value')
        self.graph.observe(self._graph_changed, names="value")
        self.name.observe(self._changed, names="value")
        for key, widget in self.controls.items():
            widget.observe(self._view_changed if key in VIEW_ONLY_SETTINGS else self._changed, names="value")
        for widget in [v for k, v in self.title_inputs.items() if k != SPECIMEN_FAMILY]:
            widget.observe(self._changed, names="value")
        for auto, lo, hi, _ in self.axes.values():
            for widget in (auto, lo, hi):
                widget.observe(self._changed, names="value")
        self.new_button.on_click(lambda _: self.new_graph())
        self.duplicate_button.on_click(lambda _: self.new_graph(duplicate=True))
        self.delete_button.on_click(self._ask_delete_graph)
        self.confirm_delete_button.on_click(self._confirm_delete_graph)
        self.cancel_delete_button.on_click(self._cancel_delete_graph)
        self.undo_delete_button.on_click(self._undo_delete_graph)
        self.saved_button.on_click(self.reload_definitions)
        self.override_group.observe(self._load_overrides, names="value")
        self.override_button.on_click(self._apply_overrides)
        self.update_button.on_click(lambda _: self.update())
        self.reload_button.on_click(self._reload_data)
        self.tables_reload_button.on_click(lambda _: self._reload_data(plots=False))
        self.export_button.on_click(self._export)
        self.tables_update_button.on_click(self._update_tables)
        self.table_export_button.on_click(self._export_properties)
        self._paused = False
        self.move_review.refresh()
        self._show_saved()
        self._start_folder_watch()
        if not self.session.files:
            self.tables.clear('No tensile sample groups found in the selected data folder.')
            self.status.value = 'Add tensile CSV files in sample-group subfolders, then click Reload data, or choose another location under Folders.'
            return
        self._refresh_analysis_results()

    def _refresh_analysis_results(self):
        """Load a restored analysis without fitting on the notebook UI loop."""
        if self.controls["live_update"].value:
            # update() already includes tables. In a notebook it queues work
            # outside the UI kernel; do not fit every specimen before display.
            self.update(save=False)
        elif (scheduler := self._background_scheduler()) is not None:
            self._update_background(self.state(), scheduler, tables_only=True)
        else:
            self._refresh_properties()
            self.status.value = ''

    def _row(self, children):
        return self.w.HBox(children, layout=self.w.Layout(flex_flow="row wrap", align_items='center', grid_gap="6px"))

    def _add_control_help(self):
        """Keep action icons and native hover help consistent across the workspace."""
        actions = (
            ('new_button', 'plus', 'Create an empty analysis. Existing analyses are kept.'),
            ('duplicate_button', 'copy', 'Copy this analysis, including its sample groups and plot settings.'),
            ('delete_button', 'trash', 'Remove this saved analysis after confirmation. Specimen data and global overrides are kept.'),
            ('undo_delete_button', 'undo', 'Restore the most recently deleted analysis.'),
            ('confirm_delete_button', 'trash', 'Delete the analysis shown in the confirmation message.'),
            ('cancel_delete_button', 'times', 'Keep this analysis and close the confirmation.'),
            ('saved_button', 'refresh', 'Reload saved analysis definitions from disk. This does not reread specimen data.'),
            ('override_button', 'check', 'Save the displayed group overrides for this analysis.'),
            ('update_button', 'line-chart', 'Generate the selected plots using the current data and settings.'),
            ('reload_button', 'refresh', 'Reread specimen and summary files from disk, then refresh tables and plots.'),
            ('export_button', 'download', 'Export the generated plot set to the output folder. Tick the Excel option to include tables.'),
            ('review_fits', 'search', 'Show specimens with checks requiring review. This does not exclude them.'),
            ('tables_update_button', 'table', 'Refresh property tables with the current settings, without generating plots.'),
            ('tables_reload_button', 'refresh', 'Reread specimen and summary files, refresh tables, and clear old plots. No page refresh needed.'),
            ('table_export_button', 'download', 'Export the property tables to Excel without exporting plots.'),
        )
        for name, icon, help_text in actions:
            button = getattr(self, name)
            button.icon, button.tooltip = icon, help_text
            button.layout.width = 'auto'
            button.layout.flex = '0 0 auto'
        self.graph.tooltip = 'Switch saved analyses, or choose Create new analysis at the end of the list. Changes save automatically.'
        self.name.tooltip = 'Rename this analysis. The name is saved automatically.'
        self.override_group.tooltip = 'Choose which sample group to edit in the controls below.'
        self.override_name.tooltip = 'Optional label for plot legends in this analysis. Tables retain the formal sample group name.'
        self.override_color_enabled.tooltip = 'Use a fixed colour for this group instead of its palette colour.'
        self.override_rep.tooltip = 'Choose the specimen shown by the Representative tensile curves plot.'
        self.display_order_up.tooltip = 'Move this group earlier in legends and tables, and leftward on categorical plots.'
        self.display_order_down.tooltip = 'Move this group later in legends and tables, and rightward on categorical plots.'
        help_texts = {
            'renderer': 'Interactive Plotly supports zoom and hover. Static previews use the publication plotting style.',
            'show_individuals': 'Add individual specimen curves or points to group plots. This changes display, not inclusion.',
            'show_both_versions': 'Generate two versions of each selected plot: with and without individual specimens.',
            'landmark_error_bars': 'Show one sample standard deviation around each group landmark; these are not confidence intervals.',
            'property_error_bars': 'Show one sample standard deviation in strength and EL around each group mean.',
            'properties_by_group_error_bars': 'Show one sample standard deviation for each property, using its eligible specimens.',
            'properties_by_group_x_variable': 'Use ordered sample group names, or plot against a saved numeric custom variable.',
            'properties_by_group_line_style': 'Choose how neighbouring means are connected. These lines are not fitted trends.',
            'color_palette': 'Set the group colours for this analysis. Explicit group colour overrides take precedence.',
            'export_tables': 'Include Excel property tables and curve data. Curve workbooks include every loaded specimen from the selected groups, with exclusions marked.',
            'columns': 'Choose how many plot panels fit across the results area. Exported figures are unchanged.',
            'plot_width': 'Initial size before the browser measures the preview.',
            'gallery_alignment': 'Align each row of plots to the left or centre.',
            'gallery_sizing': 'Use a consistent width, or let each row fill the available space.',
            'landmark_points': 'Number of plotting-grid points in each aligned curve stage; raw measurements are retained.',
            'pointwise_points': 'Number of strain-grid points used for the pointwise tensile average.',
            'wh_points': 'Display sampling density for work hardening. Does not change the shared fitted curve or its derivative.',
            'modulus_gpa': 'Elastic modulus used to calculate plastic strain for work hardening; does not change specimen elastic fits.',
            'min_plastic_strain': 'Start work-hardening plots at this true plastic strain, in percent.',
            'tail_enabled': 'Extend the pointwise tensile mean using the fitted terminal segment. Does not change specimen fracture selections.',
        }
        for key, help_text in help_texts.items():
            self.controls[key].tooltip = help_text
        for family in PROPERTY_FAMILIES:
            self.controls[family + '_mean_population'].tooltip = (
                'All eligible values uses each property’s own specimens. Paired specimens uses only specimens with both strength and EL.')
        for auto, lo, hi, _ in self.axes.values():
            auto.tooltip = 'Fit this axis to the plotted data. Untick to use the limits below.'
            lo.tooltip, hi.tooltip = 'Lower axis limit when Automatic is off.', 'Upper axis limit when Automatic is off.'
        for title in self.title_inputs.values():
            title.tooltip = 'Leave blank to use the automatic title. Use _2 or ^2 for subscripts or superscripts.'

    def _check(self, key, label):
        self.controls[key] = self.w.Checkbox(description=label, indent=False, layout=self.w.Layout(width="auto"))

    def _controls_box(self, *keys):
        return self.w.VBox([self.controls[k] for k in keys])

    def _index(self, ident=None):
        ident = ident or self.graph.value
        return next(i for i, graph in enumerate(self.store.data["graphs"]) if graph["id"] == ident)

    def _current(self):
        return self.store.data["graphs"][self._index()]

    def _refresh_graph_options(self):
        old, self._paused = self._paused, True
        try:
            self.graph.options = graph_menu_options(self.store.data['graphs'])
            self.graph.value = self.store.data['selected_graph']
        finally:
            self._paused = old

    def _show_saved(self):
        detail = 'Changes save automatically. Revision ' + str(self.store.data['revision']) + ' · ' + self.store.path.name
        self.save_status.value = '<span title="' + escape(detail, quote=True) + '">✓ Saved</span>'
        if self.store.backup_warning:
            self.save_status.value += '<br><b>' + escape(self.store.backup_warning) + '</b> Open Backups & restore to retry.'
        deleted = self.store.data.get('deleted_graphs', [])
        self.undo_delete_button.disabled = not deleted
        self.undo_delete_button.tooltip = ('Restore ' + deleted[-1]['graph']['name']) if deleted else 'No deleted analyses to restore'

    def state(self):
        state = {key: control.value for key, control in self.controls.items()}
        state['considere_manual_max_true_strain'] = state['considere_max_true_strain']
        state['considere_manual_min_true_strain'] = state['considere_min_true_strain']
        state['considere_overview_x_min_auto'] = self.considere_overview_x_min_auto.value
        if self.considere_overview_x_min_auto.value:
            state['considere_min_true_strain'] = 0.0
        if self.considere_overview_x_auto.value:
            state['considere_max_true_strain'] = 0.0
        state["groups"] = list(state["groups"])
        state[COLOR_SLOTS] = self.session.color_slots({**state, COLOR_SLOTS: self._color_slots})
        state['group_order'] = list(self._display_order)
        state['properties_by_group_labels'] = dict(self._group_labels)
        state["families"] = [family for family, box in self.family_boxes.items() if box.value]
        for key, (auto, lo, hi, _) in self.axes.items():
            state[key] = None if auto.value else [lo.value, hi.value]
        variants = self.property_variants.snapshot()
        state[SPECIMEN_VARIANTS_KEY] = self.specimen_charts.snapshot()
        if variants:
            state[VARIANTS_KEY] = variants
            # Keep the original top-level keys as the first plot for compatibility.
            state.update({key: value for key, value in variants[0]['settings'].items() if key in GROUP_DEFAULTS})
        return state

    def _capture_property_chart(self):
        values = {key: control.value for key, control in self.controls.items() if key in GROUP_DEFAULTS}
        values['properties_by_group_labels'] = dict(self._group_labels)
        for key in GROUP_DEFAULTS.keys() & self.axes.keys():
            auto, low, high, _ = self.axes[key]
            values[key] = None if auto.value else [low.value, high.value]
        values[TITLE_KEY] = self.title_inputs[GROUP_FAMILY].value.strip()
        values['properties_by_group_level'] = 'group'
        return values

    def _variable_options(self, selected=None):
        control = self.controls['properties_by_group_x_variable']
        selected = control.value if selected is None else selected
        variables = self.store.data.get('group_variables', {})
        options = [('Sample names', '')]
        options += [(variable_label(v), k) for k, v in variables.items()]
        if selected and selected not in dict((value, name) for name, value in options):
            options.append(('Unavailable variable · choose another', selected))
        control.options = options
        control.value = selected

    def _sync_property_title(self):
        ident = self.controls['properties_by_group_x_variable'].value
        variable = self.store.data.get('group_variables', {}).get(ident)
        properties = [key for key in ('ys', 'uts', 'el', 'ra') if self.controls['properties_by_group_show_' + key].value]
        self.title_inputs[GROUP_FAMILY].placeholder = ('Choose an available custom variable'
            if ident and variable is None else property_chart_title(variable, properties))

    def _apply_property_chart(self, values):
        old, self._paused = self._paused, True
        try:
            self._variable_options(values.get('properties_by_group_x_variable', ''))
            for key, control in self.controls.items():
                if key in GROUP_DEFAULTS:
                    control.value = values.get(key, GROUP_DEFAULTS[key])
            self._group_labels = dict(values.get('properties_by_group_labels', {}))
            self._sync_group_labels(force=True)
            for key in GROUP_DEFAULTS.keys() & self.axes.keys():
                auto, low, high, _ = self.axes[key]
                pair = values.get(key)
                auto.value = pair is None
                low.value, high.value = pair or AXIS_DEFAULTS[key]
            self.title_inputs[GROUP_FAMILY].value = values.get(TITLE_KEY, '')
            self._sync_property_title()
        finally:
            self._paused = old

    def _save_group_variable(self, ident, variable):
        variables = deepcopy(self.store.data.get('group_variables', {}))
        variables[ident] = variable
        self._save_group_variables(variables)

    def _save_group_variables(self, variables):
        self._save_variables(variables, 'group')

    def _save_specimen_variable(self, ident, variable):
        variables = deepcopy(self.store.data.get('specimen_variables', {}))
        variables[ident] = variable
        self._save_specimen_variables(variables)

    def _save_specimen_variables(self, variables):
        self._save_variables(variables, 'specimen')

    def _save_variables(self, variables, scope):
        validate_variables(variables, scope=scope)
        if not REQUIRED_VARIABLES[scope].keys() <= variables.keys():
            raise ValueError('Required variables cannot be deleted.')
        if not self.save_current():
            raise ValueError('Save the current analysis settings before updating variables.')
        project = deepcopy(self.store.data)
        minimums = project['group_variables'][SPECIMEN_COUNT].get('minimums', {})
        project[scope + '_variables'] = deepcopy(variables)
        project['group_variables'][SPECIMEN_COUNT]['minimums'] = minimums
        project = reconcile_specimen_counts(project, self.session.imported_counts)
        self.store.save(project)
        self.session.set_project(self.store.data)
        old, self._paused = self._paused, True
        try:
            self._variable_options()
            self.specimen_charts.refresh_variables()
        finally:
            self._paused = old
        self._changed()

    def _open_reduction_area(self):
        if self.workspace_popup.close() is False:
            return
        from tensile_reduction_area_view import ReductionAreaView
        if self.reduction_area is None:
            self.reduction_area = ReductionAreaView(self.w, self.store,
                lambda: self.session.specimen_variable_catalogue(self.controls['groups'].value),
                on_saved=self._reduction_area_saved, groups=lambda: list(self.controls['groups'].value))
            self.reduction_area_host.children = (self.reduction_area.popup.ui,)
        try:
            self.reduction_area.open()
        except Exception as error:
            self.save_status.value = '<b>Could not open reduction in area:</b> ' + escape(str(error))

    def _reduction_area_saved(self):
        # Measurement edits are durable immediately; external views refresh once
        # when the RA popup closes. Hydrating dropdowns must not trigger updates.
        old, self._paused = self._paused, True
        try:
            self.session.set_project(self.store.data)
            self._variable_options()
            self.specimen_charts.refresh_variables()
            self._specimen_variables_force = True
        finally:
            self._paused = old
        self._apply_analysis_changes(refresh_on_close=True)

    def _open_workspace_settings(self, key):
        if self.workspace_popup.close() is False:
            return
        if key == 'colours':
            self._sync_group_appearance()
        dismiss = self.workspace_popup.done
        dismiss.description = '×' if key == 'colours' else 'Done'
        dismiss.icon = '' if key == 'colours' else 'check'
        dismiss.tooltip = ('Save group edits and close.' if key == 'colours' else 'Close this window.')
        panel = self.workspace_panels[key]
        self._workspace_panel_open = key
        panel.selected_index = 0
        self.workspace_popup.open(panel.get_title(0), panel.children,
                                  height='min(760px, 88vh)' if key == 'variables' else None)

    def _save_workspace_settings_on_close(self):
        if self._workspace_panel_open == 'colours':
            return self.labels_editor.apply_pending()
        return True

    def _close_applied_appearance(self):
        if self._workspace_panel_open == 'colours':
            self.workspace_popup.close()

    def _close_workspace_settings(self):
        if self._workspace_panel_open is not None:
            self.workspace_panels[self._workspace_panel_open].selected_index = None
        self._workspace_panel_open = None

    def _specimen_variable_ids(self, groups):
        catalogue = self.session.specimen_variable_catalogue(ordered_groups(list(groups), self._display_order))
        self._specimen_variable_labels.update({row['id']: row['label'] for row in catalogue})
        self._specimen_numbers.update({row['id']: row['number'] for row in catalogue})
        return [row['id'] for row in catalogue]

    def _all_specimen_variable_ids(self):
        return self._specimen_variable_ids(self.session.files)

    @busy('Loading specimen locations…')
    def _refresh_specimen_variables(self, *, force=False, redraw=False):
        if force:
            self._specimen_variables_force = True
            self._specimen_variable_labels.clear()
            self._specimen_numbers.clear()
            self.specimen_variables._cancel_delete()
        if self.custom_variables_panel.selected_index is None or self.custom_variable_tabs.selected_index != 1:
            return
        try:
            identities = self._specimen_variable_ids(self.controls['groups'].value)
            order = identities
            if self.specimen_variables.all_groups.value:
                order = identities + [ident for ident in self._all_specimen_variable_ids() if ident not in identities]
            view = self.specimen_variables
            view.refresh(identities, order=order, force=self._specimen_variables_force, redraw=redraw)
            self._specimen_variables_force = False
        except Exception as error:
            self.specimen_variables.status.value = '<b>Could not load specimen locations:</b> ' + escape(str(error))

    def _refresh_group_choices(self, groups):
        """Update the picker without resetting the analysis or displayed results."""
        choices = sorted(set(self.session.files) | set(self.session.visible_groups(groups)))
        def group_label(group):
            label = (group[len(SAMPLE_GROUP_PREFIX):].removeprefix('Demo_') + ' (sample)'
                     if group.startswith(SAMPLE_GROUP_PREFIX) else group)
            return label if group in self.session.files else label + ' (unavailable)'
        self.controls['groups'].options = [(group_label(g), g) for g in choices]
        self.controls['groups'].value = tuple(self.session.visible_groups(groups))

    def _apply_graph(self, ident):
        self._cancel_delete_graph()
        old, self._paused = self._paused, True
        try:
            self.graph.value = ident
            graph = self._current()
            state = graph["settings"]
            self._color_slots = dict(state.get(COLOR_SLOTS, {}))
            self.name.value = graph["name"]
            # Preserve missing groups rather than silently dropping them on save.
            self._refresh_group_choices(state['groups'])
            self._variable_options(state.get('properties_by_group_x_variable', ''))
            self.considere_overview_x_auto.value = not state.get('considere_max_true_strain', 0)
            self.considere_overview_x_min_auto.value = state.get(
                'considere_overview_x_min_auto', not state.get('considere_min_true_strain', 0))
            for key, control in self.controls.items():
                value = state.get(key, {"color_palette": DEFAULT_PALETTE, "export_tables": False, "live_update": False, "plot_width": 640, "renderer": "static", "gallery_alignment": "left", "gallery_sizing": "same", "considere_min_true_strain": 0.0, "considere_max_true_strain": 0.0, **NECKING_DEFAULTS, **PROPERTY_DEFAULTS, **GROUP_DEFAULTS, **PLOT_DISPLAY_DEFAULTS}.get(key, control.value))
                if key == "groups":
                    value = tuple(self.session.visible_groups(value))
                if key == 'considere_min_true_strain' and self.considere_overview_x_min_auto.value:
                    value = state.get('considere_manual_min_true_strain', 1.0)
                if key == 'considere_max_true_strain':
                    value = value or state.get('considere_manual_max_true_strain') or 10.0
                if key == 'considere_layouts':
                    value = selected_layouts(state)
                if isinstance(control, (self.w.IntSlider, self.w.FloatSlider)):
                    control.min = min(control.min, value)
                    control.max = max(control.max, value)
                control.value = value
            for family, box in self.family_boxes.items():
                box.value = family in state["families"]
            self._display_order = list(state.get('group_order', []))
            self._sync_display_order()
            self._group_labels = dict(state.get('properties_by_group_labels', {}))
            self._sync_group_labels(force=True)
            for key, (auto, lo, hi, _) in self.axes.items():
                pair = state.get(key)
                auto.value = pair is None
                lo.value, hi.value = pair or AXIS_DEFAULTS[key]
            legacy = graph["definition"].get("titles", {})
            title_keys = {"landmark": "tensile_landmark_aligned", "pointwise": "tensile_averages_only", "comparison": "tensile_comparison", "representative": "tensile_representative", "work_hardening": "work_hardening_averages_only", "work_hardening_landmark": "work_hardening_landmark"}
            for family, control in self.title_inputs.items():
                control.value = graph["definition"].get("workbench_titles", {}).get(family, legacy.get(title_keys.get(family), ""))
            self.property_variants.load(state.get(VARIANTS_KEY), self._capture_property_chart())
            self.specimen_charts.load(state.get(SPECIMEN_VARIANTS_KEY))
            self.group_variables.refresh(self.controls['groups'].value, order=self._display_order, force=True)
            self._refresh_specimen_variables(force=True)
            self._sync_override_groups()
            self._sync_gauge_rows(force=True)
            self._sample_data_note()
            self._load_overrides()
            self._sync_group_appearance()
            self._sync_disabled()
            self._results, self._signature = [], None
            self.viewer.clear()
            self.tables.clear()
            self.table_export_button.disabled = True
            self.export_button.disabled = True
        finally:
            self._paused = old

    def _sync_disabled(self):
        old, self._paused = self._paused, True
        try:
            self.individual_display.value = ('both' if self.controls['show_both_versions'].value else
                'individuals' if self.controls['show_individuals'].value else 'groups')
        finally:
            self._paused = old
        self.palette_swatches.value = palette_preview(self.controls['color_palette'].value,
            self.session.engine.plt.rcParams['axes.prop_cycle'].by_key()['color'])
        self._sync_plot_controls()
        self.controls["show_individuals"].disabled = self.controls["show_both_versions"].value
        self.viewer.apply_layout()
        for family, settings in self.plot_settings.items():
            selected = (any(self.family_boxes[key].value for key in CONSIDERE_FAMILIES)
                        if family in CONSIDERE_FAMILIES else self.family_boxes[family].value)
            settings.layout.display = "" if selected else "none"

    def _sync_plot_controls(self):
        self._sync_property_title()
        for auto, lo, hi, _ in self.axes.values():
            lo.disabled = hi.disabled = auto.value

    def _individual_display_changed(self, change):
        if self._paused:
            return
        self._paused = True
        try:
            self.controls['show_both_versions'].value = change['new'] == 'both'
            if change['new'] != 'both':
                self.controls['show_individuals'].value = change['new'] == 'individuals'
        finally:
            self._paused = False
        self._changed()

    def _sync_display_order_buttons(self):
        options = list(self.display_order_select.options)
        selected = self.display_order_select.value
        index = options.index(selected) if selected in options else -1
        self.display_order_up.disabled = index <= 0
        self.display_order_down.disabled = index < 0 or index >= len(options) - 1

    def _sync_override_groups(self):
        """Follow presentation order without changing the group being edited."""
        options = ordered_groups(list(self.controls['groups'].value), self._display_order)
        if tuple(self.override_group.options) == tuple(options):
            return
        selected = self.override_group.value
        self._syncing_override_groups = True
        try:
            self.override_group.options = options
            self.override_group.value = selected if selected in options else next(iter(options), None)
        finally:
            self._syncing_override_groups = False
        if self.override_group.value != selected and not self._paused:
            self._load_overrides()

    def _sync_display_order(self):
        groups = sorted(self.controls['groups'].value)
        self._display_order += [g for g in groups if g not in self._display_order]
        selected = self.display_order_select.value
        options = ordered_groups(groups, self._display_order)
        if list(self.display_order_select.options) != options:
            self.display_order_select.options = options
        if selected in options:
            self.display_order_select.value = selected
        self._sync_display_order_buttons()
        self.specimen_charts.refresh_groups(options)

    def _move_display_order(self, direction):
        visible = list(self.display_order_select.options)
        selected = self.display_order_select.value
        if selected not in visible:
            return
        other = visible.index(selected) + direction
        if not 0 <= other < len(visible):
            return
        a, b = self._display_order.index(selected), self._display_order.index(visible[other])
        self._display_order[a], self._display_order[b] = self._display_order[b], self._display_order[a]
        self._sync_display_order()
        self._changed()

    def _sync_group_labels(self, *, force=False):
        groups = list(self.display_order_select.options)
        if not force and groups == list(self.group_label_fields):
            return
        old_rows = self.group_labels_box.children
        self.group_labels_box.children = ()
        for row in old_rows:
            for child in row.children:
                child.close()
            row.close()
        self.group_label_fields = {}
        rows = []
        for group in groups:
            field = self.w.Textarea(value=self._group_labels.get(group, ''), rows=2,
                placeholder='Automatic display name', continuous_update=False,
                layout=self.w.Layout(width='70%', min_width='160px'))
            field.observe(lambda change, group=group: self._group_label_changed(group, change['new']), names='value')
            self.group_label_fields[group] = field
            name = self.w.HTML(escape(group), layout=self.w.Layout(width='28%', min_width='100px'))
            rows.append(self._row([name, field]))
        self.group_labels_box.children = tuple(rows)

    def _group_label_changed(self, group, label):
        if self._paused:
            return
        if label.strip():
            self._group_labels[group] = label.strip()
        else:
            self._group_labels.pop(group, None)
        self._changed()

    def save_current(self):
        """Validate then autosave; never discard a conflicting external edit."""
        try:
            state = self.state()
            check = {**state, "groups": state["groups"] or ["draft"], "family": state["families"][0] if state["families"] else "landmark"}
            self.session._validate(check)
            # Preserve legacy gauge choices before replacing settings with the
            # current controls (which no longer contain analysis-wide gauge fields).
            project = migrate_group_gauges(self.store.data)
            graph = project["graphs"][self._index()]
            previous_groups = list(graph['settings']['groups'])
            graph["name"] = self.name.value.strip()
            # Hiding samples is not an analysis edit. Keep their previous selections
            # while saving changes to the visible research groups/settings.
            hidden = [g for g in graph['settings']['groups'] if self.session.hidden_sample_group(g)]
            # The order in state is an export snapshot, not an analysis setting.
            legacy_filters = ('despike', 'despike_window', 'despike_sigma', 'median', 'median_window',
                              'smooth', 'smooth_window')
            # Retain the old chart values for older Workbench versions, but never
            # feed them into current plots or the current export's effective settings.
            saved_state = {key: graph['settings'][key] for key in legacy_filters if key in graph['settings']}
            saved_state.update({key: value for key, value in state.items() if key != 'poly_order'})
            if hidden:
                previous_order = graph['settings']['groups']
                selected = set(state['groups']) | set(hidden)
                groups = [g for g in previous_order if g in selected]
                groups += [g for g in state['groups'] if g not in groups]
                graph["settings"] = {**saved_state, 'groups': groups}
            else:
                graph["settings"] = saved_state
            graph["definition"]["name"] = graph["name"]
            graph["definition"]["workbench_titles"] = {family: field.value.strip() for family, field in self.title_inputs.items()}
            graph['definition']['workbench_titles'][GROUP_FAMILY] = state[VARIANTS_KEY][0]['settings'].get(TITLE_KEY, '')
            graph['definition']['workbench_titles'][SPECIMEN_FAMILY] = state[SPECIMEN_VARIANTS_KEY][0]['settings'].get(TITLE_KEY, '')
            project["selected_graph"] = graph["id"]
            if project != self.store.data:
                self.store.save(project)
                self.session.set_project(self.store.data)
                old, self._paused = self._paused, True
                try:
                    self._refresh_graph_options()
                finally:
                    self._paused = old
            if previous_groups != graph['settings']['groups']:
                self.move_review.refresh()
            self._color_slots = dict(state[COLOR_SLOTS])
            self._show_saved()
            self._sync_override_groups()
            self._sync_automatic_color()
            self._sync_group_appearance()
            self._sync_gauge_rows()
            return True
        except Exception as error:
            self._save_error = str(error)
            self.save_status.value = "<b>Not saved:</b> " + escape(str(error))
            self.export_button.disabled = True
            return False

    def _show_plot_save_error(self):
        """Show the actual blocker where the user requested a plot update."""
        self._cancel_background(mark_stale=True)
        self.export_button.disabled = True
        message = getattr(self, '_save_error', 'Analysis settings could not be saved.')
        self.status.value = '<b>Plots not updated:</b> ' + escape(message)
        if not self.viewer.items:
            self.viewer.retain_items(set(), message='Plots not updated: ' + message)

    def _family_changed(self, change):
        """Deselecting output is a display edit, never a new calculation."""
        if self._paused:
            return
        if change['new']:
            self._changed(change)
            return
        families = [family for family, box in self.family_boxes.items() if box.value]
        self._plot_settings_pending = False
        self.export_button.disabled = True
        keys = {item['key'] for item in self.viewer.items if item['family'] in families}
        removed_keys = {item['key'] for item in self.viewer.items} - keys
        self.viewer.retain_items(keys, message=(
            'Selected plots have not been calculated. Click Update plots.' if families else
            'No plot types selected. Property tables remain available above.'))
        self._results = [result for result in self._results if result['state']['family'] in families]
        self._sync_disabled()
        saved = self.save_current()
        ready = False
        if saved and self._signature is not None:
            current = self._current_signature()
            previous_snapshot, current_snapshot = json.loads(self._signature), json.loads(current)
            previous_families = previous_snapshot[0]['settings']['families']
            # Removing a family cannot make unrelated stale settings current,
            # or make an added but uncalculated family ready for export.
            if set(families) <= set(previous_families):
                previous_snapshot[0]['settings']['families'] = current_snapshot[0]['settings']['families']
                ready = previous_snapshot == current_snapshot
            if ready:
                self._signature = current
        if self._live_context is not None:
            previous = json.loads(self._live_context['signature'])
            current = json.loads(self._current_signature())
            previous[0]['settings']['families'] = current[0]['settings']['families']
            if saved and previous == current:
                self._live_context['signature'] = self._current_signature()
                for key in removed_keys:
                    self._live_scheduler.remove(key)
            else:
                self._cancel_background(mark_stale=True)
        for result in self._results:
            result['state']['families'] = list(families)
        self._refresh_considere_axis_readouts(self.plot_picker._settings_family)
        self.details.value = '\n\n'.join(
            item['label'] + ':\n' + (item['result']['log'] if item.get('result') else item.get('error', 'Waiting to calculate.'))
            for item in self.viewer.items)
        self.export_button.disabled = not (saved and ready and self._results)
        if not saved:
            self._show_plot_save_error()
        elif not families:
            self.status.value = 'No plot types selected. Property tables remain available above.'
        elif ready:
            folded = sum(bool(item.get('pending')) for item in self.viewer.items)
            self.status.value = (f'{len(self._results)} plot{"s" if len(self._results) != 1 else ""} ready'
                + (f' · {folded} folded (calculate when opened)' if folded else '')
                + ' · no results exported.')
        elif self._live_context is not None and self._live_scheduler.busy:
            self.status.value = 'Plot removed. Remaining plots are updating in the background.'
        else:
            self.status.value = 'Plot removed. Update plots to apply the remaining pending settings.'

    def _changed(self, _=None):
        if self._paused:
            return
        if self.plot_picker.settings_open:
            self._plot_settings_pending = True
            self.export_button.disabled = True
            self._sync_plot_controls()
            self._refresh_considere_axis_readouts(self.plot_picker._settings_family)
            if self.controls['live_update'].value and self._background_scheduler() is not None:
                self._apply_analysis_changes()
            else:
                self._cancel_background(mark_stale=True)
            return
        self._apply_analysis_changes()

    def _apply_closed_plot_settings(self):
        pending, self._plot_settings_pending = self._plot_settings_pending, False
        if pending and not self._paused:
            self._apply_analysis_changes(refresh_on_close=True)

    @busy('Applying analysis settings…')
    def _apply_analysis_changes(self, *, refresh_on_close=False):
        self._sync_display_order()
        self._sync_group_labels()
        self.group_variables.refresh(self.controls['groups'].value, order=self._display_order)
        self._refresh_specimen_variables()
        self._cancel_delete_graph()
        self._sync_disabled()
        self.export_button.disabled = True
        if not self.save_current():
            self._show_plot_save_error()
            return
        if refresh_on_close and self._results and self._signature == self._current_signature():
            self.export_button.disabled = False
        elif refresh_on_close or self.controls["live_update"].value:
            self.update(save=False)
        else:
            self._cancel_background(mark_stale=True)
            self._refresh_properties()
            self.status.value = "Settings saved. Click <b>Update plots</b>; displayed plots may reflect previous settings."

    def _sync_automatic_color(self):
        # Selection edits can reclaim colours too. Keep the swatch in sync while
        # leaving a pending manual override alone.
        if self.override_group.value is not None and not self.override_color_enabled.value:
            from matplotlib.colors import to_hex
            colors = self.session.color_map(self.state(), {})
            self.override_color.value = to_hex(colors.get(self.override_group.value, '#1f77b4'))

    def _view_changed(self, change=None):
        """Layout, display width and export preferences do not invalidate curves."""
        if self._paused:
            return
        self.viewer.apply_layout()
        if not self.save_current():
            return
        for result in self._results:
            for key in VIEW_ONLY_SETTINGS:
                result["state"][key] = self.controls[key].value
        ready = bool(self._results) and self._signature == self._current_signature()
        self.export_button.disabled = not ready
        if change and change.get('owner') is self.controls['live_update'] and change['new'] and not ready:
            self.update(save=False)
        elif change and change.get('owner') is self.controls['live_update'] and not change['new']:
            self._cancel_background(mark_stale=True)
            if not ready:
                self.status.value = 'Automatic plot updates paused. Click Update plots when ready.'

    @busy('Loading analysis and sample groups…')
    def _graph_changed(self, change):
        if self._paused:
            return
        if change['new'] == NEW_GRAPH_ACTION:
            # Restore a real analysis before save_current/_index reads the selector.
            old, self._paused = self._paused, True
            try:
                self.graph.value = change['old']
            finally:
                self._paused = old
            self.new_graph()
            return
        try:
            project = deepcopy(self.store.data)
            project["selected_graph"] = change["new"]
            self.store.save(project)
            self.session.set_project(self.store.data)
            self._apply_graph(change["new"])
            self._show_saved()
            self._refresh_analysis_results()
        except Exception as error:
            self._paused = True
            self.graph.value = change["old"]
            self._paused = False
            self.save_status.value = "<b>Could not switch:</b> " + escape(str(error))

    @busy('Preparing analysis…')
    def new_graph(self, duplicate=False):
        if not self.save_current():
            return
        try:
            template = self._current() if duplicate else None
            self.store.add_graph(template)
            self.session.set_project(self.store.data)
            self._paused = True
            self._refresh_graph_options()
            self._apply_graph(self.store.data["selected_graph"])
            self._paused = False
            self._show_saved()
            self.status.value = "Analysis created and saved. Choose groups and the plots to display."
            self._refresh_properties()
            if duplicate and self.controls["live_update"].value:
                self.update(save=False)
        except Exception as error:
            self._paused = False
            self.save_status.value = "<b>Could not create analysis:</b> " + escape(str(error))

    @busy('Loading saved analysis definitions…')
    def reload_definitions(self, _=None):
        try:
            self.store.reload()
            upgraded = reconcile_specimen_counts(migrate_specimen_selections(migrate_group_gauges(self.store.data)),
                                                self.session.imported_counts)
            if upgraded != self.store.data:
                self.store.save(upgraded, reason='pre-migration')
            self.session.set_project(self.store.data)
            self._paused = True
            self._refresh_graph_options()
            self._apply_graph(self.store.data["selected_graph"])
            self._paused = False
            self._show_saved()
            self._refresh_analysis_results()
        except Exception as error:
            self._paused = False
            self.save_status.value = "<b>Reload failed:</b> " + escape(str(error))

    def _ask_delete_graph(self, _=None):
        if not self.save_current():
            return
        self._pending_delete = self.graph.value
        self.delete_message.value = ('Delete analysis <b>' + escape(self._current()['name'])
            + '</b>? Only its saved definition is removed. Data and exported files are untouched. '
              'You can restore it with Undo delete.')
        self.delete_confirmation.layout.display = ''

    def _cancel_delete_graph(self, _=None):
        self._pending_delete = None
        self.delete_confirmation.layout.display = 'none'

    def _after_graph_action(self, message):
        upgraded = migrate_specimen_selections(migrate_group_gauges(self.store.data))
        if upgraded != self.store.data:
            self.store.save(upgraded)
        self.session.set_project(self.store.data)
        self._refresh_graph_options()
        self._apply_graph(self.store.data['selected_graph'])
        self._show_saved()
        self._refresh_properties()
        if self.controls['live_update'].value:
            self.update(save=False)
        self.status.value = escape(message)

    def _confirm_delete_graph(self, _=None):
        ident = self._pending_delete
        if ident is None or ident != self.graph.value or not self.save_current():
            return
        try:
            name = self._current()['name']
            self.store.delete_graph(ident)
            self._after_graph_action(f'Deleted analysis “{name}”. Undo delete can restore it; data and exports are unchanged.')
        except Exception as error:
            self.save_status.value = '<b>Could not delete analysis:</b> ' + escape(str(error))

    def _undo_delete_graph(self, _=None):
        deleted = self.store.data.get('deleted_graphs', [])
        if not deleted:
            return
        # Widget hydration adds default fields on save. That is not a user edit
        # to the automatic empty draft and must not prevent its removal on Undo.
        untouched_draft = deleted[-1].get('replacement') == self._current()
        if not untouched_draft and not self.save_current():
            return
        try:
            self.store.undo_delete()
            self._after_graph_action('Deleted analysis restored, including its specimen selections.')
        except Exception as error:
            self.save_status.value = '<b>Could not restore analysis:</b> ' + escape(str(error))

    @busy('Applying specimen data-use settings…')
    def _specimen_changed(self, ident, included, reason, scope='global', action='selection', mode=None):
        if self._paused:
            return
        if not self.save_current():
            self._refresh_properties()
            return
        try:
            # Never apply a stale browser row to a different selected group/analysis.
            known = {r['specimen_id'] for group in self.state()['groups'] for r in self.session._load(group)}
            if ident not in known:
                raise ValueError('Specimen is no longer in this analysis. Reload its tables.')
            if action == 'reason':
                self._specimen_reason_changed(ident, reason, scope, mode)
                return
            project = deepcopy(self.store.data)
            spec = project['graphs'][self._index()]['definition']
            mode = mode if mode is not None else ('all' if included else 'exclude')
            validate_data_mode(mode)
            included = mode != 'exclude'
            overrides = spec.setdefault('specimen_inclusion_overrides', {})
            clear_disabled(spec, ('specimen_inclusion_overrides', 'specimen_exclusions'), ident)
            if action == 'inherit':
                overrides.pop(ident, None)
            elif scope == 'graph':
                overrides[ident] = {'included': included, 'mode': mode, 'reason': reason.strip()}
            else:
                # Normal Include changes are global. Existing explicit overrides
                # in other analyses remain deliberate exceptions.
                clear_disabled(project, ('specimen_exclusions', 'specimen_data_modes'), ident)
                exclusions = project.setdefault('specimen_exclusions', {})
                modes = project.setdefault('specimen_data_modes', {})
                if mode in ('all', 'exclude'):
                    modes.pop(ident, None)
                else:
                    modes[ident] = {'mode': mode, 'reason': reason.strip()}
                if included:
                    exclusions.pop(ident, None)
                else:
                    exclusions[ident] = reason.strip()
                overrides.pop(ident, None)
            if project != self.store.data:
                self.store.save(project)
                self.session.set_project(self.store.data)
            self._show_saved()
            self._results, self._signature = [], None
            self.export_button.disabled = True
            self.viewer.clear('Specimen selection changed. Update plots to use the saved selection.')
            self._load_overrides()
            self._refresh_properties()
            if self.controls['live_update'].value:
                self.update(save=False)
            else:
                self.status.value = ('Specimen selection saved ' + ('for this analysis.' if scope == 'graph' and action != 'inherit'
                    else 'globally; explicit analysis overrides remain in effect.' if action != 'inherit'
                    else 'using the global default.') + ' Tables updated; click Update plots when ready.')
        except Exception as error:
            self.save_status.value = '<b>Specimen selection not saved:</b> ' + escape(str(error))
            self._refresh_properties()

    def _specimen_reason_changed(self, ident, reason, scope, mode):
        """Save annotation-only edits without invalidating displayed plots."""
        background_active = (self._live_context is not None
                             and (self._live_scheduler.busy or self._signature is None))
        project = deepcopy(self.store.data)
        spec = project['graphs'][self._index()]['definition']
        selection = selection_state({'specimen_id': ident, 'source_file': ident}, spec, project)
        if selection['scope'] != scope or selection['mode'] != mode or mode == 'all':
            raise ValueError('Specimen data use changed. Reload its row before editing the reason.')
        ready = bool(self._results) and self._signature == self._current_signature()
        if scope == 'graph':
            spec['specimen_inclusion_overrides'][ident]['reason'] = reason.strip()
        elif mode == 'exclude':
            project['specimen_exclusions'][ident] = reason.strip()
        else:
            project['specimen_data_modes'][ident]['reason'] = reason.strip()
        changed = project != self.store.data
        if changed:
            self.store.save(project)
            self.session.set_project(self.store.data)
            if background_active:
                self._cancel_background(mark_stale=True)
        # Export provenance must use the saved note, while stale numerical
        # results must remain stale if some other setting already changed.
        if ready:
            for result in self._results:
                result['selection_signature'] = self.session.selection_signature()
                for key in ('specimen_inclusion_overrides', 'specimen_exclusions'):
                    if key in spec:result['graph_spec'][key] = deepcopy(spec[key])
                    else:result['graph_spec'].pop(key, None)
                for key in ('export_records', 'individual_export_records'):
                    if key not in result:continue
                    result[key] = {group: [
                        {**record, '_selection': {**record.get('_selection', {}), 'reason': reason.strip(),
                            **({'global_reason': reason.strip()} if scope == 'global' else {})}}
                        if specimen_id(record) == ident else record for record in rows]
                        for group, rows in result[key].items()}
            self._signature = self._current_signature()
        self.tables.update_exclusion_reason(ident, reason.strip(), scope)
        self._load_overrides()
        self._show_saved()
        self.status.value = 'Exclusion reason saved. Plots unchanged.'
        if changed and background_active and self.controls['live_update'].value:
            self.update(save=False)

    def _sync_gauge_rows(self, force=False):
        """Rebuild only on analysis/group changes, not while a row is being edited."""
        graph, w = self._current(), self.w
        groups = self.session.visible_groups(graph['settings']['groups'])
        if not force and self._gauge_graph_id == graph['id'] and tuple(self._gauge_rows) == tuple(groups):
            return
        self._gauge_sync = True
        previous = self.gauge_grid.children
        try:
            cells = [w.HTML('<b>' + title + '</b>') for title in ('Sample group', 'Target (mm)', 'Reconstruct')]
            cells[2].value = help_html('Reconstruct', self.gauge_help)
            self._gauge_rows = {}
            self._gauge_graph_id = graph['id']
            for group in groups:
                policy = group_policy(graph['settings'], graph['definition'], group)
                label = (group[len(SAMPLE_GROUP_PREFIX):].removeprefix('Demo_') + ' (sample)'
                         if group.startswith(SAMPLE_GROUP_PREFIX) else group)
                if group not in self.session.files:
                    label += ' (unavailable)'
                target = w.BoundedFloatText(value=policy['target_gauge_mm'], min=0,
                    max=max(100000, policy['target_gauge_mm']), step=1, continuous_update=False,
                    tooltip=label + ': target gauge length in mm; 0 means unset',
                    layout=w.Layout(width='135px', margin='0'))
                enabled = w.Checkbox(value=policy['enabled'], indent=False,
                    tooltip=label + ': use reconstructed post-peak strain',
                    layout=w.Layout(width='auto', margin='0'))
                self._gauge_rows[group] = (target, enabled)
                cells.extend([w.HTML(escape(label), layout=w.Layout(margin='0')), target, enabled])
                for control in (target, enabled):
                    control.observe(lambda change, group=group, graph_id=graph['id']:
                                    self._gauge_row_changed(group, graph_id), names='value')
            if not groups:
                cells.append(w.HTML('Select sample groups above to set their target gauges.',
                                    layout=w.Layout(grid_column='1 / -1')))
            self.gauge_grid.children = tuple(cells)
            self.gauge_message.value = ''
        finally:
            self._gauge_sync = False
        for control in previous:
            control.close()

    @busy('Updating gauge reconstruction…')
    def _gauge_row_changed(self, group, graph_id):
        if self._paused or self._gauge_sync or graph_id != self.graph.value or group not in self._gauge_rows:
            return
        target, enabled = self._gauge_rows[group]
        try:
            policy = validate_group_policy({'enabled': enabled.value, 'target_gauge_mm': target.value})
            if not self.save_current():
                raise ValueError('Analysis settings could not be saved; gauge settings were not applied.')
            project = deepcopy(self.store.data)
            project['graphs'][self._index()]['definition'].setdefault('gauge_reconstruction', {})[group] = policy
            self.store.save(project)
            self.session.set_project(self.store.data)
            self._show_saved()
            self._changed()
            self.gauge_message.value = 'Saved · ' + escape(group) + ': ' + escape(
                group_basis_label(self._current()['settings'], self._current()['definition'], group))
        except Exception as error:
            # An invalid edit must not look applied while calculations still use
            # the previous saved policy. Restore that row without another event.
            policy = group_policy(self._current()['settings'], self._current()['definition'], group)
            self._gauge_sync = True
            try:
                target.value, enabled.value = policy['target_gauge_mm'], policy['enabled']
            finally:
                self._gauge_sync = False
            self.gauge_message.value = '<b>Not saved:</b> ' + escape(str(error))

    def _sync_group_appearance(self):
        graph = self._current()
        groups = ordered_groups(list(self.controls['groups'].value), self._display_order)
        self.labels_editor.refresh(graph['id'], groups, graph['definition'],
            {group: self.session.engine.get_display_name(group) for group in groups},
            self.session.color_map(self.state(), {}))

    @busy('Applying labels and colours…')
    def _apply_group_appearance(self, analysis, edits):
        if analysis != self._current()['id']:
            raise ValueError('Return to the analysis being edited before applying these changes.')
        if not self.save_current():
            raise ValueError('Save the current analysis settings before applying labels and colours.')
        project = deepcopy(self.store.data)
        spec = project['graphs'][self._index()]['definition']
        for group, fields in edits.items():
            for field, edit in fields.items():
                key = {'label': 'name_overrides', 'nickname': 'nickname_overrides', 'color': 'color_overrides'}[field]
                values = spec.setdefault(key, {})
                if values.get(group) not in (edit['before'], edit['after']):
                    raise ValueError(f'{group}: saved {field} changed while you were editing. Discard edits to reload it.')
                if edit['after'] is None:
                    values.pop(group, None)
                else:
                    values[group] = edit['after']
        self.store.save(project)
        self.session.set_project(self.store.data)
        # The representative/modulus editors still share these legacy controls.
        # Keep their later Apply actions from restoring an old label or colour.
        group = self.override_group.value
        if group is not None:
            self.override_name.value = self.session.engine.get_display_name(group, spec.get('name_overrides'))
            color = spec.get('color_overrides', {}).get(group)
            self.override_color_enabled.value = color is not None
            self.override_color.value = color or self.session.color_map(self.state(), {})[group]
        if any('nickname' in fields for fields in edits.values()):
            if self.group_search.value.strip():
                self._filter_groups()
            table_pending = (self._live_scheduler is not None
                             and '__tables__' in self._live_scheduler.pending_keys)
            if table_pending:
                # Update presentation without duplicating the running numerical
                # calculation or making the previous table look current.
                state = self.state()
                colors = self.session.color_map(state, spec)
                nicknames = spec.get('nickname_overrides', {})
                labels = {**spec.get('name_overrides', {}), **nicknames}
                self.group_picker.set_presentation(colors, labels, nicknames)
                if self.tables.frames:
                    status = self.tables.status.value
                    self.tables.set_frames(self.tables.frames, color_map=colors, group_labels=labels,
                        group_order=state.get('group_order', []), group_nicknames=nicknames)
                    self.tables.status.value = status
            else:
                self._refresh_properties()
            self._refresh_gallery_short_names(spec.get('nickname_overrides', {}))
        if any(field != 'nickname' for fields in edits.values() for field in fields):
            self._changed()

    def _hover_groups(self, nicknames):
        if not nicknames:return {}
        names = self._current()['definition'].get('name_overrides', {})
        return {group: (self.session.engine.get_display_name(group, names), nicknames.get(group))
                for group in set(self.controls['groups'].value) | set(nicknames)}

    def _refresh_gallery_short_names(self, nicknames):
        hover_groups = self._hover_groups(nicknames)
        items = []
        for item in self.viewer.items:
            if item.get('hover_groups', {}) != hover_groups:
                item = {**item, 'hover_groups': hover_groups}
            if 'group_caption' in item:
                group, full_label, prefix, suffix = item['group_caption']
                label = prefix + (nicknames.get(group) or full_label) + suffix
                item = item if label == item['label'] else {**item, 'label': label}
            items.append(item)
        if any(old is not new for old, new in zip(self.viewer.items, items)):
            self.viewer.set_items(items)

    @busy('Loading sample-group settings…')
    def _load_overrides(self, _=None):
        if getattr(self, '_syncing_override_groups', False):
            return
        group = self.override_group.value
        if group is None:
            return
        spec = self._current()["definition"]
        self.override_name.value = self.session.engine.get_display_name(group, spec.get('name_overrides'))
        from matplotlib.colors import to_hex
        color = spec.get('color_overrides', {}).get(group)
        self.override_color_enabled.value = color is not None
        self.override_color.value = color or to_hex(self.session.color_map(self.state(), {}).get(group, '#1f77b4'))
        modulus = spec.get("youngs_modulus_overrides", {}).get(group)
        self.override_e_enabled.value = modulus is not None
        self.override_e.value = modulus/1000 if modulus is not None else self.controls["modulus_gpa"].value
        # A specimen-name menu needs the inventory, not full fitted properties.
        # Use verified loaded records when available; otherwise defer fitting
        # to the background calculation just as the specimen-variable menu does.
        rows = self.session._records.get(group)
        if rows is None:
            catalogue = self.session.instron.catalogue(group, self.session.files.get(group, []),
                self.session.engine.STRAIN_COLS,
                self.session.engine.STRESS_COLS + self.session.engine.FORCE_COLS)
            rows = [{**row, 'specimen_id': self.session.source_id(group, row['source_file'])}
                    for row in catalogue] if group in self.session.files else []
        rows = [r for r in rows if is_included(r, spec, self.store.data)]
        choices = [("Automatic: closest failure elongation", "")] + [(r["sample"], r["sample"]) for r in rows]
        saved = spec.get("representative_overrides", {}).get(group, "")
        if saved and saved not in [value for _, value in choices]:
            choices.append((saved + " (excluded/unavailable; automatic fallback)", saved))
        self.override_rep.options = choices
        self.override_rep.value = saved

    @busy('Applying analysis settings…')
    def _apply_overrides(self, _=None):
        if not self.save_current() or self.override_group.value is None:
            return
        try:
            project = deepcopy(self.store.data)
            spec = project["graphs"][self._index()]["definition"]
            group = self.override_group.value
            labels = spec.setdefault("name_overrides", {})
            if self.override_name.value.strip():
                labels[group] = self.override_name.value.strip()
            else:
                labels.pop(group, None)
            colors = spec.setdefault('color_overrides', {})
            if self.override_color_enabled.value:
                colors[group] = self.override_color.value
            else:
                colors.pop(group, None)
            modulus = spec.setdefault("youngs_modulus_overrides", {})
            if self.override_e_enabled.value:
                modulus[group] = self.override_e.value * 1000
            else:
                modulus.pop(group, None)
            representative = spec.setdefault("representative_overrides", {})
            if self.override_rep.value:
                representative[group] = self.override_rep.value
            else:
                representative.pop(group, None)
            self.store.save(project)
            self.session.set_project(self.store.data)
            self._show_saved()
            self._changed()
        except Exception as error:
            self.save_status.value = "<b>Override not saved:</b> " + escape(str(error))

    @busy('Reloading source data…')
    def _reload_data(self, _=None, *, plots=True):
        if self._busy or not self.save_current():
            return
        self.reload_button.disabled = self.tables_reload_button.disabled = True
        self.export_button.disabled = True
        self.table_export_button.disabled = True
        self._results, self._signature = [], None
        self.viewer.clear('Source files are being reloaded; previous plots have been cleared.')
        self.tables.clear('Reloading source CSVs and summaries…')
        try:
            self.session.reload_data()
            self._reset_folder_watch()
            self._save_reconciled_counts()
            self.move_review.refresh()
            self._show_saved()
            self._apply_graph(self.graph.value)
            if plots:
                self.update(save=False)
            else:
                self._refresh_properties()
                self.status.value = 'Data reloaded. Tables refreshed; click Update plots when ready.'
                self.viewer.clear('Data reloaded. Click Update plots when ready.')
        except Exception as error:
            self.status.value = "<b>Data reload failed:</b> " + escape(str(error))
            self.tables.status.value = self.status.value
        finally:
            self.reload_button.disabled = self.tables_reload_button.disabled = False

    def _filter_groups(self, _=None):
        from tensile_sources import prefix
        owner, query = self.project_filter.value, self.group_search.value.strip().casefold()
        source = next((s for s in self.session.sources if s['id'] == owner), None)
        def visible(group):
            belongs = (not owner or self.session.group_sources.get(group) == owner
                or (group not in self.session.files and source and
                    (group.startswith(prefix(source)) if prefix(source) else
                     not any(group.startswith(prefix(s)) for s in self.session.sources if prefix(s)))))
            return bool(belongs and (not query or query in group.casefold()
                or query in self.store.data.get('display_names', {}).get(group, '').casefold()
                or query in self._current()['definition'].get('nickname_overrides', {}).get(group, '').casefold()))
        self.group_picker.visible = visible
        self.group_picker._options_changed()

    def _start_folder_watch(self):
        from tensile_folder_watch import FolderPulse
        self._folder_watch = FolderPulse(self._poll_sources, layout=self.w.Layout(display='none'))
        self.ui.children = (*self.ui.children, self._folder_watch)
        self._reset_folder_watch()

    def _reset_folder_watch(self):
        from tensile_sources import FolderChanges, folder_snapshot
        try:
            self._folder_changes = FolderChanges(folder_snapshot(self.session.sources))
            self.folder_status.value = ''
        except OSError as error:
            self._folder_changes = FolderChanges({})
            self.folder_status.value = '<small>Folder watch will retry: ' + escape(str(error)) + '</small>'

    def _poll_sources(self):
        if self._paused or self._busy or self.activity.state.get('busy'):
            return
        from tensile_sources import folder_snapshot
        try:
            current = folder_snapshot(self.session.sources)
            if self._folder_changes is None:
                self._reset_folder_watch()
                return
            if not self._folder_changes.observe(current):
                return
            if not self.save_current():
                return
            before = self._folder_changes.accepted
            changed = {key for key in before.keys() | current.keys() if before.get(key) != current.get(key)}
            affected = set()
            previously_available = set(self.session.files)
            for group, owner in self.session.group_sources.items():
                relative = self.session.source_directories[group].relative_to(self.session.source_roots[group]).as_posix()
                if any(source == owner and (not path or relative == '.' or path.startswith(relative + '/'))
                       for source, path in changed):
                    affected.add(group)
            selected = self.controls['groups'].value
            background_active = (self._live_context is not None
                                 and (self._live_scheduler.busy or self._signature is None))
            ready = bool(self._results) and self._signature == self._current_signature()
            if set(selected) & affected:
                self._invalidate_watched_outputs()
            elif background_active:
                # Every reload advances the session epoch, even when only an
                # unselected folder changed. Retire the old request before its
                # callbacks can become permanently ineligible under that epoch.
                self._cancel_background(mark_stale=True)
            self.session.reload_data(preserve_groups=set(self.session.files) - affected)
            affected.update(set(self.session.files) ^ previously_available)
            self._save_reconciled_counts()
            self.move_review.refresh()
            old, self._paused = self._paused, True
            try:
                selected = self.controls['groups'].value
                choices = sorted(set(self.session.files) | set(selected))
                self.controls['groups'].options = [(g if g in self.session.files else g + ' (unavailable)', g) for g in choices]
                self.controls['groups'].value = selected
                self._filter_groups()
            finally:
                self._paused = old
            if set(selected) & affected:
                self._invalidate_watched_outputs()
            elif background_active:
                # Preserve the user's pending Update request, including an
                # explicit update made while automatic updates are paused.
                self.update(save=False)
            elif ready:
                # Reconciled counts in unrelated groups can change the global
                # signature without changing these completed selected plots.
                self._signature = self._current_signature()
            self._folder_changes.accept(current)
            missing = [s['name'] for s in self.session.sources if not Path(s['path']).is_dir()]
            self.folder_status.value = ('<small>Project folder unavailable: ' + escape(', '.join(missing))
                + '. Reconnect it in Projects.</small>') if missing else ''
        except Exception as error:
            self.folder_status.value = '<small>Folder refresh will retry: ' + escape(str(error)) + '</small>'

    def _invalidate_watched_outputs(self):
        self._results, self._signature = [], None
        self.viewer.clear('Source data changed. Update plots to calculate from the refreshed files.')
        self.tables.clear('Source data changed. Update tables to calculate from the refreshed files.')
        self.export_button.disabled = self.table_export_button.disabled = True

    def close(self):
        """Detach timers when the launcher replaces/restores a workspace."""
        self._paused = True
        if self._live_scheduler is not None:
            self._live_scheduler.close()
        if hasattr(self, '_folder_watch'):
            self._folder_watch.enabled = False
            self._folder_watch.close()
        self.labels_editor.close()
        self.tables.clear()
        self.viewer.clear()
        self.ui.close()

    def _move_applied(self, action='File identities updated'):
        """Refresh saved identities after one explicitly approved migration."""
        self.group_picker.display_names = self.store.data.get('display_names', {})
        self._apply_graph(self.store.data['selected_graph'])
        self._show_saved()
        self.viewer.clear(action + '. Click Update plots when ready.')
        self.tables.clear(action + '. Click Update tables when ready.')
        self.status.value = action + '; saved references updated and previous results cleared.'

    def _save_reconciled_counts(self):
        project = reconcile_specimen_counts(self.store.data, self.session.imported_counts)
        if project != self.store.data:
            self.store.save(project)
        self.session.set_project(self.store.data)

    def _sample_data_note(self):
        if self.session.show_sample_data and not self.session.sample_data_dir.is_dir():
            message = 'Bundled samples unavailable; your own data is unaffected.'
        else:
            message = ''
        self.sample_data_note.value = '<small>' + escape(message) + '</small>' if message else ''

    @busy('Loading sample groups…')
    def _sample_data_changed(self, change):
        if self._paused:
            return
        previous = self.session.show_sample_data
        selected = tuple(self.controls['groups'].value)
        background_active = (self._live_context is not None
                             and (self._live_scheduler.busy or self._signature is None))
        self.sample_data_toggle.disabled = True
        try:
            if not self.save_current():
                raise RuntimeError('Resolve the analysis-save warning before changing sample visibility.')
            ready = bool(self._results) and self._signature == self._current_signature()
            if background_active:
                self._cancel_background(mark_stale=True)
            self.session.show_sample_data = change['new']
            self.session.reload_data(sample_visibility_only=True)
            self._save_reconciled_counts()
            folder_backup_warning = save_sample_data_visibility(self.project_dir, change['new'])
        except Exception as error:
            self.session.show_sample_data = previous
            if background_active:
                self._cancel_background(mark_stale=True)
            try:
                self.session.reload_data(sample_visibility_only=True)
            except Exception:
                # The primary folder may have gone offline. Keep the preference
                # and report the original failure instead of a second UI error.
                self._results, self._signature = [], None
                self.export_button.disabled = True
            old, self._paused = self._paused, True
            try:
                self.sample_data_toggle.value = previous
            finally:
                self._paused = old
            self.status.value = '<b>Sample visibility not changed:</b> ' + escape(str(error))
        else:
            groups = self._current()['settings']['groups']
            if tuple(self.session.visible_groups(groups)) != selected:
                # Previously selected examples really entered/left the analysis.
                self._apply_graph(self.graph.value)
                self._refresh_properties()
                if self.controls['live_update'].value:
                    self.update(save=False)
                else:
                    self.status.value = 'Sample selection changed. Click Update plots when ready.'
            else:
                old, self._paused = self._paused, True
                try:
                    self._refresh_group_choices(groups)
                    self.group_variables.refresh(selected, order=self._display_order)
                    self._refresh_specimen_variables(force=True)
                finally:
                    self._paused = old
                # New example counts do not alter existing experimental plots.
                if ready:
                    self._signature = self._current_signature()
                elif background_active and self.controls['live_update'].value:
                    self.update(save=False)
            if folder_backup_warning:
                self.status.value += '<br><b>' + escape(folder_backup_warning) + '</b> Open Backups & restore to retry.'
        finally:
            self._sample_data_note()
            self.sample_data_toggle.disabled = False

    def _current_signature(self):
        graph = deepcopy(self._current())
        graph['definition'].pop('nickname_overrides', None)
        for key in VIEW_ONLY_SETTINGS:
            graph['settings'].pop(key, None)
        return json.dumps([graph, self.session.fit_signature(), self.store.data.get('specimen_exclusions', {}),
                           self.store.data.get('specimen_data_modes', {}), self.store.data.get('group_variables', {}),
                           self.store.data.get('specimen_variables', {})], sort_keys=True)

    def _fit_settings_saved(self):
        self.session.set_project(self.store.data)
        self._results, self._signature = [], None
        self.export_button.disabled = True
        self.viewer.clear('Specimen calculation settings changed. Update plots to use the saved settings.')
        self._show_saved()
        if self.controls['live_update'].value and self._background_scheduler() is not None:
            self.update(save=False)
        else:
            self._refresh_properties()

    def _saved_overrides_applied(self):
        """Invalidate results without doing expensive calculations on the settings page."""
        self.session.set_project(self.store.data)
        self._results, self._signature = [], None
        self.export_button.disabled = True
        self.table_export_button.disabled = True
        message = 'Saved specimen overrides changed. Update tables or plots to use the new settings.'
        self.viewer.clear(message)
        self.tables.clear(message)
        self._update_fit_warning()
        self._show_saved()
        self.status.value = message

    def _get_uts_settings(self, group=None):
        from tensile_settings import UTS_GROUP_OVERRIDES, uts_processing
        if group is None:
            return uts_processing(self.store.data)
        return self.store.data.get(UTS_GROUP_OVERRIDES, {}).get(group)

    @busy('Recalculating specimen properties…')
    def _apply_uts_settings(self, settings, group=None):
        from tensile_settings import UTS_GROUP_OVERRIDES, uts_processing
        if group is not None and group not in self.session.visible_groups(self.state()['groups']):
            raise ValueError('Select a sample group in the current analysis.')
        if not self.save_current():
            raise ValueError('The analysis could not be saved.')
        project = deepcopy(self.store.data)
        if group is None:
            project['uts_processing'] = uts_processing({'uts_processing': settings})
        elif settings is not None:
            project.setdefault(UTS_GROUP_OVERRIDES, {})[group] = uts_processing({'uts_processing': settings})
        else:
            project.get(UTS_GROUP_OVERRIDES, {}).pop(group, None)
            if not project.get(UTS_GROUP_OVERRIDES):
                project.pop(UTS_GROUP_OVERRIDES, None)
        if project != self.store.data:
            self.store.save(project)
            self._fit_settings_saved()

    def _change_fit_threshold(self, value):
        threshold = validate_threshold(value)
        if not self.save_current():
            raise ValueError('Save failed; the warning threshold was not changed.')
        project = deepcopy(self.store.data)
        project['yield_r2_warning'] = threshold
        if project != self.store.data:
            self.store.save(project)
            self._fit_settings_saved()

    @busy('Applying elastic-fit override…')
    def _apply_specimen_fit(self, ident, source_sha256, override, reason):
        """Validate preview and source, then atomically save a project-wide override."""
        if not self.save_current():
            raise ValueError('Save failed; the specimen fit was not changed.')
        payload = self._inspect_specimen(ident)
        record = payload['record']
        if (source_sha256 != record['source_sha256'] or
                hashlib.sha256(Path(record['source_file']).read_bytes()).hexdigest() != source_sha256):
            raise ValueError('Source data changed during review. Reload data before applying a fit.')
        project = deepcopy(self.store.data)
        before = deepcopy(project.get('specimen_fit_overrides', {}).get(ident))
        clear_disabled(project, ('specimen_fit_overrides',), ident)
        timestamp = datetime.now().astimezone().isoformat()
        if override is not None:
            candidate = deepcopy(override)
            candidate['source_sha256'] = source_sha256
            validate_override(candidate)
            fractions = payload['calculation']['fit_fractions']
            result = specimen_calculation(record, fractions, override=candidate)['properties']
            if result['Yield status'] != 'resolved':
                raise ValueError('Cannot apply this fit: ' + result['Notes'])
            automatic = specimen_calculation(record, fractions, override=None)['properties']
            import math
            fields = ('Yield (MPa)', 'Yield strain (%)', 'Fitted E (GPa)', 'Elastic fit R2', 'Elastic intercept (MPa)', 'Yield status', 'Notes')
            snapshot = {key: (automatic[key] if isinstance(automatic[key], str) or math.isfinite(automatic[key]) else None) for key in fields}
            candidate.update(reason=reason.strip(), saved_at=timestamp, automatic_snapshot=snapshot,
                             automatic_fit_fractions=list(fractions))
            validate_override(candidate, saved=True)
            project.setdefault('specimen_fit_overrides', {})[ident] = candidate
        else:
            candidate = None
            project.setdefault('specimen_fit_overrides', {}).pop(ident, None)
        if before == candidate:
            if project != self.store.data:
                self.store.save(project)
                self._fit_settings_saved()
            return
        project.setdefault('specimen_fit_history', []).append({'specimen_id': ident, 'saved_at': timestamp,
            'action': 'apply' if candidate else 'restore automatic', 'before': before, 'after': candidate})
        self.store.save(project)
        self._fit_settings_saved()

    @busy('Applying failure-elongation override…')
    def _apply_specimen_failure(self, ident, source_sha256, override, reason):
        """Validate against unchanged raw data, then save an endpoint for all analyses."""
        if not self.save_current():
            raise ValueError('Save failed; failure EL was not changed.')
        payload = self._inspect_specimen(ident)
        record = payload['record']
        if (source_sha256 != record['source_sha256'] or
                hashlib.sha256(Path(record['source_file']).read_bytes()).hexdigest() != source_sha256):
            raise ValueError('Source data changed during review. Reload data before changing failure EL.')
        project = deepcopy(self.store.data)
        before = deepcopy(project.get('specimen_failure_overrides', {}).get(ident))
        clear_disabled(project, ('specimen_failure_overrides',), ident)
        timestamp = datetime.now().astimezone().isoformat()
        candidate = None
        if override is not None:
            candidate = deepcopy(override)
            endpoint = manual_failure_endpoint(record, candidate)
            # Validate the exact trimmed prefix too, before committing any setting.
            trial = {**record, '_failure_override': {**candidate, 'source_sha256': source_sha256}}
            fracture_curve(trial)
            automatic = automatic_fracture_endpoint(record)
            import math
            fields = ('status', 'method', 'strain_pct', 'stress_mpa', 'row_before', 'time_s', 'reason', 'endpoint_kind')
            snapshot = {key: (value if isinstance(value, str) or (isinstance(value, (int, float)) and math.isfinite(value)) else None)
                        for key in fields for value in [automatic.get(key)]}
            candidate.update(source_sha256=source_sha256, reason=reason.strip(), saved_at=timestamp,
                             automatic_snapshot=snapshot, strain_pct=endpoint['strain_pct'], stress_mpa=endpoint['stress_mpa'])
            validate_failure_override(candidate, saved=True)
            project.setdefault('specimen_failure_overrides', {})[ident] = candidate
        else:
            project.setdefault('specimen_failure_overrides', {}).pop(ident, None)
        if before == candidate:
            if project != self.store.data:
                self.store.save(project)
                self._fit_settings_saved()
            return
        project.setdefault('specimen_failure_history', []).append({'specimen_id': ident, 'saved_at': timestamp,
            'action': 'apply' if candidate else 'restore automatic', 'before': before, 'after': candidate})
        self.store.save(project)
        self._fit_settings_saved()

    def _review_fits(self, _=None):
        self.properties_panel.selected_index = 0
        self.tables.filter.value = ''
        self.tables.review_only.value = True
        self.tables.show_inspector()
        ids = [ident for _, ident in self.tables.inspector.choice.options if ident]
        if ids:
            self.tables.inspector.select(ids[0])
        else:
            self.tables.tabs.selected_index = 0

    def _update_fit_warning(self, frames=None):
        samples = frames['tensile_samples'] if frames else None
        issues = len(frames.get('import_diagnostics', [])) if frames else 0
        import_note = (f'<div style="padding:9px;background:var(--tw-warning-bg,#fff4dc);color:var(--tw-warning-text,inherit);'
                       'border-left:3px solid var(--tw-warning-border,#d97706)">'
                       f'<b>{issues} import review {"item" if issues == 1 else "items"}</b> · '
                       'See filenames and reasons in Specimen properties.</div>') if issues else ''
        if samples is None or samples.empty:
            self.fit_warning.value = import_note
            self.fit_review_bar.layout.display = '' if issues else 'none'
            self.review_fits.disabled = not issues
            self.review_fits.layout.display = '' if issues else 'none'
            return
        flagged = samples[specimen_review_mask(samples)]
        self.fit_review_bar.layout.display = '' if len(flagged) or issues else 'none'
        self.review_fits.disabled = flagged.empty and not issues
        self.review_fits.layout.display = 'none' if self.review_fits.disabled else ''
        included = int(flagged['Included'].sum())
        withheld = int(flagged['Duplicate review'].ne('').sum()) if 'Duplicate review' in flagged else 0
        excluded = len(flagged) - included - withheld
        duplicate_note = f'{withheld} withheld pending duplicate review. ' if withheld else ''
        review_note = 'Other checks do not automatically exclude specimens.' if withheld else 'No automatic exclusion.'
        threshold = self.store.data.get('yield_r2_warning', .98)
        self.fit_warning.value = (
            f'<div style="padding:9px;background:var(--tw-warning-bg,#fff4dc);color:var(--tw-warning-text,inherit);'
            'border-left:3px solid var(--tw-warning-border,#d97706)">'
            f'<b>{len(flagged)} {"specimen needs" if len(flagged) == 1 else "specimens need"} review</b> · {included} included; {excluded} excluded. '
            + duplicate_note + f'Fit, fracture/EL, reconstruction or Instron checks. R² threshold {threshold:.5f}. {review_note}</div>'
            if len(flagged) else '')
        self.fit_warning.value += import_note

    def _inspect_specimen(self, ident):
        with redirect_stdout(io.StringIO()):
            payload = self.session.specimen_inspection(self.state(), self._current()['definition'], ident)
            samples = self.session.property_tables({**self.state(), 'groups': [payload['group']]},
                self._current()['definition'])['tensile_samples']
            matches = samples.loc[samples['Specimen ID'] == ident]
            if not matches.empty:
                payload['review'] = matches.iloc[0][['Checks', 'Reviewed checks', 'Review fingerprint', 'Needs review']].to_dict()
            return payload

    def _review_specimen_checks(self, ident, fingerprint, accepted):
        payload = self._inspect_specimen(ident)
        review = payload.get('review', {})
        if review.get('Review fingerprint') != fingerprint:
            raise ValueError('The checks changed. Inspect the updated checks before marking them reviewed.')
        if accepted and not review.get('Needs review'):
            raise ValueError('There are no pending checks to mark reviewed.')
        if accepted and hashlib.sha256(Path(payload['source_file']).read_bytes()).hexdigest() != payload['source_sha256']:
            raise ValueError('The source file changed. Reload data and inspect it again.')
        project = deepcopy(self.store.data)
        saved = project.setdefault('specimen_review_acknowledgements', {})
        if accepted:
            saved[ident] = {'fingerprint': fingerprint, 'checks': review['Checks'],
                            'saved_at': datetime.now().isoformat(timespec='seconds')}
        else:
            saved.pop(ident, None)
        self.store.save(project)
        self.session.set_project(self.store.data)
        # Keep the inspected specimen available after it leaves the review-only list.
        self.tables.review_only.value = False
        self._refresh_properties()
        self.tables.inspector.select(ident)

    @busy('Calculating specimen properties and tables…')
    def _refresh_properties(self):
        scheduler = self._background_scheduler()
        if scheduler is not None:
            self._update_background(self.state(), scheduler, tables_only=True)
            return
        state, spec = self.state(), self._current()['definition']
        colors = self.session.color_map(state, spec)
        labels = dict(spec.get('name_overrides', {}))
        nicknames = spec.get('nickname_overrides', {})
        labels.update(nicknames)
        self.group_picker.set_presentation(colors, labels, nicknames)
        table_key = self.session.property_table_key(state, spec)
        signature = json.dumps([self.session.data_generation, table_key, state.get('group_order', []), colors, labels, nicknames,
                                state['landmark_points']], sort_keys=True)
        if (self.tables.frames and table_key in self.session._property_frames
                and signature == getattr(self, '_table_view_signature', None)):
            return
        self.table_export_button.disabled = True
        self.tables.set_threshold(self.store.data.get('yield_r2_warning', .98))
        self._update_fit_warning()
        if not state['groups']:
            self.tables.clear()
            return
        self.tables_update_button.disabled = True
        keys = self._begin_table_update(state, spec)
        try:
            with redirect_stdout(io.StringIO()):
                frames = self.session.property_tables(state, spec)
            self.tables.set_frames(frames, color_map=colors, group_labels=labels,
                                   group_order=state.get('group_order', []), group_nicknames=nicknames)
            self._table_view_signature = signature
            self._ready_table_groups = keys
            self._update_fit_warning(frames)
            self.table_export_button.disabled = frames['tensile_samples'].empty and frames['import_diagnostics'].empty
        except Exception as error:
            self.tables.clear('<b>Property tables unavailable:</b> ' + escape(str(error)))
        finally:
            self.tables_update_button.disabled = False

    def _update_tables(self, _=None):
        if self.save_current():
            scheduler = self._background_scheduler()
            if scheduler is None:
                self._refresh_properties()
            else:
                self._update_background(self.state(), scheduler, tables_only=True)

    @busy('Exporting specimen tables…')
    def _export_properties(self, _=None):
        if not self.save_current():
            return
        self.table_export_button.disabled = True
        try:
            destination = self.session.export_properties(self.state(), self._current()['definition'],
                                                         significance_alpha=self.tables.significance.alpha)
            self.tables.status.value = 'Tables exported to <code>' + escape(str(destination)) + '</code>. No plots generated.'
        except Exception as error:
            self.tables.status.value = '<b>Table export failed:</b> ' + escape(str(error))
        finally:
            self.table_export_button.disabled = False

    def _considere_axis_fields(self, key, auto, manual):
        w = self.w
        for field in manual:
            field.style.description_width = 'initial'
        readouts = [w.Text(description=field.description, disabled=True, value='—',
                           style={'description_width': 'initial'}) for field in manual]
        self._considere_axis_readouts[key] = readouts
        row = w.Box(manual)
        row.add_class('tw-considere-axis-fields')
        switches = list(auto) if isinstance(auto, (tuple, list)) else [auto] * len(manual)
        def toggle(change=None):
            row.children = tuple(readout if switch.value else field
                                 for switch, readout, field in zip(switches, readouts, manual))
        for switch in dict.fromkeys(switches):
            switch.observe(toggle, names='value')
        toggle()
        return row

    def _refresh_considere_axis_readouts(self, family):
        if family not in CONSIDERE_FAMILIES:
            return
        boxes = self._considere_axis_readouts
        values = {key: [] for key in boxes}
        for result in self._results:
            if result['state']['family'] != family:
                continue
            fig = result['figure']
            data = fig._considere_axis_data
            log_y = fig.axes[0].get_yscale() == 'log'
            (xlo, xhi), y_base = fig._considere_auto_base
            overview_min = (xlo if self.considere_overview_x_min_auto.value else
                            self.controls['considere_min_true_strain'].value)
            overview_max = (xhi if self.considere_overview_x_auto.value else
                            self.controls['considere_max_true_strain'].value)
            values['overview_x'].append((xlo, xhi))
            if not (self.considere_overview_x_min_auto.value and self.considere_overview_x_auto.value):
                window = (overview_min, overview_max)
                y_overview = window_y_limits(data, window, log_y=log_y) if window[0] < window[1] else None
            else:
                y_overview = y_base
            if y_overview:
                values['considere_overview_ylim'].append(y_overview)
            auto_window = automatic_necking_window(data)
            values['necking_x'].append(auto_window)
            neck_window = (auto_window if self.controls['considere_necking_auto'].value else
                           tuple(self.controls[k].value for k in ('considere_necking_min', 'considere_necking_max')))
            if neck_window[0] < neck_window[1] and (y_neck := window_y_limits(data, neck_window, log_y=log_y)):
                values['considere_necking_ylim'].append(y_neck)
        for key, fields in boxes.items():
            for index, field in enumerate(fields):
                distinct = sorted({round(float(row[index]), 3) for row in values[key]})
                field.value = ('—' if not distinct else f'{distinct[0]:g}' if len(distinct) == 1
                               else f'{distinct[0]:g} to {distinct[-1]:g}')

    def _refresh_open_plots(self):
        if not self._paused:
            self.update(save=False, reuse_ready=True)

    def _background_scheduler(self):
        """Notebook callbacks use the running UI loop; headless calls stay synchronous."""
        if self._live_scheduler is None:
            import asyncio
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                return None
            from tensile_background import BackgroundPlots
            from tensile_live_plots import LivePlotScheduler
            self._live_scheduler = LivePlotScheduler(BackgroundPlots(), loop=loop)
        return self._live_scheduler

    def _cancel_background(self, *, mark_stale=False):
        table_pending = (self._live_scheduler is not None
                         and '__tables__' in self._live_scheduler.pending_keys)
        if self._live_scheduler is not None:
            self._live_scheduler.cancel()
        self._live_context = None
        if table_pending:
            self.tables.end_update('Not up to date. Update tables or plots to refresh.')
            self.table_export_button.disabled = True
        if mark_stale and any(item.get('updating') for item in self.viewer.items):
            self.viewer.reconcile_items([
                {**item, 'updating': False, 'stale': True} if item.get('updating') else item
                for item in self.viewer.items])

    def _live_is_current(self, generation):
        context = self._live_context
        return (not self._paused and context is not None
                and self._live_scheduler.is_current(generation)
                and context['generation'] == generation
                and context['data_generation'] == self.session.data_generation
                and context['signature'] == self._current_signature())

    def _table_group_keys(self, state, spec):
        return {group: (self.session.data_generation,
                       self.session.property_table_key({**state, 'groups': [group]}, spec))
                for group in state['groups']}

    def _begin_table_update(self, state, spec):
        keys = self._table_group_keys(state, spec)
        previous = getattr(self, '_ready_table_groups', {})
        pending = [group for group, key in keys.items() if previous.get(group) != key]
        catalogue = self.session.specimen_variable_catalogue(pending)
        self.tables.begin_update(pending, catalogue, state['groups'])
        return keys

    def _update_background(self, state, scheduler, *, tables_only=False):
        from tensile_background import capture_session
        self.export_button.disabled = True
        self._signature = None
        if not state['groups']:
            self.viewer.clear('Select sample groups to calculate plots.')
            self._results = []
            self.tables.clear()
            return
        epoch = self.session.data_generation
        if self._live_snapshot is None or self._live_snapshot[0] != epoch:
            self._live_snapshot = (epoch, capture_session(self.session))
        spec = deepcopy(self._current()['definition'])
        colors = self.session.color_map(state, spec)
        labels = {**spec.get('name_overrides', {}), **spec.get('nickname_overrides', {})}
        nicknames = spec.get('nickname_overrides', {})
        table_key = self.session.property_table_key(state, spec)
        table_signature = json.dumps([epoch, table_key, state.get('group_order', []), colors, labels, nicknames,
                                      state['landmark_points']], sort_keys=True)
        context = {'signature': self._current_signature(), 'data_generation': epoch,
                   'start': perf_counter(), 'table_key': table_key, 'table_signature': table_signature,
                   'colors': colors, 'labels': labels, 'nicknames': nicknames,
                   'table_state': deepcopy(state)}
        jobs = []
        if not self.tables.frames or table_signature != getattr(self, '_table_view_signature', None):
            jobs.append({'key': '__tables__', 'kind': 'tables', 'state': deepcopy(state), 'spec': spec})
            context['table_group_keys'] = self._begin_table_update(state, spec)
            self.table_export_button.disabled = True
        if tables_only:
            # Initial tables must also be asynchronous when automatic plots are
            # paused. Do not create plot cards or render a saved plot selection.
            context['tables_only'] = True
            self._live_context = context
            self.group_picker.set_presentation(colors, labels, nicknames)
            self.status.value = 'Loading specimen tables in the background. Controls remain available.'
            context['generation'] = scheduler.request(
                {'snapshot': self._live_snapshot[1], 'project': deepcopy(self.session.project), 'data_generation': epoch},
                jobs, on_result=self._live_plot_result, on_done=self._live_plots_done)
            return
        existing = {item['key']: item for item in self.viewer.items}
        items = []
        for item, render_state in self._plot_requests(state):
            previous = existing.get(item['key'], {})
            if self.viewer.is_folded(item['gallery']):
                items.append({**item, 'pending': True})
            elif (previous.get('result') is not None and previous.get('result_key') == item['render_key']
                  and previous['result'].get('fit_signature') == self.session.fit_signature()
                  and previous['result'].get('selection_signature') == self.session.selection_signature()):
                previous['result']['state']['families'] = list(state['families'])
                items.append({**item, 'result': previous['result'], 'result_key': item['render_key'],
                              'warning': previous.get('warning', '')})
            else:
                if previous.get('result') is not None:
                    item.update(result=previous['result'], result_key=previous.get('result_key'))
                items.append({**item, 'updating': True})
                jobs.append({'key': item['key'], 'kind': 'plot', 'state': render_state})
        self.viewer.reconcile_items(items)
        self._results = [item['result'] for item in items if item.get('result') is not None and not item.get('updating')]
        self._live_context = context
        self.group_picker.set_presentation(colors, labels, nicknames)
        self.status.value = ('Updating plots in the background. Controls remain available.' if jobs else
                             'Selected plots are up to date.')
        context['generation'] = scheduler.request(
            {'snapshot': self._live_snapshot[1], 'project': deepcopy(self.session.project), 'data_generation': epoch},
            jobs, on_result=self._live_plot_result, on_done=self._live_plots_done)

    def _live_plot_result(self, generation, job, result, error):
        if not self._live_is_current(generation):
            return
        if job['kind'] == 'tables':
            state, spec = self.state(), self._current()['definition']
            table_key = self.session.property_table_key(state, spec)
            submitted_key = result['table_key'] if error is None else self._live_context['table_key']
            if submitted_key != table_key:
                # Review acknowledgements can change table values while leaving
                # plot calculations valid. Never overwrite a newer table with
                # an earlier result (or an earlier calculation's error).
                frames = self.session._property_frames.get(table_key)
                if frames is None:
                    self.update(save=False)
                    return
            elif error is not None:
                self.tables.end_update('<b>Table update failed:</b> ' + escape(str(error)))
                return
            else:
                frames = result['frames']
                # Reuse the worker's measured records and fitted curves in the
                # inspector. Otherwise opening a fit repeats the entire group
                # calculation synchronously in the UI kernel.
                self.session._records.update(result.get('records', {}))
                self.session.import_issues.update(result.get('import_issues', {}))
            self.session._property_frames[table_key] = frames
            frames = {name: sort_group_frame(frame, state.get('group_order', []))
                      for name, frame in frames.items()}
            # Nicknames and display order can change without invalidating the
            # numerical job. Apply its frozen frames with current presentation.
            colors = self.session.color_map(state, spec)
            nicknames = spec.get('nickname_overrides', {})
            labels = {**spec.get('name_overrides', {}), **nicknames}
            self.tables.set_threshold(self.store.data.get('yield_r2_warning', .98))
            self.tables.set_frames(frames, color_map=colors, group_labels=labels,
                group_order=state.get('group_order', []), group_nicknames=nicknames)
            self._ready_table_groups = self._live_context.get('table_group_keys', {})
            self._table_view_signature = json.dumps([self.session.data_generation, table_key,
                state.get('group_order', []), colors, labels, nicknames, state['landmark_points']], sort_keys=True)
            self._update_fit_warning(frames)
            self.table_export_button.disabled = frames['tensile_samples'].empty and frames['import_diagnostics'].empty
            return
        previous = next((item for item in self.viewer.items if item['key'] == job['key']), None)
        if (previous is None or not self.family_boxes[previous['family']].value
                or self.viewer.is_folded(previous['gallery'])):
            return
        item = {key: value for key, value in previous.items()
                if key not in ('result', 'result_key', 'error', 'updating', 'stale')}
        if error is not None:
            item['error'] = str(error)
        else:
            result['state']['families'] = self.state()['families']
            for key in VIEW_ONLY_SETTINGS:
                result['state'][key] = self.controls[key].value
            item.update(result=result, result_key=item['render_key'])
            item['warning'] = result.get('preview_warning', '') or getattr(result['figure'], '_tensile_variable_warning', '')
        self.viewer.replace_item(item)
        self._results = [entry['result'] for entry in self.viewer.items
                         if entry.get('result') is not None and not entry.get('updating') and not entry.get('stale')]
        self._refresh_considere_axis_readouts(self.plot_picker._settings_family)

    def _live_plots_done(self, generation, errors):
        if not self._live_is_current(generation):
            return
        if self._live_context.get('tables_only'):
            self.status.value = ('Specimen tables could not be loaded; see the table status.' if errors else
                                 'Specimen tables ready. Click Update plots when needed.')
            return
        if any(item.get('updating') and not item.get('pending') for item in self.viewer.items):
            self._signature = None
            self.export_button.disabled = True
            self.viewer.reconcile_items([{**item, 'updating': False, 'stale': True}
                if item.get('updating') else item for item in self.viewer.items])
            self.status.value = '<b>Plot update could not be displayed.</b> Click Update plots to retry.'
            return
        self._signature = self._live_context['signature']
        self._results = [item['result'] for item in self.viewer.items
                         if item.get('result') is not None and not item.get('updating') and not item.get('stale')]
        folded = sum(bool(item.get('pending')) for item in self.viewer.items)
        failed = sum(bool(item.get('error')) for item in self.viewer.items)
        self.details.value = '\n\n'.join(item['label'] + ':\n' +
            (item['result']['log'] if item.get('result') else item.get('error', 'Waiting to calculate.'))
            for item in self.viewer.items)
        self.status.value = (f'{len(self._results)} plot{"s" if len(self._results) != 1 else ""} ready'
            + (f' · {folded} folded (calculate when opened)' if folded else '')
            + (f' · {failed} unavailable (see details)' if failed else '')
            + ' · no results exported.')
        self.export_button.disabled = not self._results

    def _plot_requests(self, state):
        """Describe selected plot cards without calculating their curves."""
        definition = self._current()['definition']
        nicknames = definition.get('nickname_overrides', {})
        colors = self.session.color_map(state, definition)
        variants = [False, True] if state["show_both_versions"] else [state["show_individuals"]]
        charts = []
        for family in PLOT_OUTPUT_ORDER:
            if family not in state['families']:
                continue
            if family == GROUP_FAMILY:
                charts.extend((family, chart, None) for chart in state[VARIANTS_KEY])
            elif family == SPECIMEN_FAMILY:
                charts.extend((family, chart, group) for chart in state[SPECIMEN_VARIANTS_KEY]
                              for group in ordered_groups(state['groups'], state.get('group_order', []))
                              if chart['settings'].get('properties_by_specimen_groups') is None
                              or group in chart['settings']['properties_by_specimen_groups'])
            elif family == CONSIDERE_SPECIMEN:
                charts.extend((family, None, group) for group in ordered_groups(state['groups'], state.get('group_order', [])))
            else:
                charts.append((family, None, None))
        for family, chart, group in charts:
            chart_state = {**state, **chart['settings']} if chart else state
            individual_chart = family == SPECIMEN_FAMILY
            family_variants = INDIVIDUAL_PLOT_VARIANTS.get(state.get(f'{family}_specimen_display'), variants)
            plot_variants = ([(False, region) for region in selected_layouts(state)] if family in CONSIDERE_FAMILIES else
                             [(v, None) for v in ([True] if individual_chart else
                               [False] if family == 'work_hardening_representative' else family_variants)])
            for individuals, region in plot_variants:
                label = dict((value, label) for label, value in FAMILIES)[family]
                location = gallery_location(family, label)
                chart_state = {**state, **chart['settings']} if chart else state
                chart_key = ''
                if chart:
                    label = 'Properties · ' + chart['name']
                    chart_key = '_' + chart['id']
                    chart_state['property_chart_id'] = chart['id']
                    chart_state['property_chart_name'] = chart['name']
                if group is not None:
                    chart_state = {**chart_state, 'groups': [group]}
                    prefix = label + ' · '
                    full_label = self.session.engine.get_display_name(group, definition.get('name_overrides', {}))
                    group_label = nicknames.get(group) or full_label
                    label = prefix + group_label
                    chart_key += '_' + hashlib.sha256(group.encode()).hexdigest()[:12]
                subtitle = 'individual specimens' if individual_chart else ("with individuals" if individuals else "without individuals")
                item = {"key": family + chart_key + ("_with" if individuals else "_without"), "label": label + " · " + subtitle}
                if family == 'work_hardening_representative':
                    item['label'] = label
                if region:
                    label += ' · ' + CONSIDERE_LABELS[region]
                    item = {"key": family + chart_key + '_' + region, "label": label}
                    chart_state = {**chart_state, 'considere_region': region}
                item['family'] = family
                item['gallery'] = location
                item['hover_groups'] = self._hover_groups(nicknames)
                if group is not None:
                    item['group_color'] = colors.get(group)
                    item['group_caption'] = (group, full_label, prefix,
                                             item['label'][len(prefix) + len(group_label):])
                render_state = {**chart_state, "graph_index": self._index(), "family": family, "show_individuals": individuals}
                item['render_key'] = (self.session.data_generation, self.session.preview_key(render_state))
                yield item, render_state

    def update(self, save=True, *, reuse_ready=False):
        if self._busy:
            return
        if save and not self.save_current():
            self._show_plot_save_error()
            return
        state = self.state()
        scheduler = self._background_scheduler()
        if scheduler is not None:
            try:
                self._update_background(state, scheduler)
            except Exception as error:
                self._cancel_background(mark_stale=True)
                self.export_button.disabled = True
                self.status.value = '<b>Plot update failed:</b> ' + escape(str(error))
            return
        previous = ({item['key']: item for item in self.viewer.items if item.get('result') is not None}
                    if reuse_ready and self._signature == self._current_signature() else {})
        self._results, self._signature = [], None
        self._refresh_considere_axis_readouts(self.plot_picker._settings_family)
        self.export_button.disabled = True
        self._refresh_properties()
        if not state["groups"] or not state["families"]:
            self.viewer.clear("No plot types selected. Property tables remain available above.")
            self.status.value = "Choose plot types when needed. Tables do not require a plot selection."
            return
        self._busy = True
        self.update_button.disabled = True
        self.status.value = "Updating selected plots…"
        start, items, messages, failed, deferred = perf_counter(), [], [], 0, 0
        try:
            requests = list(self._plot_requests(state))
            for item, render_state in requests:
                family, label, location = item['family'], item['label'], item['gallery']
                if self.viewer.is_folded(location):
                    items.append({**item, 'pending': True})
                    deferred += 1
                    continue
                if item['key'] in previous:
                    ready = previous[item['key']]
                    items.append(ready)
                    self._results.append(ready['result'])
                    messages.append(label + ":\n" + ready['result']['log'])
                    continue
                try:
                    if family in PROPERTY_FAMILIES:
                        item['warning'] = self.session.scatter_omission_warning(state, self._current()['definition'], family)
                    result = self.session.render(render_state)
                    if 'property_chart_id' in render_state:
                        item['warning'] = getattr(result['figure'], '_tensile_variable_warning', '')
                    self._results.append(result)
                    items.append({**item, "result": result, 'result_key': item['render_key']})
                    messages.append(label + ":\n" + result["log"])
                except Exception as error:
                    failed += 1
                    message = str(error)
                    items.append({**item, "error": message})
                    messages.append(label + ": " + message)
            if not requests:
                self.viewer.clear('No sample groups selected for specimen plots. Tick All sample groups or individual groups in their Settings.')
                self.status.value = 'Choose sample groups for the specimen plots. Workspace tables are unchanged.'
                return
            self.viewer.set_items(items)
            self._refresh_considere_axis_readouts(self.plot_picker._settings_family)
            self._signature = self._current_signature()
            if any(r['state']['family'] in CONSIDERE_FAMILIES for r in self._results):
                messages.insert(0, 'Considère: UTS and necking metrics are included in the calculation log and CSV when exporting plots.')
            self.details.value = "\n\n".join(messages)
            self.status.value = (f"{len(self._results)} plot{'s' if len(self._results) != 1 else ''} ready in {perf_counter()-start:.2f} s"
                                 + (f" · {deferred} folded (calculate when opened)" if deferred else "")
                                 + (f" · {failed} unavailable (see details)" if failed else "")
                                 + " · no results exported.")
            self.export_button.disabled = not self._results
        finally:
            self._busy = False
            self.update_button.disabled = False

    @busy('Exporting plots and results…')
    def _export(self, _=None):
        if not self._results or self._signature != self._current_signature() or not self.save_current():
            self.status.value = "Update the visible plots before exporting."
            return
        self.export_button.disabled = True
        try:
            destination = self.session.export(self._results, include_tables=self.controls["export_tables"].value,
                                              significance_alpha=self.tables.significance.alpha)
            self.status.value = "Exported the ready plots and settings to <code>" + escape(str(destination)) + "</code>"
        except Exception as error:
            self.status.value = "<b>Export failed:</b> " + escape(str(error))
        finally:
            self.export_button.disabled = False

    def show(self):
        from IPython.display import display
        display(self.ui)
        return self
