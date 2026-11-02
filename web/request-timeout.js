export const READ_TIMEOUT_MS=20000;
export const WRITE_TIMEOUT_MS=120000;

function timeoutError(message,code){
  const error=new Error(message);
  error.code=code;
  return error;
}

// 通用超时：任何请求都必须能中止（问题清单 P0-16）。
// 历史缺陷：只有 GET 套了超时，POST/PUT 在后端卡住时按钮会被 pendingActions 永久锁死。
export async function withTimeout(operation,{timeoutMs=WRITE_TIMEOUT_MS,message,code='REQUEST_TIMEOUT'}={}){
  const controller=new AbortController();
  let timer;
  const deadline=new Promise((resolve,reject)=>{
    timer=setTimeout(()=>{
      const error=timeoutError(message||`请求超时（${Math.round(timeoutMs/1000)} 秒），请重试。`,code);
      reject(error);
      controller.abort(error);
    },timeoutMs);
  });
  try{
    return await Promise.race([Promise.resolve().then(()=>operation(controller.signal)),deadline]);
  }finally{
    clearTimeout(timer);
  }
}

// Bound the whole read, including response.json(), so a stalled response body
// cannot keep the generation polling lock held after fetch resolves.
export async function withReadTimeout(operation,{timeoutMs=READ_TIMEOUT_MS}={}){
  return withTimeout(operation,{
    timeoutMs,
    message:'读取请求超时，尚未获取最新状态。请刷新重试；后台已提交的任务不会因此停止。',
    code:'REQUEST_TIMEOUT'
  });
}
