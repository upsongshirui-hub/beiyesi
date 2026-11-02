import {readFileSync, existsSync} from 'node:fs';
import {basename, join, resolve} from 'node:path';

export function selectRuntime(request, routing) {
  if (routing?.version !== 1 || routing?.enabled !== true || !Array.isArray(routing.legacy_jobs)) return 'legacy';
  try {
    const workspace = resolve(request.workspace);
    const file = join(workspace, 'job.json');
    if (!existsSync(file)) return 'legacy'; // Protocol fixtures and manually replayed jobs stay compatible.
    const job = JSON.parse(readFileSync(file, 'utf8'));
    if (!/^wa_[a-f0-9]{32}$/.test(job.job_id) || job.job_id !== basename(workspace)) return 'legacy';
    return routing.legacy_jobs.includes(job.job_id) ? 'legacy' : 'efficient';
  } catch {return 'legacy';}
}
