"""Content-verified identities: automatic local renames, reviewed group changes.

Only the personal project is changed; source CSVs are never edited or moved.
The index lives in that ignored project, not in shared deployment defaults.
"""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from pathlib import Path, PurePosixPath
import re

from tensile.data.selection import SAMPLE_GROUP_PREFIX, SAMPLE_ID_PREFIX, valid_specimen_id
from tensile.storage.overrides import DISABLED
from tensile.storage.locations import SPECIMEN_COUNT
from tensile.plotting.colors import COLOR_SLOTS

GROUP_MAPS = ('name_overrides', 'nickname_overrides', 'color_overrides', 'youngs_modulus_overrides',
              'representative_overrides', 'gauge_reconstruction')
SPECIMEN_MAPS = ('specimen_exclusions', 'specimen_data_modes',
                 'specimen_review_acknowledgements',
                 'specimen_fit_overrides', 'specimen_failure_overrides',
                 'specimen_inclusion_overrides')
HISTORIES = ('specimen_fit_history', 'specimen_failure_history')


def graph_blocks(project):
    yield from project.get('graphs', [])
    for entry in project.get('deleted_graphs', []):
        for key in ('graph', 'replacement'):
            if key in entry:
                yield entry[key]
    if 'new_graph_defaults' in project:
        yield project['new_graph_defaults']


def references(project):
    groups = set(project.get('display_names', {})) | set(project.get('uts_processing_group_overrides', {}))
    for ident, variable in project.get('group_variables', {}).items():
        groups.update(g for g, value in variable.get('values', {}).items()
                      if ident != SPECIMEN_COUNT or value > variable.get('minimums', {}).get(g, 0))
    area = project.get('reduction_in_area', {})
    groups.update(group for group in area.get('folder_groups', {}).values() if group)
    groups.update(entry['sample_group'] for entry in area.get('images', {}).values() if entry.get('sample_group'))
    specimens = {entry['specimen_id'] for entry in area.get('images', {}).values() if entry.get('specimen_id')}
    for variable in project.get('specimen_variables', {}).values():
        specimens.update(variable.get('values', {}))
    for block in [project, *(g.get('definition', {}) for g in graph_blocks(project))]:
        for key in SPECIMEN_MAPS:
            specimens.update(block.get(key, {}))
            specimens.update(block.get(DISABLED, {}).get(key, {}))
    for key in HISTORIES:
        specimens.update(e['specimen_id'] for e in project.get(key, []))
    for graph in graph_blocks(project):
        settings, definition = graph.get('settings', {}), graph.get('definition', {})
        for key in ('groups', 'group_order'):
            groups.update(settings.get(key, []))
        groups.update(settings.get('properties_by_group_labels', {}))
        for chart in [*settings.get('properties_by_group_variants', []), *settings.get('properties_by_specimen_variants', [])]:
            groups.update(chart.get('settings', {}).get('properties_by_group_labels', {}))
            groups.update(chart.get('settings', {}).get('properties_by_specimen_groups') or [])
        for key in GROUP_MAPS:
            groups.update(definition.get(key, {}))
    return ({g for g in groups if not g.startswith(SAMPLE_GROUP_PREFIX)},
            {s for s in specimens if not s.startswith(SAMPLE_ID_PREFIX)})


def under(ident, group):
    return ident.startswith(group + '/')


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def validate_tracking(project):
    tracking = project.get('data_move_tracking')
    if tracking is None:
        return
    if not isinstance(tracking, dict) or tracking.get('version') != 1:
        raise ValueError('Unsupported data-move index; existing settings were preserved.')
    if not isinstance(tracking.get('groups'), dict) or not isinstance(tracking.get('cache'), dict):
        raise ValueError('Invalid data-move index; existing settings were preserved.')
    known = tracking.get('known_groups', [])
    if not isinstance(known, list) or any(not valid_specimen_id(g) for g in known):
        raise ValueError('Invalid known group inventory.')
    review = tracking.get('review', {})
    if not isinstance(review, dict) or any(not valid_specimen_id(k) or not isinstance(v, str) for k, v in review.items()):
        raise ValueError('Invalid pending file-identity review.')
    for group, entry in tracking['groups'].items():
        if not valid_specimen_id(group) or group.startswith((SAMPLE_GROUP_PREFIX, SAMPLE_ID_PREFIX)):
            raise ValueError('Invalid research group in data-move index.')
        if (not isinstance(entry, dict) or not isinstance(entry.get('complete'), bool)
                or not isinstance(entry.get('files'), dict)):
            raise ValueError('Invalid data-move group inventory.')
        for ident, digest in entry['files'].items():
            if not valid_specimen_id(ident) or not under(ident, group) or not valid_hash(digest):
                raise ValueError('Invalid data-move file fingerprint.')
    for ident, entry in tracking.get('cache', {}).items():
        if (not valid_specimen_id(ident) or ident.startswith(SAMPLE_ID_PREFIX)
                or not isinstance(entry, dict) or not valid_hash(entry.get('sha256'))):
            raise ValueError('Invalid data-move fingerprint cache.')
        if any(not isinstance(entry.get(key), int) for key in ('size', 'mtime_ns', 'ctime_ns')):
            raise ValueError('Invalid data-move file metadata.')


def fingerprint(path, cached=None):
    before = path.stat()
    metadata = dict(size=before.st_size, mtime_ns=before.st_mtime_ns, ctime_ns=before.st_ctime_ns)
    if cached and all(cached.get(k) == v for k, v in metadata.items()):
        return cached
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_size, after.st_mtime_ns, after.st_ctime_ns):
        raise ValueError(f'File changed during move check: {path.name}. Reload data and retry.')
    return {**metadata, 'sha256': digest.hexdigest()}


def seed_legacy(project, history):
    """Older installations may already have hashes on manual overrides.

    These are partial evidence, not a fabricated full-group inventory. Settings
    for any other unverified specimens are explicitly left at their old IDs.
    """
    groups, _ = references(project)
    for key in ('specimen_fit_overrides', 'specimen_failure_overrides'):
        overrides = {**project.get(DISABLED, {}).get(key, {}), **project.get(key, {})}
        for ident, override in overrides.items():
            if ident.startswith(SAMPLE_ID_PREFIX) or not valid_hash(override.get('source_sha256')):
                continue
            owners = [g for g in groups if under(ident, g)]
            if owners:
                group = max(owners, key=len)
                if group not in history:
                    history[group] = {'complete': False, 'files': {}}
                # Never replace previously recorded content with an older override.
                history[group]['files'].setdefault(ident, override['source_sha256'])


def match_files(old, new, sources, targets):
    """Stable relative filenames disambiguate identical files within a group.

    Renamed files need a unique hash match. Never use names alone as evidence.
    """
    available, mapping = dict(targets), {}
    for ident, digest in sources.items():
        same = new + '/' + ident[len(old) + 1:]
        if available.get(same) == digest:
            mapping[ident] = same
            available.pop(same)
    for ident, digest in sources.items():
        if ident in mapping:
            continue
        matches = [p for p, sha in available.items() if sha == digest]
        if len(matches) != 1:
            return None
        mapping[ident] = matches[0]
        available.pop(matches[0])
    return mapping


def scan_moves(project, root, files, *, force_groups=(), source_id=None, source_path=None, non_specimen_ids=(), source_available=None):
    """Compare content before paths, retaining unresolved identities across reloads.

    This function only proposes changes. Local renames can be applied by the UI;
    changes of sample group always require approval. No source files are edited.
    """
    validate_tracking(project)
    root = Path(root)
    identify = source_id or (lambda group, path: Path(path).relative_to(root).as_posix())
    tracking = deepcopy(project.get('data_move_tracking', {'version': 1, 'groups': {}, 'cache': {}}))
    history = tracking['groups']
    seed_legacy(project, history)
    # Older indexes included summary CSVs. Positively identified reports are
    # metadata, not specimen identities; changing labels must not quarantine data.
    for entry in history.values():
        for ident in non_specimen_ids:
            entry['files'].pop(ident, None)
    known_groups = set(tracking.get('known_groups', history))
    group_refs, specimen_refs = references(project)
    current, cache, warnings, failed = {}, deepcopy(tracking['cache']), [], set()

    def relevant(group):
        return group in history or group in group_refs or any(under(s, group) for s in specimen_refs)

    def read_group(group):
        manifest = {}
        try:
            for path in files[group]:
                path = Path(path)
                ident = identify(group, path)
                cached = None if group in force_groups else tracking['cache'].get(ident)
                info = fingerprint(path, cached)
                cache[ident] = info
                manifest[ident] = info['sha256']
            if manifest:
                current[group] = {'complete': True, 'files': manifest}
        except (OSError, ValueError) as error:
            failed.add(group)
            warnings.append(f'{group}: move check incomplete — {error}')

    for group in sorted(group_refs - files.keys() - history.keys()):
        warnings.append(f'{group}: no earlier file fingerprints are available to verify a move. '
                        'Restore the original location and reload once to establish move protection, '
                        'or reselect the group and review its settings manually.')
    for group in files:
        if not group.startswith(SAMPLE_GROUP_PREFIX) and relevant(group):
            read_group(group)
    unavailable = {g for g in history if source_available and not source_available(g)}
    warnings.extend(f'{g}: source folder unavailable; saved identities retained until it reconnects.' for g in sorted(unavailable))
    displaced = {g: {p: sha for p, sha in entry['files'].items()
                    if current.get(g, {}).get('files', {}).get(p) != sha}
                 for g, entry in history.items() if g not in failed and g not in unavailable}
    # Expand only when an indexed identity changed. This also catches swaps at
    # occupied paths, unlike an existence-only check.
    if any(displaced.values()):
        for group in files:
            if not group.startswith(SAMPLE_GROUP_PREFIX) and group not in current and group not in failed:
                read_group(group)
    live = {p: (g, sha) for g, entry in current.items() for p, sha in entry['files'].items()}
    stable = {p for g, entry in history.items() for p, sha in entry['files'].items()
              if live.get(p) == (g, sha)}
    available = {p: value for p, value in live.items() if p not in stable}
    review, proposals, handled = {}, [], set()

    def propose(old, new, mapping, kind):
        mapping = {a: b for a, b in mapping.items() if a != b or old != new}
        if not mapping:
            return
        unresolved = sorted(s for s in specimen_refs if under(s, old)
                            and s not in mapping and s not in stable)
        proposals.append(dict(old=old, new=new, mapping=mapping, kind=kind,
            target=current[new], unresolved=unresolved,
            partial_evidence=not history[old]['complete'], blocked=''))
        handled.update(mapping)

    # Whole-group renames carry group settings only for a unique new group.
    for old, missing in displaced.items():
        if not missing or old in files:
            continue
        baseline = history[old]
        candidates = []
        for new, entry in current.items():
            sources, targets = baseline['files'], entry['files']
            if baseline['complete'] and Counter(sources.values()) != Counter(targets.values()):
                continue
            if Counter(sources.values()) - Counter(targets.values()):
                continue
            candidates.append((new, match_files(old, new, sources, targets)))
        if len(candidates) == 1 and candidates[0][1] is not None and candidates[0][0] not in known_groups:
            new, mapping = candidates[0]
            propose(old, new, mapping, 'group')
        elif len(candidates) > 1 or (candidates and candidates[0][1] is None):
            warnings.append(f'{old}: ambiguous move (duplicate contents or multiple matching groups). No settings migrated.')
            handled.update(missing)
            for new, _ in candidates:
                for ident in current[new]['files']:
                    review[ident] = 'Ambiguous group identity; review the moved groups.'

    # Reserve unchanged identities, then require a unique content match in both
    # directions. Do not let iteration order assign identical renamed copies.
    remaining = {p: (g, sha) for g, moved in displaced.items() for p, sha in moved.items() if p not in handled}
    target_claims = Counter(b for proposal in proposals for b in proposal['mapping'].values())
    matches = {}
    for ident, (old, digest) in remaining.items():
        candidates = [p for p, (g, sha) in available.items() if sha == digest and not target_claims[p]
                      and (old in files or g in known_groups)]
        matches[ident] = candidates
    claims = Counter(p for candidates in matches.values() for p in candidates)
    batches = {}
    for ident, candidates in matches.items():
        old, _ = remaining[ident]
        if len(candidates) == 1 and claims[candidates[0]] == 1:
            target = candidates[0]
            new = live[target][0]
            batches.setdefault((old, new), {})[ident] = target
        else:
            reason = ('Ambiguous file identity; multiple copies match.' if candidates else
                      'Indexed file missing or contents changed; saved settings retained at the original path.')
            warnings.append(f'{ident}: {reason}')
            for target in candidates:
                review[target] = reason
        if ident in live:
            review[ident] = 'Indexed contents changed; restore the original data or resolve its identity before using results.'
    for (old, new), mapping in batches.items():
        propose(old, new, mapping, 'rename' if old == new else 'specimens')

    claims = Counter(b for proposal in proposals for b in proposal['mapping'].values())
    for proposal in proposals:
        if any(claims[b] > 1 for b in proposal['mapping'].values()):
            proposal['blocked'] = 'Multiple missing groups match this destination. Resolve the ambiguity first.'
        else:
            try:
                migrate_settings(project, proposal, audit=False)
            except ValueError as error:
                proposal['blocked'] = str(error)
        for target in proposal['mapping'].values():
            review[target] = proposal['blocked'] or (
                'Sample-group change pending approval; results withheld.' if proposal['kind'] != 'rename'
                else 'Verified rename pending settings transfer; results withheld.')
    for old, missing in displaced.items():
        if missing and old not in files and not any(p['old'] == old for p in proposals):
            warnings.append(f'{old}: saved files unavailable or ambiguous; settings retained at their original paths.')
    for group in failed:
        for path in files[group]:
            review[identify(group, path)] = 'File identity check incomplete; reload when the source is available.'
    # Never overwrite an old digest just because that path still exists. Keep
    # pending targets unindexed, so another reload cannot turn a move into a copy.
    for group, entry in current.items():
        if not relevant(group):
            continue
        previous = history.get(group)
        if previous is None:
            accepted = {p: sha for p, sha in entry['files'].items() if p not in review}
            if accepted:
                history[group] = {'complete': len(accepted) == len(entry['files']), 'files': accepted}
        else:
            for ident, digest in entry['files'].items():
                if ident not in review:
                    previous['files'].setdefault(ident, digest)
            if not displaced.get(group):
                previous['complete'] = True
    if not any(displaced.values()) and not failed and not unavailable:
        tracking['known_groups'] = sorted(g for g in files if not g.startswith(SAMPLE_GROUP_PREFIX))
    tracking['cache'], tracking['review'] = cache, review
    return tracking, proposals, warnings


def automatic_move(proposal):
    """A complete unique group rename or a verified local rename is routine."""
    return not proposal['blocked'] and (proposal.get('kind') == 'rename' or
        proposal.get('kind') == 'group' and not proposal['partial_evidence'] and not proposal['unresolved'])


def remap_keys(block, key, mapping):
    """Apply swaps/cycles in one pass; never overwrite an unmapped destination."""
    if key not in block:
        return
    values, moved = block[key], {}
    for old, value in values.items():
        new = mapping.get(old, old)
        if new in moved and moved[new] != value:
            raise ValueError(f'Conflicting {key} settings at {new}; nothing will be overwritten.')
        moved[new] = value
    block[key] = moved


def migrate_settings(project, proposal, *, audit=True, automatic=False):
    """Pure, atomic application of a verified automatic or explicitly approved change."""
    result = deepcopy(project)
    old, new, specimens = proposal['old'], proposal['new'], proposal['mapping']
    kind = proposal.get('kind', 'group' if old != new else 'rename')
    groups = {old: new} if kind == 'group' and old != new else {}
    inventories = result.get('data_move_tracking', {}).get('groups', {})
    destination = inventories.get(new, {}).get('files', {})
    for source, target in specimens.items():
        if (target in destination and target not in specimens
                and destination[target] != proposal['target']['files'][target]):
            raise ValueError(f'Conflicting indexed specimen at {target}; its old identity must be resolved first.')
    remap_keys(result, 'display_names', groups)
    remap_keys(result, 'uts_processing_group_overrides', groups)
    for ident, variable in result.get('group_variables', {}).items():
        if ident == SPECIMEN_COUNT:
            # Discovery may already have seeded a minimum at the new path.
            # Preserve the larger planned total; this is not a conflicting measurement.
            for key in ('values', 'minimums'):
                values = variable.get(key, {})
                if old in groups and old in values:
                    values[new] = max(values.get(new, 0), values.pop(old))
        else:
            remap_keys(variable, 'values', groups)
    for variable in result.get('specimen_variables', {}).values():
        remap_keys(variable, 'values', specimens)
    area = result.get('reduction_in_area', {})
    remap_keys(area, 'selected', specimens)
    for folder,group in area.get('folder_groups',{}).items():
        area['folder_groups'][folder] = groups.get(group,group)
    for entry in area.get('images', {}).values():
        if kind == 'specimens' and entry.get('specimen_id') in specimens:
            entry['sample_group'] = new
        if entry.get('sample_group') in groups:entry['sample_group']=groups[entry['sample_group']]
        entry['specimen_id'] = specimens.get(entry.get('specimen_id'), entry.get('specimen_id', ''))
    for key in SPECIMEN_MAPS:
        remap_keys(result, key, specimens)
        remap_keys(result.get(DISABLED, {}), key, specimens)
    for key in HISTORIES:
        for event in result.get(key, []):
            if event['specimen_id'] in specimens:
                event.setdefault('original_specimen_id', event['specimen_id'])
                event['specimen_id'] = specimens[event['specimen_id']]
    for graph in graph_blocks(result):
        settings, definition = graph.get('settings', {}), graph.get('definition', {})
        for key in ('groups', 'group_order'):
            if key in settings:
                settings[key] = list(dict.fromkeys(groups.get(g, g) for g in settings[key]))
        remap_keys(settings, 'properties_by_group_labels', groups)
        remap_keys(settings, COLOR_SLOTS, groups)
        for chart in [*settings.get('properties_by_group_variants', []), *settings.get('properties_by_specimen_variants', [])]:
            remap_keys(chart['settings'], 'properties_by_group_labels', groups)
            selected = chart['settings'].get('properties_by_specimen_groups')
            if selected is not None:
                chart['settings']['properties_by_specimen_groups'] = list(dict.fromkeys(groups.get(g, g) for g in selected))
        representatives = definition.get('representative_overrides', {})
        if old in representatives:
            matches = {PurePosixPath(b).stem for a, b in specimens.items()
                       if PurePosixPath(a).stem == representatives[old]}
            if len(matches) > 1:
                raise ValueError(f'Ambiguous representative specimen in {old}.')
            if matches:
                if kind == 'specimens':
                    # A representative belongs to its group, not its new home.
                    representatives.pop(old)
                else:
                    representatives[old] = matches.pop()
        for key in GROUP_MAPS:
            remap_keys(definition, key, groups)
        for key in SPECIMEN_MAPS:
            remap_keys(definition, key, specimens)
            remap_keys(definition.get(DISABLED, {}), key, specimens)
    for block in [result, *(g.get('definition', {}) for g in graph_blocks(result))]:
        for key in SPECIMEN_MAPS:
            if set(block.get(key, {})) & set(block.get(DISABLED, {}).get(key, {})):
                raise ValueError(f'Conflicting active and disabled {key} settings after move.')
    if audit:
        result.setdefault('data_move_history', []).append({
            'approved_at': datetime.now(timezone.utc).isoformat(),
            'old_group': old, 'new_group': new, 'specimen_paths': dict(specimens),
            'unresolved_paths': proposal['unresolved'], 'kind': kind,
            'basis': 'SHA-256 verified; automatic rename' if automatic else 'SHA-256 verified; user approved'})
        tracking = result.setdefault('data_move_tracking', {'version': 1, 'groups': {}, 'cache': {}})
        if kind == 'group':
            tracking['groups'].pop(old, None)
            tracking['groups'][new] = deepcopy(proposal['target'])
        else:
            source_files = tracking['groups'].setdefault(old, {'complete': False, 'files': {}})['files']
            for ident in specimens:
                source_files.pop(ident, None)
            target_files = tracking['groups'].setdefault(new, {'complete': False, 'files': {}})['files']
            for ident in specimens.values():
                target_files[ident] = proposal['target']['files'][ident]
        for ident in set(specimens) | set(specimens.values()):
            tracking.get('review', {}).pop(ident, None)
    return result


def forget_group(project, group, *, live_groups=()):
    """Forget a removed group's preferences and tracking, not its source files.

    No deletion log or tombstone is created. Other live groups retain their
    specimen settings, including when an old group folder became a container.
    """
    if not valid_specimen_id(group) or group.startswith((SAMPLE_GROUP_PREFIX, SAMPLE_ID_PREFIX)):
        raise ValueError('Only a specific research group can be forgotten.')
    if group in live_groups:
        raise ValueError('This group is available again. Reload and review it before forgetting settings.')
    result = deepcopy(project)
    def owned(ident):
        return under(ident, group) and not any(under(ident, live) for live in live_groups)
    area = result.get('reduction_in_area', {})
    for folder,assigned in area.get('folder_groups',{}).items():
        if assigned==group:area['folder_groups'][folder]=''
    for entry in area.get('images', {}).values():
        if entry.get('sample_group')==group:entry['sample_group']=''
        if owned(entry.get('specimen_id', '')):
            entry['specimen_id'] = ''
            entry['match_note'] = 'Previous specimen group was forgotten; choose a specimen.'
    if 'selected' in area:
        area['selected'] = {ident: value for ident, value in area['selected'].items() if not owned(ident)}
    result.get('display_names', {}).pop(group, None)
    result.get('uts_processing_group_overrides', {}).pop(group, None)
    for variable in result.get('group_variables', {}).values():
        variable.get('values', {}).pop(group, None)
        variable.get('minimums', {}).pop(group, None)
    for variable in result.get('specimen_variables', {}).values():
        variable['values'] = {ident: value for ident, value in variable.get('values', {}).items() if not owned(ident)}
    for block in [result, *(g.get('definition', {}) for g in graph_blocks(result))]:
        for key in SPECIMEN_MAPS:
            if key in block:
                block[key] = {ident: value for ident, value in block[key].items() if not owned(ident)}
            parked = block.get(DISABLED, {})
            if key in parked:
                parked[key] = {ident: value for ident, value in parked[key].items() if not owned(ident)}
                if not parked[key]:
                    parked.pop(key)
            if not parked:
                block.pop(DISABLED, None)
    for graph in graph_blocks(result):
        settings, definition = graph.get('settings', {}), graph.get('definition', {})
        for key in ('groups', 'group_order'):
            if key in settings:
                settings[key] = [g for g in settings[key] if g != group]
        settings.get('properties_by_group_labels', {}).pop(group, None)
        settings.get(COLOR_SLOTS, {}).pop(group, None)
        for chart in [*settings.get('properties_by_group_variants', []), *settings.get('properties_by_specimen_variants', [])]:
            chart.get('settings', {}).get('properties_by_group_labels', {}).pop(group, None)
            selected = chart.get('settings', {}).get('properties_by_specimen_groups')
            if selected is not None:
                chart['settings']['properties_by_specimen_groups'] = [g for g in selected if g != group]
        for key in GROUP_MAPS:
            definition.get(key, {}).pop(group, None)
    for key in HISTORIES:
        if key in result:
            result[key] = [e for e in result[key] if not owned(e['specimen_id'])]
    tracking = result.get('data_move_tracking', {})
    tracking.get('groups', {}).pop(group, None)
    if 'cache' in tracking:
        tracking['cache'] = {ident: item for ident, item in tracking['cache'].items() if not owned(ident)}
    if 'data_move_history' in result:
        result['data_move_history'] = [e for e in result['data_move_history']
                                      if group not in (e.get('old_group'), e.get('new_group'))]
    # Clean up a dismissal saved by the earlier UI, without maintaining a log.
    if 'data_move_dismissed_groups' in result:
        result['data_move_dismissed_groups'] = [g for g in result['data_move_dismissed_groups'] if g != group]
        if not result['data_move_dismissed_groups']:
            result.pop('data_move_dismissed_groups')
    return result
