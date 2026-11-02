// Connect the opaque generated document to the student's existing reading bar.
// Keep the published course, renderer, and speech engine unchanged.
export function wordReaderSections(preview){
  const anchors=preview.wordSite?.sectionAnchors||{},seen=new Set();
  return (preview.blocks||[]).flatMap((block,index)=>{
    const anchor=anchors[block.block_id||block.id];
    if((block.block_type||block.type)!=='heading'||typeof anchor!=='string'||!anchor||seen.has(anchor))return [];
    seen.add(anchor);
    return [{anchor,id:`lesson-block-${index}`,index}];
  });
}

export function mountWordCourseReader(root,preview){
  const frame=root.querySelector('[data-word-course-frame]');
  if(!frame)return ()=>{};
  const sections=wordReaderSections(preview);
  const allowed=new Map(sections.map(section=>[section.id,section]));
  const paragraphs=new Set(),blocks=new Set();
  let disposed=false,playing=false;
  const send=message=>{if(!disposed)window.parent.postMessage({source:'jinke-lesson-reader',...message},location.origin);};
  const command=(name,detail={})=>{if(!disposed)frame.contentWindow?.postMessage({type:'jinke-word-reader-command',command:name,...detail},'*');};
  const configure=()=>{command('configure',{sections});command('read-state',{playing});};
  const activity=reason=>send({type:'read-activity',reason});
  const receiveBlocks=data=>{
    if(!Array.isArray(data.blocks)||data.blocks.length>sections.length)return;
    const validated=[],found=new Set();
    let total=0;
    for(const block of data.blocks){
      const section=allowed.get(block?.id);
      if(!section||found.has(block.id)||!Array.isArray(block.paragraphs)||block.paragraphs.length>5000)return;
      const clean=[],ids=new Set();
      for(const paragraph of block.paragraphs){
        if(typeof paragraph?.id!=='string'||!paragraph.id.startsWith(section.id+'#word-')||!/^\d+$/.test(paragraph.id.slice((section.id+'#word-').length))
          ||ids.has(paragraph.id)||typeof paragraph.text!=='string'||paragraph.text.length>24000)return;
        const text=paragraph.text.trim();if(!text)continue;
        total+=text.length;if(total>2000000)return;
        ids.add(paragraph.id);clean.push({id:paragraph.id,text});
      }
      found.add(section.id);
      if(clean.length)validated.push({id:section.id,index:section.index,text:clean.map(paragraph=>paragraph.text).join(' '),paragraphs:clean});
    }
    paragraphs.clear();blocks.clear();
    for(const block of validated){blocks.add(block.id);for(const paragraph of block.paragraphs)paragraphs.add(paragraph.id);}
    send({type:'read-blocks',requestId:typeof data.requestId==='string'?data.requestId.slice(0,100):'auto',blocks:validated});
  };
  const onMessage=event=>{
    const data=event.data;
    if(!data||disposed)return;
    if(event.source===frame.contentWindow&&event.origin==='null'&&data.source==='jinke-word-course-reader'){
      if(data.type==='ready'){configure();return;}
      if(data.type==='read-blocks'){receiveBlocks(data);return;}
      if((data.type==='read-pick'||data.type==='read-position')&&(paragraphs.has(data.readerId)||blocks.has(data.readerId))){send({type:data.type,readerId:data.readerId});return;}
      if(data.type==='lesson-click'){send({type:'lesson-click'});return;}
      if(data.type==='read-activity'&&typeof data.reason==='string'&&data.reason.length<=200)activity(data.reason);
      return;
    }
    if(event.source!==window.parent||event.origin!==location.origin)return;
    if(data.type==='read-request'){command('read-request',{requestId:typeof data.requestId==='string'?data.requestId.slice(0,100):'manual'});return;}
    if(data.type==='read-state'){playing=data.playing===true;command('read-state',{playing});return;}
    if(data.type==='read-clear'){command('read-clear');return;}
    if(data.type==='read-mark'&&paragraphs.has(data.readerId))command('read-mark',{readerId:data.readerId});
  };
  const onMedia=event=>{if(event.target instanceof HTMLMediaElement)activity('正在播放小节讲解或视频');};
  const onNarration=event=>{if(event.detail?.state==='playing')activity('正在播放小节讲解');};
  const onExplanation=event=>{if(event.target instanceof Element&&event.target.closest('[data-word-open-explanation]'))activity('正在查看小节讲解');};
  frame.addEventListener('load',configure);
  window.addEventListener('message',onMessage);
  root.addEventListener('play',onMedia,true);
  root.addEventListener('narration:state',onNarration);
  root.addEventListener('click',onExplanation,true);
  configure();
  return ()=>{
    command('read-clear');command('read-state',{playing:false});disposed=true;
    frame.removeEventListener('load',configure);
    window.removeEventListener('message',onMessage);
    root.removeEventListener('play',onMedia,true);
    root.removeEventListener('narration:state',onNarration);
    root.removeEventListener('click',onExplanation,true);
    paragraphs.clear();blocks.clear();
  };
}
