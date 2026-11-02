import test from 'node:test';
import assert from 'node:assert/strict';
import {createDisclosureState} from '../../web/disclosure-state.js';

function details({key='',id='',label='说明',className='',open=false,parent=null}={}){
  const node={dataset:{disclosureKey:key},id,className,open,children:[{tagName:'SUMMARY',textContent:label}],parentElement:{closest:()=>parent}};
  return node;
}
function fixture(){
  let nodes=[];
  const root={querySelectorAll:()=>nodes};
  return {state:createDisclosureState(root),set:items=>{nodes=items;}};
}

test('count updates preserve both open and manually closed default-open disclosures',()=>{
  const f=fixture(),first=details({className:'ledger',label:'最近 1 次记录'}),batch=details({id:'batch',open:true});
  f.set([first,batch]);f.state.restore('course-a');
  first.open=true;batch.open=false;f.state.remember();
  const refreshed=details({className:'ledger',label:'最近 12 次记录'}),newBatch=details({id:'batch',open:true});
  f.set([refreshed,newBatch]);f.state.restore('course-a');
  assert.equal(refreshed.open,true);assert.equal(newBatch.open,false);
});

test('document and page scopes preserve choices independently without leaking into a new document',()=>{
  const f=fixture(),a=details({key:'suggestion'});
  f.set([a]);f.state.restore('editor/course-a');a.open=true;f.state.leave();
  const b=details({key:'suggestion'});
  f.set([b]);f.state.restore('editor/course-b');assert.equal(b.open,false);f.state.leave();
  const review=details({key:'suggestion'});
  f.set([review]);f.state.restore('review/course-a');assert.equal(review.open,false);f.state.leave();
  const returned=details({key:'suggestion'});
  f.set([returned]);f.state.restore('editor/course-a');assert.equal(returned.open,true);
});

test('stable item keys survive reorder and preserve nested sections under their own parent',()=>{
  const f=fixture(),a=details({key:'a'}),b=details({key:'b'});
  const nestedA=details({className:'technical',parent:a}),nestedB=details({className:'technical',parent:b});
  f.set([a,nestedA,b,nestedB]);f.state.restore('course');
  a.open=true;b.open=true;nestedA.open=true;f.state.remember();
  const newB=details({key:'b'}),newA=details({key:'a'});
  const newNestedB=details({className:'technical',parent:newB}),newNestedA=details({className:'technical',parent:newA});
  f.set([newB,newNestedB,newA,newNestedA]);f.state.restore('course');
  assert.equal(newA.open,true);assert.equal(newB.open,true);
  assert.equal(newNestedA.open,true);assert.equal(newNestedB.open,false);
});

test('temporarily missing sections keep choices, while unseen sections retain renderer defaults',()=>{
  const f=fixture(),a=details({id:'a'});
  f.set([a]);f.state.restore('course');a.open=true;f.state.remember();
  f.set([]);f.state.restore('course');f.state.remember();
  const returned=details({id:'a'}),newDefault=details({id:'new',open:true});
  f.set([returned,newDefault]);f.state.restore('course');
  assert.equal(returned.open,true);assert.equal(newDefault.open,true);
});
