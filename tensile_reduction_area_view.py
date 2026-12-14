"""Large microscope measurement popup, using the Workbench project store."""
from html import escape
from pathlib import Path

import anywidget
import traitlets

from tensile_popup import SettingsPopup
from tensile_reduction_area import ReductionAreaStore, result_for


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
    def __init__(self, w, store, catalogue, on_saved=lambda: None):
        self.w, self.on_saved = w, on_saved
        self.repo = ReductionAreaStore(store, catalogue)
        self.catalogue = catalogue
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
        self.status = w.HTML()
        self.role = w.ToggleButtons(options=[('Fracture','fracture'),('Calibration','calibration')])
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
        self.calibration_fields = w.VBox([self.reference_width,self.check_thickness])
        self.results = w.HTML()
        self.use_result = w.Button(description='Use this result for specimen', button_style='primary',
                                    layout=w.Layout(width='auto'))
        self.source = w.HTML(layout=w.Layout(width='100%',overflow='visible'))
        self.canvas = ImageMeasurement(layout=w.Layout(width='100%', min_width='0'))
        self.records = w.HTML()
        self.record_panel = w.Accordion(children=[self.records],selected_index=None)
        self.record_panel.set_title(0,'Saved measurements')
        controls=w.VBox([self.role,self.specimen,self.match_note,self.fracture_fields,self.calibration_fields,
                         self.results,self.use_result,self.source],layout=w.Layout(width='290px',min_width='240px',flex='0 0 290px'))
        self.path_panel = w.Accordion(children=[w.HBox([self.folder,self.import_folder],
            layout=w.Layout(flex_flow='row wrap',grid_gap='8px'))], selected_index=None)
        self.path_panel.set_title(0,'Or import from a folder path')
        self.ui=w.VBox([w.HBox([self.folder_picker,self.upload],layout=w.Layout(flex_flow='row wrap',grid_gap='8px')),
            self.path_panel,
            w.HBox([self.images,self.previous,self.next],layout=w.Layout(flex_flow='row wrap',grid_gap='8px')),self.status,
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
        self.use_result.on_click(self._use_result)
        self.apply_calibration.on_click(self._apply_calibration)
        for field in (self.role,self.specimen,self.calibration,self.initial_width,self.initial_thickness,self.reference_width,self.check_thickness):
            field.observe(self._fields,names='value')

    def open(self):
        self._catalogue=self.catalogue()
        self.folder.value=self.repo.state.get('source_directory','')
        self.refresh()
        self.popup.open('Reduction in area', [self.ui], height='88vh')

    def _message(self,message,error=False):
        self.status.value=('<b>Not saved:</b> ' if error else '')+escape(str(message))

    def _after_save(self):
        self.on_saved()
        self.refresh(self.images.value, reload_image=False)

    def refresh(self, selected=None, *, reload_image=True):
        state=self.repo.state; images=state['images']; previous=self.images.value
        self._sync=True
        try:
            self.images.options=[(entry['name']+' — '+entry['role'],ident) for ident,entry in images.items()]
            ident=selected if selected in images else previous if previous in images else next(iter(images),None)
            self.images.value=ident
            options=[('Unassigned','')]+[(row['label'],row['id']) for row in self._catalogue]
            entry=images.get(ident)
            if entry and entry['specimen_id'] and entry['specimen_id'] not in {value for _,value in options}:
                options.append((entry['specimen_id']+' (unavailable)',entry['specimen_id']))
            self.specimen.options=options
            calibration_options=[('Choose calibration','')]+[(item['name'],key) for key,item in images.items()
                if item['role']=='calibration' and key!=ident]
            self.calibration.options=calibration_options
            self.previous.disabled=not ident or list(images).index(ident)==0
            self.next.disabled=not ident or list(images).index(ident)==len(images)-1
            if entry:
                self.role.value=entry['role'];self.specimen.value=entry['specimen_id']
                self.calibration.value=entry.get('calibration_id','') if entry.get('calibration_id','') in dict((value,label) for label,value in calibration_options) else ''
                for key,field in self._dimension_fields().items():field.value=entry[key]
                self.match_note.value='<small>'+escape(entry.get('match_note',''))+'</small>'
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
        keys=list(self.repo.state['images'])
        if self.images.value in keys:
            index=keys.index(self.images.value)+direction
            if 0<=index<len(keys):self.images.value=keys[index]

    def _fields(self,_):
        if self._sync or not self.images.value:return
        try:
            self.repo.update(self.images.value,role=self.role.value,specimen_id=self.specimen.value,
                calibration_id=self.calibration.value,**{key:field.value for key,field in self._dimension_fields().items()})
            self._after_save();self._message('Saved.')
        except Exception as error:self._message(error,True)

    def _canvas_event(self,_,content,buffers):
        ident=content.get('image_id')
        if ident not in self.repo.state['images']:return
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
            self._message('Copying selected images…')
        elif action == 'image':
            request = message.get('request_id')
            try:
                if len(buffers) != 1:
                    raise ValueError('Image upload is incomplete.')
                ident = self.repo.import_bytes(message.get('name', 'image'), buffers[0],
                    source=message.get('relative_path', ''))
                self._folder_first = self._folder_first or ident
                widget.send({'action':'ack','request_id':request})
            except Exception as error:
                widget.send({'action':'ack','request_id':request,'error':str(error)})
        elif action == 'finish':
            self.refresh(self._folder_first); self.on_saved()
            errors = message.get('errors', [])
            text = f"{message.get('imported', 0)} images imported; originals copied with the project."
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

    def _apply_calibration(self,_):
        ident=self.calibration.value
        if not ident:self._message('Choose a calibration first.');return
        try:
            state=self.repo.state
            for entry in state['images'].values():
                if entry['role']=='fracture' and not entry.get('calibration_id'):entry['calibration_id']=ident
            self.repo.save(state);self._after_save();self._message('Calibration assigned to previously uncalibrated fracture images.')
        except Exception as error:self._message(error,True)

    def _table(self,state):
        rows=[]
        for ident,entry in state['images'].items():
            result=result_for(entry,state)
            cells=[entry['name'],entry['specimen_id'],entry['role'],
                f"{result['width_px']:.2f}" if 'width_px' in result else '',
                f"{result['thickness_px']:.2f}" if 'thickness_px' in result else '',
                f"{result['ra_pct']:.2f}" if 'ra_pct' in result else '',
                'Used' if state['selected'].get(entry['specimen_id'])==ident else '',result['status']]
            rows.append('<tr>'+''.join('<td style="padding:6px 10px">'+escape(str(cell))+'</td>' for cell in cells)+'</tr>')
        self.records.value='<div style="overflow:auto"><table><thead><tr>'+''.join('<th>'+text+'</th>' for text in
            ['Image','Specimen','Role','Width (px)','Thickness (px)','RA (%)','Specimen result','Status'])+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'
