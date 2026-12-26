"""Large microscope measurement popup, using the Workbench project store."""
from tensile.paths import APP_ROOT
from html import escape
from pathlib import Path
import uuid

import anywidget
import traitlets

from tensile.ui.popup import SettingsPopup
from tensile.analysis.reduction_area import (ReductionAreaStore, result_for, active_images, catalogue_group,
                                    image_match, folder_identity, MATCH_OPTIONS, is_declared_calibration)


class ImageMeasurement(anywidget.AnyWidget):
    image_id = traitlets.Unicode('').tag(sync=True)
    image_uri = traitlets.Unicode('').tag(sync=True)
    shape = traitlets.Dict(default_value=None, allow_none=True).tag(sync=True)
    crop = traitlets.Dict(default_value=None, allow_none=True).tag(sync=True)
    can_undo = traitlets.Bool(False).tag(sync=True)
    calibration_mode = traitlets.Bool(False).tag(sync=True)
    status = traitlets.Unicode('').tag(sync=True)
    revision = traitlets.Int(0).tag(sync=True)
    _esm = APP_ROOT/'web/static/tensile-ra-measure.js'
    _css = '''
    .tw-ra-dialog {height:96dvh!important;max-height:96dvh!important;padding:14px!important;}
    .tw-ra-dialog .tw-settings-body {overflow:hidden!important;margin-top:8px;}
    .tw-ra-panel,.tw-ra-tabs,.tw-ra-tabs > .widget-tab-contents {height:100%;min-height:0!important;overflow:hidden!important;}
    .tw-ra-tabs {display:flex;flex-direction:column;}
    .tw-ra-tabs > .widget-tab-contents {flex:1;padding:8px!important;}
    .tw-ra-measure-page {height:100%;min-height:0!important;overflow:hidden;gap:4px;}
    .tw-ra-navigation {flex:0 0 auto;gap:6px;align-items:center;}
    .tw-ra-workspace {display:grid!important;grid-template-columns:minmax(0,1fr) 216px 360px;gap:12px;width:100%;flex:1 1 0;min-height:0!important;overflow:hidden;align-items:start;}
    .tw-ra-workspace > * {min-width:0!important;max-width:100%;}
    .tw-ra-measure {width:100%;height:100%;min-height:0;min-width:0;display:flex;flex-direction:column;color:var(--tw-text,#24354a);}
    .tw-ra-measure .ra-tools {display:flex;gap:4px;flex-wrap:wrap;align-items:center;flex:0 0 auto;}
    .tw-ra-measure button,.tw-ra-measure select {font:inherit;border:1px solid var(--tw-control-border,#b6c1cd);border-radius:5px;padding:4px 6px;background:var(--tw-control-bg,#fff);color:var(--tw-control-text,#24354a);}
    .tw-ra-measure button {cursor:pointer;}.tw-ra-measure button:disabled{opacity:.45;cursor:default;}
    .tw-ra-measure .ra-reading {padding:5px 0;font-variant-numeric:tabular-nums;font-weight:600;flex:0 0 auto;}
    .tw-ra-measure .ra-view {position:relative;overflow:auto;background:#171c24;flex:1 1 0;min-height:0;}
    .tw-ra-measure canvas {display:block;touch-action:none;cursor:crosshair;outline:none;}
    .tw-ra-panel .ra-loupe {box-sizing:border-box;pointer-events:none;width:100%;padding:7px;background:#202630;color:#fff;border:1px solid #d600ff;border-radius:6px;font-size:11px;font-variant-numeric:tabular-nums;}
    .tw-ra-preview-column > .jupyter-widgets {margin:0;width:100%;min-width:0;box-sizing:border-box;}
    .tw-ra-preview-column .widget-html-content {width:100%;min-width:0;box-sizing:border-box;}
    .tw-ra-preview-host {width:100%;box-sizing:border-box;}
    .tw-ra-panel .ra-loupe canvas {display:block;width:100%;height:auto;aspect-ratio:1;background:#161a21;}
    .tw-ra-controls {width:100%!important;min-width:0!important;gap:4px;}
    .tw-ra-controls .jupyter-widgets {margin-left:0;margin-right:0;max-width:100%;}
    .tw-ra-controls .widget-dropdown select,.tw-ra-controls input {min-width:0!important;}
    .tw-ra-controls .widget-toggle-buttons .widget-toggle-button {width:140px;}
    .tw-ra-controls .widget-html-content {line-height:1.35;}
    .tw-ra-controls .widget-html-content p {margin:6px 0;}
    .tw-ra-panel .ra-tools label {white-space:nowrap;}
    .tw-ra-measure .ra-hint {font-size:12px;color:var(--tw-muted,#526170);padding-top:4px;flex:0 0 auto;}
    .tw-ra-source .widget-html-content {overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px;}
    .tw-ra-manage {height:100%;min-height:0;overflow:hidden;gap:8px;}
    .tw-ra-records {width:100%;min-width:0;}
    .tw-ra-records table {width:100%;table-layout:fixed;border-collapse:collapse;}
    .tw-ra-records th,.tw-ra-records td {padding:7px 5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;text-align:left;border-bottom:1px solid var(--tw-border,#d5dde6);}
    .tw-ra-folder-row {display:grid!important;grid-template-columns:minmax(100px,1fr) minmax(200px,1.1fr) minmax(310px,1fr);gap:8px;}
    .tw-ra-folder-row > * {min-width:0!important;width:100%!important;max-width:100%;margin:0;}
    @media (max-width:1200px) {.tw-ra-workspace {grid-template-columns:minmax(0,1fr) 160px 310px;gap:8px;}}
    @media (max-height:760px) {.tw-ra-dialog {font-size:12px;} .tw-ra-controls {gap:0;} .tw-ra-dialog .widget-label {font-size:12px;} .tw-ra-dialog .jupyter-widgets {margin-top:1px;margin-bottom:1px;}}
    '''


class DirectoryImport(anywidget.AnyWidget):
    """Native browser folder chooser; originals arrive sequentially as binary buffers."""
    _esm = APP_ROOT/'web/static/tensile-ra-import.js'
    _css = '.tw-ra-import button {font:inherit;padding:4px 12px;cursor:pointer;} .tw-ra-import input {display:none;}'


class ReductionAreaView:
    def __init__(self, w, store, catalogue, on_saved=lambda: None, groups=None):
        self.w, self.on_saved = w, on_saved
        self.repo = ReductionAreaStore(store, catalogue)
        self.catalogue = catalogue
        self.groups = groups
        self._folder_rows = {}
        self._folder_page=0
        self._record_page=0
        self._folder_batch = uuid.uuid4().hex
        self._sync = False
        self._catalogue = []
        self._pending_refresh = False
        self.popup = SettingsPopup(w, on_close=self._flush_saved, width='1650px')
        self.popup.dialog.add_class('tw-ra-dialog')
        self.folder = w.Text(placeholder='Source directory of microscope images', continuous_update=False,
                             layout=w.Layout(width='55%', min_width='200px'))
        self.folder_picker = DirectoryImport()
        self.folder_picker.on_msg(self._folder_event)
        self._folder_first = None
        self.import_folder = w.Button(description='Import path', icon='folder-open', layout=w.Layout(width='auto'))
        self.upload = w.FileUpload(accept='.png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp', multiple=False,
                                   description='Upload image', layout=w.Layout(width='auto'))
        self.images = w.Dropdown(description='Image:', options=[], layout=w.Layout(width='auto', min_width='0', flex='1 1 0'))
        self.previous = w.Button(description='Previous', layout=w.Layout(width='auto'))
        self.next = w.Button(description='Next', layout=w.Layout(width='auto'))
        self.remove_image = w.Button(description='Remove image', icon='trash', layout=w.Layout(width='auto'),
            tooltip='Remove this image from the measurement list. Undo remove restores it; source files are kept.')
        self.undo_remove = w.Button(description='Undo remove', icon='undo', disabled=True, layout=w.Layout(width='auto'))
        self.folder_assignments = w.VBox(layout=w.Layout(width='100%'))
        self.folder_previous=w.Button(description='Previous folders',layout=w.Layout(width='auto'))
        self.folder_next=w.Button(description='Next folders',layout=w.Layout(width='auto'))
        self.folder_page_label=w.HTML()
        self.folder_pager=w.HBox([self.folder_previous,self.folder_page_label,self.folder_next])
        self.folder_panel = w.Accordion(children=[w.VBox([self.folder_assignments,self.folder_pager])],selected_index=None)
        self.folder_panel.set_title(0,'Assign image folders to sample groups')
        self.status = w.HTML(layout=w.Layout(height='24px',min_height='24px',flex='0 0 24px'))
        self.import_status = w.HTML(layout=w.Layout(width='100%'))
        self.role = w.ToggleButtons(options=[('Fracture','fracture'),('Calibration','calibration')])
        self.confirm_calibration = w.Button(description='Confirm calibration image',layout=w.Layout(width='auto'))
        self.calibration_notice = w.HTML()
        self.sample_group = w.Dropdown(description='Sample group:',options=[('Choose group','')],
            layout=w.Layout(width='100%'),style={'description_width':'initial'})
        self.specimen = w.Dropdown(description='Specimen:', options=[('Unassigned','')],
                                   layout=w.Layout(width='100%'), style={'description_width':'initial'})
        self.match_note = w.HTML()
        self.calibration = w.Dropdown(description='Calibration:', options=[('Choose calibration','')],
                                      layout=w.Layout(width='100%'), style={'description_width':'initial'})
        def dimension(description, value):
            return w.BoundedFloatText(value=value, min=.001, max=100000, step=.1, description=description,
                continuous_update=False, style={'description_width':'initial'}, layout=w.Layout(width='100%'))
        self.initial_width = dimension('Initial width (mm):',4)
        self.initial_thickness = dimension('Initial thickness (mm):',4.5)
        self.reference_width = dimension('Reference dimension 1 (mm):',7.5)
        self.check_thickness = dimension('Reference dimension 2 (mm):',4)
        self.calibration_axis = w.Dropdown(description='Use for scale:',
            options=[('Long axis','long'),('Short axis','short')],value='long',
            layout=w.Layout(width='100%'),style={'description_width':'initial'},
            tooltip='Choose the better-measured axis. The other is a check only; the scales are not averaged.')
        self.axis_note = w.HTML()
        self.apply_calibration = w.Button(description='Use for uncalibrated images', layout=w.Layout(width='auto'),
            tooltip='Assign this calibration to fracture images that do not yet have one. Use only for the same optical setup.')
        self.fracture_fields = w.VBox([self.calibration,self.apply_calibration,self.initial_width,self.initial_thickness])
        self.calibration_fields = w.VBox([self.calibration_notice,self.confirm_calibration,self.reference_width,self.check_thickness,self.calibration_axis,self.axis_note])
        self.results = w.HTML()
        self.source = w.HTML(layout=w.Layout(width='100%',overflow='visible'))
        self.canvas = ImageMeasurement(layout=w.Layout(width='100%', min_width='0'))
        self.records = w.HTML(layout=w.Layout(width='100%',min_width='0'))
        self.records.add_class('tw-ra-records')
        self.record_previous=w.Button(description='Previous page',layout=w.Layout(width='auto'))
        self.record_next=w.Button(description='Next page',layout=w.Layout(width='auto'))
        self.record_page_label=w.HTML()
        records_page=w.VBox([self.records,w.HBox([self.record_previous,self.record_page_label,self.record_next])],layout=w.Layout(width='100%',min_width='0'))
        self.preview_host=w.HTML('<div class="tw-ra-preview-host"></div>',layout=w.Layout(width='100%'))
        controls=w.VBox([self.role,self.sample_group,self.specimen,self.match_note,self.fracture_fields,self.calibration_fields,
                         self.results],layout=w.Layout(width='100%',min_width='0'))
        controls.add_class('tw-ra-controls')
        self.source.add_class('tw-ra-source')
        preview_column=w.VBox([self.preview_host,self.source],layout=w.Layout(width='100%',min_width='0'))
        preview_column.add_class('tw-ra-preview-column')
        self.workspace=w.GridBox([self.canvas,preview_column,controls],layout=w.Layout(width='100%',min_width='0'))
        self.workspace.add_class('tw-ra-workspace')
        self.path_panel = w.Accordion(children=[w.HBox([self.folder,self.import_folder],
            layout=w.Layout(flex_flow='row wrap',grid_gap='8px'))], selected_index=None)
        self.path_panel.set_title(0,'Or import from a folder path')
        navigation=w.HBox([self.images,self.previous,self.next,self.remove_image,self.undo_remove],layout=w.Layout(width='100%',min_width='0'))
        navigation.add_class('tw-ra-navigation')
        measure_page=w.VBox([navigation,self.status,self.workspace],layout=w.Layout(width='100%',height='100%',min_height='0'))
        measure_page.add_class('tw-ra-measure-page')
        manage_page=w.VBox([w.HBox([self.folder_picker,self.upload],layout=w.Layout(flex_flow='row wrap',grid_gap='8px')),
            self.import_status,self.path_panel,self.folder_panel],layout=w.Layout(width='100%',height='100%',min_height='0'))
        manage_page.add_class('tw-ra-manage')
        self.tabs=w.Tab(children=[measure_page,manage_page,records_page],selected_index=0)
        for index,title in enumerate(['Measure','Import & assign','Saved measurements']):self.tabs.set_title(index,title)
        self.tabs.add_class('tw-ra-tabs')
        self.ui=w.VBox([self.tabs],layout=w.Layout(width='100%',height='100%',min_height='0'))
        self.ui.add_class('tw-ra-panel')
        self.canvas.layout.max_width='100%'
        self.folder_previous.on_click(lambda _:self._step_folders(-1))
        self.folder_next.on_click(lambda _:self._step_folders(1))
        self.record_previous.on_click(lambda _:self._step_records(-1))
        self.record_next.on_click(lambda _:self._step_records(1))
        self.import_folder.on_click(self._import_folder)
        self.upload.observe(self._upload,names='value')
        self.images.observe(self._select,names='value')
        self.previous.on_click(lambda _:self._step(-1));self.next.on_click(lambda _:self._step(1))
        self.canvas.on_msg(self._canvas_event)
        self.remove_image.on_click(self._remove_image)
        self.undo_remove.on_click(self._undo_remove)
        self.apply_calibration.on_click(self._apply_calibration)
        self.confirm_calibration.on_click(self._confirm_calibration)
        for field in (self.role,self.sample_group,self.specimen,self.calibration,self.initial_width,self.initial_thickness,self.reference_width,self.check_thickness,self.calibration_axis):
            field.observe(self._fields,names='value')

    def open(self):
        self._catalogue=self.catalogue()
        roles_changed=self.repo.prepare_roles()
        folders_changed=self.repo.prepare_folders(self._catalogue)
        if roles_changed or folders_changed:self._pending_refresh=True
        self.folder.value=self.repo.state.get('source_directory','')
        self.refresh()
        self.popup.open('Reduction in area', [self.ui], height='96dvh')

    def _message(self,message,error=False):
        self.status.value=('<b>Not saved:</b> ' if error else '')+escape(str(message))
        self.import_status.value=self.status.value

    def _mark_saved(self):
        self._pending_refresh = True
        if self.popup.overlay.layout.display == 'none':
            self._flush_saved()

    def _flush_saved(self):
        if self._pending_refresh:
            self._pending_refresh = False
            self.on_saved()

    def _after_save(self):
        self._mark_saved()
        self.refresh(self.images.value, reload_image=False)

    def refresh(self, selected=None, *, reload_image=True):
        state=self.repo.state; images=active_images(state); previous=self.images.value
        self._sync=True
        try:
            labels=[]
            for key,item in images.items():
                role='calibration (unconfirmed)' if item['role']=='calibration' and not is_declared_calibration(item) else item['role']
                label=item['name']+' — '+role+' · '+('Annotated' if item.get('shape') else 'Not annotated')
                result=result_for(item,state)
                if item['role']=='fracture' and result['status']=='Ready':label+=f" · RA: {result['ra_pct']:.2f}%"
                labels.append((label,key))
            self.images.options=labels
            ident=selected if selected in images else previous if previous in images else next(iter(images),None)
            self.images.value=ident
            entry=images.get(ident)
            groups=list(self.groups()) if self.groups else list(dict.fromkeys(catalogue_group(row) for row in self._catalogue))
            self.sample_group.options=[('Choose group','')]+[(group,group) for group in groups]
            group=entry.get('sample_group','') if entry else ''
            self.sample_group.value=group if group in groups else ''
            occupied={item['specimen_id'] for key,item in images.items()
                      if key!=ident and item['role']=='fracture' and item.get('specimen_id')}
            rows=[row for row in self._catalogue if (not group or catalogue_group(row)==group)
                  and row['id'] not in occupied]
            self.specimen.options=[('Unassigned','')]+[(row['label'],row['id']) for row in rows]
            self.remove_image.disabled=not ident
            self.undo_remove.disabled=not state.get('removal_history')
            self._draw_folder_assignments(state,groups)
            calibration_options=[('Choose calibration','')]+[(item['name'],key) for key,item in images.items()
                if is_declared_calibration(item) and key!=ident]
            if entry and entry.get('calibration_id') in state['images'] and entry['calibration_id'] not in images:
                removed=state['images'][entry['calibration_id']]
                calibration_options.append((removed['name']+' (removed)',entry['calibration_id']))
            self.calibration.options=calibration_options
            self.previous.disabled=not ident or list(images).index(ident)==0
            self.next.disabled=not ident or list(images).index(ident)==len(images)-1
            if entry:
                self.role.value=entry['role']
                self.specimen.layout.display='' if entry['role']=='fracture' else 'none'
                pending=entry['role']=='calibration' and not is_declared_calibration(entry)
                self.confirm_calibration.layout.display='' if pending else 'none'
                self.calibration_notice.value=('<small>An older version marked this image as calibration without recording an explicit choice. Confirm its role to use it.</small>' if pending else '')
                self.specimen.value=entry['specimen_id'] if entry['specimen_id'] in {row['id'] for row in rows} else ''
                self.calibration.value=entry.get('calibration_id','') if entry.get('calibration_id','') in dict((value,label) for label,value in calibration_options) else ''
                for key,field in self._dimension_fields().items():field.value=entry[key]
                note=(entry.get('match_note','') if entry['role']=='fracture' else
                      'Calibration reference; available across sample groups.')
                if entry['specimen_id'] and entry['specimen_id'] not in {row['id'] for row in rows}:
                    note='Saved assignment is outside this analysis: '+entry['specimen_id']
                self.match_note.value='<small>'+escape(note)+'</small>'
                self.fracture_fields.layout.display='' if entry['role']=='fracture' else 'none'
                self.calibration_fields.layout.display='' if entry['role']=='calibration' else 'none'
                dimensions=sorted((entry['reference_width_mm'],entry['check_thickness_mm']),reverse=True)
                self.calibration_axis.options=[(f'Long axis · {dimensions[0]:g} mm','long'),(f'Short axis · {dimensions[1]:g} mm','short')]
                self.calibration_axis.value=entry.get('calibration_axis','long')
                legacy=bool(entry.get('shape') and entry['shape']['mode']!='axes')
                self.calibration_axis.disabled=legacy
                self.reference_width.description='Known width (mm):' if legacy else 'Reference dimension 1 (mm):'
                self.check_thickness.description='Thickness check (mm):' if legacy else 'Reference dimension 2 (mm):'
                self.axis_note.value=('<small>Existing outline calibration retained. Choose New axes to replace it with two independent lines.</small>' if legacy else
                    '<small>Click two endpoints per axis, in either order. Long/short follow the measured lengths and entered dimensions. The other axis checks the scale.</small>')
                result=result_for(entry,state)
                if 'ra_pct' in result:
                    self.results.value=f"<p><b>RA: {result['ra_pct']:.2f}%</b><br>Final area: {result['final_area_mm2']:.4f} mm²<br>Initial area: {result['initial_area_mm2']:.4f} mm²</p><small>"+escape(result['status'])+'</small>'
                elif 'check_mm' in result:
                    self.results.value=f"<p>Scale from {result['calibration_axis']} axis: {result['mm_per_px']:.8f} mm/px<br>{result['check_axis'].capitalize()} check: {result['check_mm']:.4f} mm / {result['check_expected_mm']:g} mm ({result['check_error_pct']:+.2f}%)</p><small>The check does not adjust the chosen scale.</small>"
                else:self.results.value='<p>'+escape(result['status'])+'</p>'
                used=state['selected'].get(entry['specimen_id'])==ident
                if used and result['status']=='Ready':self.results.value+='<p><b>Applied to specimen automatically</b></p>'
                self.source.value='<span title="'+escape(str(self.repo.assets/entry['asset']),quote=True)+'">Original image copy saved</span>'
            else:
                self.results.value='Import an image to begin.';self.source.value=''
                self.match_note.value='';self.fracture_fields.layout.display='none';self.calibration_fields.layout.display='none'
            with self.canvas.hold_sync():
                if reload_image or self.canvas.image_id!=(ident or ''):
                    self.canvas.image_uri=self.repo.image_uri(ident) if entry else ''
                self.canvas.calibration_mode=bool(entry and entry['role']=='calibration')
                self.canvas.image_id=ident or '';self.canvas.shape=entry.get('shape') if entry else None
                self.canvas.crop=entry.get('crop') if entry else None
                self.canvas.can_undo=bool(entry and entry.get('undo'))
                self.canvas.status=('Two independent axes: click two endpoints per axis. Either axis first.' if entry and entry['role']=='calibration' else
                    'Saved to the Workbench project.' if entry else 'Import an image to begin.')
                self.canvas.revision+=1
            self._table(state)
        finally:self._sync=False

    def _dimension_fields(self):
        return {'initial_width_mm':self.initial_width,'initial_thickness_mm':self.initial_thickness,
                'reference_width_mm':self.reference_width,'check_thickness_mm':self.check_thickness}

    def _select(self,change):
        if not self._sync and change['new']:
            try:self.refresh(change['new'])
            except Exception as error:self._message(error,True)

    def _step(self,direction):
        keys=list(active_images(self.repo.state))
        if self.images.value in keys:
            index=keys.index(self.images.value)+direction
            if 0<=index<len(keys):self.images.value=keys[index]

    def _fields(self, change):
        if self._sync or not self.images.value:return
        owner=change['owner']
        try:
            if owner is self.sample_group:
                group=self.sample_group.value
                matched,note=image_match(self.repo.state['images'][self.images.value]['name'],self._catalogue,group=group,match_by=self.repo.state['images'][self.images.value].get('match_by','operator_number')) if group else ('','Choose a sample group or specimen.')
                changes=dict(sample_group=group,specimen_id=matched,match_note=note,assignment_source='auto')
            elif owner is self.specimen:
                selected=self.specimen.value
                group=next((catalogue_group(row) for row in self._catalogue if row['id']==selected),self.sample_group.value)
                changes=dict(sample_group=group,specimen_id=selected,assignment_source='manual',match_note='Specimen selected manually.' if selected else 'Left unassigned manually.')
            else:
                fields={**self._dimension_fields(),'role':self.role,'calibration_id':self.calibration,'calibration_axis':self.calibration_axis}
                changes={key:field.value for key,field in fields.items() if field is owner}
            if changes:self.repo.update(self.images.value,**changes)
            self._after_save();self._message('Saved.')
        except Exception as error:
            self.refresh(self.images.value,reload_image=False)
            self._message(error,True)

    def _draw_folder_assignments(self,state,groups):
        folders={}
        for entry in active_images(state).values():
            if entry.get('folder'):
                folders.setdefault(entry['folder'],[]).append(entry)
        new_folders=set(folders)-set(self._folder_rows)
        for key in list(self._folder_rows):
            if key not in folders:
                row=self._folder_rows.pop(key)
                for widget in row['ui'].children:widget.close()
                row['ui'].close()
        for key,entries in folders.items():
            if key not in self._folder_rows:
                name=self.w.HTML(layout=self.w.Layout(flex='1 1 200px'))
                choice=self.w.Dropdown(description='Group:',options=[('Choose sample group','')],
                    layout=self.w.Layout(width='40%',min_width='250px'),style={'description_width':'initial'})
                choice.observe(lambda change,key=key:self._assign_folder(key,change),names='value')
                method=self.w.Dropdown(description='Match filenames by:',options=MATCH_OPTIONS,
                    layout=self.w.Layout(width='auto',min_width='310px'),style={'description_width':'initial'})
                method.observe(lambda change,key=key:self._assign_folder(key,change),names='value')
                row=self.w.HBox([name,choice,method],layout=self.w.Layout(width='100%',flex_flow='row wrap',align_items='center'))
                row.add_class('tw-ra-folder-row')
                self._folder_rows[key]=dict(ui=row,name=name,choice=choice,method=method)
            row=self._folder_rows[key]
            assigned=state.get('folder_groups',{}).get(key,'')
            row['name'].value='<b>'+escape(entries[0].get('folder_name') or key)+'</b> · '+str(len(entries))+(' image' if len(entries)==1 else ' images')+(
                '<br><small>Assigned outside this analysis: '+escape(assigned)+'</small>' if assigned and assigned not in groups else '')
            if assigned and state.get('folder_group_source',{}).get(key)=='auto':
                row['name'].value+='<br><small>Matched folder name</small>'
            options=tuple([('Choose sample group','')]+[(group,group) for group in groups])
            # Avoid resetting dropdown indices on unrelated measurement refreshes.
            with row['choice'].hold_sync():
                if tuple(row['choice'].options)!=options:row['choice'].options=options
                row['choice'].value=assigned if assigned in groups else ''
            row['method'].value=state.get('folder_match_by',{}).get(key,'operator_number')
        self._show_folder_page()
        self.folder_panel.layout.display='' if folders else 'none'
        if any(not state.get('folder_groups',{}).get(key) for key in new_folders):
            self.folder_panel.selected_index=0;self.tabs.selected_index=1

    def _show_folder_page(self):
        rows=list(self._folder_rows.values());last=max(0,(len(rows)-1)//4)
        self._folder_page=max(0,min(self._folder_page,last));start=self._folder_page*4
        self.folder_assignments.children=tuple(row['ui'] for row in rows[start:start+4])
        self.folder_previous.disabled=self._folder_page==0;self.folder_next.disabled=self._folder_page==last
        self.folder_page_label.value=f'Page {self._folder_page+1} of {last+1}'
        self.folder_pager.layout.display='' if len(rows)>4 else 'none'

    def _step_folders(self,direction):
        self._folder_page+=direction;self._show_folder_page()

    def _step_records(self,direction):
        self._record_page+=direction;self._table(self.repo.state)

    def _assign_folder(self, key, change):
        if self._sync:return
        try:
            row=self._folder_rows[key]
            source='manual' if change['owner'] is row['choice'] else self.repo.state.get('folder_group_source',{}).get(key,'manual')
            count=self.repo.assign_folder(key,row['choice'].value,self._catalogue,match_by=row['method'].value,group_source=source)
            self._after_save()
            self._message(f'Folder assigned. {count} image-to-specimen matches; check any unassigned images.')
        except Exception as error:self._message(error,True)

    def _remove_image(self,_):
        ident=self.images.value
        if not ident:return
        try:
            state=self.repo.state;name=state['images'][ident]['name']
            dependents=sum(entry.get('calibration_id')==ident for entry in active_images(state).values())
            self.repo.remove(ident);self.refresh();self._mark_saved()
            self._message('Removed '+name+'. Undo remove restores it.'+(
                f' {dependents} fracture images need another calibration until this image is restored.' if dependents else ''))
        except Exception as error:self._message(error,True)

    def _undo_remove(self,_):
        try:
            ident=self.repo.restore();self.refresh(ident);self._mark_saved();self._message('Image and its saved measurement restored.')
        except Exception as error:self._message(error,True)

    def _canvas_event(self,_,content,buffers):
        ident=content.get('image_id')
        if ident not in active_images(self.repo.state):return
        try:
            if content.get('action')=='measure':self.repo.update(ident,shape=content.get('shape'))
            elif content.get('action')=='crop':self.repo.update(ident,crop=content.get('crop'))
            elif content.get('action')=='undo':self.repo.undo(ident)
            else:return
            self._after_save();self._message('Saved measurement.')
        except Exception as error:
            self.refresh(self.images.value,reload_image=False)
            self.canvas.status=str(error);self.canvas.revision+=1;self._message(error,True)

    def _upload(self,change):
        if not change['new']:return
        try:
            item=change['new'][0]
            ident=self.repo.import_bytes(item['name'],item['content'])
            self.refresh(ident);self._mark_saved();self._message('Image copied and saved.')
        except Exception as error:self._message(error,True)
        finally:self.upload.value=()

    def _folder_event(self, widget, message, buffers):
        action = message.get('action')
        if action == 'start':
            self._folder_first = None
            self._folder_batch = uuid.uuid4().hex
            self._message('Copying selected images…')
        elif action == 'image':
            request = message.get('request_id')
            try:
                if len(buffers) != 1:
                    raise ValueError('Image upload is incomplete.')
                relative=message.get('relative_path',message.get('name','image'))
                folder,label=folder_identity(relative,self._folder_batch)
                ident = self.repo.import_bytes(message.get('name', 'image'), buffers[0],
                    source=relative,folder=folder,folder_name=label)
                self._folder_first = self._folder_first or ident
                widget.send({'action':'ack','request_id':request})
            except Exception as error:
                widget.send({'action':'ack','request_id':request,'error':str(error)})
        elif action == 'finish':
            self.refresh(self._folder_first); self._mark_saved()
            errors = message.get('errors', [])
            text = f"{message.get('imported', 0)} images imported. Folder names matched where unique; review assignments above."
            self._message(text + (' ' + '; '.join(str(error) for error in errors) if errors else ''))

    def _import_folder(self,_):
        self.import_folder.disabled=True
        try:
            imported,failed=self.repo.import_directory(self.folder.value)
            self.refresh(imported[0] if imported else None);self._mark_saved()
            self._message(f'{len(imported)} images available. '+('; '.join(name+': '+reason for name,reason in failed) if failed else 'Copies saved with the project.'))
        except Exception as error:self._message(error,True)
        finally:self.import_folder.disabled=False

    def _confirm_calibration(self,_):
        ident=self.images.value
        if not ident:return
        try:
            self.repo.update(ident,role='calibration')
            self._after_save();self._message('Image explicitly marked as calibration.')
        except Exception as error:self._message(error,True)

    def _apply_calibration(self,_):
        ident=self.calibration.value
        if not ident:self._message('Choose a calibration first.');return
        try:
            state=self.repo.state
            if not is_declared_calibration(state['images'][ident]) or state['images'][ident].get('removed'):
                raise ValueError('Choose an explicitly declared calibration image.')
            for entry in active_images(state).values():
                if entry['role']=='fracture' and not entry.get('calibration_id'):entry.update(calibration_id=ident,calibration_source='manual')
            self.repo.save(state);self._after_save();self._message('Calibration assigned to previously uncalibrated fracture images.')
        except Exception as error:self._message(error,True)

    def _table(self,state):
        rows=[];items=list(active_images(state).items());last=max(0,(len(items)-1)//8)
        self._record_page=max(0,min(self._record_page,last));start=self._record_page*8
        self.record_previous.disabled=self._record_page==0;self.record_next.disabled=self._record_page==last
        self.record_page_label.value=f'Page {self._record_page+1} of {last+1} · {len(items)} images'
        for ident,entry in items[start:start+8]:
            result=result_for(entry,state)
            cells=[entry['name'],entry['specimen_id'],entry['role'],
                f"{result['width_px']:.2f}" if 'width_px' in result else '',
                f"{result['thickness_px']:.2f}" if 'thickness_px' in result else '',
                f"{result['ra_pct']:.2f}" if 'ra_pct' in result else '',
                'Applied' if state['selected'].get(entry['specimen_id'])==ident and result['status']=='Ready' else '',result['status']]
            rows.append('<tr>'+''.join('<td title="'+escape(str(cell),quote=True)+'">'+escape(str(cell))+'</td>' for cell in cells)+'</tr>')
        self.records.value='<table><thead><tr>'+''.join('<th>'+text+'</th>' for text in
            ['Image','Specimen','Role','Width / long (px)','Thickness / short (px)','RA (%)','Specimen result','Status'])+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table>'
