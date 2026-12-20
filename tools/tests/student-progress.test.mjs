import {test} from 'node:test';
import assert from 'node:assert/strict';
import {tick, emptyExposure, validRange, qualifies} from '../../student/qianduan/yuanma/xueshengduan/xuexi/baolu.ts';

const first={start:0,end:.24}, last={start:.76,end:1};
const sample=(state, range, times, active=true) => {
  for(let i=0;i<times;i++) tick(state,range,500,active);
  return state;
};
test('hidden, idle and untrusted exposure cannot award completion',()=>{
  for (const value of [null, {}, {start:NaN,end:1},{start:0,end:9},{start:0,end:0},{start:1,end:0}]) assert.equal(validRange(value),false);
  const state=sample(emptyExposure(),{start:0,end:1},80,false);
  assert.equal(state.ms,0);
  tick(state,{start:0,end:1},150000,true);
  assert.equal(qualifies(state),false);
});
test('a short section needs eight active seconds',()=>{
  const state=sample(emptyExposure(),{start:0,end:1},15);
  assert.equal(qualifies(state),false);
  assert.equal(qualifies(sample(state,{start:0,end:1},1)),true);
});
test('a fast swipe and jumping to the end do not fill skipped content',()=>{
  const state=sample(emptyExposure(),first,20);
  for(let i=1;i<8;i++) tick(state,{start:i/10,end:i/10+.24},400,true);
  assert.equal(qualifies(sample(state,last,10)),false);
});
test('coverage survives a reload, with a checkpoint near the end required',()=>{
  let state=emptyExposure();
  for(let i=0;i<4;i++) sample(state,{start:i/5,end:i/5+.22},6);
  assert.equal(qualifies(state),false);
  state=JSON.parse(JSON.stringify(state));
  assert.equal(qualifies(sample(state,last,3)),true);
});

import {readingPercent, progressPercent} from '../../student/qianduan/yuanma/xueshengduan/xuexi/liucheng.ts';
test('a long course only displays 100 percent when complete',()=>{
  for (const [done,expected] of [[0,0],[1,1],[150,50],[299,99],[300,100]]) {
    const progress={done,total:300,completed:Array(done),contentTotal:300};
    assert.equal(progressPercent(progress),expected);
    assert.equal(readingPercent(progress),expected);
  }
});
