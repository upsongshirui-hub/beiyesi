/** Keep a useful local failure cause while excluding credentials and service URLs. */
export function renderFailure(error, stderr) {
  const lines=String(stderr||'').trim().split(/\r?\n/);
  const reason=[...lines].reverse().find(line=>/(?:Error|Exception|error|failed|denied|不存在)/.test(line))||error.message||'工具未完成';
  const safe=String(reason).replace(/sk-[a-z0-9_-]+|bearer\s+\S+/gi,'[已隐藏凭据]')
    .replace(/((?:api[_-]?key|token|secret|password)\s*[:=]\s*)[^\s,;]+/gi,'$1[已隐藏]')
    .replace(/https?:\/\/\S+/g,'[服务地址]').slice(0,450);
  const code=error.killed?'VIDEO_RENDER_TIMEOUT':/PermissionError|WinError 32|temporarily unavailable|EACCES|EPERM/.test(reason)?'VIDEO_RENDER_IO':'VIDEO_RENDER_FAILED';
  return Object.assign(new Error(`教学视频合成失败：${safe}；已完成画面和配音已保留`),{code});
}
