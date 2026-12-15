// Keep native Plotly hover contents while leaving a clear space around the mouse.
function hoverOffset(box, pointer, bounds, gap=14) {
  const {x, y} = pointer;
  if (x < box.left-gap || x > box.right+gap || y < box.top-gap || y > box.bottom+gap)
    return {x: 0, y: 0};
  const clamp = (n, low, high) => Math.max(low, Math.min(n, Math.max(low, high)));
  const safeX = clamp(box.left, bounds.left, bounds.right-box.width);
  const safeY = clamp(box.top, bounds.top, bounds.bottom-box.height);
  // Prefer a vertical offset: engineering labels can span most of the plot.
  const candidates = [
    {left:safeX, top:y+gap},
    {left:safeX, top:y-gap-box.height},
    {left:x+gap, top:safeY},
    {left:x-gap-box.width, top:safeY},
  ];
  const fitting = candidates.filter(p => p.left >= bounds.left && p.top >= bounds.top &&
    p.left+box.width <= bounds.right && p.top+box.height <= bounds.bottom);
  // If the chart is shorter than the label, allow vertical overflow rather
  // than placing the label under the pointer. The layer never catches input.
  const nearest = (fitting.length ? fitting : candidates.slice(0,2)).sort((a,b) =>
    Math.hypot(a.left-box.left, a.top-box.top)-Math.hypot(b.left-box.left, b.top-box.top))[0];
  return {x: nearest.left-box.left, y: nearest.top-box.top};
}

function watchPlotHover(graph) {
  let frame, pointer;
  const setTranslation = (label, x, y) => {
    const value = x || y ? `${x.toFixed(2)}px ${y.toFixed(2)}px` : '';
    if (label.style.translate !== value) label.style.translate = value;
  };
  const labels = () => graph.querySelectorAll('.hoverlayer .hovertext');
  const leave = () => {
    pointer = undefined;
    cancelAnimationFrame(frame);
    labels().forEach(label => setTranslation(label,0,0));
  };
  const move = event => {
    if (event.pointerType === 'touch' || event.buttons) { leave(); return; }
    // Plotly measures SVG text during its next mousemove. Restore native
    // coordinates first, or its text shift and background disagree.
    labels().forEach(label => setTranslation(label,0,0));
    pointer = {x:event.clientX, y:event.clientY};
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      if (!pointer) return;
      const view = document.documentElement;
      const rect = graph.getBoundingClientRect();
      labels().forEach(label => {
        const current = label.getBoundingClientRect();
        const [dx,dy] = label.style.translate.split(' ').map(parseFloat);
        const left = current.left-(dx || 0), top = current.top-(dy || 0);
        const box = {left,top,right:left+current.width,bottom:top+current.height,
                     width:current.width,height:current.height};
        if (!box.width || !box.height) return;
        const bounds = {
          left:Math.max(4,rect.left),
          right:Math.min(view.clientWidth-4,rect.right),
          top:Math.max(4,rect.top),
          bottom:Math.min(view.clientHeight-4,rect.bottom),
        };
        // Keep oversized labels within the readable portion of the viewport
        // where possible instead of relying on the native left/right flip.
        if (bounds.right-bounds.left < box.width) {
          bounds.left=4; bounds.right=view.clientWidth-4;
        }
        if (bounds.bottom-bounds.top < box.height) {
          bounds.top=4; bounds.bottom=view.clientHeight-4;
        }
        const shift = hoverOffset(box,pointer,bounds);
        setTranslation(label,shift.x,shift.y);
      });
    });
  };
  graph.addEventListener('pointermove',move,{passive:true,capture:true});
  graph.addEventListener('pointerleave',leave);
  return () => {
    leave();
    graph.removeEventListener('pointermove',move,true);
    graph.removeEventListener('pointerleave',leave);
  };
}
