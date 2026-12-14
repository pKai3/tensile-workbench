from copy import deepcopy
from pathlib import Path
import base64
import io
import json
import tempfile
import unittest

from PIL import Image
from workbench_project import ProjectStore
from workbench_backups import ProjectConflict
from tensile_reduction_area import (KEY, VARIABLE, ReductionAreaStore, empty_state, image_match,
                                    measure_shape, result_for, validate_state)
from tensile_reduction_area_view import ReductionAreaView

ROOT=Path(__file__).resolve().parents[1]

def photo(colour='grey',size=(1200,800)):
    stream=io.BytesIO();Image.new('RGB',size,colour).save(stream,format='PNG');return stream.getvalue()

def rectangle(w,h,cx=600,cy=400):
    return dict(mode='rectangle',cx=cx,cy=cy,w=w,h=h,angle=0)

class ReductionAreaTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.store=ProjectStore(self.root/'test.project.json',ROOT/'tensile_workbench_defaults.json',backup_root=self.root/'backups')
        self.catalogue=[dict(id='Project/AB/specimen_1.csv',label='Project/AB · 1',number=1)]
        self.repo=ReductionAreaStore(self.store,lambda:self.catalogue)

    def prepared(self):
        cal=self.repo.import_bytes('AB-1-c2.png',photo())
        sample=self.repo.import_bytes('AB-1.png',photo('silver'))
        self.repo.update(cal,shape=rectangle(908.51,492.01))
        self.repo.update(sample,shape=rectangle(285,305),calibration_id=cal)
        return cal,sample

    def test_rectangle_calculation_and_independent_check(self):
        cal,sample=self.prepared();state=self.repo.state
        result=result_for(state['images'][sample],state)
        self.assertAlmostEqual(result['ra_pct'],67.08943811498449)
        check=result_for(state['images'][cal],state)
        self.assertAlmostEqual(check['check_mm'],4.061677912185886)
        self.repo.update(cal,check_thickness_mm=6)
        self.assertAlmostEqual(result_for(self.repo.state['images'][sample],self.repo.state)['ra_pct'],result['ra_pct'])
        self.repo.update(cal,reference_width_mm=8)
        self.assertNotEqual(result_for(self.repo.state['images'][sample],self.repo.state)['ra_pct'],result['ra_pct'])

    def test_free_outline_uses_polygon_area(self):
        cal,sample=self.prepared()
        shape={'mode':'free','points':[{'x':100,'y':100},{'x':400,'y':100},{'x':350,'y':300},{'x':100,'y':300}]}
        measured=measure_shape(shape)
        self.assertEqual(measured['area_px2'],55000)
        self.assertEqual(measured['width_px'],275)
        self.assertNotEqual(measured['area_px2'],measured['width_px']*measured['thickness_px'])
        self.repo.update(sample,shape=shape)
        result=result_for(self.repo.state['images'][sample],self.repo.state)
        self.assertAlmostEqual(result['final_area_mm2'],55000*(7.5/908.51)**2)
        bad={'mode':'free','points':[shape['points'][i] for i in (0,2,1,3)]}
        with self.assertRaises(ValueError):self.repo.update(sample,shape=bad)
        self.assertEqual(self.repo.state['images'][sample]['shape'],shape)

    def test_name_match_unique_ambiguous_and_unmatched(self):
        self.assertEqual(image_match('AB-1-c2.JPG',self.catalogue)[:2],('Project/AB/specimen_1.csv','calibration'))
        self.assertEqual(image_match('AB-1-fracture.png',self.catalogue)[:2],('Project/AB/specimen_1.csv','fracture'))
        other=dict(id='Other/AB/specimen_1.csv',label='Other/AB · 1',number=1)
        self.assertEqual(image_match('AB-1.jpg',self.catalogue+[other])[0],'')
        self.assertEqual(image_match('unknown.jpg',self.catalogue)[0],'')

    def test_source_copy_survives_original_removal(self):
        folder=self.root/'source';folder.mkdir()
        original=folder/'AB-1.png';data=photo();original.write_bytes(data)
        (folder/'bad.jpg').write_bytes(b'not an image')
        nested=folder/'nested';nested.mkdir();(nested/'unknown.png').write_bytes(photo('red'))
        imported,failed=self.repo.import_directory(folder)
        self.assertEqual(len(imported),2);self.assertEqual(len(failed),1)
        ident=imported[0];original.unlink()
        entry=self.repo.state['images'][ident]
        self.assertEqual((self.repo.assets/entry['asset']).read_bytes(),data)
        self.assertTrue(self.repo.image_uri(ident).startswith('data:image/png;base64,'))
        self.assertEqual(self.repo.import_bytes('same-content.png',data),ident)
        self.assertEqual(len(self.repo.state['images']),2)

    def test_undo_clear_and_project_reopen(self):
        cal,sample=self.prepared();before=self.repo.state['images'][sample]['shape']
        self.repo.update(sample,shape=rectangle(250,290))
        self.repo.undo(sample);self.assertEqual(self.repo.state['images'][sample]['shape'],before)
        self.repo.update(sample,shape=None);self.repo.undo(sample)
        reloaded=ProjectStore(self.store.path,self.store.defaults_path,backup_root=self.root/'backups')
        repo=ReductionAreaStore(reloaded)
        self.assertEqual(repo.state['images'][sample]['shape'],before)
        self.assertEqual(repo.state['images'][sample]['calibration_id'],cal)

    def test_use_one_result_per_specimen_and_update(self):
        cal,sample=self.prepared();self.repo.use_for_specimen(sample)
        ident=self.catalogue[0]['id']
        self.assertAlmostEqual(self.store.data['specimen_variables'][VARIABLE]['values'][ident],67.08943811498449)
        self.repo.update(sample,shape=None)
        self.assertNotIn(ident,self.store.data['specimen_variables'][VARIABLE]['values'])
        self.repo.undo(sample)
        self.assertIn(ident,self.store.data['specimen_variables'][VARIABLE]['values'])
        second=self.repo.import_bytes('AB-1-fracture.png',photo('blue'))
        self.repo.update(second,shape=rectangle(260,280),calibration_id=cal)
        self.repo.use_for_specimen(second)
        self.assertEqual(self.repo.state['selected'],{ident:second})
        self.assertEqual(len(self.store.data['specimen_variables'][VARIABLE]['values']),1)

    def test_missing_calibration_and_out_of_bounds(self):
        sample=self.repo.import_bytes('AB-1.png',photo())
        self.repo.update(sample,shape=rectangle(285,305))
        self.assertNotIn('ra_pct',result_for(self.repo.state['images'][sample],self.repo.state))
        with self.assertRaises(ValueError):self.repo.update(sample,shape=rectangle(1000,1000))
        with self.assertRaises(ValueError):self.repo.update(sample,initial_width_mm=0)
        with self.assertRaises(ValueError):self.repo.use_for_specimen(sample)
        state=self.repo.state;state['images'][sample]['asset']='../../outside.png'
        with self.assertRaises(ValueError):validate_state(state)

    def test_conflicting_project_edit_is_not_overwritten(self):
        _,sample=self.prepared()
        outside=ProjectStore(self.store.path,self.store.defaults_path,backup_root=self.root/'backups')
        project=deepcopy(outside.data);project['external_test_marker']='keep';outside.save(project)
        before=self.store.path.read_bytes()
        with self.assertRaises(ProjectConflict):self.repo.update(sample,shape=None)
        self.assertEqual(self.store.path.read_bytes(),before)

    def test_popup_upload_controls_and_save_without_tensile_recalculation(self):
        import ipywidgets as w
        saved=[];view=ReductionAreaView(w,self.store,lambda:self.catalogue,on_saved=lambda:saved.append(True))
        view.open();self.addCleanup(view.popup.close)
        self.assertEqual(view.popup.overlay.layout.display,'flex')
        view._upload({'new':({'name':'AB-1.png','content':memoryview(photo())},)})
        ident=view.images.value
        self.assertEqual(view.specimen.value,self.catalogue[0]['id'])
        view._canvas_event(None,{'action':'measure','image_id':ident,'shape':rectangle(285,305)},[])
        self.assertEqual(view.canvas.shape,rectangle(285,305))
        self.assertTrue(view.canvas.can_undo)
        view._canvas_event(None,{'action':'undo','image_id':ident},[])
        self.assertIsNone(view.canvas.shape);self.assertTrue(saved)


    def test_native_folder_import_acknowledges_each_binary_image(self):
        from unittest.mock import Mock
        import ipywidgets as w
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();self.addCleanup(view.popup.close)
        widget=Mock()
        view._folder_event(widget,{'action':'start'},[])
        view._folder_event(widget,{'action':'image','request_id':'one','name':'AB-1-c.png',
            'relative_path':'images/AB-1-c.png'},[memoryview(photo())])
        widget.send.assert_called_with({'action':'ack','request_id':'one'})
        view._folder_event(widget,{'action':'finish','imported':1,'errors':[]},[])
        entry=view.repo.state['images'][view.images.value]
        self.assertEqual(entry['role'],'calibration')
        self.assertEqual(entry['specimen_id'],self.catalogue[0]['id'])
        self.assertTrue((view.repo.assets/entry['asset']).is_file())
        view._folder_event(widget,{'action':'image','request_id':'bad','name':'bad.png'},[])
        self.assertIn('error',widget.send.call_args.args[0])

    def test_specimen_links_follow_approved_move_and_forget(self):
        from tensile_moves import references, migrate_settings, forget_group
        cal,sample=self.prepared();self.repo.use_for_specimen(sample)
        old=self.catalogue[0]['id'];new='Moved/AB/specimen_1.csv'
        self.assertIn(old,references(self.store.data)[1])
        proposal={'old':'Project/AB','new':'Moved/AB','mapping':{old:new}}
        moved=migrate_settings(self.store.data,proposal,audit=False)
        validate_state(moved[KEY])
        self.assertEqual(moved[KEY]['images'][cal]['specimen_id'],new)
        self.assertEqual(moved[KEY]['selected'],{new:sample})
        self.assertIn(new,moved['specimen_variables'][VARIABLE]['values'])
        forgotten=forget_group(moved,'Moved/AB')
        validate_state(forgotten[KEY])
        self.assertEqual(forgotten[KEY]['images'][sample]['specimen_id'],'')
        self.assertEqual(forgotten[KEY]['selected'],{})
        self.assertTrue((self.repo.assets/forgotten[KEY]['images'][sample]['asset']).is_file())

    def test_rectangle_construction_survives_fourth_corner_and_undo(self):
        cal,sample=self.prepared()
        shape=rectangle(285,305)
        shape['construction']=[{'x':457.5,'y':247.5},{'x':742.5,'y':247.5},{'x':730,'y':552.5}]
        self.repo.update(sample,shape=shape)
        self.repo.update(sample,shape={'mode':'free','points':shape['construction']+[{'x':460,'y':540}]})
        self.repo.undo(sample)
        self.assertEqual(self.repo.state['images'][sample]['shape'],shape)
        self.assertEqual(image_match('AB-1.png',[{**self.catalogue[0],'number':1.0}])[0],self.catalogue[0]['id'])

if __name__=='__main__':unittest.main()
