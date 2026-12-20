import {readFileSync, existsSync} from 'node:fs';
import {basename, isAbsolute, join, resolve} from 'node:path';

const IDENTITY_FIELDS = ['protocol_version', 'job_id', 'execution_profile'];

export function selectRuntime(request, routing) {
  // Database-backed jobs have no job.json. Their identity and profile come
  // directly from the trusted backend request, never from optional sidecars.
  if (request && IDENTITY_FIELDS.some(name => Object.hasOwn(request, name))) {
    if (request.protocol_version !== 2 || typeof request.job_id !== 'string'
        || !/^wa_[a-f0-9]{32}$/.test(request.job_id)
        || typeof request.workspace !== 'string' || !isAbsolute(request.workspace)
        || basename(resolve(request.workspace)) !== request.job_id
        || request.execution_profile !== 'efficient-v1') {
      throw Object.assign(Error('Invalid Word runtime identity or profile'), {code: 'WORD_RUNTIME_REQUEST_INVALID'});
    }
    return 'efficient';
  }
  // Requests without explicit identity retain the original compatibility path.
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
