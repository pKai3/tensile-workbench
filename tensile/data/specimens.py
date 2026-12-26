"""Editable inclusion column; numerical properties stay read-only."""
import anywidget
import traitlets
from html import escape
from tensile.data.selection import DATA_MODES, data_mode_effects
from tensile.ui.help import help_html


def data_use_help():
    rows = ''.join('<tr><th scope="row">' + escape(DATA_MODES[mode]) + '</th><td>'
                   + escape(effect['keeps']) + '</td><td>' + escape(effect['shape']) + '</td></tr>'
                   for mode, effect in data_mode_effects().items())
    return help_html('Data use: what contributes',
        '<div class="tw-data-mode-guide"><table><thead><tr><th>Option</th><th>Properties retained</th>'
        '<th>Curve shape</th></tr></thead><tbody>' + rows + '</tbody></table>'
        '<p>E = fitted elastic modulus. EL = elongation. Only valid values contribute.</p>'
        '<p>Retained properties still contribute to group means and landmark anchors, even when curve shape is excluded. '
        'Without failure EL, the specimen is omitted from individual strength–EL pairs.</p>'
        '<p>Property exclusions also apply to Instron comparisons. Source readings remain available for inspection. '
        'Use <b>Applies to</b> to choose all analyses or just this analysis.</p></div>', compact=True)


class SpecimenTable(anywidget.AnyWidget):
    columns = traitlets.List(traitlets.Unicode()).tag(sync=True)
    column_groups = traitlets.List(traitlets.Dict()).tag(sync=True)
    rows = traitlets.List(traitlets.Dict()).tag(sync=True)
    pending_groups = traitlets.List(traitlets.Unicode()).tag(sync=True)
    pending_message = traitlets.Unicode('Calculating…').tag(sync=True)
    context = traitlets.Unicode('').tag(sync=True)
    highlight_enabled = traitlets.Bool(False).tag(sync=True)
    highlighted_id = traitlets.Unicode('').tag(sync=True)
    modes = traitlets.Dict(DATA_MODES).tag(sync=True)
    mode_effects = traitlets.Dict(data_mode_effects()).tag(sync=True)
    mode_help = traitlets.Unicode(data_use_help()).tag(sync=True)

    _css = """
    @keyframes tw-cell-spin {to{transform:rotate(360deg)}}
    .tw-cell-spinner {display:inline-block;width:.7em;height:.7em;margin-right:.4em;
      border:2px solid currentColor;border-right-color:transparent;border-radius:50%;animation:tw-cell-spin .8s linear infinite;}
    @media(prefers-reduced-motion:reduce){.tw-cell-spinner{animation:none}}

    .tw-specimens {overflow:auto; max-height:510px; width:100%; min-width:0; max-width:100%; border:1px solid var(--tw-border, #cbd5e1); box-sizing:border-box;}
    .tw-specimens table {border-collapse:separate; border-spacing:0; width:100%; font:12px/1.4 Arial,sans-serif;}
    .tw-specimens th,.tw-specimens td {padding:7px 9px; border-bottom:1px solid var(--tw-border, #dce3e9); text-align:right; min-width:100px;}
    .tw-specimens th {position:sticky; top:0; z-index:2; background:var(--tw-table-head-bg, #e8eef4); color:var(--tw-table-head-text, #152c3f); text-align:left;}
    .tw-specimens thead tr:nth-child(2) th {top:var(--tw-specimen-header-height,34px);text-align:center;}
    .tw-specimens th[scope=colgroup] {text-align:center;}
    .tw-specimens .property-start {border-left:1px solid var(--tw-border, #cbd5e1);}
    .tw-specimens td {background:var(--tw-panel-bg, #fff);}
    .tw-specimens tr:nth-child(even) td {background:var(--tw-table-stripe-bg, #f6f8fa);}
    .tw-specimens tr.excluded td {background:var(--tw-surface-alt, #eef0f3); color:var(--tw-muted, #737b86);}
    .tw-specimens tr.fit-warning td:first-child {border-left:4px solid var(--tw-warning-border, #d97706);}
    .tw-specimens tr.tw-curve-row {cursor:pointer;}
    .tw-specimens tr.tw-curve-highlighted td {background:var(--tw-selected-bg, #e8f0f8);}
    .tw-specimens tr.tw-curve-highlighted .inspect {font-weight:700;}
    .tw-specimens .fit-override {color:var(--tw-link, #175ca5);font-weight:bold;}
    .tw-specimens thead tr:first-child th:first-child,.tw-specimens tbody td:first-child {position:sticky; left:0; min-width:210px; text-align:left; z-index:1;}
    .tw-specimens tbody td:nth-child(-n+3),.tw-specimens thead tr:first-child th:nth-child(-n+3) {position:sticky;left:0;z-index:1;}
    .tw-specimens tbody td:nth-child(2),.tw-specimens thead tr:first-child th:nth-child(2) {left:var(--tw-specimen-frozen-2,228px);}
    .tw-specimens tbody td:nth-child(3),.tw-specimens thead tr:first-child th:nth-child(3) {left:var(--tw-specimen-frozen-3,376px);border-right:1px solid var(--tw-border,#cbd5e1);}
    .tw-specimens thead tr:first-child th:nth-child(-n+3) {z-index:3;}
    .tw-specimens .property-excluded {text-decoration:line-through;color:var(--tw-muted, #88929e);}
    .tw-specimens thead tr:first-child th:first-child {z-index:3;}
    .tw-specimens td:nth-child(2),.tw-specimens td:nth-child(3) {text-align:left; min-width:130px; max-width:220px; overflow-wrap:anywhere;}
    .tw-specimens input[type=checkbox] {width:17px; height:17px; cursor:pointer; accent-color:var(--tw-accent, #1767a5);}
    .tw-specimens input[type=text] {box-sizing:border-box; width:215px; padding:5px; border:1px solid var(--tw-control-border, #b6c1cd); border-radius:3px; font:inherit; color:var(--tw-control-text, #24354a); background:var(--tw-control-bg, #fff);}
    .tw-specimens input:focus-visible {outline:2px solid var(--tw-accent, #1767a5); outline-offset:2px;}
    .tw-specimens input:disabled {cursor:default; opacity:.65;}
    .tw-specimens select {font:inherit;padding:5px;min-width:135px;cursor:pointer;}
    .tw-specimens .data-use-effect {display:block;max-width:255px;margin-top:5px;font-size:11px;line-height:1.4;color:var(--tw-muted, #526170);}
    .tw-specimens .selection-scope {text-align:left;white-space:nowrap;}
    .tw-specimens .selection-scope small {display:block;color:var(--tw-muted, #526170);}
    .tw-specimens .checks {white-space:pre-line;text-align:left;min-width:260px;max-width:420px;color:var(--tw-warning-text, #944900);}
    .tw-specimens .inspect {border:0;background:none;padding:0;color:var(--tw-link, #1767a5);text-align:left;font:inherit;cursor:pointer;overflow-wrap:anywhere;}
    .tw-specimens .inspect:hover {text-decoration:underline;}
    .tw-specimens .inspect:focus-visible {outline:2px solid var(--tw-accent, #1767a5);outline-offset:3px;}
    .tw-specimens .source-file {margin-top:4px;font-size:11px;color:var(--tw-muted, #526170);max-width:220px;}
    .tw-specimens .source-file summary {cursor:pointer;overflow-wrap:anywhere;}
    .tw-specimens .source-file textarea {box-sizing:border-box;width:100%;max-width:220px;resize:vertical;
      font:11px/1.4 monospace;white-space:pre-wrap;overflow-wrap:anywhere;}
    .tw-specimens .assigned-row {display:block;font-size:11px;color:var(--tw-muted, #526170);margin-top:3px;}
    .tw-specimens .group-label {display:flex;align-items:baseline;gap:7px;}
    .tw-specimens .group-swatch {width:.8em;height:.8em;flex:0 0 auto;border-radius:3px;border:1px solid var(--tw-control-border,#94a3b8);}
    .tw-specimens .group-id {display:block;font-size:11px;color:var(--tw-muted,#526170);}
    """
    _esm = """
    export default {render({model, el}) {
      const container = document.createElement('div');
      container.className = 'tw-specimens';
      container.tabIndex = 0;
      container.setAttribute('role','region');
      container.setAttribute('aria-label','Specimen inclusion and properties; scroll horizontally for additional columns');
      el.append(container);
      let headerObserver;
      const rowIndex = new Map();
      function highlight(reveal=false) {
        const id = model.get('highlighted_id');
        const enabled = model.get('highlight_enabled');
        for (const [key, {tr, inspect}] of rowIndex) {
          const selected = enabled && key === id;
          tr.classList.toggle('tw-curve-highlighted', selected);
          if (enabled) inspect.setAttribute('aria-pressed', String(selected));
        }
        if (!enabled || !reveal || !rowIndex.has(id)) return;
        const row = rowIndex.get(id).tr.getBoundingClientRect();
        const bounds = container.getBoundingClientRect();
        const headerHeight = container.querySelector('thead')?.getBoundingClientRect().height || 0;
        // Scroll only the table, never the page or a focused input.
        const top = bounds.top + headerHeight;
        if (bounds.bottom <= top) return;
        if (row.top < top) container.scrollTop += row.top - top;
        else if (row.bottom > bounds.bottom) container.scrollTop += row.bottom - bounds.bottom;
      }
      const revealHighlight = () => highlight(true);
      function render() {
        headerObserver?.disconnect();
        rowIndex.clear();
        const left = container.scrollLeft, top = container.scrollTop;
        const context = model.get('context');
        const canHighlight = model.get('highlight_enabled');
        const columns = model.get('columns');
        const groups = model.get('column_groups');
        const table = document.createElement('table');
        const head = table.createTHead(), header = head.insertRow();
        const grouped = groups.some(group => group.span > 1);
        const subheader = grouped ? head.insertRow() : null;
        ['Data use','Group','Specimen','Applies to','Reason (optional)'].forEach(label => {
          const th = document.createElement('th'); th.textContent = label; th.scope='col';
          if (label==='Data use') {
            const guide=document.createElement('span'); guide.innerHTML=model.get('mode_help'); th.append(guide);
          }
          th.rowSpan=grouped ? 2 : 1; header.append(th);
        });
        const propertyStarts = new Set();
        let offset=0;
        (groups.length ? groups : columns.map(label => ({label,span:1}))).forEach(group => {
          const th=document.createElement('th'); th.textContent=group.label;
          if (group.span > 1) {
            th.colSpan=group.span; th.scope='colgroup'; th.className='property-start';
            propertyStarts.add(offset);
            columns.slice(offset,offset+group.span).forEach((label,index) => {
              const child=document.createElement('th'); child.textContent=label; child.scope='col';
              if (index===0) child.className='property-start';
              child.title=label==='Calc' ? 'Calculated using this group’s selected analysis basis' :
                          label==='Instron' ? 'Original Instron-reported value; never gauge reconstructed' : label;
              subheader.append(child);
            });
          } else {th.scope='col'; th.rowSpan=grouped ? 2 : 1;}
          header.append(th); offset+=group.span;
        });
        const body = table.createTBody();
        let pending = false;
        for (const row of model.get('rows')) {
          const tr = body.insertRow();
          if (!row.included) tr.className='excluded';
          if (row.check_warning || row.fit_warning) tr.classList.add('fit-warning');
          const mode = document.createElement('select');
          const effects=model.get('mode_effects');
          Object.entries(model.get('modes')).forEach(([value,label]) => {
            const option=document.createElement('option'); option.value=value; option.textContent=label;
            option.title=effects[value]?.description || ''; mode.append(option);
          });
          mode.value=row.mode || (row.included ? 'all' : 'exclude');
          mode.title=effects[mode.value]?.description || '';
          mode.setAttribute('aria-label', 'Data use for ' + row.group + ' / ' + row.sample);
          const dataUseCell=tr.insertCell(); dataUseCell.append(mode);
          if (mode.value!=='all') {
            const effect=document.createElement('small'); effect.className='data-use-effect';
            effect.textContent=effects[mode.value]?.summary || ''; dataUseCell.append(effect);
          }
          const groupCell=tr.insertCell(),groupLabel=document.createElement('span');groupLabel.className='group-label';
          groupCell.title=row.group;
          if(row.group_color){const swatch=document.createElement('span');swatch.className='group-swatch';
            swatch.style.backgroundColor=row.group_color;swatch.setAttribute('aria-hidden','true');groupLabel.append(swatch);}
          const label=document.createElement('span');label.textContent=row.group_label || row.group;groupLabel.append(label);
          groupCell.append(groupLabel);
          if(row.group_label && row.group_label!==row.group){const id=document.createElement('small');
            id.className='group-id';id.textContent=row.group;groupCell.append(id);}
          const inspect = document.createElement('button'); inspect.type='button'; inspect.className='inspect';
          inspect.textContent=(row.check_warning || row.fit_warning ? '⚠ ' : '') + row.sample;
          inspect.title=canHighlight ? 'Highlight this specimen curve' : 'Inspect this specimen’s property calculations';
          inspect.setAttribute('aria-label',(canHighlight ? 'Highlight ' : 'Inspect ') + row.group + ' / ' + row.sample);
          const choose = () => model.send({type:'inspect', context, id:row.id});
          inspect.addEventListener('click', choose);
          rowIndex.set(row.id, {tr, inspect});
          if (canHighlight) {
            tr.classList.add('tw-curve-row');
            tr.addEventListener('click', event => {
              if (event.target.closest('button, select, input, textarea, a, details, label')) return;
              choose();
            });
          }
          const specimenCell=tr.insertCell(); specimenCell.append(inspect);
          if (row.csv_filename) {
            const details=document.createElement('details'); details.className='source-file';
            const filename=document.createElement('summary'); filename.textContent='CSV: ' + row.csv_filename;
            filename.title='Click for the full source path';
            const path=document.createElement('textarea'); path.readOnly=true; path.rows=4;
            path.value=row.source_file || row.id;
            path.setAttribute('aria-label','Source path for ' + row.csv_filename);
            details.append(filename,path); specimenCell.append(details);
          }
          const assigned=document.createElement('small'); assigned.className='assigned-row';
          assigned.textContent=row.instron_row ? 'Assigned Instron row: ' + row.instron_row : 'No assigned Instron row';
          specimenCell.append(assigned);
          tr.title=row.id;
          const scope = document.createElement('select');
          [['global','Global default'],['graph','This analysis only']].forEach(([value,label]) => {
            const option=document.createElement('option'); option.value=value; option.textContent=label; scope.append(option);
          });
          scope.value=row.scope || 'global';
          scope.setAttribute('aria-label','Inclusion scope for ' + row.group + ' / ' + row.sample);
          const scopeCell=tr.insertCell(); scopeCell.className='selection-scope'; scopeCell.append(scope);
          if (row.scope==='graph') {
            const note=document.createElement('small'); note.textContent='Global: ' + (model.get('modes')[row.global_mode] || (row.global_included ? 'included' : 'excluded'));
            scopeCell.append(note);
          }
          const reason = document.createElement('input'); reason.type='text'; reason.value=row.reason;
          reason.placeholder='Optional reason'; reason.disabled=mode.value==='all'; reason.maxLength=2000;
          reason.setAttribute('aria-label','Exclusion reason for ' + row.group + ' / ' + row.sample);
          tr.insertCell().append(reason);
          const calculating=(model.get('pending_groups') || []).includes(row.group);
          if(calculating) tr.setAttribute('aria-busy','true');
          row.values.forEach((value, index) => {
            const cell=tr.insertCell();
            if(calculating) {
              const spinner=document.createElement('span');spinner.className='tw-cell-spinner';
              spinner.setAttribute('aria-hidden','true');cell.append(spinner);
              cell.append(document.createTextNode(model.get('pending_message')));
              cell.setAttribute('role','status');
            } else cell.textContent=value;
            if (propertyStarts.has(index)) cell.classList.add('property-start');
            if (columns[index]==='Fit method' && value.startsWith('Manual')) cell.classList.add('fit-override');
            if (columns[index]==='Checks') cell.classList.add('checks');
            if ((row.excluded_values || []).includes(index)) {
              cell.classList.add('property-excluded'); cell.title='Excluded from statistics: ' + model.get('modes')[mode.value];
            }
          });
          if(row.placeholder) [mode, scope, reason, inspect].forEach(control=>control.disabled=true);
          const submit = (action='selection') => {
            if (pending) return;
            pending = true;
            const message = {type:'selection', context, id:row.id, included:mode.value!=='exclude', mode:mode.value,
                             reason:reason.value, scope:scope.value, action};
            // Wait for the Python-side save/validation; don't silently change statistics in the browser.
            container.querySelectorAll('input, select').forEach(input => {input.disabled=true;});
            model.send(message);
          };
          mode.addEventListener('change', () => submit());
          scope.addEventListener('change', () => submit(scope.value==='global' ? 'inherit' : 'selection'));
          let edited = false;
          reason.addEventListener('input', () => {edited=true;});
          reason.addEventListener('change', () => submit('reason'));
          reason.addEventListener('blur', () => {if(edited) submit('reason');});
          reason.addEventListener('keydown', event => {if(event.key==='Enter') {event.preventDefault(); submit('reason');}});
        }
        container.replaceChildren(table);
        // Headers can wrap or become visible when their tab is opened. Measure
        // the first row rather than assuming a fixed offset for the second.
        const sizeHeader = () => {
          const height=header.getBoundingClientRect().height;
          if (height>0) container.style.setProperty('--tw-specimen-header-height',height+'px');
          let offset=0;
          [...header.cells].slice(0,3).forEach((cell,index)=>{
            container.style.setProperty('--tw-specimen-frozen-'+(index+1),offset+'px');
            offset+=cell.getBoundingClientRect().width;
          });
        };
        headerObserver=new ResizeObserver(sizeHeader); headerObserver.observe(header); [...header.cells].slice(0,3).forEach(cell=>headerObserver.observe(cell)); sizeHeader();
        if (!model.get('rows').length) {
          const note=document.createElement('p'); note.textContent='No matching specimens.'; container.append(note);
        }
        container.scrollLeft=left; container.scrollTop=top;
        highlight();
      }
      const renderEvents = 'change:rows change:columns change:column_groups change:context change:highlight_enabled change:pending_groups change:pending_message';
      model.on(renderEvents, render);
      model.on('change:highlighted_id', revealHighlight);
      render();
      return () => {
        headerObserver?.disconnect();
        model.off(renderEvents, render);
        model.off('change:highlighted_id', revealHighlight);
      };
    }};
    """

    def __init__(self, on_selection=None, on_inspect=None, **kwargs):
        super().__init__(**kwargs)
        self.on_selection = on_selection
        self.on_inspect = on_inspect
        self.on_msg(self._receive)

    def _receive(self, widget, content, buffers):
        if content.get('context') != self.context:
            return
        if content.get('id') not in {row['id'] for row in self.rows}:
            return
        if content.get('type') == 'inspect':
            if self.on_inspect:
                self.on_inspect(content['id'])
            return
        if (content.get('type') != 'selection' or not isinstance(content.get('included'), bool)
                or not isinstance(content.get('reason'), str)
                or content.get('scope', 'global') not in ('global', 'graph')
                or content.get('action', 'selection') not in ('selection', 'inherit', 'reason')):
            return
        if self.on_selection:
            args = (content['id'], content['included'], content['reason'][:2000],
                    content.get('scope', 'global'), content.get('action', 'selection'))
            if 'mode' in content:
                if not isinstance(content['mode'], str) or content['mode'] not in DATA_MODES or content['included'] != (content['mode'] != 'exclude'):
                    return
                self.on_selection(*args, content['mode'])
            else:
                self.on_selection(*args)
