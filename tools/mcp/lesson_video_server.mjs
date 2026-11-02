/** Local narrated-video composition, dispatched by DSH. No new paid media call. */
import {execFile} from 'node:child_process';
import {existsSync,writeFileSync} from 'node:fs';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {StdioServerTransport} from '@modelcontextprotocol/sdk/server/stdio.js';
import {z} from 'zod';
import {registerTool} from './tool_gate.mjs';
import {renderFailure} from './render_error.mjs';
const ROOT=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const local=join(ROOT,'.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
const python=process.env.JINKE_VIDEO_PYTHON||(existsSync(local)?local:'python');
const DEFAULT_TIMEOUT=900_000;
const server=new McpServer({name:'jinke-lesson-video',version:'1.1.0'});
registerTool(server,'render_lesson_video',{
  title:'合成带讲解的教学视频',description:'复用已配音讲稿，以课件分镜画面和同步字幕生成带音轨的 MP4。超时由任务剩余时间决定，已生成分段会保留以便续跑。',
  inputSchema:{manifest_path:z.string().min(1),
    timeout_ms:z.number().int().min(30_000).max(3_600_000).optional().describe('本次渲染的超时（毫秒）；缺省 15 分钟')},
},async({manifest_path,timeout_ms})=>{
  const timeout=Math.min(3_600_000,Math.max(30_000,Number(timeout_ms)||DEFAULT_TIMEOUT));
  const result=await new Promise((resolveCall,reject)=>execFile(python,['-X','utf8','-B',join(ROOT,'tools/render_teaching_video.py'),'--manifest',manifest_path],
    {cwd:ROOT,timeout,windowsHide:true,maxBuffer:1024*1024},(error,stdout,stderr)=>{
      if(error){
        try{writeFileSync(join(dirname(resolve(manifest_path)),'render-error.log'),`${error.message}\n${stderr||''}`,{encoding:'utf8',mode:0o600});}catch{}
        return reject(renderFailure(error,stderr));
      }
      try{resolveCall(JSON.parse(stdout.trim()));}catch{reject(new Error('教学视频工具未返回有效结果'));}
    }));
  return {structuredContent:result,content:[{type:'text',text:JSON.stringify(result)}]};
});
await server.connect(new StdioServerTransport());
