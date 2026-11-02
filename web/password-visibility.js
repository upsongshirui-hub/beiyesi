const eyeIcon='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>';
const hiddenEyeIcon='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m3 3 18 18M10.6 5.1A12 12 0 0 1 12 5c6.5 0 10 7 10 7a19 19 0 0 1-3.1 4.1M6.1 6.1A20 20 0 0 0 2 12s3.5 7 10 7a12 12 0 0 0 5.9-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>';

export function initPasswordVisibility(root){
  const resets=[];
  root.querySelectorAll('input[type="password"]').forEach(input=>{
    if(input.closest('.password-control'))return;
    const wrapper=document.createElement('span');
    wrapper.className='password-control';
    input.before(wrapper);
    wrapper.append(input);
    const button=document.createElement('button');
    button.type='button';
    button.className='password-visibility';
    if(input.id)button.setAttribute('aria-controls',input.id);
    function setVisible(visible){
      input.type=visible?'text':'password';
      const label=input.labels?.[0]?.textContent.trim()||'密码';
      const action=(visible?'隐藏':'显示')+label;
      button.setAttribute('aria-label',action);
      button.title=action;
      button.innerHTML=visible?hiddenEyeIcon:eyeIcon;
    }
    button.addEventListener('click',()=>setVisible(input.type==='password'));
    wrapper.append(button);
    const reset=()=>setVisible(false);
    resets.push(reset);
    reset();
  });
  return ()=>resets.forEach(reset=>reset());
}
