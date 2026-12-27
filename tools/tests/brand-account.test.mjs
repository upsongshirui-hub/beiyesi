import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';
import vm from 'node:vm';

const loginHtml=readFileSync(new URL('../../web/login.html',import.meta.url),'utf8');
const loginJs=readFileSync(new URL('../../web/login.js',import.meta.url),'utf8');
const workspaceJs=readFileSync(new URL('../../web/workspace.js',import.meta.url),'utf8');
const brand=readFileSync(new URL('../../web/brand.svg',import.meta.url),'utf8');

test('Brand and SVG mark are user-facing while internal identifiers remain compatible',()=>{
  assert.match(loginHtml,/智商博学 SMART BUSINESS · 登录/);
  assert.match(loginHtml,/portal-assets\/brand\.svg/);
  assert.match(brand,/β与打开的书/);
  assert.match(brand,/#2b5a4a/i);
  assert.doesNotMatch(loginHtml,/津课 JINKE|贝叶斯/);
});

test('registration uses server enabled state and falls closed to administrator guidance',()=>{
  assert.match(loginHtml,/id="registration-dialog"/);
  assert.match(loginHtml,/暂未接入验证码注册服务/);
  assert.match(loginJs,/registrationDialog\.showModal\(\)/);
  assert.match(loginJs,/query\.get\('mode'\)==='activate'/);
  assert.match(loginJs,/request\('registration-config'\)\)\.enabled===true/);
  assert.match(loginJs,/catch\{return false;\}/);
  assert.match(loginJs,/if\(enabled\)\{switchMode\('register'\);return;\}/);
});

test('admin account UI exposes search filters and status actions',()=>{
  assert.match(workspaceJs,/member-q/);
  assert.match(workspaceJs,/member-role/);
  assert.match(workspaceJs,/member-status/);
  assert.match(workspaceJs,/\/status'/);
  assert.match(workspaceJs,/待激活账号仍需先激活/);
  assert.match(workspaceJs,/m\.status\s*===\s*'disabled'\s*\?\s*'active'\s*:\s*'disabled'/);
  assert.doesNotMatch(workspaceJs,/m\.status\s*!==\s*'pending'/);
});

test('admin can create one student and import only an Excel roster',()=>{
  assert.match(workspaceJs,/id="student-form"/);
  assert.match(workspaceJs,/\/admin\/students/);
  assert.match(workspaceJs,/name="student_number"/);
  assert.match(workspaceJs,/accept="\.xlsx"/);
  assert.match(workspaceJs,/下载 Excel 模板/);
  assert.match(workspaceJs,/admin\/student-roster-template/);
});

test('the teacher celadon theme remains intact and added account styles stay scoped',()=>{
  const css=readFileSync(new URL('../../web/theme-jinke.css',import.meta.url),'utf8');
  const tokens=css.match(/:root\{([\s\S]*?)\}/)[1];
  for(const [name,value] of Object.entries({deep:'#2b5a4a',green:'#37715d',ink:'#24302a',paper:'#f6f7f2',muted:'#5f6f64',line:'#e2e8de',sage:'#edf1ea','brand-soft':'#e7f1ec'})){
    assert.match(tokens,new RegExp(`--${name}:\\s*${value}\\b`));
  }
  const additions=css.split('/* 43.')[1];
  assert(additions,'account controls have a bounded CSS section');
  assert.doesNotMatch(additions,/(?:^|\})\s*(?:body|a|button|input|textarea|select|:root)\b/m);
  assert.match(additions,/\.auth-page \.registration-dialog/);
  assert.match(additions,/\.admin-page \.member-filters/);
});

test('every module ancestor refreshes its changed renderer imports from HTML entries',()=>{
  const version='20261031-bayes-phase1';
  const brandVersion='20261222-zsboxue';
  const agentVersion='20261222-agent-label';
  const narrationAgentVersion='20261222-narration-agent';
  const lightbulbVersion='20261223-narration-lightbulb';
  const topbarVersion='20261223-student-topbar';
  const labVersion='20261223-jupyter-lab';
  const labVersion2='20261223-jupyter-lab2';
  const labVersion3='20261223-jupyter-lab3';
  const mergedVersion='20261224-merged';
  const videoIconsVersion='20261224-video-opt2';
  const versions={'brand.js':brandVersion,'narration-player.js':videoIconsVersion,'admin-feedback.js':brandVersion,'login.js':'20261222-zsboxue2','workspace.js':mergedVersion,'teacher.js':videoIconsVersion,'course-flow.js':videoIconsVersion,'review-feedback.js':agentVersion,'word-authoring.js':narrationAgentVersion,'published-lesson.js':videoIconsVersion,'student-word-course-preview.js':videoIconsVersion,'narration-studio.js':videoIconsVersion,'video-studio.js':narrationAgentVersion,'word-course-preview.js':videoIconsVersion,'learning-analytics.js':labVersion3,'work-review.js':topbarVersion,'lesson-preview.js':videoIconsVersion,'jupyter-kernel.js':labVersion2,'jupyter-lab.js':labVersion3};
  const changed=new Set(['brand.js','admin-feedback.js','lesson-preview.js','narration-player.js','login.js','teacher.js','workspace.js','word-authoring.js','review-feedback.js','course-flow.js','narration-studio.js','video-studio.js','word-course-preview.js','student-word-course-preview.js','published-lesson.js','learning-analytics.js','work-review.js','jupyter-kernel.js','jupyter-lab.js']);
  const directory=new URL('../../web/',import.meta.url);
  const modules=new Map(readdirSync(directory).filter(name=>name.endsWith('.js')).map(name=>[name,readFileSync(new URL(name,directory),'utf8')]));
  const imports=source=>[...source.matchAll(/(?:from\s*|import\s*)['"]\.\/([^'"?]+)(\?[^'"]*)?['"]/g)];
  let grew=true;
  while(grew){grew=false;for(const [name,source] of modules){if(!changed.has(name)&&imports(source).some(match=>changed.has(match[1]))){changed.add(name);grew=true;}}}
  for(const [name,source] of modules){for(const match of imports(source)){if(changed.has(match[1]))assert.equal(match[2],`?v=${versions[match[1]]||version}`,`${name} → ${match[1]}`);}}
  for(const name of ['login.html','workspace.html','teacher.html','published-lesson.html']){
    const html=readFileSync(new URL(name,directory),'utf8');
    assert.match(html,new RegExp(`theme-jinke\\.css\\?v=${name==='login.html'?'20261203-login-back':name==='teacher.html'?'20261218-assessment-analytics':version}`));
    for(const match of html.matchAll(/src="\/portal-assets\/([^"?]+)(\?[^"']*)?"/g)){if(changed.has(match[1]))assert.equal(match[2],`?v=${versions[match[1]]||version}`,name);}
  }
});

test('teacher glass stays exclusive to teacher.html, loads last and keeps unique profile anchors',()=>{
  const directory=new URL('../../web/',import.meta.url);
  const pages=readdirSync(directory).filter(name=>name.endsWith('.html'));
  const withGlass=pages.filter(name=>readFileSync(new URL(name,directory),'utf8').includes('teacher-glass.css'));
  assert.deepEqual(withGlass,['teacher.html'],'teacher-glass.css is linked only by the teacher entry');
  for(const name of ['login.html','workspace.html','published-lesson.html']){
    const html=readFileSync(new URL(name,directory),'utf8');
    assert.doesNotMatch(html,/teacher-glass\.css/,`${name} must not link the teacher glass layer`);
  }
  const teacherHtml=readFileSync(new URL('teacher.html',directory),'utf8');
  const styles=[...teacherHtml.matchAll(/<link[^>]*rel="stylesheet"[^>]*>/g)].map(match=>match[0]);
  const versioned=styles.filter(tag=>/href="[^"]*\?v=/.test(tag));
  assert.ok(versioned.length>=2);
  assert.match(versioned.at(-1),/href="\/portal-assets\/teacher-glass\.css\?v=20261224-danger-btn"/);
  assert.match(teacherHtml,/href="\/portal-assets\/work-review\.css\?v=20261224-danger-btn"/);
  assert.equal(styles.at(-1),versioned.at(-1),'teacher-glass.css must remain the final stylesheet');
  const wrCss=readFileSync(new URL('../../web/work-review.css',import.meta.url),'utf8');
  assert.match(wrCss,/\.btn\.danger\{[^}]*color:#fff/, 'work-review.css danger button must keep readable white text');
  const tgCss=readFileSync(new URL('../../web/teacher-glass.css',import.meta.url),'utf8');
  assert.match(tgCss,/\.btn\.danger[\s\S]{0,160}color:#fff/, 'teacher-glass.css must style .btn.danger with readable white text');
  assert.doesNotMatch(teacherHtml,/id="help-button"/,'sidebar help button must stay removed');
  assert.doesNotMatch(teacherHtml,/class="page-footer"|让知识被理解/,'bottom page-footer captions must stay removed');
  for(const id of ['profile-button','profile-avatar','profile-name']){
    assert.equal((teacherHtml.match(new RegExp(`id="${id}"`,'g'))||[]).length,1,`#${id} must be unique in teacher.html`);
  }
});

test('teacher glass ships opaque fallbacks before its backdrop-filter enhancement',()=>{
  const css=readFileSync(new URL('../../web/teacher-glass.css',import.meta.url),'utf8');
  const marker='@supports (backdrop-filter: blur(1px)){';
  const at=css.indexOf(marker);
  assert.ok(at>0,'progressive glass enhancement must be guarded by @supports');
  const before=css.slice(0,at);
  assert.doesNotMatch(before,/-?backdrop-filter\s*:\s*blur/,'base rules must stay readable without filter support');
  const supportsEnd=css.indexOf('\n}\n',at);
  assert.ok(supportsEnd>at);
  const enhanced=css.slice(at,supportsEnd);
  for(const selector of ['> .sidebar','.main-wrap > .topbar','#page-content','.tg-chart-tip']){
    assert.ok(enhanced.includes(selector),`enhanced glass must cover ${selector}`);
  }
  assert.ok((enhanced.match(/(?:^|[;\s])backdrop-filter\s*:\s*blur/g)||[]).length>=4);
  const reduced=css.indexOf('@media (prefers-reduced-transparency:reduce)');
  assert.ok(reduced>supportsEnd,'reduced-transparency rules must follow the enhancement');
  assert.match(css.slice(reduced),/backdrop-filter:none/);
});

test('embedded offline renderer retains brand labels without an unresolved brand-module import',()=>{
  const files=['lesson-python.js','lesson-interactions.js','narration-player.js','lesson-preview.js'];
  const source=files.map(name=>readFileSync(new URL('../../web/'+name,import.meta.url),'utf8')).join('\n')
    .split('\n').filter(line=>!line.startsWith('import ')).join('\n').replaceAll('export function ','function ');
  const lesson=vm.runInNewContext(source+'\nrenderLessonPreview({chapterTitle:"合成课件",blocks:[],resources:[]})');
  assert.match(lesson,/<div class="lesson-brand">智商博学/);
  const narration=vm.runInNewContext(source+'\nrenderNarrationPlayer({narration:{scenes:[{title:"合成讲解",sentences:[]}]}})');
  assert.match(narration,/智商博学 · 智慧讲解/);
});

test('teacher workspace renames work review entry and heading to 作业审核智能体',()=>{
  const teacherJs=readFileSync(new URL('../../web/teacher.js',import.meta.url),'utf8');
  const workReviewJs=readFileSync(new URL('../../web/work-review.js',import.meta.url),'utf8');
  assert.match(teacherJs,/works:\['作业审核智能体','check'\]/);
  assert.match(workReviewJs,/pageHead\('STUDENT WORKS', '作业审核智能体'/);
  assert.doesNotMatch(workReviewJs,/pageHead\('STUDENT WORKS', '作品审核'/);
});

test('narration slide renderer replaces all platform emoji icons with inline SVGs and keeps all layout elements',()=>{
  const playerSrc=readFileSync(new URL('../../web/narration-player.js',import.meta.url),'utf8')
    .split('\n').filter(line=>!line.startsWith('import ')).join('\n').replaceAll('export function ','function ');
  const narCss=readFileSync(new URL('../../web/narration.css',import.meta.url),'utf8');
  assert.doesNotMatch(narCss,/content:\s*['"](?:✅|➜)['"]/,'narration.css must use SVG data URIs instead of raw emoji/dingbat glyphs');
  assert.match(narCss,/\.nar-r-cards:has\(>\s*:nth-child\(4\)\)/,'4+ card grids should wrap to 2 columns instead of cramped columns');
  assert.match(narCss,/\.nar-token\s*>\s*span:not\(\.nar-latex\)/,'token subtitle rule must not shrink LaTeX spans');
  const allIcons=['📈','📉','📊','🔍','💡','⚠️','⚠','✅','❌','🧮','📐','🎯','🔁','⏱️','⏱','📦','🛒','🏪','💰','🧪','📚','🧠','❓','🔗','🌊','🎲','🧩','📏','🗂️','🗂','👩‍🏫','✨'];
  const scenes=[
    {id:'s1',title:'图标验证',layout:'points',elements:allIcons.map((icon,i)=>({id:`c_${i}`,kind:'card',label:`卡片${i}`,text:'说明',icon})),sentences:[{id:'u1',caption:'测试'}]},
    {id:'s2',title:'公式与行元素',layout:'compare',elements:[
      {id:'f1',kind:'formula',label:'总收入',detail:'价格乘销量',latex:'TR=P\\times Q',icon:'💰'},
      {id:'t1',kind:'token',latex:'|E_d|>1',label:'富有弹性',detail:'涨价反而降收益'},
      {id:'r1',kind:'row',label:'涨价前',text:'20元 × 100杯 = 2000元'},
      {id:'n1',kind:'note',text:'💡 内联图标测试',icon:'⚠️'},
    ],sentences:[{id:'u2',caption:'测试2'}]},
    {id:'s3',title:'柱状图配公式',layout:'chart',elements:[
      {id:'f2',kind:'formula',label:'弹性公式',latex:'|E_d|=2'},
      {id:'b1',kind:'bar',label:'富有弹性',value:1760,unit:'元'},
      {id:'b2',kind:'bar',label:'缺乏弹性',value:2112,unit:'元'},
    ],sentences:[{id:'u3',caption:'测试3'}]},
  ];
  const html=vm.runInNewContext(playerSrc+'\nrenderNarrationPlayer({narration:'+JSON.stringify({scenes})+'})');
  assert.equal((html.match(/<svg viewBox="0 0 24 24"/g)||[]).length,allIcons.length+3,'every card/formula/note/inline icon renders as SVG');
  for(const emoji of allIcons){
    assert.ok(!html.includes(emoji),`rendered slide HTML must not contain raw emoji ${emoji}`);
  }
  assert.match(html,/价格乘销量/,'formula detail fallback must render');
  assert.match(html,/nar-token-label[^>]*>富有弹性<[\s\S]*nar-token-detail[^>]*>涨价反而降收益/,'token must render label and detail alongside latex');
  assert.match(html,/nar-r-table[\s\S]*20元 × 100杯 = 2000元/,'compare layout must not drop row elements');
  assert.match(html,/nar-split-chart[\s\S]*nar-formula/,'chart layout must keep companion formula');
});
