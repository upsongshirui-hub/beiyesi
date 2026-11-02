/** Read-only diagnostics. Never prints credentials or their hashes. */
import {readFileSync,existsSync,mkdirSync,writeFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {homedir} from 'node:os';
import yaml from 'js-yaml';
const home=process.env.JINKE_DSH_CONFIG_HOME||process.env.DSH_HOME||join(homedir(),'.dsh');
const read=path=>existsSync(path)?yaml.load(readFileSync(path,'utf8'))||{}:{};
const settings=read(join(home,'settings.yaml')),credentials=read(join(home,'.credentials.yaml'));
const refs=credentials.refs||credentials;
const envFile=Object.fromEntries(readFileSync('backend/.env','utf8').split(String.fromCharCode(10)).filter(line=>line.trim()&&!line.trim().startsWith('#')&&line.includes('=')).map(line=>{
  const index=line.indexOf('=');let value=line.slice(index+1).trim();
  if([34,39].includes(value.charCodeAt(0))&&value.at(-1)===value[0])value=value.slice(1,-1);
  return [line.slice(0,index).trim(),value];
}));
const effective={...envFile,...process.env};
const provider=effective.JINKE_DSH_PROVIDER||settings['agent-default-model']?.provider||'deepseek-official';
const connection=provider==='deepseek-official'?settings['llm-deepseek']||{}:settings['llm-pi-ai']?.providers?.[provider]||{};
const keyRef=connection.apiKeyEnv||(provider==='deepseek-official'?'DEEPSEEK_API_KEY':'');
const environmentKey=effective[keyRef]?.trim(),storedKey=refs[keyRef]?.trim();
const base=effective.JINKE_DSH_BASE_URL||connection.baseURL||(provider==='deepseek-official'?'https://api.deepseek.com':'');
const report={checked_at:new Date().toISOString(),provider,model:effective.JINKE_DSH_MODEL||settings['agent-default-model']?.model,
  config_home:home,base_url:base,key_reference:keyRef,credential_source:environmentKey?'launch_environment':storedKey?'dsh_credentials_file':'missing',
  shell_key_present:Boolean(process.env[keyRef]),platform_env_key_present:Boolean(envFile[keyRef]),stored_key_present:Boolean(storedKey),
  environment_matches_stored:environmentKey&&storedKey?environmentKey===storedKey:null,
  platform_key_matches_bailian:envFile[keyRef]&&envFile.DASHSCOPE_API_KEY?envFile[keyRef]===envFile.DASHSCOPE_API_KEY:null};
if(process.argv.includes('--balance')){
  if(new URL(base).origin!=='https://api.deepseek.com')throw Error('Balance diagnostics only support the configured official DeepSeek endpoint');
  const candidates=[['effective',environmentKey||storedKey]];
  if(storedKey&&environmentKey&&storedKey!==environmentKey)candidates.push(['stored',storedKey]);
  report.balances=[];
  for(const [source,key] of candidates){
    if(!key)continue;
    try{
      const response=await fetch('https://api.deepseek.com/user/balance',{headers:{Authorization:'Bearer '+key},redirect:'error',signal:AbortSignal.timeout(15000)});
      const result=await response.json();
      report.balances.push({source,status:response.status,is_available:result.is_available,
        balances:result.balance_infos?.map(row=>({currency:row.currency,total_balance:row.total_balance})),error_code:result.error?.code});
    }catch(error){report.balances.push({source,network_error:error.cause?.code||error.name});}
  }
}
const dir=resolve('artifacts/dsh-connection-check');mkdirSync(dir,{recursive:true});
writeFileSync(join(dir,'report.json'),JSON.stringify(report,null,2));
console.log(JSON.stringify(report,null,2));
