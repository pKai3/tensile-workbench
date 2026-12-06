"""Small shared popup shell for workspace settings."""
import anywidget
from html import escape


class PopupEvents(anywidget.AnyWidget):
    _esm = """
    export default {render({el,model}) {
      const root=()=>el.closest('.tw-popup-host');
      const overlay=()=>root()?.querySelector('.tw-settings-overlay');
      let wasOpen=false,previousFocus,shell,home,backdropPress=false,blankPress=false,locked=[];
      const isOpen=()=>overlay() && getComputedStyle(overlay()).display!=='none';
      const close=()=>model.send({action:'close'});
      // A tab can change height between pointer-down and click. Dismiss only
      // when the press and release are both outside the popup's active image.
      const outsideMedia=target=>root()?.classList.contains('tw-dismiss-outside-media') &&
        overlay()?.querySelector('.tw-media-dialog')?.contains(target) &&
        !target.closest?.('img,.js-plotly-plot,button,.widget-dropdown,select,input,option,label');
      const down=event=>{backdropPress=event.target===overlay();blankPress=!!outsideMedia(event.target);};
      let axisMenu, axisTrigger;
      const axisOpen=()=>axisMenu?.matches(':popover-open');
      const placeAxisMenu=()=>{
        if(!axisOpen())return;
        const button=axisTrigger.getBoundingClientRect(), gutter=12, gap=6;
        const below=innerHeight-button.bottom-gutter-gap, above=button.top-gutter-gap;
        const opensUp=below<Math.min(axisMenu.scrollHeight,380) && above>below;
        axisMenu.style.maxHeight=Math.max(0,opensUp ? above : below)+'px';
        axisMenu.style.left=Math.min(Math.max(gutter,button.left),innerWidth-axisMenu.offsetWidth-gutter)+'px';
        axisMenu.style.top=(opensUp ? button.top-gap-axisMenu.offsetHeight : button.bottom+gap)+'px';
      };
      const hideAxisMenu=()=>{if(axisOpen())axisMenu.hidePopover();};
      const click=event=>{
        const trigger=event.target.closest?.('.tw-axis-popover-trigger');
        if(trigger && overlay()?.contains(trigger)){
          const panel=trigger.closest('.tw-axis-popover-host').querySelector('.tw-axis-popover');
          if(axisOpen() && axisMenu===panel){hideAxisMenu();return;}
          hideAxisMenu();
          axisMenu=panel;axisTrigger=trigger;
          panel.setAttribute('popover','auto');
          panel.ontoggle=()=>trigger.setAttribute('aria-expanded',String(panel.matches(':popover-open')));
          panel.showPopover({source:trigger});
          placeAxisMenu();
          return;
        }
        if((backdropPress && event.target===overlay()) ||
        (blankPress && outsideMedia(event.target)))close();backdropPress=blankPress=false;};
      const unlock=()=>{for(const [node,property,value,priority] of locked){
        if(value)node.style.setProperty(property,value,priority);else node.style.removeProperty(property);
      }locked=[];};
      const preserve=(node,property,value)=>{
        locked.push([node,property,node.style.getPropertyValue(property),node.style.getPropertyPriority(property)]);
        node.style.setProperty(property,value,'important');
      };
      const dismiss=event=>{event.preventDefault();close();};
      const key=event=>{
        if(!isOpen())return;
        if(event.key==='Escape'){
          event.preventDefault();event.stopPropagation();
          if(axisOpen()){hideAxisMenu();axisTrigger.focus({preventScroll:true});}
          else close();
          return;
        }
        if(event.key!=='Tab')return;
        const items=[...overlay().querySelectorAll('button,input,select,textarea,[tabindex="0"],summary')]
          .filter(node=>!node.disabled && node.getClientRects().length);
        const first=items[0],last=items.at(-1),outside=!overlay().contains(document.activeElement);
        if(event.shiftKey && (document.activeElement===first || outside)){event.preventDefault();last?.focus();}
        else if(!event.shiftKey && (document.activeElement===last || outside)){event.preventDefault();first?.focus();}
      };
      const sync=()=>{
        const open=isOpen();
        if(open){const panel=overlay().querySelector('.tw-settings-dialog');
          if(!panel)return;
          // The browser's top layer is viewport-relative even inside notebook
          // containers with transforms or CSS containment. Keep the original
          // ancestry so widget themes and delegated help still work.
          if(!shell){
            shell=document.createElement('dialog');shell.className='tw-modal-shell';
            home=overlay().parentElement;home.append(shell);shell.append(overlay());
            shell.addEventListener('cancel',dismiss);
          }
          shell.setAttribute('aria-modal','true');
          shell.setAttribute('aria-label',panel.querySelector('h3')?.textContent || 'Settings');
          if(!wasOpen){
            previousFocus=document.activeElement;
            // Voilà can scroll an inner container rather than body.
            for(let node=root();node;node=node.parentElement){
              const css=getComputedStyle(node);
              const gutter=node===document.documentElement ? innerWidth-node.clientWidth
                : node.offsetWidth-node.clientWidth-parseFloat(css.borderLeftWidth || 0)-parseFloat(css.borderRightWidth || 0);
              // Keep an existing scrollbar's space, but do not introduce a
              // gutter on the many non-scrolling widget ancestors.
              if(gutter>1 && css.scrollbarGutter==='auto')preserve(node,'scrollbar-gutter','stable');
              preserve(node,'overflow','hidden');
            }
            shell.showModal();panel.querySelector('button')?.focus({preventScroll:true});
          }}
        else if(wasOpen){hideAxisMenu();shell.close();unlock();previousFocus?.focus({preventScroll:true});}
        wasOpen=open;
      };
      const observer=new MutationObserver(sync);
      observer.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['style']});
      document.addEventListener('pointerdown',down,true);document.addEventListener('click',click);document.addEventListener('keydown',key);
      window.addEventListener('resize',placeAxisMenu);
      document.addEventListener('scroll',placeAxisMenu,true);
      sync();
      return ()=>{observer.disconnect();hideAxisMenu();unlock();
        window.removeEventListener('resize',placeAxisMenu);
        document.removeEventListener('scroll',placeAxisMenu,true);
        if(shell){shell.close();shell.removeEventListener('cancel',dismiss);if(home?.isConnected)home.append(...shell.children);shell.remove();}
        document.removeEventListener('pointerdown',down,true);document.removeEventListener('click',click);document.removeEventListener('keydown',key);};
    }};
    """


class SettingsPopup:
    def __init__(self, w, on_close=None, width='1100px'):
        self.on_close = on_close
        self.title = w.HTML()
        self.done = w.Button(description='Done', icon='check', tooltip='Close this window.',
                             layout=w.Layout(width='auto'))
        self.done.on_click(lambda _: self.close())
        self.body = w.VBox(layout=w.Layout(width='100%', min_width='0', min_height='0',
                                         flex='1 1 auto', overflow='auto'))
        self.dialog = w.VBox([w.HBox([self.title, self.done], layout=w.Layout(
            justify_content='space-between', align_items='center', flex_flow='row wrap', flex='0 0 auto')), self.body],
            layout=w.Layout(width=f'min({width}, 94vw)', max_height='88vh', overflow='hidden', padding='20px'))
        self.dialog.add_class('tw-settings-dialog')
        self.body.add_class('tw-settings-body')
        self.overlay = w.Box([self.dialog], layout=w.Layout(display='none'))
        self.overlay.add_class('tw-settings-overlay')
        self.events = PopupEvents(layout=w.Layout(display='none'))
        self.events.on_msg(lambda _, content, buffers: self.close() if content.get('action') == 'close' else None)
        self.ui = w.VBox([self.events, self.overlay])
        self.ui.add_class('tw-popup-host')

    def open(self, title, children, *, height=None):
        self.title.value = '<h3 style="margin:0">' + escape(title) + '</h3>'
        self.dialog.layout.height = height
        self.body.children = tuple(children)
        self.overlay.layout.display = 'flex'

    def close(self):
        self.overlay.layout.display = 'none'
        self.body.children = ()
        if self.on_close:
            self.on_close()


def axis_limits_dropdown(w, controls):
    trigger = w.Button(description='Axis limits', icon='caret-down',
                       layout=w.Layout(width='auto', align_self='flex-start'))
    trigger.add_class('tw-axis-popover-trigger')
    menu = w.VBox(controls)
    menu.add_class('tw-axis-popover')
    host = w.VBox([trigger, menu])
    host.add_class('tw-axis-popover-host')
    return host
