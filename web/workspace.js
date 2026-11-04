import {initPasswordVisibility} from './password-visibility.js';
import {BRAND} from './brand.js?v=20261031-bayes-phase1';
document.title=`${BRAND.name} ${BRAND.english} · 管理控制台`;
// 这个壳层**只服务 /admin/**：教师端已经迁到 /teacher/（teacher.html + teacher.js），
// 旧的 teacher 分支既过时、又容易被 /portal-assets 静态路径直达，因此整段移除。
const portalLogin='/admin/login';
let identity,preview,memberLoadSequence=0;
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const message=document.querySelector('#message'),content=document.querySelector('#content');
const labels={admin:'管理员',teacher:'教师',student:'学生',pending:'待激活',active:'正常',disabled:'停用',new:'待创建',existing:'已存在',created:'已创建',error:'有错误',approved:'已批准',rejected:'已拒绝',cancelled:'已取消'};
function notify(text,error=false){message.textContent=text;message.className='notice'+(error?' error':'');message.scrollIntoView({block:'nearest'});}
async function api(path,{body,method='GET',key}={}){const headers={'X-Jinke-Portal':'admin'};if(body && !(body instanceof FormData))headers['Content-Type']='application/json';if(method!=='GET'){headers['X-CSRF-Token']=identity?.csrf_token||'';headers['Idempotency-Key']=key||crypto.randomUUID();}const response=await fetch('/api/v1'+path,{method,credentials:'same-origin',headers,body:body instanceof FormData?body:body?JSON.stringify(body):undefined});const result=await response.json();if(response.status===401){location.assign(portalLogin);throw new Error('登录已失效。');}if(!response.ok)throw new Error(result.message||'操作未完成，请重试。');return result;}
function modal(title,html){document.querySelector('#dialog-title').textContent=title;document.querySelector('#dialog-body').innerHTML=html;initPasswordVisibility(document.querySelector('#dialog-body'));document.querySelector('#dialog').showModal();}
document.querySelector('#dialog-close').onclick=()=>{document.querySelector('#dialog').close();document.querySelector('#dialog-body').textContent='';};
document.querySelector('#dialog').addEventListener('close',()=>{if(!document.querySelector('#dialog').open)document.querySelector('#dialog-body').textContent='';});

async function copyActivationCode(code,button,status){
  button.disabled=true;status.textContent='';
  try{
    try{
      if(!navigator.clipboard?.writeText)throw new Error('Clipboard unavailable');
      await navigator.clipboard.writeText(code);
    }catch{
      const dialog=document.querySelector('#dialog');
      if(!dialog.open||!button.isConnected)throw new Error('Dialog closed');
      const field=document.createElement('textarea');
      field.value=code;field.readOnly=true;field.setAttribute('aria-label','待复制的激活码');
      Object.assign(field.style,{position:'fixed',left:'0',top:'0',width:'1px',height:'1px',opacity:'0'});
      dialog.appendChild(field);
      try{
        field.focus({preventScroll:true});field.select();field.setSelectionRange(0,code.length);
        if(!document.execCommand('copy'))throw new Error('Copy rejected');
      }finally{field.remove();if(button.isConnected)button.focus({preventScroll:true});}
    }
    status.textContent='已复制';
  }catch{
    status.textContent='自动复制未成功，请选中上方激活码原文后复制。';
  }finally{button.disabled=false;}
}
document.querySelector('#logout').onclick=async()=>{try{await api('/auth/logout',{method:'POST',body:{}});location.assign(portalLogin);}catch(e){notify(e.message,true);}};
document.querySelector('#password-change').onclick=()=>{modal('修改密码','<form id="password-form" class="stack"><div class="password-field"><label for="current-password">当前密码</label><input id="current-password" name="current_password" type="password" autocomplete="current-password" required></div><div class="password-field"><label for="new-password">新密码</label><input id="new-password" name="new_password" type="password" autocomplete="new-password" minlength="8" maxlength="128" required></div><small>至少 8 位，包含英文字母和数字。修改后需要重新登录。</small><button type="submit">保存密码</button><p id="password-error" role="alert"></p></form>');document.querySelector('#password-form').onsubmit=async e=>{e.preventDefault();const button=e.target.querySelector('button[type="submit"]');button.disabled=true;try{await api('/auth/change-password',{method:'POST',body:Object.fromEntries(new FormData(e.target))});location.assign(portalLogin);}catch(err){document.querySelector('#password-error').textContent=err.message;button.disabled=false;}};};
async function boot(){try{identity=await api('/auth/me');if(identity.role!=='admin'){location.replace(identity.portal_path);return;}document.querySelector('#identity').textContent=identity.display_name;document.querySelector('#portal-label').textContent=labels[identity.role]+'工作台';await admin();}catch(e){notify(e.message,true);}}

async function admin(){document.querySelector('#title').textContent='为教学，准备好每个账号';document.querySelector('#subtitle').textContent='创建教师、导入学生、管理账号状态；新用户通过一次性激活码设置密码。';content.innerHTML=`<div class="grid admin-create-grid"><section class="card"><h2>创建教师账号</h2><form id="teacher-form" class="stack"><label>教师账号<input name="login_name" pattern="[A-Za-z0-9_.-]+" maxlength="64" required placeholder="例如 teacher.wang"></label><label>姓名<input name="display_name" maxlength="100" required></label><button>创建账号</button></form></section><section class="card"><h2>创建学生账号</h2><form id="student-form" class="stack"><label>学号<input name="student_number" pattern="[A-Za-z0-9_.-]{2,64}" maxlength="64" required placeholder="例如 001001"></label><label>姓名<input name="display_name" maxlength="100" required></label><button>创建学生账号</button></form><p class="aside-note">创建后仍需在账号列表中签发一次性激活码，学生不能自行注册。</p></section><section class="card"><h2>导入学生名单（Excel）</h2><p class="muted">上传 Excel 文件（.xlsx），两列：学号、姓名。学号请使用文本格式，以保留开头的 0。</p><form id="roster-form" class="stack"><label>Excel 文件<input type="file" name="file" accept=".xlsx" required></label><div class="row"><button>检查名单</button><button id="template" type="button" class="secondary">下载 Excel 模板</button></div></form><p class="aside-note">先检查预览，再确认创建账号。学生由管理员导入或审核开通；使用教师发放的有效班级码加入课堂。</p></section></div><section class="card hidden" id="preview-card"><h2>导入预览</h2><p id="preview-summary"></p><div class="scroll" id="preview-table"></div><div class="row" style="margin-top:16px"><button id="commit">确认导入有效行</button><small>错误行将跳过，已存在的账号不会被覆盖。</small></div></section><section class="card"><div class="row between"><h2>账号列表</h2><button id="refresh-members" class="secondary">刷新列表</button></div><div class="member-filters"><label>搜索<input id="member-q" maxlength="80" placeholder="姓名、账号或学号"></label><label>身份<select id="member-role"><option value="">全部身份</option><option value="teacher">教师</option><option value="student">学生</option><option value="admin">管理员</option></select></label><label>状态<select id="member-status"><option value="">全部状态</option><option value="active">正常</option><option value="pending">待激活</option><option value="disabled">停用</option></select></label><button id="member-filter" class="secondary" type="button">筛选</button></div><p id="member-summary" class="muted" role="status"></p><div class="scroll" id="members"></div></section><section class="card" id="audit-card"><div class="row between"><h2>最近操作</h2><button id="refresh-audit" class="secondary" type="button">刷新记录</button></div><div class="scroll" id="audit-logs"></div></section><section class="card" id="model-card"><div class="row between"><h2>模型服务</h2></div><div class="loading-state"><span class="loading-dot"></span>正在读取模型配置…</div></section>`;
document.querySelector('#template').onclick=async()=>{
  try{
    const response=await fetch('/api/v1/admin/student-roster-template',{credentials:'same-origin',headers:{'X-Jinke-Portal':'admin'}});
    if(!response.ok)throw new Error('模板下载失败，请重新登录后重试。');
    const url=URL.createObjectURL(await response.blob());
    const a=document.createElement('a');a.href=url;a.download='学生名单模板.xlsx';a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(error){notify(error.message,true);}
};
document.querySelector('#teacher-form').onsubmit=async e=>{e.preventDefault();const b=e.target.querySelector('button');b.disabled=true;try{await api('/admin/teachers',{method:'POST',body:Object.fromEntries(new FormData(e.target))});e.target.reset();notify('教师账号已创建。请在账号列表中签发激活码。');await loadMembers();await loadAuditLogs();}catch(err){notify(err.message,true);}finally{b.disabled=false;}};
document.querySelector('#student-form').onsubmit=async e=>{e.preventDefault();const b=e.target.querySelector('button');b.disabled=true;try{await api('/admin/students',{method:'POST',body:Object.fromEntries(new FormData(e.target))});e.target.reset();notify('学生账号已创建。请在账号列表中签发激活码。');await loadMembers();await loadAuditLogs();}catch(err){notify(err.message,true);}finally{b.disabled=false;}};
document.querySelector('#roster-form').onsubmit=async e=>{e.preventDefault();const b=e.target.querySelector('button');b.disabled=true;try{preview=await api('/student-roster-imports',{method:'POST',body:new FormData(e.target)});renderPreview();}catch(err){notify(err.message,true);}finally{b.disabled=false;}};
document.querySelector('#commit').onclick=async e=>{e.target.disabled=true;try{preview=await api('/student-roster-imports/'+preview.import_id+'/commit',{method:'POST',body:{preview_sha256:preview.preview_sha256}});renderPreview();await loadMembers();notify('名单处理完成。请为新账号签发激活码，线下交给对应学生。');}catch(err){notify(err.message,true);e.target.disabled=false;}};
document.querySelector('#refresh-members').onclick=()=>loadMembers().catch(e=>notify(e.message,true));
document.querySelector('#refresh-audit').onclick=()=>loadAuditLogs().catch(e=>notify(e.message,true));
document.querySelector('#member-filter').onclick=()=>loadMembers().catch(e=>notify(e.message,true));
document.querySelector('#member-role').onchange=()=>loadMembers().catch(e=>notify(e.message,true));
document.querySelector('#member-status').onchange=()=>loadMembers().catch(e=>notify(e.message,true));
document.querySelector('#member-q').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();loadMembers().catch(e=>notify(e.message,true));}});
await loadMembers();await loadAuditLogs();await loadModelConfig();}
function renderPreview(){document.querySelector('#preview-card').classList.remove('hidden');document.querySelector('#preview-summary').textContent=Object.entries(preview.summary).map(([s,n])=>(labels[s]||s)+' '+n+' 人').join(' · ');const errors={DUPLICATE_STUDENT_NUMBER:'本文件内学号重复',STUDENT_NUMBER_MUST_BE_TEXT:'学号必须是文本格式',INVALID_ROW:'学号或姓名格式错误',COLUMN_COUNT:'列数不正确',IDENTITY_CONFLICT:'学号与已有身份冲突',LOGIN_NAME_CONFLICT:'账号名称已被占用',ACCOUNT_DISABLED:'账号已停用'};document.querySelector('#preview-table').innerHTML=`<table><thead><tr><th>行</th><th>学号</th><th>姓名</th><th>检查结果</th></tr></thead><tbody>${preview.rows.map(r=>`<tr><td>${r.row_no}</td><td>${esc(r.student_number)}</td><td>${esc(r.display_name)}</td><td>${esc(r.error_code?(errors[r.error_code]||r.error_code):(labels[r.validation_status]||r.validation_status))}</td></tr>`).join('')}</tbody></table>`;document.querySelector('#commit').disabled=preview.status!=='preview_ready'||!(preview.summary.new||preview.summary.existing);}
async function loadMembers(){
  const sequence=++memberLoadSequence,params=new URLSearchParams();
  const q=document.querySelector('#member-q')?.value.trim()||'';
  const role=document.querySelector('#member-role')?.value||'';
  const status=document.querySelector('#member-status')?.value||'';
  if(q)params.set('q',q);if(role)params.set('role',role);if(status)params.set('status',status);
  const query=params.toString();
  const result=await api('/admin/members'+(query?'?'+query:''));
  if(sequence!==memberLoadSequence)return;
  document.querySelector('#member-summary').textContent=`共 ${result.items.length} 个账号${query?'（当前筛选）':''}`;
  const rows=result.items.map(m=>{
    const activation=m.role!=='admin'&&m.status!=='disabled'?`<button class="secondary" data-activate="${esc(m.id)}" data-name="${esc(m.display_name)}" data-login="${esc(m.login_name)}">${m.status==='active'?'重置激活码':'签发激活码'}</button>`:'';
    const toggle=m.role!=='admin'?`<button class="secondary" data-toggle="${esc(m.id)}" data-name="${esc(m.display_name)}" data-login="${esc(m.login_name)}" data-next="${m.status==='disabled'?'active':'disabled'}">${m.status==='disabled'?'启用':'停用'}</button>`:'';
    return `<tr><td>${esc(m.display_name)}</td><td>${esc(m.login_name)}</td><td>${labels[m.role]}</td><td><span class="tag">${labels[m.status]||esc(m.status)}</span></td><td><div class="row">${activation}${toggle||(!activation?'—':'')}</div></td></tr>`;
  }).join('');
  document.querySelector('#members').innerHTML=`<table><thead><tr><th>姓名</th><th>账号</th><th>身份</th><th>状态</th><th>账号操作</th></tr></thead><tbody>${rows||'<tr><td colspan="5">没有符合当前条件的账号。</td></tr>'}</tbody></table>`;
  document.querySelectorAll('[data-activate]').forEach(b=>b.onclick=()=>{
    modal('签发一次性激活码',`<p>为 ${esc(b.dataset.name)}（${esc(b.dataset.login)}）签发新码。</p><p class="muted">新码会使旧码失效，并退出该账号已有登录。请只在线下交给本人。</p><button id="issue-code">确认签发</button><p id="issue-error" role="alert"></p>`);
    document.querySelector('#issue-code').onclick=async e=>{
      const issueButton=e.currentTarget,issueError=document.querySelector('#issue-error');
      issueButton.disabled=true;
      try{
        const result=await api('/admin/members/'+b.dataset.activate+'/activation',{method:'POST',body:{}});
        if(!issueButton.isConnected||!document.querySelector('#dialog').open){
          notify('激活码已签发，但签发窗口已关闭。请重新签发后保存新码。');
          await loadMembers();return;
        }
        const code=typeof result.activation_code==='string'?result.activation_code:'';
        document.querySelector('#dialog-body').innerHTML=`<p>账号：<strong>${esc(b.dataset.login)}</strong></p><p>一次性激活码：</p><div id="activation-code" class="credential">${esc(code||'此请求已处理。如未保存，请重新签发。')}</div><div class="row" style="margin:12px 0"><button id="copy-activation-code" type="button" class="secondary"${code?'':' disabled'}>复制激活码</button><span id="copy-activation-status" class="muted" role="status" aria-live="polite"></span></div><p class="muted">有效期至 ${esc(result.expires_at?new Date(result.expires_at).toLocaleString():'—')}。此码只在本次显示。</p><p>请让本人在登录页选择“激活已有账号”，设置自己的密码。</p>`;
        const copyButton=document.querySelector('#copy-activation-code'),copyStatus=document.querySelector('#copy-activation-status');
        if(code)copyButton.onclick=()=>copyActivationCode(code,copyButton,copyStatus);
        await loadMembers();
      }catch(err){if(issueError.isConnected)issueError.textContent=err.message;else notify(err.message,true);issueButton.disabled=false;}
    };
  });
  document.querySelectorAll('[data-toggle]').forEach(b=>b.onclick=()=>{
    const disabling=b.dataset.next==='disabled';
    modal(disabling?'停用账号':'启用账号',`<p>确认${disabling?'停用':'启用'} ${esc(b.dataset.name)}（${esc(b.dataset.login)}）？</p><p class="muted">${disabling?'停用后，该账号现有会话会立即失效，不能继续登录。':'启用后，已设置密码的账号可重新登录；待激活账号仍需先激活。'}</p><button id="status-confirm">确认${disabling?'停用':'启用'}</button><p id="status-error" role="alert"></p>`);
    document.querySelector('#status-confirm').onclick=async e=>{
      e.target.disabled=true;
      try{
        const updated=await api('/admin/members/'+b.dataset.toggle+'/status',{method:'POST',body:{status:b.dataset.next}});
        document.querySelector('#dialog').close();notify(updated.status==='pending'?'账号已启用，仍需先激活。':`账号已${disabling?'停用':'启用'}。`);await loadMembers();await loadAuditLogs();
      }catch(err){document.querySelector('#status-error').textContent=err.message;e.target.disabled=false;}
    };
  });
}

async function loadAuditLogs(){
  const host=document.querySelector('#audit-logs');
  if(!host)return;
  const result=await api('/admin/audit-logs');
  const actionLabels={'auth.login':'登录','auth.logout':'退出登录','auth.activated':'账号激活','auth.password_changed':'修改密码','teacher.created':'创建教师','student.created':'创建学生','activation.issued':'签发激活码','member.status_changed':'变更账号状态','admin.initialized':'初始化管理员'};
  host.innerHTML=result.items.length?`<table><thead><tr><th>时间</th><th>操作</th><th>操作人</th><th>对象</th></tr></thead><tbody>${result.items.map(item=>`<tr><td>${esc(new Date(item.created_at).toLocaleString('zh-CN'))}</td><td>${esc(actionLabels[item.action]||item.action)}</td><td>${esc(item.actor_name||'系统')}</td><td>${esc(item.target_type)}</td></tr>`).join('')}</tbody></table>`:'<p class="muted">还没有账号或管理员操作记录。</p>';
}

async function loadModelConfig(){
  const host=document.querySelector('#model-card');
  if(!host)return;
  try{
    const config=await api('/model-config');
    const options=config.transports.map(item=>`<option value="${esc(item.value)}"${item.value===config.transport?' selected':''}>${esc(item.label)}</option>`).join('');
    host.innerHTML=`<div class="row between"><h2>模型服务</h2><span class="badge">${esc(config.transport_label)}</span></div>
      <p class="muted">平台级模型配置：保存到 <code>backend/.env</code> 并立即生效；API Key 只显示是否已设置，不回显明文。</p>
      <div class="notice${config.model_ready?'':' error'}" role="status">${config.model_ready?'模型服务已配置完整。':'模型服务尚未配置完整：填写服务地址、模型名和 API Key 后保存。'}</div>
      <form id="model-form" class="stack">
        <label>模型通道<select name="transport">${options}</select></label>
        <small class="muted">${esc(config.transport_note)}</small>
        <label>服务地址<input name="base_url" value="${esc(config.api.base_url)}" placeholder="https://dashscope.aliyuncs.com/compatible-mode/v1" required maxlength="500"></label>
        <label>模型名<input name="model" value="${esc(config.api.model)}" placeholder="例如 qwen-plus / deepseek-v4-pro" required maxlength="200"></label>
        <label>API Key<input name="api_key" type="password" autocomplete="off" placeholder="${config.api.api_key.set?('已设置 '+esc(config.api.api_key.hint)+'，留空保持不变'):'输入 API Key'}" maxlength="500"></label>
        <div class="row"><button type="submit">保存配置</button><button type="button" class="secondary" id="model-test">测试连接</button></div>
        <p id="model-result" role="status" class="muted"></p>
      </form>
      <p class="aside-note">当前通道为「${esc(config.transport_label)}」时，模型由对应运行时提供；如需直连 OpenAI 兼容端点，请把通道切到「${esc(config.transports[0].label)}」并保存。切换 DSH / 百炼 CLI 通道后建议重启平台。</p>`;
    const form=document.querySelector('#model-form');
    const result=document.querySelector('#model-result');
    form.onsubmit=async event=>{
      event.preventDefault();
      const button=form.querySelector('button[type="submit"]');
      button.disabled=true;
      try{
        const payload=Object.fromEntries(new FormData(form));
        if(!payload.api_key)delete payload.api_key;
        const saved=await api('/model-config',{method:'PUT',body:payload});
        notify(saved.restart_recommended?'模型配置已保存。当前通道需要重启平台后生效。':'模型配置已保存并生效。');
        await loadModelConfig();
      }catch(error){
        result.textContent=error.message;
        result.className='error-text';
        button.disabled=false;
      }
    };
    document.querySelector('#model-test').onclick=async event=>{
      const button=event.currentTarget;
      button.disabled=true;
      result.textContent='正在测试模型连接…';
      result.className='muted';
      try{
        const tested=await api('/model-config/test',{method:'POST',body:{}});
        result.textContent=tested.message;
        result.className=tested.ok?'notice':'muted';
      }catch(error){
        result.textContent=error.message;
        result.className='error-text';
      }finally{button.disabled=false;}
    };
  }catch(error){
    host.innerHTML=`<div class="row between"><h2>模型服务</h2></div><p class="error-text" role="alert">读取模型配置失败：${esc(error.message)}</p>`;
  }
}

boot();
