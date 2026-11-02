import assert from 'node:assert/strict';
import test from 'node:test';
import {parseLesson} from '../../student/qianduan/yuanma/gongxiang/kecheng/jiaoyan.ts';

function lesson() {
  const sha='a'.repeat(64);
  return {
    course:{id:'course_word',subject:'经济数据分析',title:'8.1 风险',subtitle:'本科生',teacher:'教师',category:'互动教材',
      level:'本科生',cover:'statistics',duration:10,points:0,learners:1,description:'生成的网页课件',goals:[],
      scenes:['gongkai'],sceneLabels:{gongkai:'公开课程'},download:false,revision:'version_word'},
    sections:[{id:'section_a',number:'1',title:'小节一',summary:'说明',minutes:10,blocks:[{id:'body_a',type:'text',text:'内容'}]}],
    version:'version_word',source:{title:'教材.docx',page:0},
    experiment:{id:'lab',title:'实验',points:[[0,0]],datasetId:'data',template:'{}'},
    interactive:{chapterTitle:'8.1',courseTitle:'经济数据分析',sourceDocumentId:'src_word',
      blocks:[{block_id:'word_a',block_type:'heading',content:'小节一'}],prerequisiteBlocks:[],resources:[],
      learningObjectives:[],reviewRequired:false,sectionAnchors:{section_a:'word_a'},narrations:[{id:'confirmed_narration'}],
      wordSite:{snapshotId:`ws_${sha}`,sha256:sha,entry:'site/index.html',sectionAnchors:{word_a:'sec-a'},
        url:`/api/v1/word-course-assets/${'t'.repeat(43)}/site/index.html`}},
  };
}

test('student validation retains the full generated delivery, anchors, and confirmed narration',()=>{
  const input=lesson();
  const parsed=parseLesson(input,{courseId:input.course.id,version:input.version});
  assert.deepEqual(parsed.interactive.wordSite,input.interactive.wordSite);
  assert.deepEqual(parsed.interactive.narrations,input.interactive.narrations);
  const sent=structuredClone({type:'lesson-data',preview:parsed.interactive});
  assert.equal(sent.preview.wordSite.url,input.interactive.wordSite.url);
});

test('generated delivery accepts only the scoped authorized resource URL matching its entry',()=>{
  for(const invalid of [
    'https://example.com/site/index.html','//example.com/site/index.html',
    '/api/v1/word-authoring/preview/old-token/site/index.html',
    `/api/v1/word-course-assets/${'t'.repeat(43)}/site/index.html?other=1`,
    `/api/v1/word-course-assets/${'t'.repeat(43)}/site/%2e%2e/index.html`,
    `/api/v1/word-course-assets/${'t'.repeat(43)}/site/other.html`,
  ]) {
    const input=lesson(); input.interactive.wordSite.url=invalid;
    assert.throws(()=>parseLesson(input,{courseId:input.course.id}));
  }
  const mismatch=lesson(); mismatch.interactive.wordSite.snapshotId=`ws_${'b'.repeat(64)}`;
  assert.throws(()=>parseLesson(mismatch,{courseId:mismatch.course.id}));
});

test('existing courses keep working without Word delivery metadata',()=>{
  const input=lesson(); delete input.interactive.wordSite;
  const parsed=parseLesson(input,{courseId:input.course.id});
  assert.equal(parsed.interactive.wordSite,undefined);
});
