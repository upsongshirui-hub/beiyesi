import {initPasswordVisibility} from './password-visibility.js';
import {requestJson} from './api-response.js';
import {BRAND} from './brand.js?v=20261222-zsboxue';

document.querySelector('.auth-footer').textContent=`${BRAND.name} ${BRAND.english} · ${BRAND.tagline}`;

function safeBackTarget(raw){
  if(!raw)return '';
  try{
    const url=new URL(raw,location.origin);
    if(url.origin!==location.origin)return '';
    const p=url.pathname;
    if(p==='/login'||p==='/admin/login'||p.startsWith('/student')||p.startsWith('/teacher')||p.startsWith('/admin'))return '';
    return url.pathname+url.search+url.hash;
  }catch{return '';}
}
const backLink=document.querySelector('#auth-back');
if(backLink){
  const backLabel=document.querySelector('#auth-back-label');
  const referrerTarget=safeBackTarget(document.referrer);
  const hasReferrer=Boolean(referrerTarget);
  const backTarget=referrerTarget||'/home';
  backLink.href=backTarget;
  if(!hasReferrer){
    if(backLabel)backLabel.textContent='返回首页';
    backLink.setAttribute('aria-label','返回首页');
  }
  backLink.addEventListener('click',event=>{
    event.preventDefault();
    if(hasReferrer&&window.history.length>1)window.history.back();
    else location.assign(backTarget);
  });
}

const form=document.querySelector('#login-form');
const hidePasswords=initPasswordVisibility(form);
const adminLogin=location.pathname==='/admin/login';
const query=new URLSearchParams(location.search);
function safeNextTarget(raw){
  if(!raw)return '';
  try{
    const url=new URL(raw,location.origin);
    if(url.origin!==location.origin)return '';
    if(!['/','/home','/classrooms','/assignments','/team'].includes(url.pathname))return '';
    return url.pathname+url.search+url.hash;
  }catch{return '';}
}
const nextTarget=adminLogin?'':safeNextTarget(query.get('next'));
let role=adminLogin?'admin':(query.get('portal')==='teacher'?'teacher':'student');
let mode=adminLogin?'login':(query.get('mode')==='activate'?'activate':'login');
let busy=false, sending=false, challenge=null, resendAt=0;
const message=document.querySelector('#message');
const codeButton=document.querySelector('#send-code');
const phonePattern=/^(?:\+86)?1[3-9]\d{9}$/;
const normalizedPhone=()=>form.elements.login_name.value.trim().replace(/^\+86/,'');

function show(text,error=false){message.textContent=text;message.className='notice'+(error?' error':'');}
function clearChallenge(){challenge=null;form.elements.code.value='';document.querySelector('#development-code').textContent='';document.querySelector('#development-code').classList.add('hidden');document.querySelector('#code-hint').textContent='';}
function refreshButtons(){
  const remaining=Math.max(0,Math.ceil((resendAt-Date.now())/1000));
  codeButton.textContent=sending?'正在获取…':remaining?remaining+' 秒后重试':'获取验证码';
  codeButton.disabled=busy||sending||remaining>0;
  document.querySelector('#submit').disabled=busy||sending;
  document.querySelectorAll('[data-role],#toggle,#activate-toggle,#forgot').forEach(button=>button.disabled=busy||sending);
  for(const input of form.querySelectorAll('input'))input.disabled=busy||sending;
  form.elements.code.disabled=busy||sending||mode!=='register';
}
function render(){
  const registering=mode==='register', activating=mode==='activate';
  document.querySelector('#role-tabs').classList.toggle('hidden',adminLogin);
  document.querySelectorAll('[data-role]').forEach(button=>{const active=button.dataset.role===role;button.classList.toggle('active',active);button.setAttribute('aria-pressed',String(active));button.textContent=(button.dataset.role==='teacher'?'教师':'学生')+(registering?'注册':'登录');});
  document.querySelector('#heading').textContent=adminLogin?'平台管理':registering?(role==='teacher'?'开启你的教学旅程':'开启你的学习旅程'):activating?'激活已有账号':role==='teacher'?'欢迎回来，老师':'欢迎回来，同学';
  document.querySelector('#description').textContent=adminLogin?'使用已有管理员账号登录。':registering?(role==='teacher'?'注册教师账号，创建班级，邀请学生加入。':'注册学生账号，用老师发放的课程／班级码加入课堂。'):activating?'输入原平台账号与激活码，设置自己的密码。':'使用手机号和密码，进入你的'+(role==='teacher'?'教学空间。':'学习空间。');
  document.querySelector('#name-field').classList.toggle('hidden',!registering);
  form.elements.display_name.required=registering;
  document.querySelector('#activation-field').classList.toggle('hidden',!activating);
  form.elements.activation_code.required=activating;
  document.querySelector('#code-field').classList.toggle('hidden',!registering);
  form.elements.code.required=registering;
  document.querySelector('#password-help').classList.toggle('hidden',mode==='login');
  form.elements.password.autocomplete=mode==='login'?'current-password':'new-password';
  form.elements.password.minLength=mode==='login'?1:8;
  form.elements.password.placeholder=mode==='login'?'请输入密码':'设置密码，至少 8 位字母和数字';
  document.querySelector('#password-label').textContent=mode==='login'?'密码':'设置密码';
  document.querySelector('#account-label').textContent=adminLogin||activating?'平台账号':'手机号';
  form.elements.login_name.placeholder=registering?'请输入 11 位手机号':adminLogin||activating?'请输入平台账号':'请输入手机号或已有平台账号';
  form.elements.login_name.inputMode=registering?'tel':'text';
  document.querySelector('#submit').textContent=registering?'注册并登录':activating?'激活账号':'登录';
  document.querySelector('#switch-text').textContent=mode==='login'?'还没有账号？':'已有账号？';
  document.querySelector('#toggle').textContent=mode==='login'?'立即注册':'返回登录';
  document.querySelector('#switch-prompt').classList.toggle('hidden',adminLogin);
  document.querySelector('#forgot').classList.toggle('hidden',mode!=='login');
  document.querySelector('#legacy-help').classList.toggle('hidden',adminLogin||mode!=='login');
  document.querySelector('#registration-note').textContent=adminLogin?'管理入口独立于师生登录，原有管理员账号继续有效。':registering?'请选择实际使用的身份。同一手机号对应一个账号，学生与教师进入各自空间。':'学生登录后可用老师发放的课程／班级码直接加入课堂。';
  hidePasswords();refreshButtons();
}
function switchMode(next){if(busy||sending)return;mode=next;message.classList.add('hidden');form.elements.password.value='';clearChallenge();render();}
document.querySelectorAll('[data-role]').forEach(button=>button.addEventListener('click',()=>{if(busy||sending)return;role=button.dataset.role;clearChallenge();message.classList.add('hidden');render();}));
const registrationDialog=document.querySelector('#registration-dialog');
async function registrationAvailable(){
  try{return (await request('registration-config')).enabled===true;}
  catch{return false;}
}
document.querySelector('#toggle').onclick=async()=>{
  if(mode!=='login'){switchMode('login');return;}
  const enabled=await registrationAvailable();
  if(busy||sending||mode!=='login')return;
  if(enabled){switchMode('register');return;}
  if(registrationDialog&&!registrationDialog.open)registrationDialog.showModal();
};
document.querySelector('#registration-close').onclick=()=>registrationDialog.close();
document.querySelector('#registration-activate').onclick=()=>{registrationDialog.close();switchMode('activate');};
registrationDialog.addEventListener('click',event=>{
  if(event.target!==registrationDialog)return;
  const box=registrationDialog.getBoundingClientRect();
  if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)registrationDialog.close();
});
document.querySelector('#activate-toggle').onclick=()=>switchMode('activate');
document.querySelector('#forgot').onclick=()=>show('请联系平台负责人协助重置密码。已有账号收到新的激活码后，可通过“激活已有账号”重新设置密码。');
form.elements.login_name.addEventListener('input',()=>{if(challenge&&normalizedPhone()!==challenge.phone)clearChallenge();});

async function request(path,body){
  return requestJson('/api/v1/auth/'+path,{method:body?'POST':'GET',credentials:'same-origin',headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});
}
codeButton.onclick=async()=>{
  if(busy||sending||Date.now()<resendAt)return;
  const phone=form.elements.login_name.value.trim();
  if(!phonePattern.test(phone)){show('请输入有效的 11 位中国大陆手机号。',true);form.elements.login_name.focus();return;}
  sending=true;refreshButtons();message.classList.add('hidden');
  try{
    const config=await request('registration-config');
    if(!config.enabled)throw new Error('手机号注册服务暂未开放，请联系平台负责人。已有账号仍可登录。');
    const result=await request('registration-code',{phone,role});
    clearChallenge();challenge={id:result.challenge_id,phone:normalizedPhone(),role,expiresAt:Date.now()+result.expires_in*1000};
    resendAt=Date.now()+result.resend_after*1000;
    document.querySelector('#code-hint').textContent='验证码 '+Math.ceil(result.expires_in/60)+' 分钟内有效。';
    if(result.development_code){const notice=document.querySelector('#development-code');notice.textContent='本机调试验证码：'+result.development_code+'（未发送短信）';notice.classList.remove('hidden');}
    else show('验证码已发送，请查收短信。');
  }catch(error){show(error.message,true);}finally{sending=false;refreshButtons();if(challenge)form.elements.code.focus();}
};
form.onsubmit=async event=>{
  event.preventDefault();if(busy||sending)return;
  const loginName=form.elements.login_name.value.trim(),password=form.elements.password.value;
  if(mode!=='login'&&(!/[A-Za-z]/.test(password)||!/[0-9]/.test(password))){show('密码须为 8–128 位，并包含英文字母和数字。',true);return;}
  if(mode==='register'){
    if(!phonePattern.test(loginName)){show('请输入有效的 11 位中国大陆手机号。',true);return;}
    if(!form.elements.display_name.value.trim()){show('请输入你的姓名。',true);return;}
    if(!challenge||challenge.phone!==normalizedPhone()||challenge.role!==role){show('请先获取当前手机号的验证码。',true);return;}
    if(Date.now()>=challenge.expiresAt){show('验证码已过期，请重新获取。',true);return;}
  }
  const body=mode==='register'?{phone:loginName,role,display_name:form.elements.display_name.value.trim(),password,challenge_id:challenge.id,code:form.elements.code.value.trim()}:mode==='activate'?{login_name:loginName,activation_code:form.elements.activation_code.value.trim(),password}:{login_name:loginName,password,requested_portal:role};
  const submittedMode=mode;busy=true;hidePasswords();refreshButtons();message.classList.add('hidden');
  try{
    const result=await request(submittedMode==='register'?'register':submittedMode==='activate'?'activate':'login',body);
    if(submittedMode==='activate'){mode='login';form.elements.activation_code.value='';form.elements.password.value='';render();show('账号已激活，请使用刚设置的密码登录。');}
    // Older installations cached /student/ before its entry document revalidated.
    // A fresh document URL after login also leaves any stale module graph behind.
    else location.assign(nextTarget||({teacher:'/teacher/#dashboard',student:'/student/?_app_reload='+Date.now(),admin:'/admin/'})[result.role]||'/login');
  }catch(error){show(error.message,true);}finally{busy=false;refreshButtons();}
};
setInterval(refreshButtons,1000);
render();
if(!adminLogin&&query.get('mode')==='register'){
  registrationAvailable().then(enabled=>{if(enabled&&mode==='login')switchMode('register');});
}

