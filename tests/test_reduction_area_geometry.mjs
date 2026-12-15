// Run with node tests/test_reduction_area_geometry.mjs (no npm dependencies).
import assert from 'node:assert/strict';
import {rectangleFromThree, measure, corners, handles, resize, world, cropFromPoints, canvasPoint, removePolygonPoint} from '../web/static/tensile-ra-measure.js';
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-7,`${a} != ${b}`);
const a={x:100,y:100},b={x:400,y:200},c={x:350,y:350};
const rect=rectangleFromThree(a,b,c).shape;
near(measure(rect).width,Math.sqrt(100000));near(measure(rect).thickness,Math.sqrt(25000));near(measure(rect).area,50000);
const skew={mode:'free',points:[{x:100,y:100},{x:400,y:100},{x:350,y:300},{x:100,y:300}]};
near(measure(skew).area,55000);near(measure(skew).width,275);
assert.notEqual(measure(skew).area,measure(skew).width*measure(skew).thickness);
assert.equal(measure({...skew,points:[skew.points[0],skew.points[2],skew.points[1],skew.points[3]]}),null);
const h=handles(rect,.5).find(v=>v.key==='se');
assert.ok(Math.hypot(h.x-h.anchor.x,h.y-h.anchor.y)*.5>=22);
const refined=resize(rect,'se',world(rect.w/2+10,rect.h/2+20,rect));
near(measure(refined).width,rect.w+10);near(measure(refined).thickness,rect.h+20);
near(corners(refined)[0].x,corners(rect)[0].x);near(corners(refined)[0].y,corners(rect)[0].y);
const freeRefined=resize(skew,'3',{x:120,y:310});
assert.deepEqual(freeRefined.points[3],{x:120,y:310});assert.deepEqual(skew.points[3],{x:100,y:300});
assert.equal(rectangleFromThree(a,a,b),null);
console.log('Geometry checks passed: rotated rectangle, free area, crossing rejection, offset handles and resizing.');

const polygon={mode:'polygon',points:[{x:100,y:100},{x:400,y:100},{x:400,y:200},{x:300,y:200},{x:300,y:300},{x:100,y:300}]};
near(measure(polygon).area,50000);near(measure(polygon).width,300);near(measure(polygon).thickness,200);
assert.equal(handles(polygon,1).length,6);
const triangle={mode:'polygon',points:[{x:0,y:0},{x:4,y:0},{x:2,y:3}]};near(measure(triangle).area,6);
assert.deepEqual(cropFromPoints({x:500,y:400},{x:100,y:200}),{x:100,y:200,width:400,height:200});
const crop={x:400,y:200,width:400,height:400};
assert.deepEqual(canvasPoint({x:148,y:198},.5,96,crop),{x:600,y:500});
console.log('Polygon area and crop-to-original coordinate checks passed.');

const inside=(q,p)=>{let yes=false;for(let i=0,j=p.length-1;i<p.length;j=i++)if((p[i].y>q.y)!==(p[j].y>q.y)&&q.x<(p[j].x-p[i].x)*(q.y-p[i].y)/(p[j].y-p[i].y)+p[i].x)yes=!yes;return yes;};
for(const points of [polygon.points,[...polygon.points].reverse(),[{x:0,y:0},{x:200,y:0},{x:200,y:200},{x:110,y:200},{x:110,y:50},{x:90,y:50},{x:90,y:200},{x:0,y:200}]]){
  for(const zoom of [.25,1,4])for(const h of handles({mode:'polygon',points},zoom)){
    assert.equal(inside(h,points),false,'Every polygon handle must be outside, including narrow concave notches.');
    assert.ok(Math.hypot(h.x-h.anchor.x,h.y-h.anchor.y)*zoom>=22-1e-8);
    assert.deepEqual(h.anchor,points[Number(h.key)]);
  }
}
console.log('Polygon handles stay outside clockwise, anticlockwise and concave outlines.');

const axes={mode:'axes',points:[{x:100,y:100},{x:400,y:400},{x:200,y:100},{x:200,y:400}]};
near(measure(axes).width,Math.sqrt(180000));near(measure(axes).thickness,300);assert.equal(measure(axes).area,null);
assert.deepEqual(measure({...axes,points:[...axes.points.slice(2),...axes.points.slice(0,2)]}),measure(axes));
assert.equal(measure({...axes,points:[axes.points[0],axes.points[0],...axes.points.slice(2)]}),null);
for(const h of handles(axes,.5)){near(Math.hypot(h.x-h.anchor.x,h.y-h.anchor.y)*.5,22);assert.deepEqual(h.anchor,axes.points[Number(h.key)]);}
const axesRefined=resize(axes,'2',{x:250,y:110});assert.deepEqual(axesRefined.points[2],{x:250,y:110});assert.deepEqual(axesRefined.points[0],axes.points[0]);
console.log('Independent calibration axes: crossing lines, inferred sizes, endpoint handles and refinement passed.');

const sharedCorner={mode:'axes',points:[{x:100,y:100},{x:700,y:100},{x:700,y:100},{x:700,y:420}]};
assert.deepEqual(measure(sharedCorner),{width:600,thickness:320,area:null});
assert.deepEqual(handles(sharedCorner,1)[1].anchor,handles(sharedCorner,1)[2].anchor);
console.log('Calibration axes may share a corner.');

const originalPolygon=structuredClone(polygon);
const simpler=removePolygonPoint(polygon,3);
assert.equal(simpler.points.length,5);assert.ok(measure(simpler).area>0);
assert.deepEqual(polygon,originalPolygon,'Removing a point must preserve the undo shape.');
assert.equal(removePolygonPoint(triangle,1),null,'A polygon must retain three corners.');
assert.equal(removePolygonPoint(skew,1),null,'Free quadrilateral mode is unchanged.');
assert.equal(removePolygonPoint(polygon,-1),null);
assert.equal(removePolygonPoint(polygon,99),null);
console.log('Polygon vertex removal preserves valid geometry, minimum corners and undo history.');
