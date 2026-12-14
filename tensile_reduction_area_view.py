"""Large microscope measurement popup, using the Workbench project store."""
from html import escape
from pathlib import Path
import uuid

import anywidget
import traitlets

from tensile_popup import SettingsPopup
from tensile_reduction_area import (ReductionAreaStore, result_for, active_images, catalogue_group,
                                    image_match, folder_identity, MATCH_OPTIONS, is_declared_calibration)


class ImageMeasurement(anywidget.AnyWidget):
    image_id = traitlets.Unicode('').tag(sync=True)
    image_uri = traitlets.Unicode('').tag(sync=True)
    shape = traitlets.Dict(default_value=None, allow_none=True).tag(sync=True)
    can_undo = traitlets.Bool(False).tag(sync=True)
    status = traitlets.Unicode('').tag(sync=True)
    revision = traitlets.Int(0).tag(sync=True)
    _esm = Path(__file__).parent/'web/static/tensile-ra-measure.js'
    _css = '''
    .tw-ra-measure {width:100%;min-width:0;color:var(--tw-text,#24354a);}
    .tw-ra-measure .ra-tools {display:flex;gap:6px;flex-wrap:wrap;align-items:center;}
    .tw-ra-measure button,.tw-ra-measure select {font:inherit;border:1px solid var(--tw-control-border,#b6c1cd);border-radius:5px;padding:5px 8px;background:var(--tw-control-bg,#fff);color:var(--tw-control-text,#24354a);}
    .tw-ra-measure button {cursor:pointer;}.tw-ra-measure button:disabled{opacity:.45;cursor:default;}
    .tw-ra-measure .ra-reading {padding:7px 0;font-variant-numeric:tabular-nums;font-weight:600;}
    .tw-ra-measure .ra-view {position:relative;overflow:auto;background:#171c24;height:52vh;min-height:300px;}
    .tw-ra-measure canvas {display:block;touch-action:none;cursor:crosshair;outline:none;}
    .tw-ra-measure .ra-loupe {position:absolute;z-index:5;pointer-events:none;width:236px;padding:7px;background:#202630;color:#fff;border:1px solid #d600ff;border-radius:6px;font-size:11px;font-variant-numeric:tabular-nums;}
    .tw-ra-measure .ra-loupe[hidden] {display:none;}
    .tw-ra-measure .ra-loupe canvas {width:220px;height:220px;}
    .tw-ra-measure .ra-hint {font-size:12px;color:var(--tw-muted,#526170);padding-top:5px;}
    '''


class DirectoryImport(anywidget.AnyWidget):
    """Native browser folder chooser; originals arrive sequentially as binary buffers."""
    _esm = Path(__file__).parent/'web/static/tensile-ra-import.js'
    _css = '.tw-ra-import button {font:inherit;padding:4px 12px;cursor:pointer;} .tw-ra-import input {display:none;}'


class ReductionAreaView:
    def __init__(self, w, store, catalogue, on_saved=lambda: None, groups=None):
        self.w, self.on_saved = w, on_saved
        self.repo = ReductionAreaStore(store, catalogue)
        self.catalogue = catalogue
        self.groups = groups
        self._folder_rows = {}
        self._folder_batch = uuid.uuid4().hex
        self._sync = False
        self._catalogue = []
        self.popup = SettingsPopup(w, width='1550px')
        self.folder = w.Text(placeholder='Source directory of microscope images', continuous_update=False,
                             layout=w.Layout(width='55%', min_width='200px'))
        self.folder_picker = DirectoryImport()
        self.folder_picker.on_msg(self._folder_event)
        self._folder_first = None
        self.import_folder = w.Button(description='Import path', icon='folder-open', layout=w.Layout(width='auto'))
        self.upload = w.FileUpload(accept='.png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp', multiple=False,
                                   description='Upload image', layout=w.Layout(width='auto'))
        self.images = w.Dropdown(description='Image:', options=[], layout=w.Layout(width='65%', min_width='250px'))
        self.previous = w.Button(description='Previous', layout=w.Layout(width='auto'))
        self.next = w.Button(description='Next', layout=w.Layout(width='auto'))
        self.remove_image = w.Button(description='Remove image', icon='trash', layout=w.Layout(width='auto'),
            tooltip='Remove this image from the measurement list. Undo remove restores it; source files are kept.')
        self.undo_remove = w.Button(description='Undo remove', icon='undo', disabled=True, layout=w.Layout(width='auto'))
        self.folder_assignments = w.VBox(layout=w.Layout(width='100%'))
        self.folder_panel = w.Accordion(children=[self.folder_assignments],selected_index=None)
        self.folder_panel.set_title(0,'Assign image folders to sample groups')
        self.status = w.HTML()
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
        self.reference_width = dimension('Known width (mm):',7.5)
        self.check_thickness = dimension('Thickness check (mm):',4)
        self.apply_calibration = w.Button(description='Use for uncalibrated images', layout=w.Layout(width='auto'),
            tooltip='Assign this calibration to fracture images that do not yet have one. Use only for the same optical setup.')
        self.fracture_fields = w.VBox([self.calibration,self.apply_calibration,self.initial_width,self.initial_thickness])
        self.calibration_fields = w.VBox([self.calibration_notice,self.confirm_calibration,self.reference_width,self.check_thickness])
        self.results = w.HTML()
        self.use_result = w.Button(description='Use this result for specimen', button_style='primary',
                                    layout=w.Layout(width='auto'))
        self.source = w.HTML(layout=w.Layout(width='100%',overflow='visible'))
        self.canvas = ImageMeasurement(layout=w.Layout(width='100%', min_width='0'))
        self.records = w.HTML()
        self.record_panel = w.Accordion(children=[self.records],selected_index=None)
        self.record_panel.set_title(0,'Saved measurements')
        controls=w.VBox([self.role,self.sample_group,self.specimen,self.match_note,self.fracture_fields,self.calibration_fields,
                         self.results,self.use_result,self.source],layout=w.Layout(width='290px',min_width='240px',flex='0 0 290px'))
        self.path_panel = w.Accordion(children=[w.HBox([self.folder,self.import_folder],
            layout=w.Layout(flex_flow='row wrap',grid_gap='8px'))], selected_index=None)
        self.path_panel.set_title(0,'Or import from a folder path')
        self.ui=w.VBox([w.HBox([self.folder_picker,self.upload],layout=w.Layout(flex_flow='row wrap',grid_gap='8px')),
            self.path_panel,self.folder_panel,
            w.HBox([self.images,self.previous,self.next,self.remove_image,self.undo_remove],layout=w.Layout(flex_flow='row wrap',grid_gap='8px')),self.status,
            w.HBox([self.canvas,controls],layout=w.Layout(width='100%',min_width='0',grid_gap='16px',align_items='flex-start',flex_flow='row wrap')),
            self.record_panel],layout=w.Layout(width='100%',min_width='0'))
        self.ui.add_class('tw-ra-panel')
        self.ui.layout.flex='0 0 auto'
        self.ui.layout.overflow='visible'
        for child in self.ui.children:
            child.layout.flex='0 0 auto'
            child.layout.overflow='visible'
        self.canvas.layout.flex='1 1 650px'
        self.import_folder.on_click(self._import_folder)
        self.upload.observe(self._upload,names='value')
        self.images.observe(self._select,names='value')
        self.previous.on_click(lambda _:self._step(-1));self.next.on_click(lambda _:self._step(1))
        self.canvas.on_msg(self._canvas_event)
        self.remove_image.on_click(self._remove_image)
        self.undo_remove.on_click(self._undo_remove)
        self.use_result.on_click(self._use_result)
        self.apply_calibration.on_click(self._apply_calibration)
        self.confirm_calibration.on_click(self._confirm_calibration)
        for field in (self.role,self.sample_group,self.specimen,self.calibration,self.initial_width,self.initial_thickness,self.reference_width,self.check_thickness):
            field.observe(self._fields,names='value')

    def open(self):
        self._catalogue=self.catalogue()
        roles_changed=self.repo.prepare_roles()
        folders_changed=self.repo.prepare_folders(self._catalogue)
        if roles_changed or folders_changed:self.on_saved()
        self.folder.value=self.repo.state.get('source_directory','')
        self.refresh()
        self.popup.open('Reduction in area', [self.ui], height='88vh')

    def _message(self,message,error=False):
        self.status.value=('<b>Not saved:</b> ' if error else '')+escape(str(message))

    def _after_save(self):
        self.on_saved()
        self.refresh(self.images.value, reload_image=False)

    def refresh(self, selected=None, *, reload_image=True):
        state=self.repo.state; images=active_images(state); previous=self.images.value
        self._sync=True
        try:
            self.images.options=[(entry['name']+' — '+('calibration (unconfirmed)' if entry['role']=='calibration' and not is_declared_calibration(entry) else entry['role']),ident) for ident,entry in images.items()]
            ident=selected if selected in images else previous if previous in images else next(iter(images),None)
            self.images.value=ident
            entry=images.get(ident)
            groups=list(self.groups()) if self.groups else list(dict.fromkeys(catalogue_group(row) for row in self._catalogue))
            self.sample_group.options=[('Choose group','')]+[(group,group) for group in groups]
            group=entry.get('sample_group','') if entry else ''
            self.sample_group.value=group if group in groups else ''
            rows=[row for row in self._catalogue if not group or catalogue_group(row)==group]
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
                pending=entry['role']=='calibration' and not is_declared_calibration(entry)
                self.confirm_calibration.layout.display='' if pending else 'none'
                self.calibration_notice.value=('<small>An older version marked this image as calibration without recording an explicit choice. Confirm its role to use it.</small>' if pending else '')
                self.specimen.value=entry['specimen_id'] if entry['specimen_id'] in {row['id'] for row in rows} else ''
                self.calibration.value=entry.get('calibration_id','') if entry.get('calibration_id','') in dict((value,label) for label,value in calibration_options) else ''
                for key,field in self._dimension_fields().items():field.value=entry[key]
                note=entry.get('match_note','')
                if entry['specimen_id'] and entry['specimen_id'] not in {row['id'] for row in rows}:
                    note='Saved assignment is outside this analysis: '+entry['specimen_id']
                self.match_note.value='<small>'+escape(note)+'</small>'
                self.fracture_fields.layout.display='' if entry['role']=='fracture' else 'none'
                self.calibration_fields.layout.display='' if entry['role']=='calibration' else 'none'
                result=result_for(entry,state)
                if 'ra_pct' in result:
                    self.results.value=f"<p><b>RA: {result['ra_pct']:.2f}%</b><br>Final area: {result['final_area_mm2']:.4f} mm²<br>Initial area: {result['initial_area_mm2']:.4f} mm²</p><small>"+escape(result['status'])+'</small>'
                elif 'check_mm' in result:
                    self.results.value=f"<p>Scale: {result['mm_per_px']:.8f} mm/px<br>Thickness check: {result['check_mm']:.4f} mm ({result['check_error_pct']:+.2f}%)</p><small>The thickness check does not adjust the width-derived scale.</small>"
                else:self.results.value='<p>'+escape(result['status'])+'</p>'
                self.use_result.disabled=not entry['specimen_id'] or result['status']!='Ready' or entry['role']!='fracture'
                used=state['selected'].get(entry['specimen_id'])==ident
                self.use_result.description='Using this specimen result' if used else 'Use this result for specimen'
                self.source.value='<small style="overflow-wrap:anywhere">Stored copy: '+escape(str(self.repo.assets/entry['asset']))+'</small>'
            else:
                self.results.value='Import an image to begin.';self.source.value='';self.use_result.disabled=True
                self.match_note.value='';self.fracture_fields.layout.display='none';self.calibration_fields.layout.display='none'
            with self.canvas.hold_sync():
                if reload_image or self.canvas.image_id!=(ident or ''):
                    self.canvas.image_uri=self.repo.image_uri(ident) if entry else ''
                self.canvas.image_id=ident or '';self.canvas.shape=entry.get('shape') if entry else None
                self.canvas.can_undo=bool(entry and entry.get('undo'))
                self.canvas.status='Saved to the Workbench project.' if entry else 'Import an image to begin.'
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
                fields={**self._dimension_fields(),'role':self.role,'calibration_id':self.calibration}
                changes={key:field.value for key,field in fields.items() if field is owner}
            if changes:self.repo.update(self.images.value,**changes)
            self._after_save();self._message('Saved.')
        except Exception as error:self._message(error,True)

    def _draw_folder_assignments(self,state,groups):
        folders={}
        for entry in active_images(state).values():
            if entry.get('folder'):
                folders.setdefault(entry['folder'],[]).append(entry)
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
        self.folder_assignments.children=tuple(self._folder_rows[key]['ui'] for key in folders)
        self.folder_panel.layout.display='' if folders else 'none'
        if any(not state.get('folder_groups',{}).get(key) for key in folders):self.folder_panel.selected_index=0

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
            self.repo.remove(ident);self.refresh();self.on_saved()
            self._message('Removed '+name+'. Undo remove restores it.'+(
                f' {dependents} fracture images need another calibration until this image is restored.' if dependents else ''))
        except Exception as error:self._message(error,True)

    def _undo_remove(self,_):
        try:
            ident=self.repo.restore();self.refresh(ident);self.on_saved();self._message('Image and its saved measurement restored.')
        except Exception as error:self._message(error,True)

    def _canvas_event(self,_,content,buffers):
        ident=content.get('image_id')
        if ident not in active_images(self.repo.state):return
        try:
            if content.get('action')=='measure':self.repo.update(ident,shape=content.get('shape'))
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
            self.refresh(ident);self.on_saved();self._message('Image copied and saved.')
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
            self.refresh(self._folder_first); self.on_saved()
            errors = message.get('errors', [])
            text = f"{message.get('imported', 0)} images imported. Folder names matched where unique; review assignments above."
            self._message(text + (' ' + '; '.join(str(error) for error in errors) if errors else ''))

    def _import_folder(self,_):
        self.import_folder.disabled=True
        try:
            imported,failed=self.repo.import_directory(self.folder.value)
            self.refresh(imported[0] if imported else None);self.on_saved()
            self._message(f'{len(imported)} images available. '+('; '.join(name+': '+reason for name,reason in failed) if failed else 'Copies saved with the project.'))
        except Exception as error:self._message(error,True)
        finally:self.import_folder.disabled=False

    def _use_result(self,_):
        try:self.repo.use_for_specimen(self.images.value);self._after_save();self._message('RA is now available as a specimen variable in Workbench.')
        except Exception as error:self._message(error,True)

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
                if entry['role']=='fracture' and not entry.get('calibration_id'):entry['calibration_id']=ident
            self.repo.save(state);self._after_save();self._message('Calibration assigned to previously uncalibrated fracture images.')
        except Exception as error:self._message(error,True)

    def _table(self,state):
        rows=[]
        for ident,entry in active_images(state).items():
            result=result_for(entry,state)
            cells=[entry['name'],entry['specimen_id'],entry['role'],
                f"{result['width_px']:.2f}" if 'width_px' in result else '',
                f"{result['thickness_px']:.2f}" if 'thickness_px' in result else '',
                f"{result['ra_pct']:.2f}" if 'ra_pct' in result else '',
                'Used' if state['selected'].get(entry['specimen_id'])==ident else '',result['status']]
            rows.append('<tr>'+''.join('<td style="padding:6px 10px">'+escape(str(cell))+'</td>' for cell in cells)+'</tr>')
        self.records.value='<div style="overflow:auto"><table><thead><tr>'+''.join('<th>'+text+'</th>' for text in
            ['Image','Specimen','Role','Width (px)','Thickness (px)','RA (%)','Specimen result','Status'])+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'
