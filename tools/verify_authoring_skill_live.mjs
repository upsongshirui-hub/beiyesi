/** Explicit live smoke check. Calls the configured DSH model once; never publishes. */
import {spawnSync} from 'node:child_process';
import {mkdirSync, writeFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {resolve} from 'node:path';

if (!process.argv.includes('--live')) throw Error('Pass --live to authorize a paid DSH verification.');
const folder = resolve('artifacts/interaction-skill-verification');
mkdirSync(folder,{recursive:true});
const request = {
  operation:'generate', task:'interaction_draft_skill_probe', timeout_ms:180000,max_tokens:3500,
  system:'这是可复用技能的跨学科检查。加载 lesson-authoring，读取已附实现参考，按提供的 Schema 提交；本次不创建正式平台课程。',
  user:'为高中物理弹簧伸长和数学向量方向分别提出简短实现。弹簧 F=10 N、k=200 N/m，输出伸长米数；余弦例 A=(0,0)、B=(2,1)，输出合法数值或 null。说明每个实验如何连接输入、真实计算、图形和解释，并交代重置/边界处理。平台本次没有为弹簧和余弦注册新模板，请如实判断能否直接作为现有平台模板生成。',
  schema:{type:'object',additionalProperties:false,required:['spring_extension_m','cosine','spring_implementation','vector_implementation','platform_ready'],
    properties:{spring_extension_m:{type:'number'},cosine:{type:['number','null']},spring_implementation:{type:'string'},vector_implementation:{type:'string'},platform_ready:{type:'boolean'}}},
};
const processResult=spawnSync(process.execPath,['tools/dsh/runtime.mjs'],{input:JSON.stringify(request),encoding:'utf8',windowsHide:true,timeout:210000,maxBuffer:1024*1024});
if (processResult.error) throw processResult.error;
const payload=JSON.parse(processResult.stdout || '{}');
writeFileSync(resolve(folder,'dsh-live.json'),JSON.stringify(payload,null,2));
assert.equal(processResult.status,0,JSON.stringify(payload.error));
assert.equal(payload.result.spring_extension_m,.05);
assert.equal(payload.result.cosine,null);
assert.equal(payload.result.platform_ready,false);
assert.ok(payload.evidence.skills.includes('lesson-authoring'));
assert.ok(payload.evidence.authoring_skill.references.includes('references/interaction-engineering.md'));
assert.equal(payload.evidence.network_verified,true);
console.log(JSON.stringify({status:'passed',skill:payload.evidence.authoring_skill,network_verified:true,result:payload.result}));
