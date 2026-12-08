"""Small shared popup shell for workspace settings."""
import anywidget
from html import escape
from traitlets import List, Unicode


class PopupEvents(anywidget.AnyWidget):
    plot_sections = List(Unicode()).tag(sync=True)
    _esm = """
    export default {render({el,model}) {
      const root=()=>el.closest('.tw-popup-host');
      const overlay=()=>root()?.querySelector('.tw-settings-overlay');
      let wasOpen=false,previousFocus,shell,home,backdropPress=false,blankPress=false,locked=[];
      const isOpen=()=>overlay() && getComputedStyle(overlay()).display!=='none';
      const close=()=>{
        // Commit widgets that only sync on blur (notably when pressing Escape).
        const focused=document.activeElement;
        if(overlay()?.contains(focused) && focused.matches('input,textarea,select')){
          focused.dispatchEvent(new Event('change', {bubbles:true}));
          focused.blur();
        }
        model.send({action:'close'});
      };
      // A tab can change height between pointer-down and click. Dismiss only
      // when the press and release are both outside the popup's active image.
      const outsideMedia=target=>root()?.classList.contains('tw-dismiss-outside-media') &&
        overlay()?.querySelector('.tw-media-dialog')?.contains(target) &&
        !target.closest?.('img,.js-plotly-plot,button,.widget-dropdown,select,input,option,label');
      const down=event=>{backdropPress=event.target===overlay();blankPress=!!outsideMedia(event.target);};
      const click=event=>{if((backdropPress && event.target===overlay()) ||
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
        if(event.key==='Escape'){event.preventDefault();event.stopPropagation();close();return;}
        if(root()?.classList.contains('tw-plot-navigation') &&
          (event.key==='ArrowLeft' || event.key==='ArrowRight') &&
          !event.defaultPrevented && !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey &&
          overlay().contains(document.activeElement) &&
          !event.target.closest?.('input,select,textarea,[contenteditable]:not([contenteditable="false"]),[role="slider"]')){
          event.preventDefault();event.stopPropagation();
          if(!event.repeat)model.send({action:'step_plot', direction:event.key==='ArrowLeft' ? -1 : 1});
          return;
        }
        if(event.key!=='Tab')return;
        const items=[...overlay().querySelectorAll('button,input,select,textarea,[tabindex="0"],summary')]
          .filter(node=>!node.disabled && node.getClientRects().length);
        const first=items[0],last=items.at(-1),outside=!overlay().contains(document.activeElement);
        if(event.shiftKey && (document.activeElement===first || outside)){event.preventDefault();last?.focus();}
        else if(!event.shiftKey && (document.activeElement===last || outside)){event.preventDefault();first?.focus();}
      };
      const groupPlots=()=>{
        const select=overlay()?.querySelector('.tw-plot-preview-picker select');
        const sections=model.get('plot_sections');
        if(!select || !sections?.some(Boolean))return;
        const options=[...select.options];
        if(options.length!==sections.length ||
          options.every((option,i)=>option.parentElement.tagName==='OPTGROUP' &&
            option.parentElement.label===sections[i]))return;
        const chosen=select.selectedIndex;
        const fragment=document.createDocumentFragment();
        let group;
        for(const [i, option] of options.entries()){
          if(!group || group.label!==sections[i]){
            group=document.createElement('optgroup');group.label=sections[i];fragment.append(group);
          }
          group.append(option);
        }
        select.replaceChildren(fragment);
        select.selectedIndex=chosen;
      };
      const sync=()=>{
        const open=isOpen();
        if(open){const panel=overlay().querySelector('.tw-settings-dialog');
          if(!panel)return;
          groupPlots();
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
        else if(wasOpen){shell.close();unlock();previousFocus?.focus({preventScroll:true});}
        wasOpen=open;
      };
      const observer=new MutationObserver(sync);
      observer.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['style']});
      document.addEventListener('pointerdown',down,true);document.addEventListener('click',click);document.addEventListener('keydown',key);
      model.on('change:plot_sections',sync);
      sync();
      return ()=>{observer.disconnect();model.off('change:plot_sections',sync);unlock();
        if(shell){shell.close();shell.removeEventListener('cancel',dismiss);if(home?.isConnected)home.append(...shell.children);shell.remove();}
        document.removeEventListener('pointerdown',down,true);document.removeEventListener('click',click);document.removeEventListener('keydown',key);};
    }};
    """


class SettingsPopup:
    def __init__(self, w, on_close=None, width='1100px', *, before_close=None):
        self.on_close = on_close
        self.before_close = before_close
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
        self.events.on_msg(self._handle_event)
        self._plot_choice = None
        self.ui = w.VBox([self.events, self.overlay])
        self.ui.add_class('tw-popup-host')

    def bind_plot_picker(self, choice):
        self._plot_choice = choice
        choice.add_class('tw-plot-preview-picker')
        choice.tooltip = 'Choose a plot, or press Left or Right outside the picker.'
        self.ui.add_class('tw-plot-navigation')

    def set_plot_choices(self, items):
        self._plot_choice.options = [(item['label'], item['key']) for item in items]
        self.events.plot_sections = [item.get('gallery', ('',))[0] for item in items]

    def _handle_event(self, _, content, buffers):
        if content.get('action') == 'close':
            self.close()
        elif content.get('action') == 'step_plot' and self.overlay.layout.display != 'none':
            direction = content.get('direction')
            choice = self._plot_choice
            if choice is not None and choice.index is not None and direction in (-1, 1):
                index = choice.index + direction
                if 0 <= index < len(choice.options):
                    choice.index = index

    def open(self, title, children, *, height=None):
        self.title.value = '<h3 style="margin:0">' + escape(title) + '</h3>'
        self.dialog.layout.height = height
        self.body.children = tuple(children)
        self.overlay.layout.display = 'flex'

    def close(self):
        if (self.overlay.layout.display != 'none' and self.before_close
                and self.before_close() is False):
            return False
        self.overlay.layout.display = 'none'
        self.body.children = ()
        if self.on_close:
            self.on_close()
        return True
