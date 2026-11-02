import test from 'node:test';
import assert from 'node:assert/strict';
import {renderReviewFeedback,reviewFindings,improvementSuggestion,visibleGenerationWarnings,renderWordReviewAcceptance} from '../../web/review-feedback.js';

const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const blocks=[{block_id:'h1',block_type:'heading',content:{text:'8.1 风险网络'}},{block_id:'p1',block_type:'paragraph',content:'相关正文'}];
const evidence={design_blueprint:{capability_gaps:Array.from({length:7},(_,i)=>({topic:'机制 '+(i+1),requested_mechanism:'编辑节点并运行',reason:'尚缺执行器',source_block_ids:['p1']}))},final_review_report:{verdict:'revise',summary:'尚有内容问题',issues:[{problem:'缺少边界解释',requested_fix:'增加解释',severity:'blocking',source_block_ids:['p1']}]}};

test('all seven gap titles are visible while details and review issues stay collapsed',()=>{
  const html=renderReviewFeedback(evidence,{blocks,resources:[],esc});
  assert.match(html,/^<section[^>]+id="review-findings"/);
  for(let i=1;i<=7;i++)assert.match(html,new RegExp('机制 '+i));
  assert.equal((html.match(/class="review-finding" data-disclosure-key=/g)||[]).length,8);
  assert.doesNotMatch(html,/name="course-review-(?:gap|issue)"/);
  assert.doesNotMatch(html,/<details[^>]*\sopen(?:\s|>)/);
  assert.match(html,/7 项交互改进建议/);
  assert.match(html,/class="review-issues-disclosure"/);
  assert.match(html,/8.1 风险网络/);
  assert.match(html,/review-source~p1/);
  assert.match(html,/缺少边界解释/);
  assert.match(html,/建议处理：/);
});

test('long resource titles are shortened without losing the full hover label',()=>{
  const title='这是一段很长的原文标题'.repeat(20);
  const html=renderReviewFeedback(evidence,{blocks,resources:[{title,source_block_id:'p1'}],esc});
  assert.match(html,new RegExp('title="'+title+'"'));
  assert.ok(html.includes('>'+title.slice(0,36)+'...</button>'));
});

test('related resources are linked without claiming a replacement implements the gap',()=>{
  const html=renderReviewFeedback(evidence,{blocks,resources:[{title:'连接数量对照图',source_block_id:'p1'}],esc});
  assert.match(html,/相关已生成资源/);
  assert.match(html,/data-review-resource="0"/);
  assert.match(html,/连接数量对照图/);
  assert.match(html,/尚缺执行器/);
});

test('model text, source identifiers, and headings are escaped',()=>{
  const attack='<img src=x onerror=alert(1)>';
  const html=renderReviewFeedback({design_blueprint:{capability_gaps:[{topic:attack,reason:attack,requested_mechanism:attack,source_block_ids:['" onclick="x']}]},review_report:{verdict:'revise',summary:attack,issues:[]}},{blocks:[],resources:[],esc});
  assert.doesNotMatch(html,/<img src=x| onclick="x/);
  assert.match(html,/&lt;img/);
  assert.match(html,/没有逐条问题记录/);
});

test('capability gaps give actionable advice and never ask teachers to implement algorithms',()=>{
  const html=renderReviewFeedback(evidence,{blocks,resources:[],esc});
  assert.match(html,/data-course-action="improve-course"/);
  assert.match(html,/data-course-action="improve-gap~0"/);
  assert.match(html,/data-course-action="discuss-gap~0"/);
  assert.doesNotMatch(html,/>需要补充<|请教师确认/);
  const suggestion=improvementSuggestion({requested_mechanism:'可复现蒙特卡洛违约模拟'},{});
  assert.match(suggestion.limitation,/不能由教师/);
  assert.match(suggestion.text,/没有数据时不编造/);
  assert.doesNotMatch(visibleGenerationWarnings(['任务书列出 7 项尚未支持的交互机制，请教师确认。','审核未通过：此版本仅供教师预览。'],evidence).join(''),/请教师确认|审核未通过/);
});

test('final review supersedes historical issues and successful evidence needs no attention panel',()=>{
  const value={review_report:{verdict:'revise',issues:[{problem:'旧意见'}]},final_review_report:{verdict:'pass',issues:[]}};
  assert.deepEqual(reviewFindings(value).issues,[]);
  assert.equal(renderReviewFeedback(value,{esc}),'');
});

test('Word DSH message-only review issues show distinct titles, severity and related files',()=>{
  const issues=[
    {id:'word_link',severity:'warning',message:'Word 教案中的网页链接使用相对路径',paths:['lesson.docx','site/index.html']},
    {id:'duplicate_assets',severity:'warning',message:'发现重复资源文件',paths:['site/assets/site.css']},
    {id:'lab_output',severity:'warning',message:'实验输出包含星号，请核对解释',paths:['labs/experiment.py']},
    {id:'directory_position',severity:'warning',message:'目录按钮的位置说明需要补充',paths:['site/index.html']},
  ];
  const html=renderReviewFeedback({word_authoring_job_id:'wa_123',final_review_report:{verdict:'pass',issues}},{esc});
  assert.match(html,/自动复核记录（4）/);
  for(const issue of issues){
    assert.ok(html.includes(`<span>${issues.indexOf(issue)+1}. ${issue.message}</span>`));
    for(const path of issue.paths)assert.ok(html.includes(`<code>${path}</code>`));
  }
  assert.equal((html.match(/<span class="tag">提醒<\/span>/g)||[]).length,4);
  assert.doesNotMatch(html,/待检查项目|教材正文/);
});

test('string review issues and model-supplied issue metadata remain readable and escaped',()=>{
  const attack='<img src=x onerror=alert(1)>';
  const html=renderReviewFeedback({word_authoring_job_id:'wa_123',review_report:{verdict:'revise',issues:[
    '增加实验步骤说明',
    {title:attack,message:attack,severity:attack,paths:[attack,'file.py','file.py'],requested_fix:attack},
  ]}},{esc});
  assert.match(html,/1\. 增加实验步骤说明/);
  assert.match(html,/&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.equal((html.match(/<code>file.py<\/code>/g)||[]).length,1);
  assert.doesNotMatch(html,/<img src=x/);
});

test('legacy QMD categories and source links retain their labels',()=>{
  const html=renderReviewFeedback({design_blueprint:{items:[{item_id:'r1',title:'原有实验标题'}]},review_report:{verdict:'revise',issues:[
    {item_id:'r1',category:'test',problem:'运行异常',source_block_ids:['p1'],severity:'blocking'},
    {category:'content',problem:'内容需要补充',source_block_ids:['p1']},
  ]}},{esc,blocks});
  assert.match(html,/1\. 原有实验标题/);
  assert.match(html,/2\. 教学内容检查/);
  assert.match(html,/review-source~p1/);
  assert.match(html,/待解决/);
});

const formulaImportWarnings=[
  '有 5 个公式未能转成 LaTeX，课件里会显示为线性文本；OMML 原文已保留，请教师逐条核对',
  '未配置本机 OMML2MML.XSL：MathML 交叉校验不可用（不影响 LaTeX 主路径）',
];
const wordEvidence={word_authoring_job_id:'wa_123',final_review_report:{verdict:'pass',passed:true,checks:[{id:'formulas',status:'passed'}]}};

test('verified Word formulas supersede only exact source-import formula diagnostics',()=>{
  const otherWarnings=['图片缺失，请核对','生成网页中的 LaTeX 尚未渲染','OMML 原文损坏'];
  assert.deepEqual(visibleGenerationWarnings([...formulaImportWarnings,...otherWarnings],wordEvidence),otherWarnings);
  assert.deepEqual(visibleGenerationWarnings(otherWarnings,wordEvidence),otherWarnings);
});

test('formula import warnings remain when job identity or matching passed check is missing',()=>{
  const cases=[
    {},
    {final_review_report:wordEvidence.final_review_report},
    {word_authoring_job_id:'wa_123',final_review_report:{verdict:'pass',checks:[]}},
    {word_authoring_job_id:'wa_123',final_review_report:{verdict:'pass',checks:[{id:'web_runtime',status:'passed'}]}},
    {word_authoring_job_id:'wa_123',final_review_report:{verdict:'revise',checks:[{id:'formulas',status:'not_verified'}]}},
    {word_authoring_job_id:'wa_123',review_report:wordEvidence.final_review_report,final_review_report:{verdict:'revise',checks:[{id:'formulas',status:'failed'}]}},
    {word_authoring_job_id:'wa_123',final_review_report:{checks:[{id:'formulas',status:'passed'},{id:'formulas',status:'failed'}]}},
  ];
  for(const value of cases)assert.deepEqual(visibleGenerationWarnings(formulaImportWarnings,value),formulaImportWarnings);
});

test('Word acceptance shows actual five check records without legacy zero-experiment statements',()=>{
  const checks=['source_coverage','formulas','word_render','web_runtime','labs_runtime'].map(id=>({id,status:'passed',evidence:'实际工具检查通过',evidence_path:`evidence/rechecking/${id}.json`}));
  const html=renderWordReviewAcceptance({word_authoring_job_id:'wa_123',final_review_report:{verdict:'pass',summary:'教案与配套资源核验完成',checks}},{esc});
  for(const label of ['教材内容覆盖','公式保真与一致性','Word 排版与可编辑性','网页交互与运行','Python 实验运行'])assert.ok(html.includes(label));
  assert.match(html,/5 \/ 5 项检查通过/);
  assert.match(html,/教案与配套资源核验完成/);
  assert.match(html,/核验依据：实际工具检查通过/);
  assert.match(html,/evidence\/rechecking\/labs_runtime.json/);
  assert.doesNotMatch(html,/0 项核心实验|尚无执行记录|尚无记录|固定 Python 参考算法/);
  assert.equal(renderWordReviewAcceptance({review_report:{verdict:'pass'}},{esc}),'');
});

test('Word acceptance keeps missing checks and later teacher edits explicit and escapes evidence',()=>{
  const attack='<img src=x onerror=alert(1)>';
  const html=renderWordReviewAcceptance({word_authoring_job_id:attack,teacher_changes:{requires_review:true},final_review_report:{verdict:'pass',summary:attack,checks:[
    {id:'formulas',status:'passed',evidence:{summary:attack,paths:[attack]},evidence_path:attack},
    {id:'labs_runtime',status:'failed',message:attack},
  ]}},{esc});
  assert.match(html,/1 \/ 5 项检查通过/);
  assert.match(html,/教师修改后待复核/);
  assert.match(html,/历史审核记录/);
  assert.match(html,/尚未记录/);
  assert.match(html,/未通过/);
  assert.match(html,/&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.doesNotMatch(html,/<img src=x/);
});
