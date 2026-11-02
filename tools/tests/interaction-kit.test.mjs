import test from 'node:test';
import assert from 'node:assert/strict';
import {computeDemand, cosineResult, tfidf, resetState, coordinateMapper} from '../dsh/skills/lesson-authoring/assets/interaction-kit.mjs';

test('demand uses price as the independent variable and revenue has the expected peak', () => {
  assert.equal(computeDemand({price:35}).quantity, 71);
  assert.equal(computeDemand({price:35}).revenue, 2485);
  const peak = 120 / 2 / 1.4;
  assert.ok(computeDemand({price:peak}).revenue > computeDemand({price:peak+5}).revenue);
  assert.equal(computeDemand({price:150}).revenue, 0);
  assert.equal(computeDemand({price:0}).quantity,120);
  for (const slope of [0,-1,NaN]) assert.throws(() => computeDemand({price:2,slope}),RangeError);
});

test('cosine handles perpendicular, parallel, opposite and undefined directions', () => {
  const a = {x:1,y:0};
  assert.equal(cosineResult(a,{x:0,y:2}).angle,90);
  assert.equal(cosineResult(a,{x:-1,y:0}).cosine,-1);
  assert.equal(cosineResult(a,{x:2,y:0}).cosine,1);
  assert.equal(cosineResult(a,{x:0,y:0}).valid,false);
  assert.equal(cosineResult(a,{x:NaN,y:0}).valid,false);
});

test('matrix recomputes df and formula under smoothing, with no stale empty-document values', () => {
  const corpus = ['a a b','b c',''];
  const smooth = tfidf(corpus), plain = tfidf(corpus,false);
  assert.equal(smooth.documents,2);
  assert.ok(Math.abs(smooth.cells[0][0].value - 2/3*(Math.log(3/2)+1)) < 1e-10);
  assert.equal(plain.cells[1][0].value,0);
  assert.equal(plain.cells[1][0].trace[1],'IDF = ln(2/2) = 0.0000');
  assert.deepEqual(tfidf(['',' ']).cells,[]);
  assert.equal(tfidf(['x x','x']).cells[0][0].value,1);
});

test('nested reset does not mutate defaults; data coordinates round trip', () => {
  const defaults={a:{x:2,y:3}}, current={a:{x:99},step:8};
  resetState(defaults,current); current.a.x=7;
  assert.equal(defaults.a.x,2); assert.equal(current.step,undefined);
  const map=coordinateMapper({}, {x0:20,y0:40,width:300,height:150,xmin:-5,xmax:5,ymin:-10,ymax:10});
  assert.deepEqual(map.data(map.x(3),map.y(-2)),{x:3,y:-2});
});
