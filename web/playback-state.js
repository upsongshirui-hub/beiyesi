// 讲解播放状态机：idle → playing ⇄ paused → ended。
// 播放器与"视频帧渲染"共用同一套语义；页面可以监听 `narration:state` 事件做联动。
export const PLAYBACK_STATES = Object.freeze({
  IDLE: 'idle',
  PLAYING: 'playing',
  PAUSED: 'paused',
  ENDED: 'ended',
});

const clampIndex = (value, total) => {
  const max = Math.max(0, Number(total) - 1);
  const number = Number(value);
  if (!Number.isFinite(number)) return 0;
  return Math.min(max, Math.max(0, Math.trunc(number)));
};

export function createPlaybackMachine({index = 0, total = 0} = {}) {
  let state = PLAYBACK_STATES.IDLE;
  let position = clampIndex(index, total);
  let slots = Math.max(0, Number(total) || 0);
  const listeners = new Set();

  const snapshot = () => ({state, index: position, total: slots});
  const emit = () => {
    const detail = snapshot();
    for (const listener of listeners) {
      try {
        listener(detail);
      } catch (error) {
        // 订阅方异常不能打断播放
      }
    }
  };

  return {
    get state() { return state; },
    get index() { return position; },
    get total() { return slots; },
    snapshot,
    subscribe(listener) {
      if (typeof listener !== 'function') return () => {};
      listeners.add(listener);
      listener(snapshot());
      return () => listeners.delete(listener);
    },
    send(event, payload = {}) {
      const before = `${state}|${position}|${slots}`;
      switch (event) {
        case 'LOAD':
          slots = Math.max(0, Number(payload.total ?? slots) || 0);
          position = clampIndex(payload.index ?? 0, slots);
          state = PLAYBACK_STATES.IDLE;
          break;
        case 'PLAY':
          if (slots === 0) break;
          state = PLAYBACK_STATES.PLAYING;
          break;
        case 'PAUSE':
          if (state === PLAYBACK_STATES.PLAYING) state = PLAYBACK_STATES.PAUSED;
          break;
        case 'SEEK':
          position = clampIndex(payload.index ?? position, slots);
          if (state === PLAYBACK_STATES.ENDED) state = PLAYBACK_STATES.PAUSED;
          break;
        case 'NEXT':
          if (slots === 0) break;
          if (position + 1 < slots) position += 1;
          else state = PLAYBACK_STATES.ENDED;
          break;
        case 'END':
          state = PLAYBACK_STATES.ENDED;
          break;
        case 'RESET':
          state = PLAYBACK_STATES.IDLE;
          position = 0;
          slots = 0;
          break;
        default:
          break;
      }
      if (`${state}|${position}|${slots}` !== before) emit();
      return snapshot();
    },
  };
}
