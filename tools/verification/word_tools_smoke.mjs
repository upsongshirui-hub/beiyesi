/** Real MCP tools on a synthetic job. No DSH/model/voice calls. */
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve,join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {cleanEnvironment} from '../dsh/word_authoring/workspace.mjs';
import {helperRuntimeEnvironment} from '../dsh/word_authoring/platform_runtime.mjs';

const root=fileURLToPath(new URL('../../',import.meta.url));
const workspace=resolve(process.argv[2]);
const client=new Client({name:'bayes-local-acceptance',version:'1.0.0'});
const transport=new StdioClientTransport({command:process.execPath,args:[join(root,'tools/dsh/word_server_efficient.mjs')],
  cwd:workspace,stderr:'pipe',env:cleanEnvironment({...helperRuntimeEnvironment(),
    ...(process.env.JINKE_WORD_PYTHON?{JINKE_WORD_PYTHON:process.env.JINKE_WORD_PYTHON}:{}),
    JINKE_WORD_WORKSPACE:workspace,JINKE_WORD_STAGE:'making',JINKE_WORD_RUN_ID:'synthetic-acceptance',
    JINKE_WORD_CACHE_DIR:workspace+'.shared-cache',JINKE_WORD_RESULT:join(workspace,'result.json')})});
const report={paid_provider_called:false,synthetic_job:true,tools:{}};
let helperDiagnostics='';
transport.stderr?.on('data',chunk=>{helperDiagnostics=(helperDiagnostics+String(chunk)).slice(-16000);});
async function call(name,args){
  const output=await client.callTool({name,arguments:args},undefined,{timeout:400000});
  if(output.isError)throw Error(output.content?.find(c=>c.type==='text')?.text||name+' failed');
  const data=output.structuredContent||JSON.parse(output.content.find(c=>c.type==='text').text);
  report.tools[name]=data;
  return data;
}
try{
  await client.connect(transport);
  const extract=await call('read_docx',{path:'input/source.docx'});
  if(!extract.evidence_path)throw Error('No source extraction evidence');
  const render=await call('render_docx',{path:'output/lesson.docx'});
  if(!render.exported||!render.page_render?.rendered||render.page_render.pages.length!==2)throw Error('Actual two-page rendering failed');
  const renderedEvidence=JSON.parse(readFileSync(join(workspace,render.evidence_path),'utf8'));
  const renderedText=renderedEvidence.page_render.pages.map(p=>p.text||'').join('').normalize('NFKC').replace(/\s/g,'');
  if(!renderedText.includes('a+b')||!renderedText.includes('c')||!renderedText.includes('平方和'))throw Error('DOCX formula or Chinese text disappeared in rendered PDF');
  report.formula_and_chinese_text_retained=true;
  const lab=await call('run_python',{path:'output/labs/squares.py'});
  if(lab.exit_code!==0||!lab.stdout.includes('30'))throw Error('Actual lab did not run');
  const site=await call('check_site',{entry:'index.html',steps:[
    {action:'click',selector:'#run'},
    {action:'wait_for',selector:'#result[data-ready="true"]',timeout_ms:60000},
    {action:'evaluate',value:'() => document.querySelector("#result").textContent',expect:'Python result: 30'},
    {action:'screenshot'}]});
  if(!site.passed)throw Error('Browser/Pyodide scenario failed');
  // Read the full saved tool report too; concise responses are not the evidence.
  const full=JSON.parse(readFileSync(join(workspace,site.evidence_path),'utf8'));
  if(full.blocked_external.length||full.failed_requests.length)throw Error('Offline browser fetched external resources');
  report.passed=true;
}catch(error){report.passed=false;report.error=String(error.message);process.exitCode=1;}
finally{
  await client.close();
  writeFileSync(join(workspace,'mcp-report.json'),JSON.stringify(report,null,2));
  writeFileSync(join(workspace,'mcp-helper.log'),helperDiagnostics);
  process.stdout.write(JSON.stringify({passed:report.passed,report:join(workspace,'mcp-report.json'),error:report.error})+'\n');
}
