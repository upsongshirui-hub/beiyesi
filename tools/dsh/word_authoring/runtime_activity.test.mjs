import test from 'node:test';
import assert from 'node:assert/strict';
import {createRuntimeActivity} from './runtime_activity.mjs';

test('progress activity follows actual protocol events without retaining model text or tool arguments', () => {
  let time = 1000;
  const activity = createRuntimeActivity('', 'making', 'session-1', {now: () => time, write: false});
  assert.equal(activity.snapshot().network_verified, false);
  activity.update('initialized', '已初始化');
  time = 2000;
  const response = {type: 'assistant/message', seq: 1, data: {message: {source: {kind: 'model'}, content: [{text: 'private model content'}]}}};
  activity.event(response);
  activity.event(response);
  assert.equal(activity.snapshot().model_response_count, 1);
  assert.equal(activity.snapshot().network_verified, true);
  activity.event({type: 'tool/call', seq: 2, data: {name: 'word-authoring__run_python', callId: 'call-1', arguments: {secret: 'private argument'}}});
  assert.match(activity.snapshot().label, /运行实验/);
  activity.event({type: 'tool/result', seq: 3, data: {message: {content: [{type: 'tool-result', callId: 'call-1', isError: true}]}}});
  assert.equal(activity.snapshot().action, 'tool_failed');
  assert.equal(activity.snapshot().tool_completed_count, 1);
  assert.doesNotMatch(JSON.stringify(activity.snapshot()), /private|secret|arguments|content/);
  const before = activity.snapshot().last_activity_at;
  time = 3000;
  activity.event({type: 'session/title', data: {title: 'cosmetic change'}});
  assert.equal(activity.snapshot().last_activity_at, before, 'cosmetic events are not work heartbeats');
});

test('only genuine activity extends idle budget, and it never extends the hard limit', () => {
  let time = 0;
  const activity = createRuntimeActivity('', 'making', 'session-2', {now: () => time, write: false});
  time = 900;
  activity.event({type: 'step/start', data: {}});
  time = 1700;
  assert.equal(activity.timeoutReason(3000, 1000), null);
  time = 1900;
  assert.equal(activity.timeoutReason(3000, 1000), 'idle');
  activity.event({type: 'step/start', data: {}});
  time = 2800;
  activity.event({type: 'step/start', data: {}});
  time = 3000;
  assert.equal(activity.timeoutReason(3000, 1000), 'hard');
});
