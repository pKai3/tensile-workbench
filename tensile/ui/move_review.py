"""Per-group approval UI for content-verified data relocations."""
from copy import deepcopy
from html import escape

from tensile.data.moves import scan_moves, migrate_settings, references, forget_group, automatic_move
from tensile.ui.activity import busy
from tensile.ui.help import notice_widget


class MoveReview:
    def __init__(self, widgets, store, session, *, before_apply, after_apply, reload_data, after_forget=None):
        self.w, self.store, self.session = widgets, store, session
        self.before_apply, self.after_apply = before_apply, after_apply
        self.after_forget = after_forget or after_apply
        self._pending_forget = None
        self._owned = []
        self.summary = notice_widget(widgets)
        self.message = notice_widget(widgets)
        self.rows = widgets.VBox(layout=widgets.Layout(width='100%'))
        self.check = widgets.Button(description='Check now', icon='refresh',
            tooltip='Moves are checked automatically at startup and after project-folder changes settle while the page is visible and idle. Check now forces an immediate reload. Unchanged same-group renames reconnect automatically. Complete group renames also reconnect automatically; transfers into existing groups require review.', layout=widgets.Layout(width='auto'))
        self.check.on_click(lambda _: reload_data())
        self.forget_message = widgets.HTML()
        self.confirm_forget = widgets.Button(description='Confirm forget', button_style='danger')
        self.cancel_forget = widgets.Button(description='Cancel')
        self.confirm_forget.icon, self.confirm_forget.tooltip = 'trash', 'Clear the removed group’s saved settings and tracking. Source files are kept.'
        self.cancel_forget.icon, self.cancel_forget.tooltip = 'times', 'Keep the group’s saved settings and close this confirmation.'
        self.confirm_forget.on_click(lambda _: self._forget())
        self.cancel_forget.on_click(lambda _: self._cancel_forget())
        self.confirmation = widgets.VBox([self.forget_message,
            widgets.HBox([self.confirm_forget, self.cancel_forget])], layout=widgets.Layout(display='none'))
        self.ui = widgets.VBox([
            self.summary, self.message, self.confirmation, self.rows], layout=widgets.Layout(width='100%', display='none', margin='0'))

    @busy('Checking for moved sample groups…')
    def refresh(self):
        self._cancel_forget()
        self.check.disabled = True
        self.summary.value = 'Checking data-folder identities…'
        committed = False
        try:
            tracking, proposals, warnings = scan_moves(
                self.store.data, self.session.data_dir, getattr(self.session, 'identity_files', self.session.files),
                source_id=getattr(self.session, 'source_id', None),
                source_path=getattr(self.session, 'source_path', None),
                source_available=getattr(self.session, 'source_available', None),
                non_specimen_ids=getattr(self.session, 'non_specimen_ids', ()))
            automatic = [p for p in proposals if automatic_move(p)]
            if automatic:
                if not self.before_apply():
                    raise ValueError('Resolve the analysis-save warning before reconnecting renamed files.')
                # Re-read every affected group before committing the automatic batch.
                tracking, proposals, warnings = scan_moves(
                    self.store.data, self.session.data_dir, getattr(self.session, 'identity_files', self.session.files),
                    force_groups=[p['new'] for p in automatic],
                    source_id=getattr(self.session, 'source_id', None),
                    source_path=getattr(self.session, 'source_path', None),
                    source_available=getattr(self.session, 'source_available', None),
                    non_specimen_ids=getattr(self.session, 'non_specimen_ids', ()))
                automatic = [p for p in proposals if automatic_move(p)]
            project = deepcopy(self.store.data)
            project['data_move_tracking'] = tracking
            for proposal in automatic:
                project = migrate_settings(project, proposal, automatic=True)
            if project != self.store.data:
                self.store.save(project, reason='pre-migration' if automatic else 'autosave')
                committed = bool(automatic)
                self.session.set_project(self.store.data)
            if automatic:
                self.after_apply()
            self._draw([p for p in proposals if p not in automatic], warnings)
            if automatic:
                count = sum(len(p['mapping']) for p in automatic)
                self.ui.layout.display = ''
                self.message.value = f'Reconnected {count} unchanged renamed file(s), including any verified group renames. Saved settings preserved.'
            else:
                self.message.value = ''
        except Exception as error:
            self.ui.layout.display = ''
            self.summary.value = '<b>Move check unavailable.</b>'
            self.message.value = escape(str(error)) + (' Settings were saved; reload the Workbench to refresh the view.'
                                                     if committed else ' No relocation settings were applied.')
            self._clear_rows()
        finally:
            self.check.disabled = False

    def _clear_rows(self):
        self.rows.children = ()
        for widget in reversed(self._owned):
            widget.close()
        self._owned = []

    def _draw(self, proposals, warnings):
        self._clear_rows()
        known, _ = references(self.store.data)
        known.update(self.store.data.get('data_move_tracking', {}).get('groups', {}))
        missing = sorted(known - self.session.files.keys(), key=len, reverse=True)
        notices = [(warning, next((g for g in missing if warning.startswith(g + ':')), None))
                   for warning in warnings]
        count = len(proposals)
        self.summary.value = (f'<b>{count} file/group change(s) need your OK.</b> These results are withheld pending review.' if count
                              else '' if not notices
                              else '<b>Move protection: review needed.</b> No settings migrated.')
        self.ui.layout.display = '' if count or notices else 'none'
        children = []
        for proposal in proposals:
            old, new = escape(proposal['old']), escape(proposal['new'])
            pairs = ''.join('<li>' + escape(a) + ' → ' + escape(b) + '</li>'
                            for a, b in proposal['mapping'].items())
            detail = (f'<b>{old} → {new}</b><br>{len(proposal["mapping"])} unchanged CSV file(s) matched. '
                      'Review this group before transferring analysis selections, specimen overrides/exclusions, '
                      'data-use modes, labels, colours, gauges and other group settings.')
            if proposal.get('kind') == 'specimens':
                detail = (f'<b>{old} → {new}</b><br>{len(proposal["mapping"])} unchanged specimen file(s) moved into another group. '
                          'Only specimen settings, fits, exclusions and RA assignments follow these files. '
                          'The destination keeps its group settings; existing analysis group selections stay unchanged. '
                          'A moved representative is cleared from its former group. Results are withheld until approved.')
            elif proposal.get('kind') == 'rename':
                detail = f'<b>{old}</b><br>Unchanged files renamed within this group. Resolve the conflict below to reconnect their settings.'
            if proposal['partial_evidence']:
                detail += '<br><b>Partial evidence:</b> matched saved override fingerprints; no older full-group inventory exists.'
            if proposal['unresolved']:
                detail += '<br><b>Not migrated (no verified file match):</b> ' + escape(', '.join(proposal['unresolved']))
            detail += '<details><summary>Review matched file paths</summary><ul>' + pairs + '</ul></details>'
            if proposal['blocked']:
                detail += '<br><b>Blocked:</b> ' + escape(proposal['blocked'])
            text = self.w.HTML(detail)
            button = self.w.Button(description='OK, migrate settings', button_style='warning', icon='exchange',
                                   tooltip='Transfer the reviewed group’s saved settings to the matched new location. This does not move source files.',
                                   disabled=bool(proposal['blocked']), layout=self.w.Layout(width='auto', align_self='flex-start'))
            button.on_click(lambda _, p=proposal, b=button: self._approve(p, b))
            row = self.w.VBox([text, button], layout=self.w.Layout(
                width='100%', border='1px solid var(--tw-warning-border,#dfb45c)', padding='10px', margin='4px 0'))
            self._owned.extend([text, button, row])
            children.append(row)
        for warning, group in notices:
            notice = self.w.HTML(escape(warning))
            controls = [notice]
            if group is not None:
                forget = self.w.Button(description='Forget group', icon='trash',
                    tooltip='Clear this removed group’s saved references and tracking; asks for confirmation',
                    layout=self.w.Layout(width='auto', align_self='flex-start'))
                forget.on_click(lambda _, g=group: self._ask_forget(g))
                controls.append(forget)
                self._owned.append(forget)
            row = self.w.VBox(controls, layout=self.w.Layout(width='100%', margin='4px 0'))
            children.append(row)
            self._owned.extend([notice, row])
        self.rows.children = tuple(children)

    def _ask_forget(self, group):
        self._pending_forget = group
        self.forget_message.value = ('<b>Forget ' + escape(group) + '?</b> This removes its saved analysis selections, '
            'labels, specimen overrides/exclusions and tracking/history. No forgotten-group log is kept. '
            'Source files and exports are untouched; specimen settings belonging to other available groups are kept.')
        self.confirmation.layout.display = ''

    def _cancel_forget(self):
        self._pending_forget = None
        self.confirmation.layout.display = 'none'

    @busy('Clearing removed-group settings…')
    def _forget(self):
        group = self._pending_forget
        if group is None:
            return
        try:
            if not self.before_apply():
                return
            self.session.reload_data()
            project = forget_group(self.store.data, group, live_groups=self.session.files)
            self.store.save(project)
            self.session.set_project(self.store.data)
        except Exception as error:
            self.message.value = '<b>Group not forgotten:</b> ' + escape(str(error))
            return
        self._cancel_forget()
        try:
            self.after_forget()
            self.refresh()
            self.message.value = 'Forgot ' + escape(group) + '. Its saved references and tracking were cleared. No source files deleted.'
        except Exception as error:
            self.message.value = '<b>Group forgotten.</b> Reload the workbench to refresh the view: ' + escape(str(error))

    @busy('Verifying move and migrating settings…')
    def _approve(self, proposal, button):
        button.disabled = self.check.disabled = True
        try:
            if not self.before_apply():
                raise ValueError('Resolve the analysis-save warning before approving a move.')
            # Rediscover and verify at approval, not just against stale UI/cache.
            self.session.reload_data()
            tracking, proposals, _ = scan_moves(self.store.data, self.session.data_dir,
                getattr(self.session, 'identity_files', self.session.files), force_groups=(proposal['new'],),
                source_id=getattr(self.session, 'source_id', None),
                source_path=getattr(self.session, 'source_path', None),
                source_available=getattr(self.session, 'source_available', None),
                non_specimen_ids=getattr(self.session, 'non_specimen_ids', ()))
            fresh = next((p for p in proposals if p['old'] == proposal['old'] and p['new'] == proposal['new']
                          and p.get('kind') == proposal.get('kind')), None)
            if (not fresh or fresh['blocked'] or any(fresh[k] != proposal[k]
                    for k in ('new', 'mapping', 'target', 'unresolved', 'partial_evidence'))):
                raise ValueError('Files or settings changed, or the match is now ambiguous. '
                                 'Check for moved groups again and review the new proposal.')
            project = deepcopy(self.store.data)
            project['data_move_tracking'] = tracking
            project = migrate_settings(project, fresh)
            self.store.save(project, reason='pre-migration')
            self.session.set_project(self.store.data)
        except Exception as error:
            self.message.value = '<b>Move not applied:</b> ' + escape(str(error))
        else:
            try:
                self.after_apply()
                self.refresh()
                self.message.value = 'Approved: ' + escape(proposal['old']) + ' → ' + escape(proposal['new']) + '. Source files were not changed.'
            except Exception as error:
                self.message.value = '<b>Migration saved.</b> Reload the workbench to refresh the view: ' + escape(str(error))
        finally:
            if button.comm is not None:
                button.disabled = bool(proposal['blocked'])
            self.check.disabled = False
