import test from 'node:test';
import assert from 'node:assert/strict';
import {renderLessonPreview} from '../../web/lesson-preview.js';

const heading=(id,title)=>({block_id:id,block_type:'heading',content:title,heading_level:2});

test('long prose is broken only at sentence boundaries without deleting characters',()=>{
  const sentence='单个机构的连接需要放在网络中解释，不能仅凭平均值判断所有节点具有相同结构。';
  const source=sentence.repeat(10);
  const html=renderLessonPreview({blocks:[{block_id:'long',block_type:'paragraph',content:source}],resources:[]});
  const paragraphs=[...html.matchAll(/<p>([^<]+)<\/p>/g)].map(m=>m[1]).filter(t=>t.includes('单个机构'));
  assert(paragraphs.length>1);
  assert.equal(paragraphs.join(''),source);
});

test('reading preserves paragraphs and keeps optional Python implementation collapsed',()=>{
  const html=renderLessonPreview({chapterTitle:'阅读与探索',blocks:[heading('h','实验'),
    {block_id:'p',block_type:'paragraph',content:'先提出一个问题。\n\n再用实验检验。'}],
    resources:[{id:'lab',type:'experiment',template_id:'regression-lab-v1',source_block_id:'p',
      title:'回归',description:'背景：比较预测与观测。\n动手实验：拖动数据点。\n局限：相关不等于因果。',params:{x:[1,2,3],y:[2,3,5]}}]});
  assert(html.includes('<p>先提出一个问题。</p><p>再用实验检验。</p>'));
  assert(html.includes('<details class="lesson-code-details"><summary>查看 Python 实现与运行代码</summary>'));
  assert(html.includes('<details class="lab-background">'));
  assert(html.includes('相关不等于因果'));
  assert(!html.includes('<details class="lesson-code-details" open'));
});
test('generated video digests use the authorized teacher or published media route',()=>{
  const digest='a'.repeat(64);
  const state={sourceDocumentId:'source-1',blocks:[{block_id:'video',block_type:'video',
    content:{media_digest:digest,caption:'教学视频'}}]};
  const teacher=renderLessonPreview(state);
  assert(teacher.includes(`/api/v1/source-documents/source-1/media/${digest}`));
  const published=renderLessonPreview({...state,mediaBase:'/api/v1/courses/course-1/media/',
    mediaQuery:'?scene=gongkai&version=v1'});
  assert(published.includes(`/api/v1/courses/course-1/media/${digest}?scene=gongkai&amp;version=v1`));
  assert(!published.includes('/source-documents/source-1/media/'));
  const malformed=renderLessonPreview({...state,blocks:[{block_id:'video',block_type:'video',
    content:{media_digest:'../outside'}}]});
  assert(!malformed.includes('<video '));
});
test('canonical body resources do not become empty demos; supplements appear with their section',()=>{
  const blocks=[heading('one','Section one'),{block_id:'text',block_type:'paragraph',content:'first explanation'},heading('two','Section two')];
  const resources=[{type:'interactive_content',content:'canonical',source_block_id:'one'},
    {type:'experiment',source_block_id:'one',title:'SMA demo',template_id:'sma-v1',params:{values:[1,3,8],window:2}}];
  const html=renderLessonPreview({blocks,resources});
  assert(!html.includes('缺少可绘制'));
  assert(html.includes('<strong>1</strong>交互演示'));
  assert(html.indexOf('data-experiment="1"')<html.indexOf('id="lesson-block-2"'));
  assert(html.includes('data-python-notebook'));
});

test('source Python groups preserve newlines, shared session, and display-only reference output',()=>{
  const blocks=[{block_id:'a',block_type:'paragraph',content:{text:'x = 6',language:'python',code_role:'source',code_group:'a'}},
    {block_id:'b',block_type:'paragraph',content:{text:'print(x * 7)',language:'python',code_role:'source',code_group:'a'}},
    {block_id:'c',block_type:'paragraph',content:{text:'42',language:'text',code_role:'output',code_group:'c'}}];
  const html=renderLessonPreview({blocks});
  assert.equal((html.match(/data-python-notebook/g)||[]).length,1);
  assert(html.includes('x = 6\nprint(x * 7)'));
  assert(html.includes('data-notebook-session="chapter-source"'));
  assert(html.includes('教材参考输出'));
});

test('chart data cannot terminate its script element or insert HTML',()=>{
  const html=renderLessonPreview({blocks:[heading('one','Section')],resources:[{
    type:'interactive_content',template_id:'chart-v1',source_block_id:'one',title:'</h3><img onerror=alert(1)>',
    params:{series:[{name:'</script><script>alert(1)</script>',values:[1,2]}],labels:['<svg onload=alert(1)>','last']}
  }]});
  assert(!html.includes('<img onerror'));
  const payload=html.match(/data-chart-payload>(.*?)<\/script>/s)[1];
  assert(!payload.includes('<'));
  assert.equal(JSON.parse(payload).series[0].name,'</script><script>alert(1)</script>');
});

test('network Python cell uses the same endpoints as the graph for numeric and object edges',()=>{
  for(const params of [
    {nodes:[0,1],edges:[[0,1]]},
    {nodes:['A','B'],edges:[{source:'A',target:'B'}]},
    {nodes:[{id:0,label:'A'},{id:1,label:'B'}],edges:[{source:0,target:1}]},
  ]){
    const html=renderLessonPreview({blocks:[heading('one','Network')],resources:[{
      type:'experiment',template_id:'network-degree-v1',source_block_id:'one',params,
    }]});
    const code=html.match(/<textarea[^>]*data-notebook-code[^>]*>(.*?)<\/textarea>/s)[1]
      .replaceAll('&quot;','"').replaceAll('&#39;',"'").replaceAll('&lt;','<').replaceAll('&gt;','>').replaceAll('&amp;','&');
    const nodes=JSON.parse(code.match(/^nodes = (.+)$/m)[1]);
    const edges=JSON.parse(code.match(/^edges = (.+)$/m)[1]);
    const graph=JSON.parse(html.match(/data-network-payload>(.*?)<\/script>/s)[1]);
    assert.deepEqual(edges,graph.links);
    assert.deepEqual(nodes.map(node=>edges.filter(edge=>edge.includes(node)).length),[1,1]);
  }
});

test('SIR controls preserve all validated endpoint rates and fractional rates on reload',()=>{
  for(const params of [{beta:.01,gamma:1},{beta:1.2,gamma:.01},{beta:.015,gamma:.975}]){
    const html=renderLessonPreview({blocks:[heading('one','SIR')],resources:[{
      type:'interactive_content',template_id:'sir-v1',source_block_id:'one',params,
    }]});
    for(const [key,maximum] of [['beta',1.2],['gamma',1]]){
      const input=html.match(new RegExp(`<input[^>]*data-lab-control="${key}"[^>]*>`))[0];
      const attrs=Object.fromEntries([...input.matchAll(/([\w-]+)="([^"]*)"/g)].map(match=>[match[1],match[2]]));
      assert.equal(Number(attrs.min),.01);
      assert.equal(Number(attrs.max),maximum);
      assert.equal(Number(attrs.value),params[key]);
      assert.equal(attrs.step,'any','valid saved rates must not be rounded to a different slider step');
    }
  }
});

test('normalized prose renders emphasis and inline code without interpreting raw HTML or identifiers',()=>{
  const html=renderLessonPreview({blocks:[{block_id:'prose',block_type:'paragraph',content:
    '**几何解释：分解是一台"滤波器组"。** 使用 `seasonal_decompose` 与 *趋势*、_季节_。\n'+
    '**<img src=x onerror=alert(1)>** `**literal** <script>` train_test_split \\*literal\\*'}]});
  assert(html.includes('<strong>几何解释：分解是一台&quot;滤波器组&quot;。</strong>'));
  assert(html.includes('<code>seasonal_decompose</code>'));
  assert(html.includes('<em>趋势</em>、<em>季节</em>'));
  assert(html.includes('<strong>&lt;img src=x onerror=alert(1)&gt;</strong>'));
  assert(html.includes('<code>**literal** &lt;script&gt;</code>'));
  assert(html.includes('train_test_split *literal*'));
  assert(!html.includes('<img src=x'));
  assert(!html.includes('<script>'));
});

test('Markdown lists and fenced samples format as text without becoming executable notebook cells',()=>{
  const html=renderLessonPreview({blocks:[{block_id:'list',block_type:'paragraph',content:
    '操作步骤：\n- **先分割**数据\n- 再估计`均值`\n\n3. 评估误差\n4. 查看结果\n'+
    '```python\nprint("**literal**")\nx = a * b * c\n# <img onerror=alert(1)>\n```'}]});
  assert(html.includes('<ul><li><strong>先分割</strong>数据</li><li>再估计<code>均值</code></li></ul>'));
  assert(html.includes('<ol start="3"><li>评估误差</li><li>查看结果</li></ol>'));
  assert(html.includes('<pre class="lesson-source-output"><code>print(&quot;**literal**&quot;)\nx = a * b * c\n# &lt;img onerror=alert(1)&gt;</code></pre>'));
  assert(!html.includes('data-python-notebook'));
});

test('Markdown leaves source cells, reference output, MathML attributes and chart JSON unchanged',()=>{
  const raw='print("**literal** <tag>")\nvalue = a * b * c',math='<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>x_y</mi><mo>*</mo></math>';
  const blocks=[heading('one','Section'),
    {block_id:'code',block_type:'paragraph',content:{text:raw,language:'python',code_role:'source',code_group:'code'}},
    {block_id:'output',block_type:'paragraph',content:{text:'**unchanged**',code_role:'output'}},
    {block_id:'math',block_type:'formula',content:{inline:[{type:'text',text:'**公式：** '},{type:'math',text:'x_y *',mathml:math}]}}];
  const html=renderLessonPreview({blocks,resources:[{type:'interactive_content',template_id:'chart-v1',source_block_id:'one',params:{series:[{name:'**literal**',values:[1,2]}]}}]});
  const code=html.match(/<textarea[^>]*data-notebook-code[^>]*>(.*?)<\/textarea>/s)[1];
  assert(code.includes('print(&quot;**literal** &lt;tag&gt;&quot;)\nvalue = a * b * c'));
  assert(html.includes('<pre class="lesson-source-output">**unchanged**</pre>'));
  assert(html.includes('data-math-fallback="x_y *"'));
  assert(html.includes('&lt;mi&gt;x_y&lt;/mi&gt;&lt;mo&gt;*&lt;/mo&gt;'));
  assert.equal(JSON.parse(html.match(/data-chart-payload>(.*?)<\/script>/s)[1]).series[0].name,'**literal**');
});

test('a formula transcribed to LaTeX renders from LaTeX while untranscribed ones keep MathML',()=>{
  const math='<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>x</mi></math>';
  const blocks=[heading('one','Section'),
    {block_id:'converted',block_type:'formula',content:{native_math:[
      {latex:'\\frac{a}{b}',mathml:math,linear_text_not_rendering:'a 除以 b'}]}},
    {block_id:'untouched',block_type:'formula',content:{native_math:[
      {mathml:math,linear_text_not_rendering:'x_y *'}]}}];
  const html=renderLessonPreview({blocks,resources:[]});
  // 教师填过 LaTeX 的公式交给 KaTeX；没填的继续走原有 MathML 路径，两者互不影响。
  assert(html.includes('data-latex="\\frac{a}{b}"'),'LaTeX is preferred when present');
  assert(!html.includes('data-latex="a 除以 b"'),'the linear text is not mistaken for LaTeX');
  assert(html.includes('data-mathml="&lt;math'),'MathML stays for untranscribed formulas');
  assert(html.includes('data-math-fallback="x_y *"'));
});

test('a code block locked by the teacher renders read-only without a run button',()=>{
  const blocks=[heading('one','Section'),
    {block_id:'locked',block_type:'pylab',runnable:false,content:{code:'print("锁定的")',language:'python'}},
    {block_id:'open',block_type:'pylab',content:{code:'print("可运行的")',language:'python'}}];
  const html=renderLessonPreview({blocks,resources:[]});
  assert.equal((html.match(/data-notebook-run\b/g)||[]).length,1,'只有未锁定的代码块提供运行入口');
  assert.equal((html.match(/data-notebook-code spellcheck/g)||[]).length,1,'锁定的块没有可编辑代码框');
  assert(html.includes('data-notebook-runnable="false"'),'锁定的块明确标注');
  assert(html.includes('仅展示')&&html.includes('不能修改或运行'),'并说明原因');
  assert(html.includes('print(&quot;锁定的&quot;)'),'锁定的代码仍然可读');
});

test('large resource collections expose six shortcuts and retain every remaining jump in a closed disclosure',()=>{
  const resources=[{type:'interactive_content',source_block_id:'one',content:'canonical source'}];
  for(let index=0;index<50;index++){
    resources.push({type:'interactive_content',template_id:'chart-v1',source_block_id:'one',title:`演示 ${index+1}`,params:{series:[{name:'序列',values:[1,2]}]}});
    if(index===3)resources.push({type:'quiz',source_block_id:'one',questions:[]});
  }
  const html=renderLessonPreview({blocks:[heading('one','Section')],resources});
  const header=html.match(/<header>(.*?)<\/header>/s)[1];
  const details=header.match(/<details class="lesson-more-demos">(.*?)<\/details>/s)[1];
  const first=header.split('<details class="lesson-more-demos">')[0];
  assert.equal((first.match(/data-lesson-jump=/g)||[]).length,6);
  assert.equal((details.match(/data-lesson-jump=/g)||[]).length,44);
  assert(details.includes('<summary>展开其余 44 个交互演示</summary>'));
  assert(!/<details[^>]*\sopen(?:[\s=>])/.test(header));
  const destinations=[...header.matchAll(/data-lesson-jump="([^"]+)"/g)].map(match=>match[1]).filter(id=>id.startsWith('lesson-resource-'));
  const expected=resources.flatMap((resource,index)=>resource.template_id?[`lesson-resource-${index}`]:[]);
  assert.deepEqual(destinations,expected,'links retain original resource indexes after filtering non-demo resources');
  assert.equal(new Set(destinations).size,50);
  for(const destination of destinations)assert(html.includes(`id="${destination}"`));
  const small=renderLessonPreview({blocks:[heading('one','Section')],resources:resources.slice(1,4)});
  assert(!small.includes('lesson-more-demos'));
});

test('quizzes and assessments move after all content and resources, grouped by source section order',()=>{
  const question=label=>[{question:label,options:['A','B'],correct_index:0}];
  const blocks=[heading('one','6.1 First section'),{block_id:'first-body',block_type:'paragraph',content:'First explanation'},
    heading('two','6.2 Second section'),{block_id:'last-body',block_type:'paragraph',content:'Final explanation'}];
  const resources=[
    {type:'quiz',source_block_id:'last-body',title:'Second quiz A',questions:question('Q2A')},
    {type:'quiz',source_block_id:'missing',title:'Unknown source',questions:question('QUNKNOWN')},
    {type:'experiment',source_block_id:'last-body',title:'Final experiment',template_id:'sma-v1',params:{values:[1,2,3],window:2}},
    {type:'assessment',source_block_id:'first-body',title:'First assessment',config:{questions:question('Q1A')}},
    {type:'assessment',source_block_id:'two',title:'Second assessment B',questions:question('Q2B')},
    {type:'quiz',source_block_id:'one',title:'First quiz B',questions:question('Q1B')},
    {type:'quiz',title:'No source',questions:question('QNONE')},
  ];
  const html=renderLessonPreview({blocks,resources});
  const body=html.split('<article>')[1].split('</article>')[0];
  const [before,after]=body.split('<section id="lesson-exercises"');
  assert(before.includes('Final explanation'));
  assert(before.includes('id="lesson-resource-2"'));
  assert(before.includes('data-python-notebook'),'the paired notebook also stays before exercises');
  assert(!before.includes('lesson-quiz'));
  assert(after,'an exercise section is appended');
  assert.deepEqual([...after.matchAll(/id="lesson-resource-(\d+)"/g)].map(match=>Number(match[1])),[3,5,0,4,1,6]);
  assert.equal((body.match(/class="lesson-resource lesson-quiz"/g)||[]).length,6);
  for(const label of ['Q1A','Q1B','Q2A','Q2B','QUNKNOWN','QNONE'])assert.equal((body.match(new RegExp(label,'g'))||[]).length,1,label+' appears exactly once');
  for(const index of [0,1,3,4,5,6])assert.equal((body.match(new RegExp('id="lesson-resource-'+index+'"','g'))||[]).length,1);
  assert(html.includes('<strong>6</strong>章末习题'),'assessment resources count as exercises');
  for(const id of ['lesson-exercises-0','lesson-exercises-2','lesson-exercises-unassigned']){
    assert(html.includes('href="#'+id+'"'),'sidebar reaches each end-of-chapter group');
    assert(html.includes('data-lesson-jump="'+id+'"'),'header reaches each end-of-chapter group');
    assert.equal((body.match(new RegExp('id="'+id+'"','g'))||[]).length,1);
  }
  assert(after.indexOf('6.1 First section')<after.indexOf('6.2 Second section'));
  assert(after.indexOf('6.2 Second section')<after.indexOf('未标注小节的习题'));
});

test('exercise groups use the nearest heading and retain unassigned and resource-only quizzes',()=>{
  const blocks=[{block_id:'preface',block_type:'paragraph',content:'Before any heading'},heading('one','6.1 Main'),
    {...heading('sub','6.1.1 Detail'),heading_level:3},{block_id:'detail',block_type:'paragraph',content:'Detail text'}];
  const resources=[{type:'quiz',source_block_id:'preface',questions:[{question:'Preface question'}]},
    {type:'quiz',source_block_id:'detail',questions:[{question:'Detail question'}]},
    {type:'quiz',source_block_id:'one',questions:[{question:'Main question'}]}];
  const html=renderLessonPreview({blocks,resources});
  const body=html.split('<article>')[1].split('</article>')[0];
  assert(body.indexOf('Main question')<body.indexOf('Detail question'));
  assert(body.indexOf('Detail question')<body.indexOf('Preface question'));
  assert(body.includes('id="lesson-exercises-2"'));
  const standalone=renderLessonPreview({resources:[resources[0],{type:'code',content:'print(1)'},resources[1]]});
  assert(standalone.indexOf('data-python-notebook')<standalone.indexOf('id="lesson-exercises"'));
  assert.equal((standalone.match(/class="lesson-resource lesson-quiz"/g)||[]).length,2);
  assert.equal((standalone.match(/id="lesson-exercises-unassigned"/g)||[]).length,1);
});

test('a lesson without quizzes has no empty exercise section or navigation',()=>{
  const html=renderLessonPreview({blocks:[heading('one','Section')],resources:[{type:'code',content:'print(1)'}]});
  assert(!html.includes('id="lesson-exercises'));
  assert(!html.includes('data-lesson-nav="exercises"'));
  assert(!html.includes('lesson-more-exercises'));
});

test('prerequisite Python groups precede selected content in a closed shared-session disclosure',()=>{
  const source=(id,code,group)=>({block_id:id,block_type:'paragraph',content:{text:code,language:'python',code_role:'source',code_group:group}});
  const prerequisiteBlocks=[source('original-a','weeks = [1, 2, 3]','setup'),source('original-b','sales = [10, 20, 30]','setup'),
    source('original-c','total = sum(sales)','derive')];
  const original=JSON.stringify(prerequisiteBlocks);
  const html=renderLessonPreview({learningObjectives:['Selected objective'],prerequisiteBlocks,blocks:[heading('selected','6.1 Selected'),source('selected-code','print(total)','main')]});
  const disclosure=html.split('<details class="lesson-prerequisites lesson-source-result">')[1]?.split('</details>')[0];
  assert(disclosure,'the prerequisite area is closed by default');
  assert(disclosure.includes('<summary>实验前置代码（来自前文，请先运行）</summary>'));
  assert(disclosure.includes('weeks = [1, 2, 3]\nsales = [10, 20, 30]'));
  assert(disclosure.indexOf('weeks =')<disclosure.indexOf('total ='));
  assert.equal((disclosure.match(/data-python-notebook/g)||[]).length,2);
  assert(disclosure.includes('data-source-block-ids="[&quot;original-a&quot;,&quot;original-b&quot;]"'));
  assert(disclosure.includes('data-source-block-ids="[&quot;original-c&quot;]"'));
  assert(disclosure.includes('id="lesson-block-prerequisite-0"'));
  assert(disclosure.includes('data-notebook="source-prerequisite-0"'));
  assert(html.includes('data-notebook="source-1"'),'selected content retains its original local indexes');
  assert.equal((html.match(/data-notebook-session="chapter-source"/g)||[]).length,3);
  assert(html.indexOf('Selected objective')<html.indexOf('lesson-prerequisites'));
  assert(html.indexOf('lesson-prerequisites')<html.indexOf('id="lesson-block-0"'));
  assert(html.includes('<strong>1</strong>章节节点'));
  assert.equal((html.match(/data-lesson-nav=/g)||[]).length,1,'prerequisites do not add chapter navigation');
  assert(!disclosure.includes('<script'),'prerequisites only render manual-run notebook controls');
  const ids=[...html.matchAll(/ id="([^"]+)"/g)].map(match=>match[1]);
  assert(ids.length>=4,'the identity check covers prerequisites and selected blocks');
  assert.equal(new Set(ids).size,ids.length,'prerequisite IDs do not collide with selected content');
  assert.equal(JSON.stringify(prerequisiteBlocks),original,'source block identities and contents remain unchanged');
});

test('empty prerequisite input adds no area and preceding prose, exercises and outputs are excluded',()=>{
  const base={blocks:[heading('selected','Selected section')]},without=renderLessonPreview(base);
  assert.equal(renderLessonPreview({...base,prerequisiteBlocks:[]}),without);
  const prerequisiteBlocks=[heading('old-heading','Unselected heading'),{block_type:'paragraph',content:'Unselected prose'},
    {block_type:'quiz',content:'Unselected exercise'},
    ...[['output','python'],['unclassified','python'],['source','javascript']].map(([code_role,language])=>({block_type:'paragraph',content:{text:'Unselected '+code_role+language,code_role,language}}))];
  const html=renderLessonPreview({...base,prerequisiteBlocks});
  assert.equal(html,without);
  assert(!html.includes('lesson-prerequisites'));
  assert(!html.includes('Unselected'));
});

// ── 学生端两个面的能力表述（T9.3 / §11.2 B5）────────────────────────
test('the interactive reading face ignores the capability switches',()=>{
  // 后端 visible_lesson 把 experiment/assessment/discussion/download 四项固定为 false，
  // 关的是**原生活动路由面**（实验提交、章末测试提交、讨论、下载）。
  // 互动阅读面（学生 iframe 加载的 published-lesson.html）共用这个渲染器，**不读这四个开关**。
  const resources=[{type:'experiment',source_block_id:'one',title:'预测实验',template_id:'forecast-lab-v1',
    params:{values:[1,2,3,4,5,6],window:3}}];
  const blocks=[heading('one','Section')];
  const withSwitches=renderLessonPreview({blocks,resources,
    capabilities:{experiment:false,assessment:false,discussion:false,download:false}});
  // 当前流水线的四个模板由专用 pyLab* 渲染器呈现（Python 实验室），
  // 旧的 sma-v1/ses-v1 才走 data-experiment 滑块演示。
  assert(withSwitches.includes('data-python-notebook'),'互动阅读面必须照常渲染受控实验');
  assert(withSwitches.includes('预测实验'),'实验要真的出现');
  const withoutSwitches=renderLessonPreview({blocks,resources});
  assert.equal(withSwitches,withoutSwitches,'渲染器不读 capabilities：传了也不该改变输出');
});
// ── 视频块渲染（T6.5 / §11.1 A7）────────────────────────────────────
const videoBlock=(id,extra={})=>({block_id:id,block_type:'video',content:'教学视频',...extra});

test('a video block with a source renders a real player and names the source',()=>{
  const html=renderLessonPreview({blocks:[heading('h','Section'),
    videoBlock('v',{url:'https://media.example.com/intro.mp4'})]});
  assert(html.includes('<video controls'),'视频块要真的渲染出播放器，而不是被当成普通段落丢掉');
  assert(html.includes('src="https://media.example.com/intro.mp4"'));
  assert(html.includes('外部来源 media.example.com'),'外部来源要说明白');
  assert(html.includes('需要联网'),'外部视频要标注联网依赖');
});

test('a platform-hosted video is labelled as such',()=>{
  const html=renderLessonPreview({blocks:[heading('h','Section'),
    videoBlock('v',{url:'/portal-assets/media/intro.mp4'})]});
  assert(html.includes('src="/portal-assets/media/intro.mp4"'));
  assert(html.includes('平台视频'));
  assert(!html.includes('需要联网'));
});

test('a video block without a source says so instead of disappearing',()=>{
  const html=renderLessonPreview({blocks:[heading('h','Section'),videoBlock('v')]});
  assert(html.includes('视频暂不可播放'),'没有来源时必须明确说明');
  assert(html.includes('没有填写视频地址'));
  assert(html.includes('请生成视频并插入课件，或补充可用的视频地址。'),'缺少来源时给出可执行的下一步');
  assert(!html.includes('<video controls'));
});

test('an unsupported scheme never reaches the player',()=>{
  const html=renderLessonPreview({blocks:[heading('h','Section'),
    videoBlock('v',{url:'javascript:alert(1)'})]});
  assert(!html.includes('javascript:alert'),'不受支持的协议不能进 src');
  assert(html.includes('协议不受支持'));
  assert(html.includes('视频暂不可播放'));
});

test('a video url carried inside the content object also works',()=>{
  const block={block_id:'v',block_type:'video',
    content:{url:'https://cdn.example.com/a.mp4',caption:'案例视频'}};
  const html=renderLessonPreview({blocks:[heading('h','Section'),block]});
  assert(html.includes('src="https://cdn.example.com/a.mp4"'));
  assert(html.includes('案例视频'),'块内 caption 优先作为说明');
});
