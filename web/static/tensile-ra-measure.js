/* Local-pixel measurement widget. Geometry exports are also used by numerical tests. */
export const world = (x,y,r) => {const c=Math.cos(r.angle*Math.PI/180),s=Math.sin(r.angle*Math.PI/180);return{x:r.cx+x*c-y*s,y:r.cy+x*s+y*c};};
export const local = (p,r) => {const c=Math.cos(r.angle*Math.PI/180),s=Math.sin(r.angle*Math.PI/180),x=p.x-r.cx,y=p.y-r.cy;return{x:x*c+y*s,y:-x*s+y*c};};
export function rectangleFromThree(a,b,p){
  const dx=b.x-a.x,dy=b.y-a.y,w=Math.hypot(dx,dy);if(w<.01)return null;
  const vx=-dy/w,vy=dx/w,h=(p.x-b.x)*vx+(p.y-b.y)*vy;
  return {shape:{mode:'rectangle',cx:(a.x+b.x)/2+vx*h/2,cy:(a.y+b.y)/2+vy*h/2,w,h:Math.abs(h),angle:Math.atan2(dy,dx)*180/Math.PI},corner:{x:b.x+vx*h,y:b.y+vy*h}};
}
export const corners = shape => shape.mode==='free'?shape.points: [world(-shape.w/2,-shape.h/2,shape),world(shape.w/2,-shape.h/2,shape),world(shape.w/2,shape.h/2,shape),world(-shape.w/2,shape.h/2,shape)];
export function measure(shape){
  const p=corners(shape),cross=(a,b,c)=>(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
  const intersects=(a,b,c,d)=>Math.max(Math.min(a.x,b.x),Math.min(c.x,d.x))<=Math.min(Math.max(a.x,b.x),Math.max(c.x,d.x))&&Math.max(Math.min(a.y,b.y),Math.min(c.y,d.y))<=Math.min(Math.max(a.y,b.y),Math.max(c.y,d.y))&&cross(a,b,c)*cross(a,b,d)<=0&&cross(c,d,a)*cross(c,d,b)<=0;
  if(p.length!==4||intersects(p[0],p[1],p[2],p[3])||intersects(p[1],p[2],p[3],p[0]))return null;
  const edge=p.map((v,i)=>Math.hypot(v.x-p[(i+1)%4].x,v.y-p[(i+1)%4].y));
  const area=Math.abs(p.reduce((sum,v,i)=>sum+v.x*p[(i+1)%4].y-p[(i+1)%4].x*v.y,0))/2;
  return Math.min(...edge)>0&&area>1e-9?{width:(edge[0]+edge[2])/2,thickness:(edge[1]+edge[3])/2,area}:null;
}
export function handles(shape,zoom){
  const gap=22/zoom;
  if(shape.mode==='free'){
    const points=shape.points,c=points.reduce((a,p)=>({x:a.x+p.x/4,y:a.y+p.y/4}),{x:0,y:0});
    return points.map((p,i)=>{const n=Math.hypot(p.x-c.x,p.y-c.y)||1;return {x:p.x+gap*(p.x-c.x)/n,y:p.y+gap*(p.y-c.y)/n,anchor:p,key:String(i)};});
  }
  return [[-1,-1,'nw'],[0,-1,'n'],[1,-1,'ne'],[1,0,'e'],[1,1,'se'],[0,1,'s'],[-1,1,'sw'],[-1,0,'w']]
    .map(([x,y,key])=>({...world(x*(shape.w/2+gap),y*(shape.h/2+gap),shape),anchor:world(x*shape.w/2,y*shape.h/2,shape),key}));
}
export function resize(shape,key,p){
  if(shape.mode==='free'){const result=structuredClone(shape);result.points[Number(key)]={...p};return result;}
  const q=local(p,shape);let l=-shape.w/2,r=shape.w/2,t=-shape.h/2,b=shape.h/2;
  if(key.includes('w'))l=q.x;if(key.includes('e'))r=q.x;if(key.includes('n'))t=q.y;if(key.includes('s'))b=q.y;
  const c=world((l+r)/2,(t+b)/2,shape);return{...shape,cx:c.x,cy:c.y,w:Math.abs(r-l),h:Math.abs(b-t)};
}
export default {render({el,model}){
  el.classList.add('tw-ra-measure');
  el.innerHTML=`<div class="ra-tools"><span>3-click rectangle · optional 4th corner</span><button data-id="undo">Undo</button><button data-id="clear">New outline</button><button data-id="fit">Fit</button><button data-id="one">100%</button><button data-id="minus">−</button><button data-id="plus">+</button><span data-id="zoom"></span><label>Preview <select data-id="mag"><option>1</option><option>2</option><option selected>4</option><option>8</option><option>16</option></select>×</label><button data-id="copy">Copy pixels</button></div><div class="ra-reading" data-id="reading">Choose an image.</div><div class="ra-view" data-id="view"><canvas data-id="canvas" tabindex="0" aria-label="Image measurement canvas"></canvas><div class="ra-loupe" data-id="loupe" hidden><canvas data-id="lens" width="220" height="220"></canvas><div data-id="coords"></div></div></div><div class="ra-hint" data-id="hint">Click three corners for a rectangle; optionally click a fourth for a free outline. First side = width. Drag handles to refine or inside to move. ⌘Z / Ctrl+Z undoes.</div>`;
  const $=id=>el.querySelector(`[data-id="${id}"]`),canvas=$('canvas'),ctx=canvas.getContext('2d'),view=$('view');
  const purple='#D600FF',clone=s=>s?structuredClone(s):null,clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
  let image=null,imageId='',uri='',shape=null,drawing=null,active=null,hover=null,pointer=null,zoom=1,pad=48,loadToken=0,disposed=false;
  function point(e){const b=canvas.getBoundingClientRect();return{x:(e.clientX-b.left)/zoom-pad,y:(e.clientY-b.top)/zoom-pad};}
  const bounded=p=>({x:clamp(p.x,0,image.width),y:clamp(p.y,0,image.height)});
  function valid(s){return !!s&&!!measure(s)&&corners(s).every(p=>p.x>=-1e-6&&p.y>=-1e-6&&p.x<=image.width+1e-6&&p.y<=image.height+1e-6);}
  function poly(g,p,closed=true){if(!p.length)return;g.moveTo(p[0].x,p[0].y);for(const v of p.slice(1))g.lineTo(v.x,v.y);if(closed)g.closePath();}
  function inside(p){if(!shape)return false;const v=corners(shape);let yes=false;for(let i=0,j=v.length-1;i<v.length;j=i++)if((v[i].y>p.y)!==(v[j].y>p.y)&&p.x<(v[j].x-v[i].x)*(p.y-v[i].y)/(v[j].y-v[i].y)+v[i].x)yes=!yes;return yes;}
  function hit(p){if(!shape)return null;for(const h of handles(shape,zoom))if(Math.hypot(h.x-p.x,h.y-p.y)<10/zoom)return h;return inside(p)?{key:'move'}:null;}
  function draft(p){
    hover=p;
    if(!drawing)return;
    drawing.cursor=p;
    if(drawing.mode==='rectangle'&&drawing.points.length===2){const result=rectangleFromThree(...drawing.points,p);shape=result?{...result.shape,construction:[...drawing.points,p]}:null;hover=result?.corner||p;}
    else if(drawing.mode==='free'&&drawing.points.length===3)shape={mode:'free',points:[...drawing.points,p]};
    else shape=null;
  }
  function lens(){
    const panel=$('loupe');if(!image||!hover||active?.key==='move'){panel.hidden=true;return;}
    const g=$('lens').getContext('2d'),size=220,mid=110,mag=Number($('mag').value),half=mid/mag;
    g.clearRect(0,0,size,size);g.fillStyle='#161a21';g.fillRect(0,0,size,size);g.imageSmoothingEnabled=false;
    const p=hover,sx=Math.max(0,p.x-half),sy=Math.max(0,p.y-half),ex=Math.min(image.width,p.x+half),ey=Math.min(image.height,p.y+half);
    if(ex>sx&&ey>sy)g.drawImage(image,sx,sy,ex-sx,ey-sy,(sx-p.x)*mag+mid,(sy-p.y)*mag+mid,(ex-sx)*mag,(ey-sy)*mag);
    let points=shape?corners(shape):drawing?[...drawing.points,drawing.cursor]:[];
    g.save();g.strokeStyle=purple;g.lineWidth=.75;g.setLineDash([5,4]);g.beginPath();poly(g,points.map(v=>({x:(v.x-p.x)*mag+mid,y:(v.y-p.y)*mag+mid})),!!shape||drawing?.mode==='free'&&points.length>2);g.stroke();g.restore();
    g.beginPath();g.moveTo(mid-20,mid);g.lineTo(mid-5,mid);g.moveTo(mid+5,mid);g.lineTo(mid+20,mid);g.moveTo(mid,mid-20);g.lineTo(mid,mid-5);g.moveTo(mid,mid+5);g.lineTo(mid,mid+20);g.strokeStyle='#fff';g.lineWidth=.75;g.stroke();
    $('coords').textContent=`X ${p.x.toFixed(2)}   Y ${p.y.toFixed(2)} px`;
    panel.hidden=false;const bounds=view.getBoundingClientRect();
    const left=pointer&&pointer.x>bounds.left+bounds.width/2?8:Math.max(8,view.clientWidth-244);
    const top=pointer&&pointer.y>bounds.top+bounds.height/2?8:Math.max(8,view.clientHeight-264);
    panel.style.left=(view.scrollLeft+left)+'px';panel.style.top=(view.scrollTop+top)+'px';
  }
  function draw(){
    if(!image){canvas.hidden=true;$('undo').disabled=true;$('clear').disabled=true;$('copy').disabled=true;return;}canvas.hidden=false;
    ctx.clearRect(0,0,canvas.width,canvas.height);ctx.save();ctx.translate(pad,pad);ctx.drawImage(image,0,0);
    ctx.strokeStyle=purple;ctx.lineWidth=.75/zoom;ctx.setLineDash([5/zoom,4/zoom]);ctx.beginPath();
    if(shape)poly(ctx,corners(shape));else if(drawing)poly(ctx,[...drawing.points,drawing.cursor],drawing.mode==='free'&&drawing.points.length>1);
    ctx.stroke();ctx.setLineDash([]);
    if(shape&&!drawing)for(const h of handles(shape,zoom)){ctx.beginPath();ctx.arc(h.x,h.y,4/zoom,0,Math.PI*2);ctx.fillStyle=purple;ctx.fill();ctx.strokeStyle='#fff';ctx.lineWidth=.75/zoom;ctx.stroke();}
    ctx.restore();const measurement=shape&&measure(shape);
    $('reading').textContent=(drawing?`Click corner ${drawing.points.length+1} of ${drawing.mode==='free'?4:3}. `:'')+(measurement?`${measurement.width.toFixed(2)} × ${measurement.thickness.toFixed(2)} px · Area ${measurement.area.toFixed(2)} px²`:drawing?'':'Click the first corner.');
    $('undo').disabled=!drawing&&!active&&!model.get('can_undo');$('clear').disabled=!shape&&!drawing;$('copy').disabled=!measurement||!!drawing;
    lens();
  }
  function setZoom(value){if(!image)return;zoom=clamp(value,.03,8);pad=48/zoom;canvas.width=Math.ceil(image.width+2*pad);canvas.height=Math.ceil(image.height+2*pad);canvas.style.width=canvas.width*zoom+'px';canvas.style.height=canvas.height*zoom+'px';$('zoom').textContent=Math.round(zoom*100)+'%';draw();}
  function fit(){if(image)setZoom(Math.min((view.clientWidth-110)/image.width,(view.clientHeight-110)/image.height,1));}
  function commit(previous){
    if(shape&&!valid(shape)){shape=previous;$('hint').textContent='Keep a non-crossing outline inside the image.';draw();return;}
    model.send({action:'measure',image_id:imageId,shape:clone(shape)});
    $('hint').textContent='Saving measurement…';
  }
  function fourth(p){
    const previous=clone(shape),candidate={mode:'free',points:[...shape.construction,bounded(p)]};
    if(!valid(candidate)){$('hint').textContent='Fourth corner must complete a non-crossing outline. Click another position, or use New outline.';return;}
    shape=candidate;hover=null;commit(previous);draw();
  }
  function undo(){
    if(drawing){drawing.points.pop();if(!drawing.points.length){shape=drawing.previous;drawing=null;hover=null;}else draft(drawing.cursor);draw();return;}
    if(active){shape=active.original;active=null;draw();return;}
    model.send({action:'undo',image_id:imageId});
  }
  const down=e=>{
    if(!image||e.button!==0)return;e.preventDefault();canvas.focus({preventScroll:true});const p=point(e);pointer={x:e.clientX,y:e.clientY};
    if(drawing){
      const q=bounded(p),points=drawing.points;
      if(points.length===1&&Math.hypot(q.x-points[0].x,q.y-points[0].y)<.5)return;
      draft(q);
      const complete=points.length===(drawing.mode==='free'?3:2);
      if(complete){if(!valid(shape)){if(drawing.mode==='rectangle'){drawing.mode='free';points.push(q);shape=null;$('hint').textContent='The rectangle extends outside the image. Click a fourth corner to finish a free outline.';draw();return;}$('hint').textContent='Choose a non-crossing outline with positive area, inside the image.';return;}const previous=drawing.previous;drawing=null;hover=null;commit(previous);}
      else points.push(q);
      draw();return;
    }
    const target=hit(p);
    if(target){active={key:target.key,start:p,original:clone(shape),moved:false,offset:target.anchor?{x:p.x-target.anchor.x,y:p.y-target.anchor.y}:null};hover=target.anchor||null;canvas.setPointerCapture(e.pointerId);}
    else if(shape?.construction){fourth(p);return;}
    else{drawing={mode:'rectangle',points:[bounded(p)],cursor:bounded(p),previous:clone(shape)};shape=null;hover=bounded(p);$('hint').textContent='Click corners in perimeter order. Esc cancels; Undo steps back one corner.';}
    draw();
  };
  const move=e=>{
    if(!image)return;const p=point(e);pointer={x:e.clientX,y:e.clientY};
    if(drawing){draft(bounded(p));draw();return;}
    if(!active){const target=hit(p);hover=target?.anchor||bounded(p);canvas.style.cursor=target?.key==='move'?'move':target?'pointer':'crosshair';lens();return;}
    const a=active;
    if(!a.moved&&Math.hypot(p.x-a.start.x,p.y-a.start.y)*zoom<3)return;
    a.moved=true;
    if(a.key==='move'){
      const dx=p.x-a.start.x,dy=p.y-a.start.y;
      shape=a.original.mode==='rectangle'?{...a.original,cx:a.original.cx+dx,cy:a.original.cy+dy}:{...a.original,points:a.original.points.map(v=>({x:v.x+dx,y:v.y+dy}))};hover=null;
    }else{const q={x:p.x-a.offset.x,y:p.y-a.offset.y};shape=resize(a.original,a.key,q);hover=q;
      if(shape.mode==='rectangle'){const candidates=handles(shape,zoom).filter(h=>h.key.length===a.key.length);hover=candidates.reduce((best,h)=>Math.hypot(h.anchor.x-q.x,h.anchor.y-q.y)<Math.hypot(best.anchor.x-q.x,best.anchor.y-q.y)?h:best).anchor;}}
    delete shape.construction;
    draw();
  };
  const up=()=>{
    if(!active)return;const action=active;active=null;hover=null;
    if(!action.moved){shape=action.original;if(action.key==='move'&&shape?.construction)fourth(action.start);else draw();return;}
    commit(action.original);draw();
  };
  canvas.addEventListener('pointerdown',down);canvas.addEventListener('pointermove',move);canvas.addEventListener('pointerup',up);canvas.addEventListener('lostpointercapture',up);
  canvas.addEventListener('pointercancel',()=>{if(active){shape=active.original;active=null;hover=null;draw();}});
  canvas.addEventListener('pointerleave',()=>{if(!active){hover=null;lens();}});
  const key=e=>{
    if(!el.contains(document.activeElement)||e.target.closest('input,select,textarea'))return;
    if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='z'&&!e.shiftKey){e.preventDefault();e.stopPropagation();undo();}
    else if(e.key==='Escape'&&drawing){e.preventDefault();e.stopPropagation();shape=drawing.previous;drawing=null;hover=null;draw();}
    else if(['Delete','Backspace'].includes(e.key)&&shape){e.preventDefault();const previous=shape;shape=null;drawing=null;commit(previous);draw();}
    else if(shape&&!drawing&&['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();e.stopPropagation();const previous=clone(shape),d=e.shiftKey?10:1,dx=e.key==='ArrowLeft'?-d:e.key==='ArrowRight'?d:0,dy=e.key==='ArrowUp'?-d:e.key==='ArrowDown'?d:0;shape=shape.mode==='rectangle'?{...shape,cx:shape.cx+dx,cy:shape.cy+dy}:{...shape,points:shape.points.map(p=>({x:p.x+dx,y:p.y+dy}))};delete shape.construction;commit(previous);draw();}
  };
  el.addEventListener('keydown',key);
  $('undo').onclick=undo;$('clear').onclick=()=>{const previous=drawing?drawing.previous:shape;drawing=null;shape=null;hover=null;commit(previous);draw();};
  $('fit').onclick=fit;$('one').onclick=()=>setZoom(1);$('plus').onclick=()=>setZoom(zoom*1.25);$('minus').onclick=()=>setZoom(zoom/1.25);$('mag').onchange=lens;
  $('copy').onclick=async()=>{const value=shape&&measure(shape);if(!value||drawing)return;const text=`${value.width.toFixed(2)}\t${value.thickness.toFixed(2)}`;
    try{await navigator.clipboard.writeText(text);$('hint').textContent='Copied two pixel values.';}
    catch{const input=document.createElement('textarea');input.value=text;el.append(input);input.select();const copied=document.execCommand('copy');input.remove();$('hint').textContent=copied?'Copied two pixel values.':'Clipboard unavailable.';}};
  function sync(){
    const nextId=model.get('image_id'),nextUri=model.get('image_uri');
    $('hint').textContent=model.get('status')||'Three corners create a rectangle. Add a fourth corner for a free outline. First side = width.';
    if(nextId!==imageId||nextUri!==uri){
      imageId=nextId;uri=nextUri;drawing=null;active=null;hover=null;shape=clone(model.get('shape'));const token=++loadToken;
      if(!uri){image=null;$('reading').textContent='Import or select an image.';draw();return;}
      const next=new Image();next.onload=()=>{if(disposed||token!==loadToken)return;image=next;shape=clone(model.get('shape'));fit();};next.onerror=()=>{$('hint').textContent='Could not display the stored image.';};next.src=uri;
    }else if(!active&&!drawing){shape=clone(model.get('shape'));draw();}
    if(shape?.construction&&!drawing)$('hint').textContent='Rectangle saved. Optionally click a fourth corner for a free outline. Drag to refine; New outline starts again.';
  }
  model.on('change:revision',sync);
  const observer=new ResizeObserver(()=>{if(image&&!active&&!drawing)fit();});observer.observe(view);
  sync();
  return()=>{disposed=true;++loadToken;observer.disconnect();model.off('change:revision',sync);el.removeEventListener('keydown',key);el.replaceChildren();};
}};
