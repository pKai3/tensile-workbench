"""Microscope images, calibrated planar areas and durable specimen measurements."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import base64
import hashlib
import io
import math
import re

from PIL import Image, ImageOps
from tensile_selection import valid_specimen_id
from workbench_backups import atomic_bytes

KEY = 'reduction_in_area'
VARIABLE = 'microscope_reduction_in_area'
FORMATS = {'JPEG': '.jpg', 'PNG': '.png', 'TIFF': '.tif', 'BMP': '.bmp', 'WEBP': '.webp'}
EXTENSIONS = {'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp'}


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
    if shape.get('mode') != 'free' or not isinstance(shape.get('points'), list) or len(shape['points']) != 4:
        raise ValueError('A free outline needs four ordered corners.')
    points = [(number(p.get('x'), 'Corner X'), number(p.get('y'), 'Corner Y'))
              for p in shape['points'] if isinstance(p, dict)]
    if len(points) != 4:
        raise ValueError('Invalid corner.')
    return points


def measure_shape(shape):
    points = shape_points(shape)
    def cross(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])
    def intersects(a, b, c, d):
        overlap = (max(min(a[0],b[0]),min(c[0],d[0])) <= min(max(a[0],b[0]),max(c[0],d[0]))
                   and max(min(a[1],b[1]),min(c[1],d[1])) <= min(max(a[1],b[1]),max(c[1],d[1])))
        return overlap and cross(a,b,c)*cross(a,b,d) <= 0 and cross(c,d,a)*cross(c,d,b) <= 0
    if intersects(points[0],points[1],points[2],points[3]) or intersects(points[1],points[2],points[3],points[0]):
        raise ValueError('The outline crosses itself. Click the corners in perimeter order.')
    edges = [math.dist(points[i],points[(i+1)%4]) for i in range(4)]
    area = abs(sum(points[i][0]*points[(i+1)%4][1] - points[(i+1)%4][0]*points[i][1] for i in range(4)))/2
    if min(edges) <= 0 or area <= 1e-9:
        raise ValueError('The outline must enclose a positive area.')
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
    for ident, entry in images.items():
        if not isinstance(ident, str) or not re.fullmatch('[0-9a-f]{64}', ident) or not isinstance(entry, dict):
            raise ValueError('Invalid image identity.')
        if entry.get('asset') not in {ident+ext for ext in FORMATS.values()}:
            raise ValueError('Invalid stored image path.')
        for key in ('name', 'source', 'match_note'):
            if not isinstance(entry.get(key, ''), str):
                raise ValueError('Invalid image metadata.')
        if entry.get('role') not in ('fracture', 'calibration'):
            raise ValueError('Choose fracture or calibration image.')
        specimen = entry.get('specimen_id', '')
        if specimen and not valid_specimen_id(specimen):
            raise ValueError('Invalid specimen identity.')
        for key in ('image_width', 'image_height', 'initial_width_mm', 'initial_thickness_mm', 'reference_width_mm', 'check_thickness_mm'):
            number(entry.get(key), key, positive=True)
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


def image_match(filename, catalogue):
    stem = Path(filename).stem
    base = re.sub(r'[-_ ](?:c(?:al(?:ibration)?)?\d*|ref(?:erence)?\d*|fracture|broken)$', '', stem, flags=re.I)
    role = 'calibration' if base != stem and not re.search(r'[-_ ](?:fracture|broken)$', stem, re.I) else 'fracture'
    norm = lambda value: re.sub(r'[^a-z0-9]', '', value.casefold())
    key = norm(base)
    candidates = set()
    for row in catalogue:
        ident, label = row['id'], row.get('label', '')
        group = str(Path(ident).parent.name)
        label_parts = label.split(' · ')
        aliases = {norm(Path(ident).stem), norm(label), norm(label_parts[-1]), norm(group+'-'+Path(ident).stem)}
        if row.get('number') is not None:
            n = str(row['number'])
            if isinstance(row['number'], (int,float)) and float(row['number']).is_integer():
                n = str(int(row['number']))
            aliases |= {norm(group+'-'+n), norm(label_parts[0].split('/')[-1]+'-'+n)}
        if key and key in aliases:
            candidates.add(ident)
    if len(candidates) == 1:
        return next(iter(candidates)), role, 'Matched filename; check the specimen selection.'
    return '', role, 'Ambiguous filename; choose a specimen.' if candidates else 'No filename match; choose a specimen.'


def result_for(entry, state):
    if not entry.get('shape'):
        return {'status': 'Draw an outline'}
    raw = measure_shape(entry['shape'])
    if entry['role'] == 'calibration':
        scale = entry['reference_width_mm']/raw['width_px']
        check = raw['thickness_px']*scale
        return {**raw, 'mm_per_px': scale, 'check_mm': check,
                'check_error_pct': 100*(check/entry['check_thickness_mm']-1), 'status': 'Calibration available'}
    calibration = state['images'].get(entry.get('calibration_id'))
    if not calibration or calibration['role'] != 'calibration' or not calibration.get('shape'):
        return {**raw, 'status': 'Choose a measured calibration image'}
    scale = calibration['reference_width_mm']/measure_shape(calibration['shape'])['width_px']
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

    def save(self, state):
        validate_state(state)
        project = deepcopy(self.store.data)
        project[KEY] = state
        publish_results(project)
        self.store.save(project, reason='reduction-in-area')

    def import_bytes(self, name, data, *, source='', catalogue=None):
        data = bytes(data)
        if len(data) > 80*1024*1024:
            raise ValueError('Image exceeds 80 MB.')
        ident = hashlib.sha256(data).hexdigest()
        state = self.state
        if ident in state['images']:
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
        matched, role, note = image_match(name, catalogue if catalogue is not None else self.catalogue())
        asset = ident+FORMATS[fmt]
        self.assets.mkdir(parents=True, exist_ok=True)
        target = self.assets/asset
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != ident:
            raise ValueError('Stored image checksum differs; the original was not overwritten.')
        if not target.exists():
            atomic_bytes(target, data)
        state['images'][ident] = {**state['defaults'], 'asset': asset, 'name': Path(name).name,
            'source': str(source), 'image_width': width, 'image_height': height, 'role': role,
            'specimen_id': matched, 'match_note': note, 'calibration_id': '', 'shape': None, 'undo': [],
            'updated_at': datetime.now(timezone.utc).isoformat()}
        self.save(state)
        return ident

    def import_directory(self, path):
        directory = Path(path).expanduser().resolve()
        if not directory.is_dir():
            raise ValueError('Choose an existing image folder.')
        catalogue = self.catalogue()
        imported, failed = [], []
        for image in sorted(directory.rglob('*')):
            if image.is_symlink() or not image.is_file() or image.suffix.lower() not in EXTENSIONS or self.assets in image.parents:
                continue
            try:
                imported.append(self.import_bytes(image.name, image.read_bytes(), source=str(image), catalogue=catalogue))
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
        if 'shape' in changes and changes['shape'] != entry.get('shape'):
            entry['undo'] = (entry.get('undo', [])+[deepcopy(entry.get('shape'))])[-50:]
        allowed = {'shape','role','specimen_id','calibration_id','initial_width_mm','initial_thickness_mm','reference_width_mm','check_thickness_mm'}
        if set(changes)-allowed:
            raise ValueError('Unknown measurement field.')
        entry.update(changes)
        entry['updated_at'] = datetime.now(timezone.utc).isoformat()
        for specimen, selected in list(state['selected'].items()):
            if selected == ident and (entry['specimen_id'] != specimen or entry['role'] != 'fracture'):
                del state['selected'][specimen]
        self.save(state)

    def undo(self, ident):
        state = self.state; entry = state['images'][ident]
        if not entry.get('undo'):
            return
        entry['shape'] = entry['undo'].pop()
        entry['updated_at'] = datetime.now(timezone.utc).isoformat()
        self.save(state)

    def use_for_specimen(self, ident):
        state = self.state; entry = state['images'][ident]
        if not entry['specimen_id'] or entry['role'] != 'fracture' or result_for(entry,state)['status'] != 'Ready':
            raise ValueError('Choose a specimen and measured calibration before using this RA.')
        state['selected'][entry['specimen_id']] = ident
        self.save(state)
