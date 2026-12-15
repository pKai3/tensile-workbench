/* Local-pixel measurement widget. Geometry exports are also used by numerical tests. */
export const world = (x,y,r) => {const c=Math.cos(r.angle*Math.PI/180),s=Math.sin(r.angle*Math.PI/180);return{x:r.cx+x*c-y*s,y:r.cy+x*s+y*c};};
export const local = (p,r) => {const c=Math.cos(r.angle*Math.PI/180),s=Math.sin(r.angle*Math.PI/180),x=p.x-r.cx,y=p.y-r.cy;return{x:x*c+y*s,y:-x*s+y*c};};
export function rectangleFromThree(a,b,p){
  const dx=b.x-a.x,dy=b.y-a.y,w=Math.hypot(dx,dy);if(w<.01)return null;
  const vx=-dy/w,vy=dx/w,h=(p.x-b.x)*vx+(p.y-b.y)*vy;
  return {shape:{mode:'rectangle',cx:(a.x+b.x)/2+vx*h/2,cy:(a.y+b.y)/2+vy*h/2,w,h:Math.abs(h),angle:Math.atan2(dy,dx)*180/Math.PI},corner:{x:b.x+vx*h,y:b.y+vy*h}};
}
export const corners = shape => shape.mode!=='rectangle'?shape.points: [world(-shape.w/2,-shape.h/2,shape),world(shape.w/2,-shape.h/2,shape),world(shape.w/2,shape.h/2,shape),world(-shape.w/2,shape.h/2,shape)];
export function measure(shape){
  if(shape.mode==='axes'){const p=shape.points;if(!Array.isArray(p)||p.length!==4)return null;const a=Math.hypot(p[1].x-p[0].x,p[1].y-p[0].y),b=Math.hypot(p[3].x-p[2].x,p[3].y-p[2].y);return a>0&&b>0?{width:Math.max(a,b),thickness:Math.min(a,b),area:null}:null;}
  const p=corners(shape),cross=(a,b,c)=>(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
  const intersects=(a,b,c,d)=>Math.max(Math.min(a.x,b.x),Math.min(c.x,d.x))<=Math.min(Math.max(a.x,b.x),Math.max(c.x,d.x))&&Math.max(Math.min(a.y,b.y),Math.min(c.y,d.y))<=Math.min(Math.max(a.y,b.y),Math.max(c.y,d.y))&&cross(a,b,c)*cross(a,b,d)<=0&&cross(c,d,a)*cross(c,d,b)<=0;
  if(p.length<3||(shape.mode==='free'&&p.length!==4))return null;
  for(let i=0;i<p.length;i++)for(let j=i+1;j<p.length;j++){
    if(j===i+1||(i===0&&j===p.length-1))continue;
    if(intersects(p[i],p[(i+1)%p.length],p[j],p[(j+1)%p.length]))return null;
  }
  const edge=p.map((v,i)=>Math.hypot(v.x-p[(i+1)%p.length].x,v.y-p[(i+1)%p.length].y));
  const area=Math.abs(p.reduce((sum,v,i)=>sum+v.x*p[(i+1)%p.length].y-p[(i+1)%p.length].x*v.y,0))/2;
  if(Math.min(...edge)<=0||area<=1e-9)return null;
  if(shape.mode==='polygon'){
    const ux=(p[1].x-p[0].x)/edge[0],uy=(p[1].y-p[0].y)/edge[0];
    const along=p.map(v=>(v.x-p[0].x)*ux+(v.y-p[0].y)*uy),across=p.map(v=>-(v.x-p[0].x)*uy+(v.y-p[0].y)*ux);
    return{width:Math.max(...along)-Math.min(...along),thickness:Math.max(...across)-Math.min(...across),area};
  }
  return{width:(edge[0]+edge[2])/2,thickness:(edge[1]+edge[3])/2,area};
}
export const cropFromPoints=(a,b)=>({x:Math.min(a.x,b.x),y:Math.min(a.y,b.y),width:Math.abs(a.x-b.x),height:Math.abs(a.y-b.y)});
export const canvasPoint=(p,zoom,pad,crop)=>({x:p.x/zoom-pad+(crop?.x||0),y:p.y/zoom-pad+(crop?.y||0)});
export function handles(shape,zoom){
  const gap=22/zoom;
  if(shape.mode==='axes')return shape.points.map((p,i)=>{const other=shape.points[i^1],length=Math.hypot(p.x-other.x,p.y-other.y)||1;return{x:p.x+gap*(p.x-other.x)/length,y:p.y+gap*(p.y-other.y)/length,anchor:p,key:String(i)};});
  if(shape.mode!=='rectangle'){
    const points=shape.points;
    const winding=Math.sign(points.reduce((sum,p,i)=>sum+p.x*points[(i+1)%points.length].y-p.y*points[(i+1)%points.length].x,0))||1;
    const interior=q=>{let inside=false;for(let i=0,j=points.length-1;i<points.length;j=i++)if((points[i].y>q.y)!==(points[j].y>q.y)&&q.x<(points[j].x-points[i].x)*(q.y-points[i].y)/(points[j].y-points[i].y)+points[i].x)inside=!inside;return inside;};
    const normal=(a,b)=>{const n=Math.hypot(b.x-a.x,b.y-a.y)||1;return{x:winding*(b.y-a.y)/n,y:-winding*(b.x-a.x)/n};};
    return points.map((p,i)=>{
      const incoming=normal(points[(i+points.length-1)%points.length],p),outgoing=normal(p,points[(i+1)%points.length]);
      const n=Math.hypot(incoming.x+outgoing.x,incoming.y+outgoing.y);
      const bisector=n>1e-9?{x:(incoming.x+outgoing.x)/n,y:(incoming.y+outgoing.y)/n}:outgoing;
      // At a concave corner use the exterior edge bisector, not the centroid.
      // A narrow notch may need a larger offset to clear the opposite boundary.
      let candidate;
      for(let distance=gap;;distance*=1.5){
        for(const direction of [bisector,incoming,outgoing]){
          candidate={x:p.x+distance*direction.x,y:p.y+distance*direction.y};
          if(!interior(candidate))return {...candidate,anchor:p,key:String(i)};
        }
      }
    });
  }
  return [[-1,-1,'nw'],[0,-1,'n'],[1,-1,'ne'],[1,0,'e'],[1,1,'se'],[0,1,'s'],[-1,1,'sw'],[-1,0,'w']]
    .map(([x,y,key])=>({...world(x*(shape.w/2+gap),y*(shape.h/2+gap),shape),anchor:world(x*shape.w/2,y*shape.h/2,shape),key}));
}
export function resize(shape,key,p){
  if(shape.mode!=='rectangle'){const result=structuredClone(shape);result.points[Number(key)]={...p};return result;}
  const q=local(p,shape);let l=-shape.w/2,r=shape.w/2,t=-shape.h/2,b=shape.h/2;
  if(key.includes('w'))l=q.x;if(key.includes('e'))r=q.x;if(key.includes('n'))t=q.y;if(key.includes('s'))b=q.y;
  const c=world((l+r)/2,(t+b)/2,shape);return{...shape,cx:c.x,cy:c.y,w:Math.abs(r-l),h:Math.abs(b-t)};
}
export function removePolygonPoint(shape,index){
  if(shape?.mode!=='polygon'||!Number.isInteger(index)||index<0||index>=shape.points.length||shape.points.length<=3)return null;
  const result={...structuredClone(shape),points:shape.points.filter((_,i)=>i!==index).map(p=>({...p}))};
  return measure(result)?result:null;
}
export default {render({el,model}){
  el.classList.add('tw-ra-measure');
  el.innerHTML=`<div class="ra-tools"><label>Outline <select data-id="mode" aria-label="Outline mode"><option value="free" selected>4-click free</option><option value="rectangle">3-click rectangle</option><option value="auto">Auto 3/4-click</option><option value="polygon">Polygon (unlimited clicks)</option></select></label><button data-id="undo">Undo</button><button data-id="clear">New outline</button><button data-id="crop" title="Crop useful area (C)">Crop</button><button data-id="resetCrop">Reset crop</button><button data-id="fit">Fit</button><button data-id="one">100%</button><button data-id="minus">−</button><button data-id="plus">+</button><span data-id="zoom"></span><label>Preview <select data-id="mag"><option>1</option><option>2</option><option selected>4</option><option>8</option><option>16</option></select>×</label><button data-id="copy">Copy pixels</button></div><div class="ra-reading" data-id="reading">Choose an image.</div><div class="ra-view" data-id="view"><canvas data-id="canvas" tabindex="0" aria-label="Image measurement canvas"></canvas><div class="ra-loupe" data-id="loupe"><div>Corner preview</div><canvas data-id="lens" width="220" height="220"></canvas><div data-id="coords">Hover over the image.</div></div></div><div class="ra-hint" data-id="hint">Click four corners for a free outline. First side = width. Drag handles to refine or inside to move. ⌘Z / Ctrl+Z undoes.</div>`;
  const nodes=Object.fromEntries([...el.querySelectorAll('[data-id]')].map(node=>[node.dataset.id,node]));
  const $=id=>nodes[id],canvas=$('canvas'),ctx=canvas.getContext('2d'),view=$('view');
  const previewObserver=new MutationObserver(mountPreview);
  function mountPreview(){const host=el.closest('.tw-ra-panel')?.querySelector('.tw-ra-preview-host');if(host){host.append($('loupe'));previewObserver.disconnect();}}
  previewObserver.observe(document.body,{childList:true,subtree:true});mountPreview();
  const purple='#D600FF',clone=s=>s?structuredClone(s):null,clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
  let lastCalibration=!!model.get('calibration_mode'),image=null,imageId='',uri='',shape=null,drawing=null,active=null,hover=null,crop=null,cropping=false,cropStart=null,cropDraft=null,zoom=1,pad=48,loadToken=0,disposed=false;
  function point(e){const b=canvas.getBoundingClientRect();return canvasPoint({x:e.clientX-b.left,y:e.clientY-b.top},zoom,pad,crop);}
  const bounds=()=>crop||{x:0,y:0,width:image.width,height:image.height};
  const bounded=p=>{const b=bounds();return{x:clamp(p.x,b.x,b.x+b.width),y:clamp(p.y,b.y,b.y+b.height)};};
  function valid(s){return !!s&&!!measure(s)&&corners(s).every(p=>p.x>=-1e-6&&p.y>=-1e-6&&p.x<=image.width+1e-6&&p.y<=image.height+1e-6);}
  const calibration=()=>!!model.get('calibration_mode');
  const drawingMode=()=>calibration()?'axes':$('mode').value;
  function path(g,p,mode,closed=true){if(mode==='axes'){for(let i=0;i+1<p.length;i+=2){g.moveTo(p[i].x,p[i].y);g.lineTo(p[i+1].x,p[i+1].y);}return;}poly(g,p,closed);}
  function poly(g,p,closed=true){if(!p.length)return;g.moveTo(p[0].x,p[0].y);for(const v of p.slice(1))g.lineTo(v.x,v.y);if(closed)g.closePath();}
  function inside(p){if(!shape)return false;if(shape.mode==='axes'){for(let i=0;i<4;i+=2){const a=shape.points[i],b=shape.points[i+1],dx=b.x-a.x,dy=b.y-a.y,t=clamp(((p.x-a.x)*dx+(p.y-a.y)*dy)/(dx*dx+dy*dy||1),0,1);if(Math.hypot(p.x-a.x-t*dx,p.y-a.y-t*dy)<6/zoom)return true;}return false;}const v=corners(shape);let yes=false;for(let i=0,j=v.length-1;i<v.length;j=i++)if((v[i].y>p.y)!==(v[j].y>p.y)&&p.x<(v[j].x-v[i].x)*(p.y-v[i].y)/(v[j].y-v[i].y)+v[i].x)yes=!yes;return yes;}
  function hit(p){if(!shape)return null;for(const h of handles(shape,zoom))if(Math.hypot(h.x-p.x,h.y-p.y)<10/zoom)return h;if(shape.mode==='polygon')for(const [i,anchor] of shape.points.entries())if(Math.hypot(anchor.x-p.x,anchor.y-p.y)<10/zoom)return{key:String(i),anchor};return inside(p)?{key:'move'}:null;}
  function draft(p){
    hover=p;
    if(!drawing)return;
    drawing.cursor=p;
    if(drawing.mode==='rectangle'&&drawing.points.length===2){const result=rectangleFromThree(...drawing.points,p);shape=result?{...result.shape,...(drawing.auto?{construction:[...drawing.points,p]}:{})}:null;hover=result?.corner||p;}
    else if((['free','axes'].includes(drawing.mode)&&drawing.points.length===3)||drawing.mode==='polygon'&&drawing.points.length>=2)shape={mode:drawing.mode,points:[...drawing.points,p]};
    else shape=null;
  }
  function lens(){
    const panel=$('loupe');if(!image||!hover||active?.key==='move')return;
    const g=$('lens').getContext('2d'),size=220,mid=110,mag=Number($('mag').value),half=mid/mag;
    g.clearRect(0,0,size,size);g.fillStyle='#161a21';g.fillRect(0,0,size,size);g.imageSmoothingEnabled=false;
    const p=hover,sx=Math.max(0,p.x-half),sy=Math.max(0,p.y-half),ex=Math.min(image.width,p.x+half),ey=Math.min(image.height,p.y+half);
    if(ex>sx&&ey>sy)g.drawImage(image,sx,sy,ex-sx,ey-sy,(sx-p.x)*mag+mid,(sy-p.y)*mag+mid,(ex-sx)*mag,(ey-sy)*mag);
    let points=shape?corners(shape):drawing?[...drawing.points,drawing.cursor]:[];
    g.save();g.strokeStyle=purple;g.lineWidth=.75;g.setLineDash([5,4]);g.beginPath();path(g,points.map(v=>({x:(v.x-p.x)*mag+mid,y:(v.y-p.y)*mag+mid})),shape?.mode||drawing?.mode,!!shape||drawing?.mode==='free'&&points.length>2);g.stroke();g.restore();
    g.beginPath();g.moveTo(mid-20,mid);g.lineTo(mid-5,mid);g.moveTo(mid+5,mid);g.lineTo(mid+20,mid);g.moveTo(mid,mid-20);g.lineTo(mid,mid-5);g.moveTo(mid,mid+5);g.lineTo(mid,mid+20);g.strokeStyle='#fff';g.lineWidth=.75;g.stroke();
    $('coords').textContent=`X ${p.x.toFixed(2)}   Y ${p.y.toFixed(2)} px`;
    panel.hidden=false;
  }
  function draw(){
    if(!image){canvas.hidden=true;for(const id of ['undo','clear','copy','crop','resetCrop'])$(id).disabled=true;return;}canvas.hidden=false;
    ctx.clearRect(0,0,canvas.width,canvas.height);ctx.save();const box=bounds();ctx.translate(pad-box.x,pad-box.y);ctx.drawImage(image,box.x,box.y,box.width,box.height,box.x,box.y,box.width,box.height);
    ctx.strokeStyle=purple;ctx.lineWidth=.75/zoom;ctx.setLineDash([5/zoom,4/zoom]);ctx.beginPath();
    if(shape)path(ctx,corners(shape),shape.mode);else if(drawing)path(ctx,[...drawing.points,drawing.cursor],drawing.mode,drawing.mode!=='rectangle'&&drawing.points.length>1);
    ctx.stroke();ctx.setLineDash([]);
    if(shape?.mode==='axes'){const points=shape.points,lengths=[Math.hypot(points[1].x-points[0].x,points[1].y-points[0].y),Math.hypot(points[3].x-points[2].x,points[3].y-points[2].y)],long=lengths[0]>=lengths[1]?0:1;ctx.font=`${12/zoom}px sans-serif`;ctx.fillStyle=purple;for(let i=0;i<2;i++){const a=points[i*2],b=points[i*2+1],length=lengths[i]||1;ctx.fillText(i===long?'Long':'Short',(a.x+b.x)/2-(b.y-a.y)/length*8/zoom,(a.y+b.y)/2+(b.x-a.x)/length*8/zoom);}}
    if(cropDraft){ctx.strokeStyle='#40e0d0';ctx.lineWidth=1/zoom;ctx.setLineDash([6/zoom,4/zoom]);ctx.strokeRect(cropDraft.x,cropDraft.y,cropDraft.width,cropDraft.height);ctx.setLineDash([]);}
    if(shape&&!drawing)for(const h of handles(shape,zoom)){ctx.beginPath();ctx.arc(h.x,h.y,4/zoom,0,Math.PI*2);ctx.fillStyle=purple;ctx.fill();ctx.strokeStyle='#fff';ctx.lineWidth=.75/zoom;ctx.stroke();}
    ctx.restore();const measurement=shape&&measure(shape);
    const prompt=cropping?'Drag to crop the useful area. ':drawing?(drawing.mode==='axes'?['Click the first axis start. ','Click the first axis end. ','Click the second axis start. ','Click the second axis end. '][drawing.points.length]:`Click corner ${drawing.points.length+1}${drawing.mode==='polygon'?' · double-click or Esc to close':` of ${drawing.mode==='free'?4:3}`}. `):'';
    const reading=measurement?(shape.mode==='axes'?`Long ${measurement.width.toFixed(2)} px · Short ${measurement.thickness.toFixed(2)} px`:`${shape.mode==='polygon'?'Bounding spans ':''}${measurement.width.toFixed(2)} × ${measurement.thickness.toFixed(2)} px · Area ${measurement.area.toFixed(2)} px²`):drawing?'':calibration()?'Click either axis’s first endpoint.':'Click the first corner.';
    $('reading').textContent=prompt+reading;
    $('crop').disabled=false;$('crop').textContent=cropping?'Cancel crop':'Crop';$('resetCrop').disabled=!crop;
    $('undo').disabled=!cropping&&!drawing&&!active&&!model.get('can_undo');$('clear').disabled=!shape&&!drawing;$('copy').disabled=!measurement||!!drawing;
    lens();
  }
  function setZoom(value){if(!image)return;zoom=clamp(value,.03,8);pad=48/zoom;const b=bounds();canvas.width=Math.ceil(b.width+2*pad);canvas.height=Math.ceil(b.height+2*pad);canvas.style.width=canvas.width*zoom+'px';canvas.style.height=canvas.height*zoom+'px';$('zoom').textContent=Math.round(zoom*100)+'%';draw();}
  function fit(){if(image){const b=bounds();setZoom(Math.min((view.clientWidth-110)/b.width,(view.clientHeight-110)/b.height,1));}}
  function saveCrop(next){crop=next;cropping=false;cropStart=null;cropDraft=null;hover=null;model.send({action:'crop',image_id:imageId,crop:clone(crop)});fit();}
  function closePolygon(){
    if(drawing?.mode!=='polygon')return;
    if(drawing.points.length<3){$('hint').textContent='A polygon needs at least three corners.';return;}
    const candidate={mode:'polygon',points:clone(drawing.points)};
    if(!valid(candidate)){$('hint').textContent='The polygon must enclose positive area without crossing itself. Undo the last corner to adjust it.';return;}
    const previous=drawing.previous;shape=candidate;drawing=null;hover=null;commit(previous);draw();
  }
  function modeHint(){if(calibration())return 'Click two endpoints per axis (four clicks), in either order. Choose the clearest spans. Long/short are inferred; drag endpoints to refine.';return $('mode').value==='polygon'?'Click any number of corners. Double-click or Esc closes the polygon. Double-click a saved corner or its handle to remove it. Bounding spans follow the first edge.':$('mode').value==='free'?'Click four corners in perimeter order. Third corner is free.':$('mode').value==='rectangle'?'Click three corners; the third defines perpendicular thickness.':'Three clicks create a rectangle; optionally click a fourth corner for a free outline.';}
  function commit(previous){
    if(shape&&!valid(shape)){shape=previous;$('hint').textContent=calibration()?'Keep two non-zero axes inside the image.':'Keep a non-crossing outline inside the image.';draw();return;}
    model.send({action:'measure',image_id:imageId,shape:clone(shape)});
    $('hint').textContent='Saving measurement…';
  }
  function fourth(p){
    const previous=clone(shape),candidate={mode:'free',points:[...shape.construction,bounded(p)]};
    if(!valid(candidate)){$('hint').textContent='Fourth corner must complete a non-crossing outline. Click another position, or use New outline.';return;}
    shape=candidate;hover=null;commit(previous);draw();
  }
  function undo(){
    if(cropping){cropping=false;cropStart=null;cropDraft=null;draw();return;}
    if(drawing){drawing.points.pop();if(!drawing.points.length){shape=drawing.previous;drawing=null;hover=null;}else draft(drawing.cursor);draw();return;}
    if(active){shape=active.original;active=null;draw();return;}
    model.send({action:'undo',image_id:imageId});
  }
  const down=e=>{
    if(!image||e.button!==0)return;e.preventDefault();canvas.focus({preventScroll:true});const p=point(e);
    if(cropping){cropStart=bounded(p);cropDraft=cropFromPoints(cropStart,cropStart);canvas.setPointerCapture(e.pointerId);draw();return;}
    if(drawing?.mode==='polygon'&&e.detail>1)return;
    if(drawing){
      const q=bounded(p),points=drawing.points;
      if(points.length&&!(drawing.mode==='axes'&&points.length===2)&&Math.hypot(q.x-points.at(-1).x,q.y-points.at(-1).y)<.5)return;
      draft(q);
      const complete=drawing.mode!=='polygon'&&points.length===(['free','axes'].includes(drawing.mode)?3:2);
      if(complete){if(!valid(shape)){if(drawing.mode==='rectangle'&&drawing.auto){drawing.mode='free';points.push(q);shape=null;$('hint').textContent='The rectangle extends outside the image. Click a fourth corner to finish a free outline.';draw();return;}$('hint').textContent='Choose a non-crossing outline with positive area, inside the image.';return;}const previous=drawing.previous;drawing=null;hover=null;commit(previous);}
      else points.push(q);
      draw();return;
    }
    const target=hit(p);
    if(target){active={key:target.key,start:p,original:clone(shape),moved:false,offset:target.anchor?{x:p.x-target.anchor.x,y:p.y-target.anchor.y}:null};hover=target.anchor||null;canvas.setPointerCapture(e.pointerId);}
    else if(shape?.construction&&drawingMode()==='auto'){fourth(p);return;}
    else{drawing={mode:drawingMode()==='auto'?'rectangle':drawingMode(),auto:drawingMode()==='auto',points:[bounded(p)],cursor:bounded(p),previous:clone(shape)};shape=null;hover=bounded(p);$('hint').textContent=modeHint()+' Undo steps back one corner.';}
    draw();
  };
  const move=e=>{
    if(!image)return;const p=point(e);
    if(cropStart){hover=bounded(p);cropDraft=cropFromPoints(cropStart,hover);draw();return;}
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
    if(cropStart){const next=cropDraft;cropStart=null;cropDraft=null;if(next.width>1&&next.height>1)saveCrop(next);else{$('hint').textContent='Drag a crop with positive width and height.';draw();}return;}
    if(!active)return;const action=active;active=null;hover=null;
    if(!action.moved){shape=action.original;if(action.key==='move'&&shape?.construction&&drawingMode()==='auto')fourth(action.start);else draw();return;}
    commit(action.original);draw();
  };
  canvas.addEventListener('dblclick',e=>{
    if(cropping)return;
    if(drawing?.mode==='polygon'){e.preventDefault();closePolygon();return;}
    if(shape?.mode!=='polygon')return;
    const target=hit(point(e));if(!target||target.key==='move')return;
    e.preventDefault();const previous=clone(shape),next=removePolygonPoint(shape,Number(target.key));
    if(!next){$('hint').textContent='Keep at least three corners and a non-crossing polygon.';return;}
    shape=next;active=null;hover=null;commit(previous);draw();
  });
  canvas.addEventListener('pointerdown',down);canvas.addEventListener('pointermove',move);canvas.addEventListener('pointerup',up);canvas.addEventListener('lostpointercapture',up);
  canvas.addEventListener('pointercancel',()=>{if(cropStart){cropStart=null;cropDraft=null;draw();}if(active){shape=active.original;active=null;hover=null;draw();}});
  canvas.addEventListener('pointerleave',()=>{if(!active){hover=null;lens();}});
  const key=e=>{
    if(!el.closest('.tw-ra-panel')?.contains(document.activeElement)||e.target.closest('input,select,textarea,[contenteditable=true]'))return;
    if(!e.metaKey&&!e.ctrlKey&&!e.altKey&&e.key.toLowerCase()==='c'){e.preventDefault();e.stopPropagation();toggleCrop();return;}
    if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='z'&&!e.shiftKey){e.preventDefault();e.stopPropagation();undo();}
    else if(e.key==='Escape'&&cropping){e.preventDefault();e.stopPropagation();cropping=false;cropStart=null;cropDraft=null;draw();}
    else if(e.key==='Escape'&&drawing?.mode==='polygon'&&drawing.points.length>=3){e.preventDefault();e.stopPropagation();closePolygon();}
    else if(e.key==='Escape'&&drawing){e.preventDefault();e.stopPropagation();shape=drawing.previous;drawing=null;hover=null;draw();}
    else if(['Delete','Backspace'].includes(e.key)&&shape){e.preventDefault();const previous=shape;shape=null;drawing=null;commit(previous);draw();}
    else if(shape&&!drawing&&['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();e.stopPropagation();const previous=clone(shape),d=e.shiftKey?10:1,dx=e.key==='ArrowLeft'?-d:e.key==='ArrowRight'?d:0,dy=e.key==='ArrowUp'?-d:e.key==='ArrowDown'?d:0;shape=shape.mode==='rectangle'?{...shape,cx:shape.cx+dx,cy:shape.cy+dy}:{...shape,points:shape.points.map(p=>({x:p.x+dx,y:p.y+dy}))};delete shape.construction;commit(previous);draw();}
  };
  document.addEventListener('keydown',key,true);
  $('undo').onclick=undo;$('clear').onclick=()=>{const previous=drawing?drawing.previous:shape;drawing=null;shape=null;hover=null;commit(previous);draw();};
  $('mode').onchange=()=>{if(drawing){shape=drawing.previous;drawing=null;}hover=null;$('hint').textContent=modeHint();draw();};
  function toggleCrop(){if(!image)return;canvas.focus({preventScroll:true});if(drawing){shape=drawing.previous;drawing=null;}cropping=!cropping;cropStart=null;cropDraft=null;hover=null;$('hint').textContent=cropping?'Drag a rectangle around the useful area. Original image and pixel coordinates are preserved.':modeHint();draw();}
  $('crop').onclick=toggleCrop;
  $('resetCrop').onclick=()=>saveCrop(null);
  $('fit').onclick=fit;$('one').onclick=()=>setZoom(1);$('plus').onclick=()=>setZoom(zoom*1.25);$('minus').onclick=()=>setZoom(zoom/1.25);$('mag').onchange=lens;
  $('copy').onclick=async()=>{const value=shape&&measure(shape);if(!value||drawing)return;const text=`${value.width.toFixed(2)}\t${value.thickness.toFixed(2)}`;
    try{await navigator.clipboard.writeText(text);$('hint').textContent='Copied two pixel values.';}
    catch{const input=document.createElement('textarea');input.value=text;el.append(input);input.select();const copied=document.execCommand('copy');input.remove();$('hint').textContent=copied?'Copied two pixel values.':'Clipboard unavailable.';}};
  function sync(){
    const nextId=model.get('image_id'),nextUri=model.get('image_uri'),nextCrop=model.get('crop');
    if(calibration()!==lastCalibration){lastCalibration=calibration();drawing=null;active=null;hover=null;}
    $('mode').closest('label').hidden=calibration();$('clear').textContent=calibration()?'New axes':'New outline';
    const cropChanged=JSON.stringify(nextCrop)!==JSON.stringify(crop);
    $('hint').textContent=model.get('status')||modeHint();
    if(nextId!==imageId||nextUri!==uri){
      imageId=nextId;uri=nextUri;drawing=null;active=null;hover=null;cropping=false;cropStart=null;cropDraft=null;crop=clone(nextCrop);shape=clone(model.get('shape'));$('lens').getContext('2d').clearRect(0,0,220,220);$('coords').textContent='Hover over the image.';const token=++loadToken;
      if(!uri){image=null;$('reading').textContent='Import or select an image.';draw();return;}
      const next=new Image();next.onload=()=>{if(disposed||token!==loadToken)return;image=next;shape=clone(model.get('shape'));fit();};next.onerror=()=>{$('hint').textContent='Could not display the stored image.';};next.src=uri;
    }else if(!active&&!drawing&&!cropStart){shape=clone(model.get('shape'));crop=clone(nextCrop);if(cropChanged)fit();else draw();}
    if(shape?.construction&&!drawing&&$('mode').value==='auto')$('hint').textContent='Rectangle saved. Optionally click a fourth corner for a free outline. Drag to refine; New outline starts again.';
  }
  model.on('change:revision',sync);
  const observer=new ResizeObserver(()=>{if(image&&!active&&!drawing)fit();});observer.observe(view);
  sync();
  return()=>{disposed=true;++loadToken;observer.disconnect();previewObserver.disconnect();$('loupe').remove();model.off('change:revision',sync);document.removeEventListener('keydown',key,true);el.replaceChildren();};
}};
