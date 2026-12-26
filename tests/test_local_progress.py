"""Local progress, unrelated-group reuse, and retained-object regressions."""
import asyncio
from collections import Counter
import gc
import pickle
import threading
import unittest
from tests.widget_fixture import WidgetTestCase, WidgetAsyncTestCase
from unittest.mock import Mock
import ipywidgets as w
from ipywidgets.widgets.widget import _instances
import numpy as np
from tensile.ui.activity import loading_html
from tensile.runtime.background import _ResultFuture
from tensile.runtime.cache import BoundedCache
from tensile.storage.settings import uts_processing
from tensile.ui.tables import PropertyTablesView
from tensile.runtime.widget_lifecycle import close_owned_widget
from tensile.ui.yield_review import GroupYieldReview
from test_specimen_inspector import bilinear_record


def row(group='A'):
    return dict(id=group+'/a.csv',group=group,sample='a',included=True,mode='all',reason='',values=[''],scope='global')


def view():
    record=bilinear_record();record.update(specimen_id='A/a.csv',source_sha256='a'*64)
    loader=Mock(return_value=[record])
    result=GroupYieldReview(w,loader,get_uts_settings=lambda group=None:uts_processing({}) if group is None else None)
    result.set_rows([row()])
    return result,loader


class LocalProgressTests(WidgetTestCase):
    def test_unchanged_group_retains_same_widgets_and_never_calls_loader(self):
        review,loader=view()
        self.addCleanup(review.clear)
        review.set_active(True)
        figures=tuple(review._owned)
        loader.reset_mock()
        review.set_rows([row(),row('B')])
        loader.assert_not_called()
        self.assertEqual(tuple(review._owned),figures)
        review.set_rows([row()])
        loader.assert_not_called()
        review.input_key=lambda group:'changed source'
        review.set_rows([row()])
        loader.assert_called_once_with('A')

    def test_redraws_release_layout_and_style_comm_registrations(self):
        review,_=view();self.addCleanup(review.clear)
        review.set_active(True)
        before=Counter(type(widget).__name__ for widget in _instances.values())
        for _ in range(5):review.render()
        gc.collect()
        after=Counter(type(widget).__name__ for widget in _instances.values())
        self.assertEqual(after-before,Counter())

    def test_table_placeholders_are_local_and_clear_on_failure(self):
        table=PropertyTablesView(w)
        table.specimens.columns=['UTS'];table.specimens.rows=[{**row(),'values':['800']}]
        table.begin_update(['B'],[dict(id='B/b.csv',group='B',operator_label='b',label='B · b')],['A','B'])
        self.assertEqual(table.specimens.pending_groups,['B'])
        self.assertEqual(table.specimens.rows[0]['values'],['800'])
        self.assertTrue(table.specimens.rows[1]['placeholder'])
        self.assertIn('Calculating summary',table.panels[0].value)
        table.end_update('Failed: synthetic error')
        self.assertFalse(table.specimens.pending_groups)
        self.assertEqual(len(table.specimens.rows),1)
        self.assertIn('synthetic error',table.status.value)
        # With no previous frames there must be no endless summary spinner.
        self.assertNotIn('Calculating summary',table.panels[0].value)

    def test_byte_budgets_and_eviction_bookkeeping(self):
        cache=BoundedCache(5000,3)
        for i in range(6):cache[i]=np.ones(250)
        self.assertLessEqual(sum(cache.sizes.values()),5000)
        self.assertLessEqual(len(cache),2)
        key=next(iter(cache));cache.pop(key)
        self.assertNotIn(key,cache.sizes)
        cache['large']=np.ones(10000)
        self.assertEqual(list(cache),['large'])
        cache.clear();self.assertEqual(cache.sizes,{})

    def test_future_keeps_only_decoded_result(self):
        future=_ResultFuture(1,'test','data')
        future.set_result(pickle.dumps({'a':np.ones(500)}))
        value=future.result()
        self.assertIsNone(future._result)
        self.assertIs(future.result(),value)

    def test_local_progress_escapes_labels_and_respects_reduced_motion(self):
        value=loading_html('<script>')
        self.assertIn('&lt;script&gt;',value)
        self.assertIn('role="status"',value)
        self.assertIn('prefers-reduced-motion',value)


class AsyncReviewTests(WidgetAsyncTestCase):
    async def test_pending_cards_do_not_block_controls_and_stale_results_cannot_publish(self):
        review,_=view()
        started,release=threading.Event(),threading.Event()
        def calculate(*args):
            started.set();release.wait(5);return [],{}
        review._calculate=calculate
        review._mount=Mock()
        try:
            review.set_active(True)
            for _ in range(100):
                if started.is_set():break
                await asyncio.sleep(.01)
            self.assertTrue(started.is_set())
            self.assertIn('Preparing fit',review.grid.children[0].value)
            self.assertFalse(review.group.disabled)
            first=review._render_task
            review.clear()
            release.set()
            await asyncio.gather(first,return_exceptions=True)
            review._mount.assert_not_called()
            self.assertFalse(review.grid.children)
        finally:
            release.set();review.clear()

    async def test_real_review_calculation_publishes_and_pending_group_change_preserves_it(self):
        review,_=view()
        try:
            review.set_active(True)
            await asyncio.wait_for(review._render_task,10)
            self.assertEqual(len(review.entries),1)
            figure=review.entries[0]['figure']
            review.mark_pending(['B'])
            review.set_rows([row(),row('B')])
            self.assertIs(review.entries[0]['figure'],figure)
            self.assertIsNone(review._render_task)
            review.mark_pending(['A'])
            self.assertIn('Updating fit',review.grid.children[0].value)
            review.mark_pending([])
            review.set_rows([row(),row('B')])
            await asyncio.wait_for(review._render_task,10)
            self.assertEqual(len(review.entries),1)
        finally:review.clear()

    async def test_group_and_inspector_loaders_publish_without_stuck_progress(self):
        from tensile.ui.group_review import GroupCurveReview
        from tensile.ui.inspector import SpecimenInspector
        from test_specimen_inspector import payload
        record=bilinear_record();record['specimen_id']='A/a.csv'
        group=GroupCurveReview(w,loader=lambda _: [record])
        inspector=SpecimenInspector(w,loader=lambda _:payload(record))
        try:
            group.set_rows([row()]);group.set_active(True)
            self.assertIn('Preparing group',group.plot.children[0].value)
            await asyncio.wait_for(group._load_task,10)
            self.assertIsNotNone(group.figure)
            inspector.set_rows([row()]);inspector.select('A/a.csv')
            self.assertIn('Calculating specimen',inspector.summary.value)
            await asyncio.wait_for(inspector._load_task,10)
            self.assertIsNotNone(inspector.chart, inspector.status.value)
            self.assertNotIn('Loading specimen',inspector.status.value)
        finally:group.clear();inspector.clear()
