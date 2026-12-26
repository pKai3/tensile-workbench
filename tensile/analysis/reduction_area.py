"""Microscope images, calibrated planar areas and durable specimen measurements."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import base64
import hashlib
import io
import math
import re
import uuid

from PIL import Image, ImageOps
from tensile.data.selection import valid_specimen_id
from tensile.analysis.measured_properties import RA_VARIABLE as VARIABLE
from tensile.storage.backups import atomic_bytes

KEY = 'reduction_in_area'
FORMATS = {'JPEG': '.jpg', 'PNG': '.png', 'TIFF': '.tif', 'BMP': '.bmp', 'WEBP': '.webp'}
EXTENSIONS = {'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp'}
MATCH_OPTIONS = [('Operator specimen number', 'operator_number'),
                 ('CSV/export row number', 'export_number'),
                 ('Specimen label', 'specimen_label'), ('Manual assignment', 'manual')]
MATCH_METHODS = {value for _, value in MATCH_OPTIONS}


def number(value, name, *, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(name + ' must be a finite number.')
    if positive and value <= 0:
        raise ValueError(name + ' must be positive.')
    return float(value)


def shape_points(shape):
    if not isinstance(shape, dict):
        raise ValueError('Invalid image outline.')
    if shape.get('mode') == 'rectangle':
        cx, cy, w, h, angle = [number(shape.get(k), k, positive=k in ('w', 'h'))
                               for k in ('cx', 'cy', 'w', 'h', 'angle')]
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        return [(cx + x*c - y*s, cy + x*s + y*c)
                for x, y in ((-w/2, -h/2), (w/2, -h/2), (w/2, h/2), (-w/2, h/2))]
    if shape.get('mode') not in ('free','polygon','axes') or not isinstance(shape.get('points'),list):
        raise ValueError('Choose a valid outline mode and ordered corners.')
    if len(shape['points'])<3 or shape['mode'] in ('free','axes') and len(shape['points'])!=4:
        raise ValueError('Two axes need four endpoints; a free quadrilateral needs four corners; a polygon needs at least three.')
    points = [(number(p.get('x'), 'Corner X'), number(p.get('y'), 'Corner Y'))
              for p in shape['points'] if isinstance(p, dict)]
    if len(points) != len(shape['points']):
        raise ValueError('Invalid corner.')
    return points


def measure_shape(shape):
    points = shape_points(shape)
    if shape['mode']=='axes':
        lengths=[math.dist(points[0],points[1]),math.dist(points[2],points[3])]
        if min(lengths)<=0:raise ValueError('Each calibration axis needs two distinct endpoints.')
        return {'width_px':max(lengths),'thickness_px':min(lengths),'area_px2':None}
    def cross(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])
    def intersects(a, b, c, d):
        overlap = (max(min(a[0],b[0]),min(c[0],d[0])) <= min(max(a[0],b[0]),max(c[0],d[0]))
                   and max(min(a[1],b[1]),min(c[1],d[1])) <= min(max(a[1],b[1]),max(c[1],d[1])))
        return overlap and cross(a,b,c)*cross(a,b,d) <= 0 and cross(c,d,a)*cross(c,d,b) <= 0
    count=len(points)
    for i in range(count):
        for j in range(i+1,count):
            if j==i+1 or i==0 and j==count-1:continue
            if intersects(points[i],points[(i+1)%count],points[j],points[(j+1)%count]):
                raise ValueError('The outline crosses itself. Click the corners in perimeter order.')
    edges = [math.dist(points[i],points[(i+1)%count]) for i in range(count)]
    area = abs(sum(points[i][0]*points[(i+1)%count][1] - points[(i+1)%count][0]*points[i][1] for i in range(count)))/2
    if min(edges) <= 0 or area <= 1e-9:
        raise ValueError('The outline must enclose a positive area.')
    if shape['mode']=='polygon':
        ux,uy=((points[1][i]-points[0][i])/edges[0] for i in (0,1))
        along=[(x-points[0][0])*ux+(y-points[0][1])*uy for x,y in points]
        across=[-(x-points[0][0])*uy+(y-points[0][1])*ux for x,y in points]
        return {'width_px':max(along)-min(along),'thickness_px':max(across)-min(across),'area_px2':area}
    return {'width_px': (edges[0]+edges[2])/2, 'thickness_px': (edges[1]+edges[3])/2, 'area_px2': area}


def empty_state():
    return {'version': 1, 'images': {}, 'selected': {}, 'source_directory': '',
            'defaults': {'initial_width_mm': 4., 'initial_thickness_mm': 4.5,
                         'reference_width_mm': 7.5, 'check_thickness_mm': 4.}}


def validate_state(state):
    if state is None:
        return
    if not isinstance(state, dict) or state.get('version') != 1:
        raise ValueError('Unsupported reduction-in-area data.')
    images, selected = state.get('images'), state.get('selected')
    if not isinstance(images, dict) or not isinstance(selected, dict):
        raise ValueError('Invalid reduction-in-area records.')
    if not isinstance(state.get('source_directory', ''), str):
        raise ValueError('Invalid image source folder.')
    for key, value in state.get('defaults', {}).items():
        number(value, key, positive=True)
    removed = state.get('removal_history', [])
    if (not isinstance(removed,list) or any(not isinstance(ident,str) for ident in removed)
            or len(set(removed)) != len(removed)
            or any(ident not in images or not isinstance(images[ident],dict) or not images[ident].get('removed') for ident in removed)):
        raise ValueError('Invalid removed-image history.')
    folders = state.get('folder_groups', {})
    if not isinstance(folders,dict) or any(not isinstance(key,str) or not isinstance(group,str)
            or group and not valid_specimen_id(group) for key,group in folders.items()):
        raise ValueError('Invalid folder assignment.')
    origins = state.get('folder_group_source', {})
    if not isinstance(origins,dict) or any(not isinstance(key,str) or origin not in ('auto','manual')
            for key,origin in origins.items()):
        raise ValueError('Invalid folder assignment source.')
    methods = state.get('folder_match_by', {})
    if not isinstance(methods,dict) or any(not isinstance(key,str) or not isinstance(method,str) or method not in MATCH_METHODS
            for key,method in methods.items()):
        raise ValueError('Invalid filename matching method.')
    for ident, entry in images.items():
        if not isinstance(ident, str) or not re.fullmatch('[0-9a-f]{64}', ident) or not isinstance(entry, dict):
            raise ValueError('Invalid image identity.')
        if entry.get('asset') not in {ident+ext for ext in FORMATS.values()}:
            raise ValueError('Invalid stored image path.')
        if not isinstance(entry.get('removed',False),bool):
            raise ValueError('Invalid removed-image flag.')
        if not isinstance(entry.get('match_by','operator_number'),str) or entry.get('match_by','operator_number') not in MATCH_METHODS:
            raise ValueError('Invalid filename matching method.')
        if entry.get('sample_group') and not valid_specimen_id(entry['sample_group']):
            raise ValueError('Invalid image sample group.')
        for key in ('name', 'source', 'match_note', 'folder', 'folder_name', 'assignment_source'):
            if not isinstance(entry.get(key, ''), str):
                raise ValueError('Invalid image metadata.')
        if entry.get('calibration_axis','long') not in ('long','short'):
            raise ValueError('Choose the long or short axis for calibration.')
        if entry.get('role_source','legacy') not in ('default','manual','legacy'):
            raise ValueError('Invalid image role source.')
        if entry.get('role') not in ('fracture', 'calibration'):
            raise ValueError('Choose fracture or calibration image.')
        specimen = entry.get('specimen_id', '')
        if specimen and not valid_specimen_id(specimen):
            raise ValueError('Invalid specimen identity.')
        for key in ('image_width', 'image_height', 'initial_width_mm', 'initial_thickness_mm', 'reference_width_mm', 'check_thickness_mm'):
            number(entry.get(key), key, positive=True)
        if entry.get('calibration_source','default') not in ('default','auto','manual'):
            raise ValueError('Invalid calibration selection source.')
        crop=entry.get('crop')
        if crop is not None:
            if not isinstance(crop,dict):raise ValueError('Invalid image crop.')
            x,y,width,height=[number(crop.get(key),'Crop '+key,positive=key in ('width','height')) for key in ('x','y','width','height')]
            if x<0 or y<0 or x+width>entry['image_width']+1e-6 or y+height>entry['image_height']+1e-6:
                raise ValueError('Keep the crop inside the source image.')
        calibration = entry.get('calibration_id', '')
        if calibration and calibration not in images:
            raise ValueError('The selected calibration image is unavailable.')
        if entry.get('shape') is not None:
            construction = entry['shape'].get('construction')
            if construction is not None:
                if not isinstance(construction, list) or len(construction) != 3:
                    raise ValueError('Invalid rectangle construction corners.')
                for point in construction:
                    if not isinstance(point, dict):
                        raise ValueError('Invalid rectangle construction corner.')
                    x, y = number(point.get('x'), 'Corner X'), number(point.get('y'), 'Corner Y')
                    if not (0 <= x <= entry['image_width'] and 0 <= y <= entry['image_height']):
                        raise ValueError('Keep construction corners inside the image.')
            measure_shape(entry['shape'])
            for x, y in shape_points(entry['shape']):
                if not (-1e-6 <= x <= entry['image_width']+1e-6 and -1e-6 <= y <= entry['image_height']+1e-6):
                    raise ValueError('Keep the outline inside the image.')
        history = entry.get('undo', [])
        if not isinstance(history, list) or len(history) > 50:
            raise ValueError('Invalid measurement history.')
        for shape in history:
            if shape is not None:
                measure_shape(shape)
    for specimen, image_id in selected.items():
        if not valid_specimen_id(specimen) or image_id not in images or images[image_id].get('specimen_id') != specimen:
            raise ValueError('Invalid selected specimen measurement.')


def catalogue_group(row):
    return row.get('group') or row.get('label','').split(' · ')[0] or str(Path(row['id']).parent)


def folder_group_match(folder_name, groups):
    """Match complete name tokens uniquely; ST must never match STA."""
    tokens = lambda value: re.findall(r'[^\W_]+', Path(str(value).replace('\\','/')).name.casefold())
    folder = tokens(folder_name)
    if not folder:
        return ''
    exact = {group for group in groups if tokens(group)==folder}
    if exact:
        return next(iter(exact)) if len(exact)==1 else ''
    candidates = set()
    for group in groups:
        parts = tokens(group)
        if any(parts[i:i+len(folder)]==folder for i in range(len(parts)-len(folder)+1)):
            candidates.add(group)
    return next(iter(candidates)) if len(candidates)==1 else ''


def operator_number(row):
    """Use the operator's specimen number, never a curve-export row index."""
    value = row.get('number')
    if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and float(value).is_integer():
        return int(value)
    label = row.get('operator_label',row.get('label','').split(' · ')[-1])
    label = re.sub(r' \[[0-9a-f]{6}\]$', '', label)
    if '/' in label:
        return None
    match = re.search(r'(?:^|[_\s#-])(\d+)$',label.strip())
    return int(match[1]) if match else None


def image_match(filename, catalogue, *, group='', match_by='operator_number'):
    if match_by not in MATCH_METHODS:
        raise ValueError('Choose a filename matching method.')
    stem = Path(filename).stem.replace('–','-').replace('—','-')
    base = re.sub(r'[-_ ](?:c(?:al(?:ibration)?)?\d*|ref(?:erence)?\d*|fracture|broken)$', '', stem, flags=re.I)
    # Suffixes are ignored for specimen matching only; they never declare an image role.
    if match_by == 'manual':
        return '', 'Manual assignment selected; choose a specimen.'
    norm = lambda value: re.sub(r'[^a-z0-9]', '', value.casefold())
    key = norm(base)
    image_number = re.search(r'(?:^|[-_ #])(\d+)$',base)
    # Also accept compact names such as AB01, but never infer an image number from X.
    if image_number is None:
        image_number = re.search(r'(?<=[A-Za-z])(\d+)$',base)
    number = int(image_number[1]) if image_number else None
    image_prefix = norm(base[:image_number.start(1)].rstrip('-_ #')) if image_number else ''
    candidates = set()
    for row in catalogue:
        row_group = catalogue_group(row)
        if group and row_group != group:
            continue
        ident = row['id']
        if match_by in ('operator_number','export_number') and number is not None:
            candidate_number = operator_number(row) if match_by=='operator_number' else row.get('export_number')
            if candidate_number != number:
                continue
            leaf = Path(row_group).name
            group_aliases = {norm(leaf), norm(row_group), norm(re.split(r'[-_ ]+',leaf)[-1])}
            if group or not image_prefix or image_prefix in group_aliases:
                candidates.add(ident)
        elif match_by=='specimen_label' or number is None and match_by=='operator_number':
            # Exact nonnumeric operator labels remain useful, but CSV row numbers do not.
            label = row.get('operator_label',row.get('label','').split(' · ')[-1])
            if key and '/' not in label and key == norm(label):
                candidates.add(ident)
    if len(candidates) == 1:
        return next(iter(candidates)), 'Matched by '+dict((value,label.lower()) for label,value in MATCH_OPTIONS)[match_by]+' within sample group; check the specimen selection.'
    return '', 'Ambiguous filename match; choose a specimen.' if candidates else 'No matching specimen; choose a specimen.'


def active_images(state):
    return {ident:entry for ident,entry in state['images'].items() if not entry.get('removed')}


def folder_identity(relative_path, batch):
    """One assignment per immediate subfolder, or the chosen root for direct images."""
    parts = Path(str(relative_path).replace('\\','/')).parts
    label = '/'.join(parts[:2] if len(parts)>2 else parts[:1])
    return batch+':'+label,label


def is_declared_calibration(entry):
    return entry.get('role')=='calibration' and entry.get('role_source')=='manual'


def calibration_measurement(entry):
    """One chosen line sets scale; the other independently checks it.

    New axes are ranked by length and paired with the entered dimensions ranked
    by size. Legacy outlines retain their exact width-based calibration.
    """
    raw=measure_shape(entry['shape'])
    if entry['shape']['mode']=='axes':
        known=sorted((entry['reference_width_mm'],entry['check_thickness_mm']),reverse=True)
        pixels=(raw['width_px'],raw['thickness_px'])
        index=0 if entry.get('calibration_axis','long')=='long' else 1
        scale=known[index]/pixels[index]
        check=pixels[1-index]*scale
        names=('long','short')
        return {**raw,'mm_per_px':scale,'check_mm':check,'check_expected_mm':known[1-index],
                'check_error_pct':100*(check/known[1-index]-1),
                'calibration_axis':names[index],'check_axis':names[1-index],
                'long_mm':known[0],'short_mm':known[1],'legacy_calibration':False}
    scale=entry['reference_width_mm']/raw['width_px']
    check=raw['thickness_px']*scale
    return {**raw,'mm_per_px':scale,'check_mm':check,'check_expected_mm':entry['check_thickness_mm'],
            'check_error_pct':100*(check/entry['check_thickness_mm']-1),
            'calibration_axis':'width','check_axis':'thickness','legacy_calibration':True}


def result_for(entry, state):
    if entry.get('removed'):
        return {'status':'Image removed'}
    if not entry.get('shape'):
        return {'status': 'Draw two calibration axes' if entry['role']=='calibration' else 'Draw an outline'}
    raw = measure_shape(entry['shape'])
    if entry['role'] == 'calibration':
        if not is_declared_calibration(entry):
            return {**raw,'status':'Confirm this image as calibration before using it'}
        return {**calibration_measurement(entry),'status':'Calibration available'}
    if entry['shape']['mode']=='axes':
        return {**raw,'status':'Draw a fracture outline; calibration axes do not define an area'}
    calibration = state['images'].get(entry.get('calibration_id'))
    if calibration and calibration.get('removed'):
        return {**raw, 'status':'Calibration image removed; choose another calibration or undo removal'}
    if calibration and calibration['role']=='calibration' and not is_declared_calibration(calibration):
        return {**raw,'status':'Confirm the assigned calibration image before using it'}
    if not calibration or not is_declared_calibration(calibration) or not calibration.get('shape'):
        return {**raw, 'status': 'Choose a measured calibration image'}
    scale = calibration_measurement(calibration)['mm_per_px']
    initial = entry['initial_width_mm']*entry['initial_thickness_mm']
    final = raw['area_px2']*scale*scale
    return {**raw, 'mm_per_px': scale, 'initial_area_mm2': initial, 'final_area_mm2': final,
            'ra_pct': 100*(1-final/initial), 'status': 'Ready' if final <= initial else 'Final area exceeds initial area'}


def publish_results(project):
    state = project.get(KEY, empty_state())
    values = {}
    for specimen, image_id in state['selected'].items():
        entry = state['images'][image_id]
        result = result_for(entry, state)
        if entry['role'] == 'fracture' and result['status'] == 'Ready':
            values[specimen] = result['ra_pct']
    variables = project.setdefault('specimen_variables', {})
    if values or VARIABLE in variables:
        name = 'Reduction in area'
        if any(key != VARIABLE and value['name'].strip().casefold() == name.casefold() for key,value in variables.items()):
            raise ValueError('A manual Reduction in area variable already exists. Rename it before publishing measured RA.')
        variables[VARIABLE] = {'name': name, 'unit': '%', 'values': values}


class ReductionAreaStore:
    def __init__(self, project_store, catalogue=lambda: []):
        self.store, self.catalogue = project_store, catalogue
        self.assets = project_store.path.with_suffix('.images')/'reduction-area'

    @property
    def state(self):
        return deepcopy(self.store.data.get(KEY, empty_state()))

    @staticmethod
    def assignment_owner(state, specimen, *, except_image=None):
        """Calibration references never occupy a specimen's measurement slot."""
        return next((ident for ident, entry in active_images(state).items()
                     if ident != except_image and specimen and entry['role'] == 'fracture'
                     and entry.get('specimen_id') == specimen), None)

    @classmethod
    def _leave_duplicate_unassigned(cls, state, ident):
        entry = state['images'][ident]
        owner = cls.assignment_owner(state, entry.get('specimen_id'), except_image=ident)
        if entry['role'] == 'fracture' and owner:
            entry.update(specimen_id='', match_note='Specimen already assigned to ' +
                         state['images'][owner]['name'] + '. Unassign or remove that image first.')

    @classmethod
    def _unique_assignments(cls, state):
        """Repair legacy duplicates without losing images, outlines or the chosen result."""
        active = active_images(state)
        for entry in active.values():
            if entry['role'] == 'calibration':
                entry['specimen_id'] = ''
        owners = {}
        ordered = sorted(active.items(), key=lambda pair: (
            state['selected'].get(pair[1].get('specimen_id')) != pair[0],
            pair[1].get('assignment_source') != 'manual',
            pair[1].get('updated_at', ''), pair[0]))
        for ident, entry in ordered:
            specimen = entry.get('specimen_id')
            if not specimen or entry['role'] != 'fracture':
                continue
            if specimen in owners:
                entry.update(specimen_id='', match_note='Specimen already assigned to ' +
                    active[owners[specimen]]['name'] + '. Saved outline retained; choose another specimen or unassign the other image first.')
            else:
                owners[specimen] = ident
        cls._drop_stale_selections(state)

    @staticmethod
    def _automatic_results(state, preferred=None):
        available={ident for ident,entry in active_images(state).items() if is_declared_calibration(entry)}
        if len(available)==1:
            sole=next(iter(available))
            for entry in active_images(state).values():
                if entry['role']=='fracture' and entry.get('calibration_source')!='manual' and entry.get('calibration_id') not in available:
                    entry.update(calibration_id=sole,calibration_source='auto')
        ready={ident:entry for ident,entry in active_images(state).items()
               if entry['role']=='fracture' and entry.get('specimen_id') and result_for(entry,state)['status']=='Ready'}
        # Each specimen has a unique image; geometry edits update that source only.
        # A cleared/invalid selected outline stays selected but publishes no value.
        for ident,entry in sorted(ready.items(),key=lambda pair:(pair[1].get('updated_at',''),pair[0]),reverse=True):
            state['selected'].setdefault(entry['specimen_id'],ident)
        if preferred in ready:
            state['selected'][ready[preferred]['specimen_id']]=preferred

    def save(self, state, *, preferred=None):
        validate_state(state)
        self._unique_assignments(state)
        self._automatic_results(state,preferred)
        project = deepcopy(self.store.data)
        project[KEY] = state
        publish_results(project)
        self.store.save(project, reason='reduction-in-area')

    def import_bytes(self, name, data, *, source='', catalogue=None, folder='', folder_name=''):
        data = bytes(data)
        if len(data) > 80*1024*1024:
            raise ValueError('Image exceeds 80 MB.')
        ident = hashlib.sha256(data).hexdigest()
        state = self.state
        if ident in state['images']:
            if folder:
                catalogue = list(self.catalogue() if catalogue is None else catalogue)
                group = self._import_folder_group(state,folder,folder_name,catalogue)
                entry = state['images'][ident]
                entry.update(name=Path(name).name,source=str(source),folder=folder,folder_name=folder_name,removed=False)
                state['removal_history']=[item for item in state.get('removal_history',[]) if item!=ident]
                # Reimport updates the folder membership, not the saved measurement.
                if entry.get('assignment_source')!='manual':
                    method=state.get('folder_match_by',{}).get(folder,'operator_number')
                    self._match_folder_entry(entry,group,catalogue,method)
                self._leave_duplicate_unassigned(state,ident)
                self._drop_stale_selections(state)
                self.save(state)
            elif state['images'][ident].get('removed'):
                self.restore(ident)
            return ident
        with Image.open(io.BytesIO(data)) as image:
            fmt = image.format
            if fmt not in FORMATS:
                raise ValueError('Use PNG, JPEG, TIFF, BMP or WebP.')
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            if image.width*image.height > 60_000_000:
                raise ValueError('Image exceeds 60 megapixels.')
            normal = ImageOps.exif_transpose(image)
            width, height = normal.size
        catalogue = list(catalogue if catalogue is not None else self.catalogue())
        group = self._import_folder_group(state,folder,folder_name,catalogue) if folder else ''
        match_by = state.get('folder_match_by',{}).get(folder,'operator_number')
        matched, note = image_match(name, catalogue, group=group, match_by=match_by)
        if folder and not group:
            matched, note = '', 'Assign this image folder to a sample group.'
        if matched and not group:
            group = next(catalogue_group(row) for row in catalogue if row['id']==matched)
        asset = ident+FORMATS[fmt]
        self.assets.mkdir(parents=True, exist_ok=True)
        target = self.assets/asset
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != ident:
            raise ValueError('Stored image checksum differs; the original was not overwritten.')
        if not target.exists():
            atomic_bytes(target, data)
        state['images'][ident] = {**state['defaults'], 'asset': asset, 'name': Path(name).name,
            'source': str(source), 'image_width': width, 'image_height': height, 'role': 'fracture', 'role_source': 'default',
            'specimen_id': matched, 'sample_group': group, 'match_note': note,
            'folder': folder, 'folder_name': folder_name, 'assignment_source': 'auto', 'match_by': match_by,
            'calibration_id': '', 'calibration_source': 'default', 'calibration_axis': 'long', 'shape': None, 'crop': None, 'undo': [],
            'updated_at': datetime.now(timezone.utc).isoformat()}
        self._leave_duplicate_unassigned(state,ident)
        self.save(state)
        return ident

    def import_directory(self, path):
        directory = Path(path).expanduser().resolve()
        if not directory.is_dir():
            raise ValueError('Choose an existing image folder.')
        catalogue = self.catalogue()
        batch = uuid.uuid4().hex
        imported, failed = [], []
        for image in sorted(directory.rglob('*')):
            if image.is_symlink() or not image.is_file() or image.suffix.lower() not in EXTENSIONS or self.assets in image.parents:
                continue
            try:
                folder, label = folder_identity(directory.name+'/'+image.relative_to(directory).as_posix(),batch)
                imported.append(self.import_bytes(image.name, image.read_bytes(), source=str(image),
                    catalogue=catalogue,folder=folder,folder_name=label))
            except (OSError, ValueError) as error:
                failed.append((image.name, str(error)))
        state = self.state; state['source_directory'] = str(directory); self.save(state)
        return imported, failed

    def image_uri(self, ident):
        entry = self.state['images'][ident]
        path = self.assets/entry['asset']
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != ident:
            raise ValueError('Stored image checksum differs.')
        with Image.open(io.BytesIO(data)) as image:
            output = io.BytesIO()
            ImageOps.exif_transpose(image).convert('RGBA').save(output, format='PNG')
        return 'data:image/png;base64,'+base64.b64encode(output.getvalue()).decode('ascii')

    def update(self, ident, **changes):
        state = self.state
        entry = state['images'][ident]
        role = changes.get('role', entry['role'])
        specimen = changes.get('specimen_id', entry.get('specimen_id', ''))
        owner = self.assignment_owner(state, specimen, except_image=ident)
        if role == 'fracture' and owner and 'specimen_id' in changes and changes.get('assignment_source') != 'auto':
            raise ValueError('Specimen already assigned to ' + state['images'][owner]['name'] +
                             '. Unassign or remove that image first.')
        if 'shape' in changes and changes['shape'] != entry.get('shape'):
            entry['undo'] = (entry.get('undo', [])+[deepcopy(entry.get('shape'))])[-50:]
        allowed = {'shape','crop','role','specimen_id','sample_group','match_by','assignment_source','match_note','calibration_id','initial_width_mm','initial_thickness_mm','reference_width_mm','check_thickness_mm','calibration_axis'}
        if set(changes)-allowed:
            raise ValueError('Unknown measurement field.')
        entry.update(changes)
        if 'role' in changes:entry['role_source']='manual'
        if entry['role']=='calibration':entry['specimen_id']=''
        elif changes.get('assignment_source')=='auto':self._leave_duplicate_unassigned(state,ident)
        if 'calibration_id' in changes:entry['calibration_source']='manual'
        entry['updated_at'] = datetime.now(timezone.utc).isoformat()
        for specimen, selected in list(state['selected'].items()):
            if selected == ident and (entry['specimen_id'] != specimen or entry['role'] != 'fracture'):
                del state['selected'][specimen]
        self.save(state,preferred=ident if set(changes)-{'crop','match_note'} else None)

    def undo(self, ident):
        state = self.state; entry = state['images'][ident]
        if not entry.get('undo'):
            return
        entry['shape'] = entry['undo'].pop()
        entry['updated_at'] = datetime.now(timezone.utc).isoformat()
        self.save(state,preferred=ident)

    def use_for_specimen(self, ident):
        state = self.state; entry = state['images'][ident]
        if not entry['specimen_id'] or entry['role'] != 'fracture' or result_for(entry,state)['status'] != 'Ready':
            raise ValueError('Choose a specimen and measured calibration before using this RA.')
        state['selected'][entry['specimen_id']] = ident
        self.save(state)


    @staticmethod
    def _import_folder_group(state, folder, folder_name, catalogue):
        assignments=state.setdefault('folder_groups',{})
        if folder not in assignments:
            assignments[folder]=folder_group_match(folder_name,{catalogue_group(row) for row in catalogue})
            state.setdefault('folder_group_source',{})[folder]='auto'
        return assignments[folder]

    @staticmethod
    def _match_folder_entry(entry, group, catalogue, method):
        matched,note=image_match(entry['name'],catalogue,group=group,match_by=method) if group else ('','Assign this image folder to a sample group.')
        if entry['role']=='calibration':
            matched,note='','Calibration reference; available across sample groups.'
        entry.update(sample_group=group,match_by=method,specimen_id=matched,match_note=note,assignment_source='auto')

    @staticmethod
    def _drop_stale_selections(state):
        for specimen,ident in list(state['selected'].items()):
            entry=state['images'][ident]
            if entry['specimen_id']!=specimen or entry.get('removed') or entry['role']!='fracture':
                del state['selected'][specimen]

    def prepare_roles(self):
        """Old releases did not record whether a calibration role was user-declared."""
        state=self.state; changed=False
        for entry in state['images'].values():
            if 'role_source' not in entry:
                entry['role_source']='legacy' if entry['role']=='calibration' else 'default'
                changed=True
        before=deepcopy(state)
        self._unique_assignments(state)
        self._automatic_results(state)
        if changed or state!=before:
            self.save(state)
            return True
        return False

    def prepare_folders(self, catalogue=None):
        """Migrate old imports and match previously unassigned folders by name."""
        state=self.state; changed=False
        catalogue=list(self.catalogue() if catalogue is None else catalogue)
        for entry in active_images(state).values():
            source=entry.get('source','')
            if source and not entry.get('folder') and str(Path(source).parent) not in ('','.'):
                parent=Path(source).parent
                entry.update(folder='legacy:'+parent.as_posix(),folder_name=parent.name)
                changed=True
        pending={entry['folder']:entry.get('folder_name','') for entry in active_images(state).values()
                 if entry.get('folder') and entry['folder'] not in state.get('folder_groups',{})}
        for folder,name in pending.items():
            group=self._import_folder_group(state,folder,name,catalogue)
            for entry in active_images(state).values():
                if entry.get('folder')==folder and entry.get('assignment_source')!='manual':
                    self._match_folder_entry(entry,group,catalogue,entry.get('match_by','operator_number'))
            changed=True
        if changed:
            self._drop_stale_selections(state)
            self.save(state)
        return changed

    def assign_folder(self, folder, group, catalogue=None, *, match_by=None, group_source='manual'):
        catalogue=list(self.catalogue() if catalogue is None else catalogue)
        if group and group not in {catalogue_group(row) for row in catalogue}:
            raise ValueError('Choose a sample group in the current analysis with available specimens.')
        state=self.state
        match_by=match_by or state.get('folder_match_by',{}).get(folder,'operator_number')
        if match_by not in MATCH_METHODS:raise ValueError('Choose a filename matching method.')
        state.setdefault('folder_groups',{})[folder]=group
        state.setdefault('folder_match_by',{})[folder]=match_by
        state.setdefault('folder_group_source',{})[folder]=group_source
        count=0
        valid={row['id'] for row in catalogue if catalogue_group(row)==group}
        for entry in active_images(state).values():
            if entry.get('folder')!=folder:continue
            entry.update(sample_group=group,match_by=match_by)
            if group and entry.get('assignment_source')=='manual' and entry.get('specimen_id') in valid:
                continue
            self._match_folder_entry(entry,group,catalogue,match_by)
            count+=bool(entry['specimen_id'])
        self._drop_stale_selections(state)
        self.save(state)
        return sum(bool(entry.get('specimen_id')) for entry in active_images(state).values()
                   if entry.get('folder')==folder and entry['role']=='fracture')

    def remove(self, ident):
        state=self.state; entry=state['images'][ident]
        if entry.get('removed'):return
        entry['removed']=True
        state.setdefault('removal_history',[]).append(ident)
        self.save(state)

    def restore(self, ident=None):
        state=self.state; history=state.get('removal_history',[])
        ident=ident or (history[-1] if history else None)
        if not ident or not state['images'][ident].get('removed'):return None
        state['images'][ident]['removed']=False
        self._leave_duplicate_unassigned(state,ident)
        self._drop_stale_selections(state)
        state['removal_history']=[item for item in history if item!=ident]
        self.save(state)
        return ident
