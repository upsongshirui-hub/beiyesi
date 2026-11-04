import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';
import vm from 'node:vm';

const loginHtml=readFileSync(new URL('../../web/login.html',import.meta.url),'utf8');
const loginJs=readFileSync(new URL('../../web/login.js',import.meta.url),'utf8');
const workspaceJs=readFileSync(new URL('../../web/workspace.js',import.meta.url),'utf8');
const brand=readFileSync(new URL('../../web/brand.svg',import.meta.url),'utf8');

test('Bayes brand and SVG mark are user-facing while internal identifiers remain compatible',()=>{
  assert.match(loginHtml,/贝叶斯 BAYES · 登录/);
  assert.match(loginHtml,/portal-assets\/brand\.svg/);
  assert.match(brand,/β与打开的书/);
  assert.match(brand,/#17324D/i);
  assert.doesNotMatch(loginHtml,/津课 JINKE/);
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
  assert.match(workspaceJs,/m\.status==='disabled'\?'active':'disabled'/);
  assert.doesNotMatch(workspaceJs,/m\.status!=='pending'/);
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
  const roleVersion='20261104-role-sessions';
  const loginVersion='20261104-login-copy';
  const versions={'login.js':loginVersion,'workspace.js':loginVersion,'teacher.js':roleVersion,'course-flow.js':roleVersion,'api-response.js':roleVersion};
  const changed=new Set(['brand.js','lesson-preview.js','narration-player.js','login.js','teacher.js','workspace.js','api-response.js','course-flow.js']);
  const directory=new URL('../../web/',import.meta.url);
  const modules=new Map(readdirSync(directory).filter(name=>name.endsWith('.js')).map(name=>[name,readFileSync(new URL(name,directory),'utf8')]));
  const imports=source=>[...source.matchAll(/(?:from\s*|import\s*)['"]\.\/([^'"?]+)(\?[^'"]*)?['"]/g)];
  let grew=true;
  while(grew){grew=false;for(const [name,source] of modules){if(!changed.has(name)&&imports(source).some(match=>changed.has(match[1]))){changed.add(name);grew=true;}}}
  for(const [name,source] of modules){for(const match of imports(source)){if(changed.has(match[1]))assert.equal(match[2],`?v=${versions[match[1]]||version}`,`${name} → ${match[1]}`);}}
  for(const name of ['login.html','workspace.html','teacher.html','published-lesson.html']){
    const html=readFileSync(new URL(name,directory),'utf8');
    assert.match(html,new RegExp(`theme-jinke\\.css\\?v=${version}`));
    for(const match of html.matchAll(/src="\/portal-assets\/([^"?]+)(\?[^"']*)?"/g)){if(changed.has(match[1]))assert.equal(match[2],`?v=${versions[match[1]]||version}`,name);}
  }
});

test('embedded offline renderer retains Bayes labels without an unresolved brand-module import',()=>{
  const files=['lesson-python.js','lesson-interactions.js','narration-player.js','lesson-preview.js'];
  const source=files.map(name=>readFileSync(new URL('../../web/'+name,import.meta.url),'utf8')).join('\n')
    .split('\n').filter(line=>!line.startsWith('import ')).join('\n').replaceAll('export function ','function ');
  const lesson=vm.runInNewContext(source+'\nrenderLessonPreview({chapterTitle:"合成课件",blocks:[],resources:[]})');
  assert.match(lesson,/<div class="lesson-brand">贝叶斯/);
  const narration=vm.runInNewContext(source+'\nrenderNarrationPlayer({narration:{scenes:[{title:"合成讲解",sentences:[]}]}})');
  assert.match(narration,/贝叶斯 · 智慧讲解/);
});
