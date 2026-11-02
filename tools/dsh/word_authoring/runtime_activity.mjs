import {writeFileSync, renameSync, unlinkSync} from 'node:fs';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';

const TOOL_LABELS = {list_files: '查看已有成果', read_text: '读取教材与制作资料', read_docx: '提取 Word 教材',
  view_image: '查看教材图片', inspect_image: '检查图片与公式', write_text: '写入教学内容与程序',
  run_python: '生成文档或运行实验', install_python_packages: '准备实验依赖', fetch_asset: '下载网页配套资源',
  check_site: '实测网页与交互', render_docx: '渲染 Word 教案', submit_result: '提交阶段成果',
  set_work_plan: '确定制作工作清单', report_progress: '更新制作说明'};

export function createRuntimeActivity(workspace, stage, sessionId, {now = Date.now, write = true} = {}) {
  const started = now();
  let last = started;
  const state = {version: 1, stage, session_id: sessionId, action: 'initializing', label: '正在初始化 DSH 制作环境',
    started_at: new Date(started).toISOString(), last_activity_at: new Date(started).toISOString(),
    model_response_count: 0, tool_call_count: 0, tool_completed_count: 0, network_verified: false};
  const calls = new Map(), seen = new Set();
  function persist() {
    if (!write) return;
    const temporary = join(workspace, 'runtime-status.' + randomUUID() + '.tmp');
    try {writeFileSync(temporary, JSON.stringify(state)); renameSync(temporary, join(workspace, 'runtime-status.json'));}
    catch {try {unlinkSync(temporary);} catch {} /* Status reporting must not abort generation. */}
  }
  function update(action, label) {
    last = now();
    Object.assign(state, {action, label, last_activity_at: new Date(last).toISOString()});
    persist();
  }
  function event(event) {
    if (!event || typeof event.type !== 'string') return;
    const identity = Number.isInteger(event.seq) ? `${event.type}:${event.seq}` : null;
    if (identity && seen.has(identity)) return;
    if (identity) seen.add(identity);
    const data = event.data || {};
    if (event.type === 'step/start') update('model_working', 'DSH 正在处理下一步制作任务');
    if (event.type === 'assistant/message' && data.message?.source?.kind === 'model') {
      state.model_response_count++;
      state.network_verified = true;
      update('model_response', '已收到模型响应，正在执行制作安排');
    }
    if (event.type === 'tool/call') {
      const name = String(data.name || data.call?.name || '').split('__').pop();
      calls.set(data.callId || data.call?.id, name);
      state.tool_call_count++;
      update('tool_running', '正在' + (TOOL_LABELS[name] || '执行制作工具'));
    }
    if (event.type === 'tool/result') {
      const block = data.message?.content?.find(value => value.type === 'tool-result');
      const name = calls.get(block?.callId) || '';
      state.tool_completed_count++;
      update(block?.isError ? 'tool_failed' : 'tool_completed',
        (block?.isError ? '工具返回问题，等待 DSH 处理：' : '已完成：') + (TOOL_LABELS[name] || '本次工具操作'));
    }
    if (event.type === 'turn/end') {
      state.terminal = data.reason?.kind || 'error';
      update('stage_ended', data.reason?.kind === 'completed' ? 'DSH 已提交本阶段结果' : 'DSH 本阶段已停止');
    }
  }
  persist();
  return {event, update, snapshot: () => ({...state}),
    timeoutReason(hardMs, idleMs) {
      const current = now();
      if (current - started >= hardMs) return 'hard';
      if (current - last >= idleMs) return 'idle';
      return null;
    }};
}
