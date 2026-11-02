import test from 'node:test';
import assert from 'node:assert/strict';
import {courseProductionStatus,generationIsComplete} from '../../web/course-status.js';

test('existing resources and publication never override active work',()=>{
  for(const status of ['resources_ready','resources_review_draft','qmd_ready']){
    assert.equal(courseProductionStatus({status,publication:{status:'published'},active_task_count:2}).key,'progress');
    assert.equal(courseProductionStatus({status,latest_generation_job:{status:'running'}}).key,'progress');
  }
});
test('review drafts, failures and cancellations are not completed lessons',()=>{
  assert.equal(courseProductionStatus({status:'resources_review_draft'}).label,'待复核');
  for(const status of ['failed','cancelled','interrupted'])assert.notEqual(courseProductionStatus({status:'resources_ready',latest_generation_job:{status}}).key,'done');
  assert.equal(courseProductionStatus({status:'resources_ready',latest_generation_job:{status:'succeeded'},active_task_count:0}).key,'done');
});
test('completion waits for related work, not just a successful parent result',()=>{
  assert(!generationIsComplete({status:'running',progress:100}));
  assert(!generationIsComplete({status:'succeeded',active_task_count:1}));
  assert(!generationIsComplete({status:'succeeded',completion_ready:false}));
  assert(generationIsComplete({status:'succeeded',completion_ready:true,active_task_count:0}));
});
