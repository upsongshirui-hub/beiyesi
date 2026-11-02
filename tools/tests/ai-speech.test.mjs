import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../../student/qianduan/package.json', import.meta.url));
const ts = require('typescript');
const sourceRoot = new URL('../../student/qianduan/yuanma/', import.meta.url);

function loadModule(path, dependencies = {}) {
  const source = readFileSync(new URL(path, sourceRoot), 'utf8');
  const output = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const module = { exports: {} };
  new Function('require', 'module', 'exports', output)(name => {
    assert.ok(name in dependencies, `unexpected dependency: ${name}`);
    return dependencies[name];
  }, module, module.exports);
  return module.exports;
}

const flush = async () => { for (let i = 0; i < 4; i++) await new Promise(resolve => setImmediate(resolve)); };

function transport() {
  const requests = [];
  const apiResponse = (path, options) => new Promise((resolve, reject) => {
    const request = { path, body: JSON.parse(options.body), signal: options.signal,
      complete: () => resolve(new Response(new Blob(['test-audio'], { type: 'audio/mpeg' }))) };
    requests.push(request);
    options.signal.addEventListener('abort', () => reject(options.signal.reason), { once: true });
  });
  const { serverSpeech } = loadModule('ai_zhujiao/jiekou.ts', {
    '@/gongxiang/jiekou/qingqiu': { apiResponse },
  });
  return { requests, serverSpeech };
}

function voiceCoordinator() {
  let current;
  let owner = null;
  const subscribers = new Set();
  const clips = [];
  const update = next => { owner = next; for (const callback of [...subscribers]) callback({ owner }); };
  const playTutorVoice = options => {
    current?.();
    const controller = new AbortController();
    let stopped = false;
    let audio;
    const stop = () => {
      if (stopped) return;
      stopped = true;
      controller.abort();
      audio?.release?.();
      if (current === stop) { current = undefined; update(null); }
    };
    current = stop;
    update(options.owner);
    void Promise.resolve().then(async () => {
      if (stopped) return;
      if (options.provider) audio = await options.provider.synthesize({ text: options.text, rate: options.rate, character: options.character }, controller.signal);
      if (stopped) { audio?.release?.(); return; }
      clips.push({ text: options.text, owner: options.owner, get stopped() { return stopped; },
        end: () => { if (!stopped) { stop(); options.onEnd?.(); } } });
    }).catch(() => { if (!stopped) { stop(); options.onError?.(); } });
    return stop;
  };
  return { clips, playTutorVoice, get owner() { return owner; },
    useTutorVoice: { subscribe: callback => { subscribers.add(callback); return () => subscribers.delete(callback); } } };
}

function engine() {
  const network = transport();
  const voice = voiceCoordinator();
  const { createSpeaker, readingSegments } = loadModule('ai_zhujiao/langdian.ts', {
    '@/zhujiao/yuyin_jiekou': loadModule('zhujiao/yuyin_jiekou.ts'),
    '@/zhujiao/yuyin': voice,
    './jiekou': network,
  });
  const prefs = { speech: 'aliyun', rate: 1, subtitles: true, autoRead: false };
  return { ...network, voice, readingSegments, speaker: createSpeaker(prefs, 'female'), createSpeaker, prefs };
}

test('speech cache deduplicates prefetch and playback, and replays without another TTS request', async () => {
  const { serverSpeech, requests } = transport();
  const provider = serverSpeech('aliyun');
  const input = { text: '同一段课件重读。', rate: 1, character: 'female' };
  provider.prefetch(input);
  const first = provider.synthesize(input, new AbortController().signal);
  assert.equal(requests.length, 1);
  assert.equal(requests[0].body.provider, 'aliyun');
  requests[0].complete();
  const audio = await first;
  audio.release();
  const replay = await provider.synthesize(input, new AbortController().signal);
  assert.equal(requests.length, 1);
  assert.notEqual(replay.url, audio.url);
  replay.release();
});

test('stop aborts synthesis and unused prefetch, while cancelled requests can be retried', async () => {
  const { serverSpeech, requests } = transport();
  const provider = serverSpeech('aliyun');
  const input = { text: '等待合成的段落。', rate: 1 };
  const control = new AbortController();
  const pending = provider.synthesize(input, control.signal);
  control.abort();
  await assert.rejects(pending, { name: 'AbortError' });
  assert.equal(requests[0].signal.aborted, true);
  provider.prefetch({ text: '未使用的下一句。', rate: 1 });
  provider.cancelPending();
  assert.equal(requests[1].signal.aborted, true);
  const retry = provider.synthesize(input, new AbortController().signal);
  requests[2].complete();
  (await retry).release();
});

test('first short sentence is requested before lookahead; next paragraph is warm when playback reaches it', async () => {
  const { speaker, readingSegments, requests, voice } = engine();
  const text = '先理解当前问题。' + '这一段逐步解释参数与误差的关系，帮助学生理解实验结果。'.repeat(5);
  const next = '接下来我们比较不同参数下的结果。';
  const chunks = readingSegments(text);
  assert.ok(chunks[0].length <= 48);
  assert.equal(chunks.join(''), text);
  speaker.speak(text, { owner: 'lesson', nextText: next,
    onEnd: () => speaker.speak(next, { owner: 'lesson' }) });
  await flush();
  assert.equal(requests.length, 1, 'lookahead must not race the first sentence');
  assert.equal(requests[0].body.text, chunks[0]);
  for (let index = 0; index < chunks.length; index++) {
    requests[index].complete();
    await flush();
    assert.equal(voice.clips[index].text, chunks[index]);
    assert.equal(requests[index + 1].body.text, chunks[index + 1] || next);
    if (index === chunks.length - 1) { requests[index + 1].complete(); await flush(); }
    voice.clips[index].end();
    await flush();
  }
  assert.equal(voice.clips.at(-1).text, next);
  assert.equal(requests.length, chunks.length + 1, 'next paragraph reuses its prefetched audio');
  speaker.stop();
});

test('pause and replay use cached first audio; an old stop cannot silence the new owner', async () => {
  const { speaker, requests, voice, createSpeaker, prefs } = engine();
  const stopOld = speaker.speak('暂停后需要重读的首句。', { owner: 'lesson' });
  await flush();
  requests[0].complete(); await flush();
  stopOld();
  speaker.speak('暂停后需要重读的首句。', { owner: 'lesson' });
  await flush();
  assert.equal(requests.length, 1);
  assert.equal(voice.clips.length, 2);
  const other = createSpeaker(prefs, 'female');
  other.speak('这是助教回答。', { owner: 'answer' });
  await flush();
  requests[1].complete(); await flush();
  stopOld(); speaker.stop();
  assert.equal(voice.owner, 'answer');
  assert.equal(voice.clips.at(-1).stopped, false);
  other.stop();
});

test('switching paragraph cancels irrelevant pending lookahead and keeps the selected voice', async () => {
  const { speaker, requests } = engine();
  speaker.speak('第一段。', { owner: 'lesson', nextText: '原来的下一段。' });
  await flush(); requests[0].complete(); await flush();
  assert.equal(requests.length, 2);
  speaker.speak('学生跳到另一节。', { owner: 'lesson' });
  await flush();
  assert.equal(requests[1].signal.aborted, true);
  assert.equal(requests[2].body.provider, 'aliyun');
  assert.equal(requests[2].body.character, 'female');
  speaker.stop();
  assert.equal(requests[2].signal.aborted, true);
});

test('a completed paragraph stop handle does not abort the next paragraph', async () => {
  const { speaker, requests, voice } = engine();
  const previous = speaker.speak('已读完的第一段。', { owner: 'lesson', nextText: '还在准备的第二段。',
    onEnd: () => speaker.speak('还在准备的第二段。', { owner: 'lesson' }) });
  await flush(); requests[0].complete(); await flush();
  voice.clips[0].end(); await flush();
  previous();
  assert.equal(requests.length, 2);
  assert.equal(requests[1].signal.aborted, false);
  requests[1].complete(); await flush();
  assert.equal(voice.clips.at(-1).text, '还在准备的第二段。');
  speaker.stop();
});
