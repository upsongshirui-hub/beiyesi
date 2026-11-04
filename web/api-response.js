const failure=(message,status,code,details=null,requestId=null)=>Object.assign(new Error(message),{status,code,details,requestId});

export function portalHeaders(source,page=globalThis.location){
  const headers=new Headers(source);
  const path=page?.pathname||'';
  let portal=path==='/admin'||path.startsWith('/admin/')?'admin':
    path==='/teacher'||path.startsWith('/teacher/')?'teacher':
    path==='/student'||path.startsWith('/student/')||path==='/portal-assets/published-lesson.html'?'student':null;
  if(path==='/login'){
    // The role tabs can change without navigation; their live value wins here.
    const selected=headers.get('X-Jinke-Portal');
    portal=['teacher','student'].includes(selected)?selected:
      new URLSearchParams(page.search||'').get('portal')==='teacher'?'teacher':'student';
  }
  if(portal)headers.set('X-Jinke-Portal',portal);
  return headers;
}

export async function requestJson(url,options={}){
  let response;
  try{response=await fetch(url,{...options,headers:portalHeaders(options.headers)});}
  catch(error){
    if(options.signal?.aborted||['AbortError','TimeoutError'].includes(error.name))throw error;
    throw failure('连接已中断，请确认平台已启动后重试。',0,'NETWORK_ERROR');
  }
  const requestId=response.headers.get('X-Request-ID');
  let data;
  try{data=await response.json();}
  catch{
    if(response.status===401)throw failure('登录已失效，请重新登录。',401,'AUTH_REQUIRED',null,requestId);
    throw failure(response.status>=500?'服务暂时出现问题，请稍后重试。':'服务返回内容异常，请重新加载页面。',
      response.status,response.status>=500?'SERVICE_ERROR':'INVALID_RESPONSE',null,requestId);
  }
  if(!response.ok){
    const message=typeof data?.message==='string'?data.message:
      response.status===401?'登录已失效，请重新登录。':
      response.status===403?'当前账号没有此操作权限。':
      response.status===404?'请求的内容不存在，请返回列表确认。':
      response.status===429?'请求过于频繁，请稍后重试。':
      response.status>=500?'服务暂时出现问题，请稍后重试。':'操作未完成，请重试。';
    throw failure(message,response.status,data?.code,data?.details,data?.request_id||requestId);
  }
  return data;
}
