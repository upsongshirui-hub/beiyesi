import test from 'node:test';
import assert from 'node:assert/strict';
import {createPlaybackMachine, PLAYBACK_STATES} from '../../web/playback-state.js';

test('播放状态机：加载、播放、暂停的合法流转', () => {
  const machine = createPlaybackMachine({total: 3});
  assert.equal(machine.state, PLAYBACK_STATES.IDLE);
  machine.send('PLAY');
  assert.equal(machine.state, PLAYBACK_STATES.PLAYING);
  machine.send('PAUSE');
  assert.equal(machine.state, PLAYBACK_STATES.PAUSED);
  machine.send('PLAY');
  assert.equal(machine.state, PLAYBACK_STATES.PLAYING);
});

test('空队列不能进入播放态', () => {
  const machine = createPlaybackMachine({total: 0});
  machine.send('PLAY');
  assert.equal(machine.state, PLAYBACK_STATES.IDLE);
});

test('SEEK 夹取范围，ENDED 后回看恢复暂停态', () => {
  const machine = createPlaybackMachine({total: 4});
  machine.send('SEEK', {index: 10});
  assert.equal(machine.index, 3);
  machine.send('SEEK', {index: -5});
  assert.equal(machine.index, 0);
  machine.send('END');
  assert.equal(machine.state, PLAYBACK_STATES.ENDED);
  machine.send('SEEK', {index: 1});
  assert.equal(machine.state, PLAYBACK_STATES.PAUSED);
  assert.equal(machine.index, 1);
});

test('NEXT 到最后一句进入 ENDED', () => {
  const machine = createPlaybackMachine({total: 2});
  machine.send('NEXT');
  assert.equal(machine.index, 1);
  assert.equal(machine.state, PLAYBACK_STATES.IDLE);
  machine.send('NEXT');
  assert.equal(machine.state, PLAYBACK_STATES.ENDED);
});

test('订阅收到快照，取消订阅后不再收到', () => {
  const machine = createPlaybackMachine({total: 2});
  const seen = [];
  const unsubscribe = machine.subscribe(detail => seen.push(detail));
  assert.deepEqual(seen[0], {state: 'idle', index: 0, total: 2});
  machine.send('PLAY');
  assert.deepEqual(seen.at(-1), {state: 'playing', index: 0, total: 2});
  unsubscribe();
  machine.send('PAUSE');
  assert.equal(seen.length, 2);
});

test('RESET 回到初始态', () => {
  const machine = createPlaybackMachine({total: 3, index: 2});
  machine.send('PLAY');
  machine.send('RESET');
  assert.deepEqual(machine.snapshot(), {state: 'idle', index: 0, total: 0});
});
