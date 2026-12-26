"""Exercise the browser probes with synthetic DOM/clock events, without a server."""
import shutil
import subprocess
import unittest
from tests.widget_fixture import WidgetTestCase
from tensile.plotting.plotly import visibility_probe, width_probe


@unittest.skipUnless(shutil.which('node'), 'Node needed for browser-probe checks')
class PlotLoadingTests(WidgetTestCase):
    def run_js(self, probe, setup, checks):
        self.addCleanup(probe.close)
        script = "import assert from 'node:assert/strict';\n" + setup + '\n' + probe._esm.replace('export default', 'const widget =') + '\n' + checks
        result = subprocess.run(['node', '--input-type=module'], input=script, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_theme_timeout_reveals_plot_and_resets_on_next_theme_change(self):
        self.run_js(width_probe(lambda _: None), """
          const timers=new Map(), mutations=[]; let seq=0;
          globalThis.setTimeout=(fn, delay)=>{assert.equal(delay,5000); timers.set(++seq,fn); return seq;};
          globalThis.clearTimeout=id=>timers.delete(id);
          globalThis.requestAnimationFrame=()=>1; globalThis.cancelAnimationFrame=()=>{};
          globalThis.ResizeObserver=class {observe(){} disconnect(){}};
          globalThis.MutationObserver=class {constructor(fn){mutations.push(fn);} observe(){} disconnect(){}};
          globalThis.document={documentElement:{dataset:{twTheme:'dark'}}};
          const classes=new Set(['tw-themed-plot']); let background='rgb(255, 255, 255)';
          globalThis.getComputedStyle=()=>({backgroundColor:background});
          const plot={matches:()=>false,querySelector:()=>({}),classList:{add:c=>classes.add(c), remove:(...cs)=>cs.forEach(c=>classes.delete(c)), contains:c=>classes.has(c)}};
          const el={style:{},isConnected:true,closest:()=>({querySelectorAll:()=>[plot]})};
          const values={theme:'light'};
          const model={get:k=>values[k],set:(k,v)=>values[k]=v,save_changes:()=>{}};
        """, """
          const dispose=widget.render({model,el});
          assert.equal(values.theme,'dark');
          assert.equal(classes.has('tw-theme-fallback'),false);
          [...timers.values()][0](); // Theme response never arrives.
          assert.equal(classes.has('tw-theme-fallback'),true);
          background='rgb(18, 28, 40)'; // A late response remains usable.
          document.documentElement.dataset.twTheme='light'; mutations[0]();
          assert.equal(classes.has('tw-theme-fallback'),false);
          assert.equal(values.theme,'light');
          background='rgb(255, 255, 255)'; [...timers.values()][0]();
          assert.equal(classes.has('tw-theme-light'),true);
          assert.equal(classes.has('tw-theme-fallback'),false);
          dispose(); assert.equal(timers.size,0);
        """)

    def test_width_probe_reports_viewport_height_and_cleans_up_resize_listener(self):
        self.run_js(width_probe(lambda _: None), """
          const frames=[],listeners={};
          globalThis.innerHeight=700;
          globalThis.addEventListener=(name,fn)=>listeners[name]=fn;
          globalThis.removeEventListener=name=>delete listeners[name];
          globalThis.requestAnimationFrame=fn=>{frames.push(fn);return frames.length;};
          globalThis.cancelAnimationFrame=()=>{};
          globalThis.setTimeout=()=>1;globalThis.clearTimeout=()=>{};
          globalThis.ResizeObserver=class {observe(){} disconnect(){}};
          globalThis.MutationObserver=class {observe(){} disconnect(){}};
          globalThis.document={documentElement:{dataset:{twTheme:'light'}}};
          const host={querySelectorAll:()=>[]};
          const el={style:{},isConnected:true,closest:()=>host,
                    getBoundingClientRect:()=>({width:500})};
          const values={pixels:0,viewport_height:0,theme:'light'};
          const model={get:k=>values[k],set:(k,v)=>values[k]=v,save_changes:()=>{}};
        """, """
          const dispose=widget.render({model,el});
          frames.splice(0).forEach(fn=>fn());
          assert.equal(values.pixels,500);
          assert.equal(values.viewport_height,700);
          globalThis.innerHeight=600;listeners.resize();
          frames.splice(0).forEach(fn=>fn());
          assert.equal(values.viewport_height,600);
          dispose();assert.equal(listeners.resize,undefined);
        """)

    def test_width_probe_reserves_overflow_and_handles_paint_after_timeout(self):
        self.run_js(width_probe(lambda _: None), """
          const frames=[], messages=[], mutations=[]; let fallback, ready=false;
          globalThis.innerHeight=700;
          globalThis.addEventListener=()=>{};globalThis.removeEventListener=()=>{};
          globalThis.requestAnimationFrame=fn=>{frames.push(fn);return frames.length;};
          globalThis.cancelAnimationFrame=()=>{};
          globalThis.setTimeout=fn=>{fallback=fn;return 1;};globalThis.clearTimeout=()=>{};
          globalThis.ResizeObserver=class {observe(){} disconnect(){}};
          globalThis.MutationObserver=class {
            constructor(fn){this.fn=fn;mutations.push(this);}
            observe(){this.active=true;} disconnect(){this.active=false;}
            fire(){if(this.active)this.fn();}
          };
          globalThis.document={documentElement:{dataset:{twTheme:'light'}}};
          globalThis.getComputedStyle=()=>({backgroundColor:'rgb(255, 255, 255)'});
          const graph=Object.assign(new EventTarget(), {
            _fullLayout:{xaxis:{range:[0,1]}},matches:()=>true,querySelectorAll:()=>[]
          });
          const classes=new Set();
          const plot={matches:()=>false,querySelector:()=>ready?graph:null,
            classList:{add:c=>classes.add(c),remove:()=>{},contains:c=>classes.has(c)}};
          const host={clientWidth:500,scrollWidth:518,querySelectorAll:()=>[plot]};
          const el={style:{},isConnected:true,closest:()=>host,
            getBoundingClientRect:()=>({width:500})};
          const values={pixels:0,viewport_height:0,theme:'light'};
          const model={get:k=>values[k],set:(k,v)=>values[k]=v,
            save_changes:()=>{},send:message=>messages.push(message)};
        """, """
          const dispose=widget.render({model,el});
          frames.splice(0).forEach(fn=>fn());
          assert.equal(values.pixels,480);
          assert.equal(messages.filter(m=>m.action==='plot_painted').length,0);
          fallback(); // The first Plotly paint can take longer than five seconds.
          assert.equal(mutations[1].active,true);
          ready=true;mutations[1].fire();frames.splice(0).forEach(fn=>fn());
          assert.equal(messages.filter(m=>m.action==='plot_painted').length,1);
          host.scrollWidth=500;
          frames.splice(0).forEach(fn=>fn());
          assert.equal(values.pixels,480); // Preserve the measured inset.
          dispose();
        """)

    def test_popup_corrects_rendered_marker_colour_after_plotly_fallback(self):
        styles = [{'marker.color': '#009e73', 'error_x.color': '#009e73'},
                  {'marker.color': '#b6699c'}, {'line.color': '#009e73'},
                  {'marker.color': ['#009e73', '#b6699c']}]
        self.run_js(width_probe(lambda _: None, trace_styles=styles), """
          const frames=[], calls=[], mutations=[];
          globalThis.innerHeight=700;
          globalThis.addEventListener=()=>{};globalThis.removeEventListener=()=>{};
          globalThis.requestAnimationFrame=fn=>{frames.push(fn);return frames.length;};
          globalThis.cancelAnimationFrame=()=>{};
          globalThis.setTimeout=()=>1;globalThis.clearTimeout=()=>{};
          globalThis.ResizeObserver=class {observe(){} disconnect(){}};
          globalThis.MutationObserver=class {
            constructor(fn){mutations.push(fn);} observe(){} disconnect(){}
          };
          globalThis.document={documentElement:{dataset:{twTheme:'dark'}}};
          globalThis.getComputedStyle=()=>({backgroundColor:'rgb(18, 28, 40)'});
          const graph=Object.assign(new EventTarget(), {
            _fullLayout:{},querySelectorAll:()=>[],_fullData:[
            {marker:{color:'#19d3f3'},error_x:{color:'#19d3f3'}},
            {marker:{color:'#b6699c'}},
            {line:{color:'#19d3f3'}},
            {marker:{color:['#19d3f3','#b6699c']}}]
          });
          globalThis.Plotly={restyle:async (_,changes,indexes)=>{
            calls.push({changes,indexes});
            for(const [path,values] of Object.entries(changes))
              indexes.forEach((index,position)=>{
                const parts=path.split('.');
                graph._fullData[index][parts[0]][parts[1]]=values[position];
              });
          }};
          const classes=new Set();
          const plot={matches:()=>false,querySelector:()=>graph,
            classList:{add:c=>classes.add(c),remove:(...names)=>names.forEach(c=>classes.delete(c)),
                       contains:c=>classes.has(c)}};
          const host={clientWidth:500,scrollWidth:500,querySelectorAll:()=>[plot]};
          const el={style:{},isConnected:true,closest:()=>host,
                    getBoundingClientRect:()=>({width:500})};
          const values={pixels:0,viewport_height:0,theme:'dark',trace_styles:[
            {'marker.color':'#009e73','error_x.color':'#009e73'},
            {'marker.color':'#b6699c'}, {'line.color':'#009e73'},
            {'marker.color':['#009e73','#b6699c']}]};
          const model={get:k=>values[k],set:(k,v)=>values[k]=v,
                       save_changes:()=>{},send:()=>{}};
        """, """
          const dispose=widget.render({model,el});
          await new Promise(resolve=>setImmediate(resolve));
          frames.splice(0).forEach(fn=>fn());
          assert.equal(graph._fullData[0].marker.color,'#009e73');
          assert.equal(graph._fullData[0].error_x.color,'#009e73');
          assert.equal(graph._fullData[1].marker.color,'#b6699c');
          assert.equal(graph._fullData[2].line.color,'#009e73');
          assert.deepEqual(graph._fullData[3].marker.color,['#009e73','#b6699c']);
          assert.equal(classes.has('tw-colors-ready'),true);
          const firstCount=calls.length;
          graph._fullData[0].marker.color='#19d3f3';
          mutations[1]();
          frames.splice(0).forEach(fn=>fn());
          assert.equal(classes.has('tw-colors-ready'),false);
          await new Promise(resolve=>setImmediate(resolve));
          frames.splice(0).forEach(fn=>fn());
          assert.equal(graph._fullData[0].marker.color,'#009e73');
          assert.equal(classes.has('tw-colors-ready'),true);
          assert.ok(calls.length>firstCount);
          dispose();
        """)

    def test_visibility_observes_whole_card_after_attachment_and_prefetches(self):
        self.run_js(visibility_probe(lambda: None), """
          let pending, observed, options, callback, saves=0, disconnected=false;
          globalThis.requestAnimationFrame=fn=>{pending=fn;return 1;};
          globalThis.cancelAnimationFrame=()=>{pending=null;};
          globalThis.IntersectionObserver=class {
            constructor(fn,opts){callback=fn;options=opts;}
            observe(target){observed=target;} disconnect(){disconnected=true;}
          };
          const listeners={}; let top=3000;
          globalThis.window={innerHeight:800,addEventListener:(name,fn)=>listeners[name]=fn,
                             removeEventListener:name=>delete listeners[name]};
          const card={getBoundingClientRect:()=>({top,bottom:top+600,width:800,height:600})};
          const el={style:{},isConnected:false,closest:()=>el.isConnected?card:null};
          const values={visible:false};
          const model={get:k=>values[k],set:(k,v)=>values[k]=v,save_changes:()=>saves++};
        """, """
          const dispose=widget.render({model,el});
          assert.equal(observed,undefined);
          el.isConnected=true; pending();
          assert.equal(observed,card);
          assert.equal(options.rootMargin,'1000px 0px');
          callback([{isIntersecting:false}]); assert.equal(saves,0);
          // Nested clipping can suppress intersection until too late; the
          // viewport prefetch still fires before the card is visible.
          top=900; listeners.scroll(); pending();
          callback([{isIntersecting:true}]);
          assert.equal(values.visible,true); assert.equal(saves,1); assert.equal(disconnected,true);
          assert.equal(listeners.scroll,undefined);
          dispose(); assert.equal(pending,null);
        """)
