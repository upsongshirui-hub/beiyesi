import {spawn} from 'node:child_process';

export async function killProcessTree(child, graceMs = 1000) {
  if (!child?.pid) return;
  if (process.platform === 'win32') {
    if (child.exitCode !== null || child.signalCode !== null) return;
    await new Promise(done => {
      const killer=spawn('taskkill',['/PID',String(child.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});
      killer.once('error',done);killer.once('exit',done);
    });
    return;
  }
  try {process.kill(-child.pid,'SIGTERM');} catch {try {child.kill('SIGTERM');} catch {}}
  await new Promise(done=>setTimeout(done,graceMs));
  // A group leader may have exited while descendants still hold the pipes or
  // ignore TERM. Group lifetime cannot be inferred from the leader's exit code.
  try {process.kill(-child.pid,'SIGKILL');} catch {}
}
