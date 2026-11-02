// Completion describes this course's current work, independently of publication.
export function courseProductionStatus(source={}){
  const latest=source.latest_generation_job;
  if(Number(source.active_task_count)>0||source.active_tasks?.length||['queued','running','finalizing'].includes(latest?.status))
    return {key:'progress',label:'制作中',kind:'progress'};
  if(['failed','cancelled','canceled','interrupted'].includes(latest?.status))
    return {key:'draft',label:latest.status==='failed'?'制作失败，待处理':'制作未完成',kind:'draft'};
  if(source.status==='resources_review_draft'||source.generation_evidence?.delivery?.status==='editable_with_suggestions')
    return {key:'draft',label:'待复核',kind:'draft'};
  if(source.status==='resources_ready')return {key:'done',label:'已完成',kind:'done'};
  if(['directory_confirmed','qmd_ready'].includes(source.status))return {key:'progress',label:'制作中',kind:'progress'};
  return {key:'draft',label:'待制作',kind:'draft'};
}

export function generationIsComplete(job={}){
  return job.status==='succeeded' && job.completion_ready!==false && !(Number(job.active_task_count)>0);
}
