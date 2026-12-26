from copy import deepcopy
from pathlib import Path
import base64
import io
import json
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase

from PIL import Image
from tensile.storage.project import ProjectStore
from tensile.storage.backups import ProjectConflict
from tensile.analysis.reduction_area import (KEY, VARIABLE, ReductionAreaStore, empty_state, image_match,
                                    measure_shape, result_for, validate_state)
from tensile.ui.reduction_area_view import ReductionAreaView

ROOT=Path(__file__).resolve().parents[1]

def photo(colour='grey',size=(1200,800)):
    stream=io.BytesIO();Image.new('RGB',size,colour).save(stream,format='PNG');return stream.getvalue()

def rectangle(w,h,cx=600,cy=400):
    return dict(mode='rectangle',cx=cx,cy=cy,w=w,h=h,angle=0)

class ReductionAreaTests(WidgetTestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.store=ProjectStore(self.root/'test.project.json',ROOT/'tensile_workbench_defaults.json',backup_root=self.root/'backups')
        self.catalogue=[dict(id='Project/AB/specimen_1.csv',label='Project/AB · 1',number=1)]
        self.repo=ReductionAreaStore(self.store,lambda:self.catalogue)

    def prepared(self):
        cal=self.repo.import_bytes('AB-1-c2.png',photo())
        self.repo.update(cal,role='calibration',shape=rectangle(908.51,492.01))
        sample=self.repo.import_bytes('AB-1.png',photo('silver'))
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
        self.assertEqual(image_match('AB-1-c2.JPG',self.catalogue)[0],'Project/AB/specimen_1.csv')
        self.assertEqual(image_match('AB-1-fracture.png',self.catalogue)[0],'Project/AB/specimen_1.csv')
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

    def test_automatically_use_one_result_per_specimen_and_update(self):
        cal,sample=self.prepared()
        ident=self.catalogue[0]['id']
        self.assertAlmostEqual(self.store.data['specimen_variables'][VARIABLE]['values'][ident],67.08943811498449)
        self.repo.update(sample,shape=None)
        self.assertNotIn(ident,self.store.data['specimen_variables'][VARIABLE]['values'])
        self.repo.undo(sample)
        self.assertIn(ident,self.store.data['specimen_variables'][VARIABLE]['values'])
        second=self.repo.import_bytes('AB-1-fracture.png',photo('blue'))
        self.repo.update(second,shape=rectangle(260,280),calibration_id=cal)
        self.assertEqual(self.repo.state['images'][second]['specimen_id'],'')
        self.assertEqual(self.repo.state['selected'],{ident:sample})
        with self.assertRaisesRegex(ValueError,'already assigned'):
            self.repo.update(second,specimen_id=ident,assignment_source='manual')
        self.repo.update(sample,specimen_id='',assignment_source='manual')
        self.repo.update(second,specimen_id=ident,assignment_source='manual')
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
        self.assertIsNone(view.canvas.shape);self.assertEqual(saved,[])
        view.popup.done.click()
        self.assertEqual(saved,[True])
        view.popup.close()
        self.assertEqual(saved,[True])


    def test_measurement_saves_are_durable_but_external_refresh_waits_for_any_close(self):
        import ipywidgets as w
        cal,sample=self.prepared()
        for close_kind in ('done','dismiss','programmatic'):
            with self.subTest(close_kind=close_kind):
                saved=[];view=ReductionAreaView(w,self.store,lambda:self.catalogue,on_saved=lambda:saved.append(True))
                view.open();view.refresh(sample)
                for width in (280,290):
                    view._canvas_event(None,{'action':'measure','image_id':sample,'shape':rectangle(width,305)},[])
                    self.assertEqual(view.repo.state['images'][sample]['shape'],rectangle(width,305))
                    self.assertIn('RA:',view.results.value)
                self.assertEqual(saved,[])
                if close_kind=='done':view.popup.done.click()
                elif close_kind=='dismiss':view.popup._handle_event(None,{'action':'close'},[])
                else:view.popup.close()
                self.assertEqual(saved,[True])
                view.popup.close();self.assertEqual(saved,[True])
                view.open();view.popup.close();self.assertEqual(saved,[True])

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
        self.assertEqual(entry['role'],'fracture')
        self.assertEqual(entry['specimen_id'],'')
        view._folder_rows[entry['folder']]['choice'].value='Project/AB'
        self.assertEqual(view.repo.state['images'][view.images.value]['specimen_id'],self.catalogue[0]['id'])
        self.assertTrue((view.repo.assets/entry['asset']).is_file())
        view._folder_event(widget,{'action':'image','request_id':'bad','name':'bad.png'},[])
        self.assertIn('error',widget.send.call_args.args[0])

    def test_specimen_links_follow_approved_move_and_forget(self):
        from tensile.data.moves import references, migrate_settings, forget_group
        cal,sample=self.prepared();self.repo.use_for_specimen(sample)
        state=self.repo.state;state['folder_groups']={'batch:AB':'Project/AB'};self.repo.save(state)
        old=self.catalogue[0]['id'];new='Moved/AB/specimen_1.csv'
        self.assertIn(old,references(self.store.data)[1])
        self.assertIn('Project/AB',references({KEY:self.repo.state})[0])
        proposal={'old':'Project/AB','new':'Moved/AB','mapping':{old:new}}
        moved=migrate_settings(self.store.data,proposal,audit=False)
        validate_state(moved[KEY])
        self.assertEqual(moved[KEY]['images'][cal]['specimen_id'],'')
        self.assertEqual(moved[KEY]['images'][sample]['sample_group'],'Moved/AB')
        self.assertEqual(moved[KEY]['folder_groups']['batch:AB'],'Moved/AB')
        self.assertEqual(moved[KEY]['selected'],{new:sample})
        self.assertIn(new,moved['specimen_variables'][VARIABLE]['values'])
        forgotten=forget_group(moved,'Moved/AB')
        validate_state(forgotten[KEY])
        self.assertEqual(forgotten[KEY]['images'][sample]['specimen_id'],'')
        self.assertEqual(forgotten[KEY]['selected'],{})
        self.assertEqual(forgotten[KEY]['folder_groups']['batch:AB'],'')
        self.assertEqual(forgotten[KEY]['images'][sample]['sample_group'],'')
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


    def test_remove_and_restore_keep_original_and_measurement_across_reopen(self):
        cal,sample=self.prepared();self.repo.use_for_specimen(sample)
        entry=deepcopy(self.repo.state['images'][sample]);asset=self.repo.assets/entry['asset']
        original=asset.read_bytes();self.repo.remove(sample)
        self.assertEqual(result_for(self.repo.state['images'][sample],self.repo.state)['status'],'Image removed')
        self.assertEqual(self.store.data['specimen_variables'][VARIABLE]['values'],{})
        self.assertEqual(asset.read_bytes(),original)
        reopened=ReductionAreaStore(ProjectStore(self.store.path,self.store.defaults_path,backup_root=self.root/'backups'))
        self.assertEqual(reopened.restore(),sample)
        self.assertEqual(reopened.state['images'][sample]['shape'],entry['shape'])
        self.assertIn(self.catalogue[0]['id'],reopened.store.data['specimen_variables'][VARIABLE]['values'])

    def test_removed_calibration_withdraws_ra_and_preserves_replacement_on_restore(self):
        cal,sample=self.prepared();self.repo.use_for_specimen(sample)
        self.repo.remove(cal)
        self.assertEqual(self.store.data['specimen_variables'][VARIABLE]['values'],{})
        self.assertIn('removed',result_for(self.repo.state['images'][sample],self.repo.state)['status'])
        other=self.repo.import_bytes('AB-1-c3.png',photo('purple'))
        self.repo.update(other,role='calibration',shape=rectangle(900,480))
        self.repo.update(sample,calibration_id=other)
        value=self.store.data['specimen_variables'][VARIABLE]['values'][self.catalogue[0]['id']]
        self.repo.restore()
        self.assertEqual(self.repo.state['images'][sample]['calibration_id'],other)
        self.assertEqual(self.store.data['specimen_variables'][VARIABLE]['values'][self.catalogue[0]['id']],value)

    def test_reimport_removed_image_restores_instead_of_duplicating(self):
        _,sample=self.prepared();self.repo.remove(sample)
        self.assertEqual(self.repo.import_bytes('again.png',photo('silver')),sample)
        self.assertFalse(self.repo.state['images'][sample]['removed'])
        self.assertEqual(self.repo.state['removal_history'],[])

    def test_folder_assignments_use_operator_numbers_not_csv_rows(self):
        from tensile.analysis.reduction_area import folder_identity
        rows=[dict(id='Batch/Group-A/exports/curve_1.csv',label='Batch/Group-A · Batch_A_#4',
                   operator_label='Batch_A_#4',number=None,group='Batch/Group-A'),
              dict(id='Batch/Group-A/exports/curve_2.csv',label='Batch/Group-A · Batch_A_#1',
                   operator_label='Batch_A_#1',number=None,group='Batch/Group-A')]
        key,label=folder_identity('Photos/A/A-1.jpg','batch')
        one=self.repo.import_bytes('A-1.jpg',photo('blue'),folder=key,folder_name=label,catalogue=rows)
        two=self.repo.import_bytes('A-4.jpg',photo('green'),folder=key,folder_name=label,catalogue=rows)
        self.assertEqual(self.repo.state['images'][one]['specimen_id'],rows[1]['id'])
        self.assertEqual(self.repo.state['folder_groups'][key],'Batch/Group-A')
        self.assertEqual(self.repo.assign_folder(key,'Batch/Group-A',rows),2)
        self.assertEqual(self.repo.state['images'][one]['specimen_id'],rows[1]['id'])
        self.assertEqual(self.repo.state['images'][two]['specimen_id'],rows[0]['id'])
        ambiguous=rows+[dict(rows[1],id='Batch/Group-A/exports/retest.csv')]
        self.assertEqual(image_match('A-1.jpg',ambiguous,group='Batch/Group-A')[0],'')
        self.assertEqual(image_match('A-x.jpg',rows,group='Batch/Group-A')[0],'')
        self.assertEqual(image_match('A-9.jpg',rows,group='Batch/Group-A')[0],'')
        # Missing operator identity must not fall back to an export filename number.
        unknown=[dict(rows[0],operator_label='',number=None)]
        self.assertEqual(image_match('A-1.jpg',unknown,group='Batch/Group-A')[0],'')

    def test_matching_method_dropdown_persists_and_keeps_manual_assignments(self):
        import ipywidgets as w
        rows=[dict(id='Batch/Group/exports/curve_1.csv',label='Batch/Group · Batch_#4',
                   operator_label='Batch_#4',number=None,export_number=1,group='Batch/Group'),
              dict(id='Batch/Group/exports/curve_2.csv',label='Batch/Group · Batch_#1',
                   operator_label='Batch_#1',number=None,export_number=2,group='Batch/Group')]
        one=self.repo.import_bytes('sample-1.jpg',photo(),folder='batch:Photos',folder_name='Photos',catalogue=rows)
        view=ReductionAreaView(w,self.store,lambda:rows)
        view.open();self.addCleanup(view.popup.close)
        row=view._folder_rows['batch:Photos']
        self.assertEqual(row['method'].value,'operator_number')
        row['choice'].value='Batch/Group'
        self.assertEqual(view.repo.state['images'][one]['specimen_id'],rows[1]['id'])
        row['method'].value='export_number'
        self.assertEqual(view.repo.state['images'][one]['specimen_id'],rows[0]['id'])
        row['method'].value='manual'
        self.assertEqual(view.repo.state['images'][one]['specimen_id'],'')
        view.specimen.value=rows[1]['id']
        row['method'].value='operator_number'
        self.assertEqual(view.repo.state['images'][one]['assignment_source'],'manual')
        self.assertEqual(view.repo.state['images'][one]['specimen_id'],rows[1]['id'])
        row['method'].value='export_number'
        self.assertEqual(view.repo.state['images'][one]['specimen_id'],rows[1]['id'])
        reopened=ReductionAreaStore(ProjectStore(self.store.path,self.store.defaults_path,backup_root=self.root/'backups'))
        self.assertEqual(reopened.state['folder_match_by']['batch:Photos'],'export_number')
        self.assertEqual(image_match('Batch_#4-c.jpg',rows,group='Batch/Group',match_by='specimen_label')[0],rows[0]['id'])
        with self.assertRaises(ValueError):self.repo.assign_folder('batch:Photos','Batch/Group',rows,match_by='unknown')

    def test_parent_folder_has_separate_assignment_for_each_subfolder(self):
        root=self.root/'Photos'
        for group,color in [('A','green'),('B','blue')]:
            path=root/group/'nested';path.mkdir(parents=True);(path/(group+'-1.png')).write_bytes(photo(color))
        (root/'direct.png').write_bytes(photo('red'))
        imported,failed=self.repo.import_directory(root)
        self.assertFalse(failed)
        labels={self.repo.state['images'][ident]['folder_name'] for ident in imported}
        self.assertEqual(labels,{'Photos','Photos/A','Photos/B'})
        self.assertEqual(len({self.repo.state['images'][ident]['folder'] for ident in imported}),3)

    def test_popup_lists_only_analysis_scope_and_remove_buttons_work(self):
        import ipywidgets as w
        cal,sample=self.prepared()
        view=ReductionAreaView(w,self.store,lambda:self.catalogue,groups=lambda:['Project/AB'])
        view.open();self.addCleanup(view.popup.close)
        view.refresh(sample);view.remove_image.click()
        self.assertNotIn(sample,[value for _,value in view.images.options])
        self.assertFalse(view.undo_remove.disabled)
        view.undo_remove.click();self.assertEqual(view.images.value,sample)
        # Switching analysis changes the available specimen list, but keeps saved associations.
        view._catalogue=[dict(id='Other/SR/coupon_1.csv',label='Other/SR · 1',number=1)]
        view.groups=lambda:['Other/SR'];view.refresh(sample)
        self.assertNotIn(self.catalogue[0]['id'],[value for _,value in view.specimen.options])
        view.initial_width.value=5
        self.assertEqual(view.repo.state['images'][sample]['specimen_id'],self.catalogue[0]['id'])

    def test_last_image_removal_leaves_empty_controls_and_can_be_undone(self):
        import ipywidgets as w
        self.repo.import_bytes('AB-1.png',photo())
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();self.addCleanup(view.popup.close)
        view.remove_image.click()
        self.assertIsNone(view.images.value);self.assertEqual(view.canvas.image_id,'')
        self.assertTrue(view.remove_image.disabled)
        view.undo_remove.click();self.assertIsNotNone(view.images.value)

    def test_folder_name_match_uses_whole_tokens_and_is_order_independent(self):
        from tensile.analysis.reduction_area import folder_group_match
        groups=['Batch/B09-STA','Batch/B09-AB','Batch/B09-ST','Batch/B09-SR']
        for order in (groups,list(reversed(groups))):
            for suffix in ('AB','SR','ST','STA'):
                self.assertEqual(folder_group_match('Photos/'+suffix,order),'Batch/B09-'+suffix)
            self.assertEqual(folder_group_match('Photos/st',order),'Batch/B09-ST')
            self.assertEqual(folder_group_match('Photos/ST',['Batch/B09-STA']),'')
            self.assertEqual(folder_group_match('Photos/SR',order+['Other/B10-SR']),'')
            self.assertEqual(folder_group_match('Photos/unknown',order),'')

    def test_native_parent_import_updates_old_folder_membership_without_losing_measurements(self):
        from unittest.mock import Mock
        import ipywidgets as w
        cal,sample=self.prepared()
        state=self.repo.state
        state['images'][sample]['source']='AB/AB-1.png'
        self.repo.save(state);self.repo.prepare_folders()
        old_folder=self.repo.state['images'][sample]['folder']
        self.repo.update(sample,assignment_source='manual')
        self.repo.use_for_specimen(sample)
        before=deepcopy(self.repo.state['images'][sample])
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();self.addCleanup(view.popup.close)
        widget=Mock();view._folder_event(widget,{'action':'start'},[])
        view._folder_event(widget,{'action':'image','name':'AB-1.png','request_id':'copy',
            'relative_path':'Photos/AB/AB-1.png'},[memoryview(photo('silver'))])
        view._folder_event(widget,{'action':'finish','imported':1,'errors':[]},[])
        after=view.repo.state['images'][sample]
        self.assertEqual(after['folder_name'],'Photos/AB')
        self.assertNotEqual(after['folder'],old_folder)
        self.assertNotIn(old_folder,view._folder_rows)
        self.assertEqual(len(view.repo.state['images']),2)
        for key in ('shape','undo','calibration_id','assignment_source','specimen_id'):
            self.assertEqual(after[key],before[key])
        self.assertEqual(view.repo.state['selected'],{self.catalogue[0]['id']:sample})
        self.assertEqual(view._folder_rows[after['folder']]['choice'].value,'Project/AB')
        self.assertIn('Matched folder name',view._folder_rows[after['folder']]['name'].value)

    def test_unique_folder_names_assign_each_subfolder_and_preserve_manual_group_choice(self):
        rows=[dict(id='Project/B09-'+name+'/curve_1.csv',label='Project/B09-'+name+' · #1',
                   group='Project/B09-'+name,operator_label='#1',number=1) for name in ['AB','SR','ST','STA']]
        self.repo.catalogue=lambda:rows
        root=self.root/'Photos'
        for name,color in [('STA','blue'),('SR','red'),('ST','green'),('AB','silver')]:
            folder=root/name;folder.mkdir(parents=True)
            (folder/(name+'-1.png')).write_bytes(photo(color))
        imported,failed=self.repo.import_directory(root)
        self.assertFalse(failed)
        for ident in imported:
            entry=self.repo.state['images'][ident]
            name=Path(entry['folder_name']).name
            self.assertEqual(entry['sample_group'],'Project/B09-'+name)
            self.assertEqual(entry['specimen_id'],'Project/B09-'+name+'/curve_1.csv')
        entry=self.repo.state['images'][imported[0]];folder=entry['folder']
        self.repo.assign_folder(folder,'Project/B09-SR',rows)
        self.repo.prepare_folders()
        self.assertEqual(self.repo.state['folder_groups'][folder],'Project/B09-SR')
        self.assertEqual(self.repo.state['folder_group_source'][folder],'manual')
        self.repo.assign_folder(folder,'',rows)
        self.repo.prepare_folders()
        self.assertEqual(self.repo.state['folder_groups'][folder],'')

    def test_reimport_rematches_automatic_association_without_republishing_to_wrong_specimen(self):
        cal,sample=self.prepared()
        other=dict(id='Project/SR/specimen_1.csv',label='Project/SR · #1',number=1)
        self.catalogue.append(other)
        self.repo.update(sample,specimen_id=other['id'],sample_group='Project/SR')
        self.repo.use_for_specimen(sample)
        self.repo.import_bytes('AB-1.png',photo('silver'),folder='batch:Photos/AB',folder_name='Photos/AB')
        entry=self.repo.state['images'][sample]
        self.assertEqual(entry['specimen_id'],self.catalogue[0]['id'])
        self.assertEqual(entry['calibration_id'],cal)
        self.assertEqual(self.repo.state['selected'],{self.catalogue[0]['id']:sample})
        self.assertEqual(set(self.store.data['specimen_variables'][VARIABLE]['values']),{self.catalogue[0]['id']})
        self.assertEqual(result_for(entry,self.repo.state)['status'],'Ready')

    def test_calibration_remains_available_across_sample_groups(self):
        import ipywidgets as w
        cal,sample=self.prepared()
        other=dict(id='Project/SR/specimen_1.csv',label='Project/SR · #1',number=1)
        self.catalogue.append(other)
        self.repo.update(sample,specimen_id=other['id'],sample_group='Project/SR')
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();self.addCleanup(view.popup.close);view.refresh(sample)
        self.assertEqual(view.sample_group.value,'Project/SR')
        self.assertIn(cal,[ident for _,ident in view.calibration.options])
        self.assertEqual(view.calibration.value,cal)
        self.assertNotIn(self.catalogue[0]['id'],[ident for _,ident in view.specimen.options])
        self.assertAlmostEqual(result_for(view.repo.state['images'][sample],view.repo.state)['ra_pct'],67.08943811498449)

    def test_filename_never_declares_calibration_and_explicit_choice_survives_reimport(self):
        import ipywidgets as w
        for name,color in [('AB-1-c.jpg','red'),('AB-1-c2.jpg','green'),('AB-1-calibration.jpg','blue'),('AB-1-ref.jpg','silver')]:
            ident=self.repo.import_bytes(name,photo(color))
            self.assertEqual(self.repo.state['images'][ident]['role'],'fracture')
            self.assertEqual(self.repo.state['images'][ident]['role_source'],'default')
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();self.addCleanup(view.popup.close)
        self.assertEqual(view.calibration.options,(('Choose calibration',''),))
        view.refresh(ident);view.role.value='calibration'
        self.assertEqual(view.repo.state['images'][ident]['role_source'],'manual')
        self.repo.import_bytes('AB-1-ref.jpg',photo('silver'),folder='batch:Photos/AB',folder_name='Photos/AB')
        self.assertEqual(self.repo.state['images'][ident]['role'],'calibration')
        self.assertEqual(self.repo.state['images'][ident]['role_source'],'manual')
        self.repo.update(ident,role='fracture')
        self.repo.import_bytes('AB-1-c.jpg',photo('silver'),folder='next:Photos/AB',folder_name='Photos/AB')
        self.assertEqual(self.repo.state['images'][ident]['role'],'fracture')

    def test_legacy_calibration_requires_confirmation_preserving_geometry_and_links(self):
        import ipywidgets as w
        cal,sample=self.prepared();self.repo.use_for_specimen(sample)
        legacy=deepcopy(self.store.data)
        legacy[KEY]['images'][cal].pop('role_source')
        self.store.save(legacy)
        before=deepcopy(legacy[KEY]['images'][cal])
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();self.addCleanup(view.popup.close);view.refresh(sample)
        self.assertNotIn(cal,[ident for _,ident in view.calibration.options])
        self.assertEqual(view.repo.state['images'][sample]['calibration_id'],cal)
        self.assertEqual(self.store.data['specimen_variables'][VARIABLE]['values'],{})
        self.assertIn('Confirm',result_for(view.repo.state['images'][sample],view.repo.state)['status'])
        view.refresh(cal)
        self.assertEqual(view.confirm_calibration.layout.display,'')
        view.confirm_calibration.click()
        self.assertEqual(view.repo.state['images'][cal]['role_source'],'manual')
        self.assertEqual(view.repo.state['images'][cal]['shape'],before['shape'])
        view.refresh(sample)
        self.assertEqual(view.calibration.value,cal)
        self.assertEqual(result_for(view.repo.state['images'][sample],view.repo.state)['status'],'Ready')
        self.assertIn(self.catalogue[0]['id'],self.store.data['specimen_variables'][VARIABLE]['values'])
        reopened=ReductionAreaStore(ProjectStore(self.store.path,self.store.defaults_path,backup_root=self.root/'backups'))
        self.assertFalse(reopened.prepare_roles())
        self.assertEqual(reopened.state['images'][cal]['role_source'],'manual')

    def test_single_declared_calibration_defaults_across_groups_but_respects_manual_choices(self):
        reference=self.repo.import_bytes('reference-c.png',photo('grey'))
        sample=self.repo.import_bytes('AB-1.png',photo('silver'))
        self.assertEqual(self.repo.state['images'][sample]['calibration_id'],'')
        self.repo.update(reference,role='calibration',shape=rectangle(900,480))
        self.assertEqual(self.repo.state['images'][sample]['calibration_id'],reference)
        self.assertEqual(self.repo.state['images'][sample]['calibration_source'],'auto')
        other=self.repo.import_bytes('SR-3.png',photo('blue'))
        self.assertEqual(self.repo.state['images'][other]['calibration_id'],reference)
        self.repo.update(other,calibration_id='')
        self.repo.update(reference,reference_width_mm=8)
        self.assertEqual(self.repo.state['images'][other]['calibration_id'],'')
        second=self.repo.import_bytes('reference2.png',photo('green'))
        self.repo.update(second,role='calibration',shape=rectangle(800,450))
        unresolved=self.repo.import_bytes('ST-1.png',photo('red'))
        self.assertEqual(self.repo.state['images'][unresolved]['calibration_id'],'')
        self.repo.remove(reference)
        self.assertEqual(self.repo.state['images'][sample]['calibration_id'],second)
        self.assertEqual(self.repo.state['images'][unresolved]['calibration_id'],second)
        self.assertEqual(self.repo.state['images'][other]['calibration_id'],'')

    def test_crop_is_saved_without_changing_original_pixels_or_measurements(self):
        import ipywidgets as w
        cal,sample=self.prepared();self.repo.use_for_specimen(sample)
        before=deepcopy(self.repo.state['images'][sample]);value=result_for(before,self.repo.state)['ra_pct']
        original=(self.repo.assets/before['asset']).read_bytes()
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();self.addCleanup(view.popup.close);view.refresh(sample)
        crop={'x':400,'y':200,'width':400,'height':400}
        view._canvas_event(None,{'action':'crop','image_id':sample,'crop':crop},[])
        entry=view.repo.state['images'][sample]
        self.assertEqual(view.canvas.crop,crop)
        self.assertEqual(entry['shape'],before['shape'])
        self.assertEqual(result_for(entry,view.repo.state)['ra_pct'],value)
        self.assertEqual((self.repo.assets/entry['asset']).read_bytes(),original)
        reopened=ReductionAreaStore(ProjectStore(self.store.path,self.store.defaults_path,backup_root=self.root/'backups'))
        self.assertEqual(reopened.state['images'][sample]['crop'],crop)
        with self.assertRaises(ValueError):self.repo.update(sample,crop={'x':1100,'y':0,'width':200,'height':100})
        self.repo.update(sample,crop=None)
        self.assertEqual(result_for(self.repo.state['images'][sample],self.repo.state)['ra_pct'],value)

    def test_annotation_label_tracks_draw_clear_and_undo(self):
        import ipywidgets as w
        sample=self.repo.import_bytes('AB-1.png',photo())
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();self.addCleanup(view.popup.close)
        label=lambda:next(label for label,ident in view.images.options if ident==sample)
        self.assertIn('Not annotated',label())
        view._canvas_event(None,{'action':'measure','image_id':sample,'shape':rectangle(285,305)},[])
        self.assertIn(' · Annotated',label())
        view._canvas_event(None,{'action':'measure','image_id':sample,'shape':None},[])
        self.assertIn('Not annotated',label())
        view._canvas_event(None,{'action':'undo','image_id':sample},[])
        self.assertIn(' · Annotated',label())

    def test_polygon_area_accepts_many_corners_and_rejects_crossings(self):
        cal,sample=self.prepared()
        points=[(100,100),(400,100),(400,200),(300,200),(300,300),(100,300)]
        polygon={'mode':'polygon','points':[dict(x=x,y=y) for x,y in points]}
        measurement=measure_shape(polygon)
        self.assertEqual(measurement,{'width_px':300,'thickness_px':200,'area_px2':50000})
        self.repo.update(sample,shape=polygon)
        self.assertAlmostEqual(result_for(self.repo.state['images'][sample],self.repo.state)['final_area_mm2'],50000*(7.5/908.51)**2)
        bad={'mode':'polygon','points':[dict(x=x,y=y) for x,y in [(100,100),(300,300),(100,300),(300,100),(400,200)]]}
        with self.assertRaises(ValueError):self.repo.update(sample,shape=bad)
        self.assertEqual(self.repo.state['images'][sample]['shape'],polygon)
        self.repo.undo(sample)
        self.assertEqual(self.repo.state['images'][sample]['shape']['mode'],'rectangle')


    def test_calibration_completion_automatically_publishes_waiting_outlines(self):
        cal=self.repo.import_bytes('reference.png',photo())
        sample=self.repo.import_bytes('AB-1.png',photo('silver'))
        self.repo.update(sample,shape=rectangle(250,300))
        self.repo.update(cal,role='calibration')
        self.assertFalse(self.repo.state['selected'])
        self.repo.update(cal,shape=rectangle(750,400))
        specimen=self.catalogue[0]['id']
        self.assertEqual(self.repo.state['images'][sample]['calibration_id'],cal)
        self.assertAlmostEqual(self.store.data['specimen_variables'][VARIABLE]['values'][specimen],100*(1-7.5/18))
        self.repo.update(cal,shape=None)
        self.assertNotIn(specimen,self.store.data['specimen_variables'][VARIABLE]['values'])
        self.repo.undo(cal)
        self.assertIn(specimen,self.store.data['specimen_variables'][VARIABLE]['values'])

    def test_existing_ready_outlines_publish_on_open_without_changing_selected_source(self):
        cal,sample=self.prepared();specimen=self.catalogue[0]['id']
        state=self.repo.state;state['selected']={}
        project=deepcopy(self.store.data);project[KEY]=state;project['specimen_variables'][VARIABLE]['values']={}
        self.store.save(project)
        self.assertTrue(self.repo.prepare_roles())
        self.assertEqual(self.repo.state['selected'],{specimen:sample})
        self.assertFalse(self.repo.prepare_roles())
        second=self.repo.import_bytes('AB-1-fracture.png',photo('blue'))
        self.repo.update(second,shape=rectangle(260,280))
        self.assertEqual(self.repo.state['selected'],{specimen:sample})
        self.repo.update(sample,specimen_id='',assignment_source='manual')
        self.repo.update(second,specimen_id=specimen,assignment_source='manual')
        self.assertEqual(self.repo.state['selected'],{specimen:second})
        self.repo.update(sample,crop=dict(x=100,y=50,width=1000,height=700))
        self.assertEqual(self.repo.state['selected'],{specimen:second})
        self.repo.update(second,shape=None)
        self.assertNotIn(specimen,self.store.data['specimen_variables'][VARIABLE]['values'])
        self.repo.undo(second)
        self.assertIn(specimen,self.store.data['specimen_variables'][VARIABLE]['values'])

    def test_dropdown_shows_only_valid_calibrated_ra(self):
        import ipywidgets as w
        cal,sample=self.prepared()
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();self.addCleanup(view.popup.close)
        label=dict((ident,label) for label,ident in view.images.options)[sample]
        self.assertIn('Annotated',label);self.assertIn('RA: 67.09%',label)
        self.repo.update(cal,shape=None);view.refresh(sample)
        label=dict((ident,label) for label,ident in view.images.options)[sample]
        self.assertIn('Annotated',label);self.assertNotIn('RA:',label)

    def test_long_lists_are_paged_and_do_not_switch_tabs_on_measurement_refresh(self):
        import ipywidgets as w
        for index in range(9):
            self.repo.import_bytes(f'image-{index}.png',photo((index*20,100,150)),folder=f'batch:folder-{index}',folder_name=f'folder-{index}')
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();self.addCleanup(view.popup.close)
        self.assertEqual(len(view.folder_assignments.children),4)
        first=view.folder_assignments.children
        view.folder_next.click()
        self.assertEqual(len(view.folder_assignments.children),4)
        self.assertNotEqual(view.folder_assignments.children,first)
        view.folder_next.click();self.assertEqual(len(view.folder_assignments.children),1)
        self.assertTrue(view.folder_next.disabled)
        self.assertEqual(view.records.value.count('<tr>'),9)  # header + eight images
        view.record_next.click();self.assertEqual(view.records.value.count('<tr>'),2)
        self.assertTrue(view.record_next.disabled)
        view.tabs.selected_index=0
        view.refresh()
        self.assertEqual(view.tabs.selected_index,0)

if __name__=='__main__':unittest.main()


class UniqueAssignmentTests(WidgetTestCase):
    setUp = ReductionAreaTests.setUp
    prepared = ReductionAreaTests.prepared

    def test_duplicate_import_retains_image_but_not_assignment_and_ui_filters_owner(self):
        import ipywidgets as w
        cal, sample = self.prepared()
        second = self.repo.import_bytes('AB-1-fracture.png', photo('blue'))
        specimen = self.catalogue[0]['id']
        state = self.repo.state
        self.assertEqual(state['images'][cal]['specimen_id'], '')
        self.assertEqual(state['images'][second]['specimen_id'], '')
        self.assertIn('already assigned', state['images'][second]['match_note'])
        self.assertTrue((self.repo.assets/state['images'][second]['asset']).exists())
        view = ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open(); view.refresh(second)
        self.assertNotIn(specimen, dict((value,label) for label,value in view.specimen.options))
        view.refresh(sample)
        self.assertIn(specimen, dict((value,label) for label,value in view.specimen.options))
        self.assertEqual(view.specimen.value,specimen)
        view.refresh(cal)
        self.assertEqual(view.specimen.layout.display,'none')
        view.popup.close()

    def test_restore_and_reimport_do_not_steal_an_occupied_specimen(self):
        cal, sample = self.prepared()
        old_shape = deepcopy(self.repo.state['images'][sample]['shape'])
        self.repo.remove(sample)
        replacement = self.repo.import_bytes('AB-1-fracture.png',photo('blue'))
        self.repo.update(replacement,shape=rectangle(250,300))
        specimen = self.catalogue[0]['id']
        self.assertEqual(self.repo.state['selected'],{specimen:replacement})
        self.repo.restore(sample)
        self.assertEqual(self.repo.state['images'][sample]['specimen_id'],'')
        self.assertEqual(self.repo.state['images'][sample]['shape'],old_shape)
        self.assertEqual(self.repo.state['selected'],{specimen:replacement})
        self.repo.import_bytes('AB-1.png',photo('silver'),folder='new:AB',folder_name='AB')
        self.assertEqual(self.repo.state['images'][sample]['specimen_id'],'')
        self.assertEqual(self.repo.state['selected'],{specimen:replacement})

    def test_legacy_duplicates_keep_applied_image_and_all_outlines(self):
        cal, sample = self.prepared()
        second = self.repo.import_bytes('AB-1-fracture.png',photo('blue'))
        self.repo.update(second,shape=rectangle(250,300))
        specimen = self.catalogue[0]['id']
        project = deepcopy(self.store.data)
        state = project[KEY]
        state['images'][second]['specimen_id'] = specimen
        state['images'][cal]['specimen_id'] = specimen
        state['selected'] = {specimen:second}
        self.store.save(project)
        self.assertTrue(self.repo.prepare_roles())
        state = self.repo.state
        self.assertEqual(state['selected'],{specimen:second})
        self.assertEqual(state['images'][second]['specimen_id'],specimen)
        self.assertEqual(state['images'][sample]['specimen_id'],'')
        self.assertEqual(state['images'][cal]['specimen_id'],'')
        self.assertIsNotNone(state['images'][sample]['shape'])
        self.assertIsNotNone(state['images'][second]['shape'])
        self.assertFalse(self.repo.prepare_roles())

    def test_folder_rematching_leaves_only_one_assignment(self):
        first = self.repo.import_bytes('AB-1.png',photo(),folder='batch:AB',folder_name='AB')
        second = self.repo.import_bytes('AB-1-fracture.png',photo('blue'),folder='batch:AB',folder_name='AB')
        count = self.repo.assign_folder('batch:AB','Project/AB')
        assigned = [ident for ident, entry in self.repo.state['images'].items() if entry.get('specimen_id')]
        self.assertEqual(count,1)
        self.assertEqual(assigned,[first])
        self.assertEqual(self.repo.state['images'][second]['specimen_id'],'')


class CalibrationAxesTests(WidgetTestCase):
    setUp = ReductionAreaTests.setUp
    prepared = ReductionAreaTests.prepared

    @staticmethod
    def axes(reverse=False):
        points=[{'x':100,'y':100},{'x':1008.51,'y':100},
                {'x':200,'y':200},{'x':200,'y':692.01}]
        return {'mode':'axes','points':points[2:]+points[:2] if reverse else points}

    def test_independent_axes_infer_dimensions_and_choose_scale(self):
        cal,sample=self.prepared();specimen=self.catalogue[0]['id']
        self.repo.update(cal,shape=self.axes())
        state=self.repo.state; result=result_for(state['images'][cal],state)
        self.assertIsNone(result['area_px2'])
        self.assertAlmostEqual(result['mm_per_px'],7.5/908.51)
        self.assertAlmostEqual(result['check_mm'],492.01*7.5/908.51)
        self.assertEqual((result['calibration_axis'],result['check_axis']),('long','short'))
        self.assertFalse(result['legacy_calibration'])
        expected=self.store.data['specimen_variables'][VARIABLE]['values'][specimen]
        # Neither input order nor line placement/orientation determines physical size.
        self.repo.update(cal,shape=self.axes(reverse=True),reference_width_mm=4,check_thickness_mm=7.5)
        self.assertAlmostEqual(self.store.data['specimen_variables'][VARIABLE]['values'][specimen],expected)
        self.repo.update(cal,calibration_axis='short')
        state=self.repo.state; result=result_for(state['images'][cal],state)
        self.assertAlmostEqual(result['mm_per_px'],4/492.01)
        self.assertAlmostEqual(result['check_mm'],908.51*4/492.01)
        self.assertEqual(result['check_expected_mm'],7.5)
        self.assertEqual((result['calibration_axis'],result['check_axis']),('short','long'))
        self.assertAlmostEqual(self.store.data['specimen_variables'][VARIABLE]['values'][specimen],
                               100*(1-(285*305)*(4/492.01)**2/18))
        with self.assertRaises(ValueError):self.repo.update(cal,calibration_axis='average')

    def test_axes_can_share_a_corner(self):
        cal,sample=self.prepared()
        axes={'mode':'axes','points':[{'x':100,'y':100},{'x':700,'y':100},
                                     {'x':700,'y':100},{'x':700,'y':420}]}
        self.repo.update(cal,shape=axes)
        state=self.repo.state; result=result_for(state['images'][cal],state)
        self.assertEqual(result['width_px'],600)
        self.assertEqual(result['thickness_px'],320)
        self.assertAlmostEqual(result['mm_per_px'],7.5/600)
        self.assertAlmostEqual(result['check_error_pct'],0)
        self.assertEqual(state['images'][cal]['shape']['points'][1],
                         state['images'][cal]['shape']['points'][2])

    def test_crossing_axes_are_valid_but_zero_lengths_and_fracture_area_are_not(self):
        axes={'mode':'axes','points':[{'x':100,'y':100},{'x':400,'y':400},
                                     {'x':200,'y':100},{'x':200,'y':400}]}
        raw=measure_shape(axes)
        self.assertAlmostEqual(raw['width_px'],(2*300**2)**.5)
        self.assertEqual(raw['thickness_px'],300)
        zero=deepcopy(axes);zero['points'][1]=zero['points'][0]
        with self.assertRaises(ValueError):measure_shape(zero)
        cal,sample=self.prepared()
        self.repo.update(sample,shape=axes)
        self.assertIn('Draw a fracture outline',result_for(self.repo.state['images'][sample],self.repo.state)['status'])
        self.assertNotIn(self.catalogue[0]['id'],self.store.data['specimen_variables'][VARIABLE]['values'])

    def test_legacy_calibration_is_preserved_until_redrawn_and_undo_restores_it(self):
        cal,sample=self.prepared();state=self.repo.state
        previous=result_for(state['images'][cal],state)
        self.assertTrue(previous['legacy_calibration'])
        self.repo.update(cal,shape=self.axes(),calibration_axis='short')
        self.repo.undo(cal)
        state=self.repo.state
        self.assertEqual(result_for(state['images'][cal],state)['mm_per_px'],previous['mm_per_px'])
        self.assertTrue(result_for(state['images'][cal],state)['legacy_calibration'])

    def test_axes_ui_mode_selector_and_check_survive_reload(self):
        import ipywidgets as w
        cal,sample=self.prepared()
        view=ReductionAreaView(w,self.store,lambda:self.catalogue)
        view.open();view.refresh(cal)
        self.assertTrue(view.canvas.calibration_mode)
        self.assertTrue(view.calibration_axis.disabled)
        self.repo.update(cal,shape=self.axes())
        view.refresh(cal)
        self.assertFalse(view.calibration_axis.disabled)
        view.calibration_axis.value='short'
        self.assertEqual(self.repo.state['images'][cal]['calibration_axis'],'short')
        self.assertIn('Long check',view.results.value)
        self.assertEqual(view.reference_width.description,'Reference dimension 1 (mm):')
        reopened=ReductionAreaStore(ProjectStore(self.store.path,self.store.defaults_path,backup_root=self.root/'backups'))
        self.assertEqual(reopened.state['images'][cal]['calibration_axis'],'short')
        self.assertEqual(reopened.state['images'][cal]['shape'],self.axes())
        view.refresh(sample)
        self.assertFalse(view.canvas.calibration_mode)
        view.popup.close()
