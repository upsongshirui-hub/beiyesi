// Deterministic video frames share the lesson's slide renderer and safe markup.
import {renderNarrationPlayer} from './narration-player.js?v=20261224-video-opt2';

const VIDEO_LAYOUT_LABELS={
  question:'问题导入',statement:'核心观点',formula:'核心公式',points:'核心要点',
  compare:'对比辨析',steps:'分步推导',figure:'图示讲解',chart:'数据演示',
  table:'案例演算',summary:'要点小结',
};

export function paintNarrationVideo(root, scene, sentenceIndex, sceneNumber=1, images={}) {
  root.innerHTML=renderNarrationPlayer({narration:{scenes:[scene]}});
  const slide=root.querySelector('.nar-slide');
  const badge=VIDEO_LAYOUT_LABELS[scene?.layout]||'教学讲解';
  slide.querySelector('.nar-slide-head span').textContent=`${String(sceneNumber).padStart(2,'0')} · ${badge}`;
  const elements=[...slide.querySelectorAll('[data-el]')];
  const find=id=>elements.find(element=>element.dataset.el===id);
  for(const sentence of scene.sentences)for(const action of sentence.actions||[])
    if(['reveal','show'].includes(action.type))find(action.element_id)?.classList.add('is-pending');
  for(const sentence of scene.sentences.slice(0,sentenceIndex+1))for(const action of sentence.actions||[]){
    const target=find(action.element_id);if(!target)continue;
    if(['show','reveal'].includes(action.type))target.classList.add('is-in');
    if(action.type==='highlight')target.classList.add('is-on');
    if(action.type==='spotlight'){slide.classList.add('has-spotlight');target.classList.add('is-spot');}
    if(action.type==='mark'){target.classList.add('is-in');target.querySelectorAll('[data-mark]').forEach(node=>{if(node.dataset.mark===action.text)node.classList.add('is-marked');});}
    if(action.type==='compare'){target.classList.add('is-compare');const second=action.second_element_id?find(action.second_element_id):null;second?.classList.add('is-compare');slide.classList.add('has-compare');}
    if(action.type==='callout'){target.classList.add('is-callout');target.dataset.callout=action.text||'';}
    if(action.type==='zoom'){target.classList.add('is-zoom');slide.classList.add('has-zoom');}
    if(action.type==='underline'){target.classList.add('is-underline');}
    if(action.type==='laser'){slide.classList.add('has-laser');target.classList.add('is-laser');}
    if(action.type==='set_value'&&Number.isFinite(action.to_value)){
      const node=target.querySelector('[data-value]');if(node)node.textContent=`${action.to_value}${target.dataset.unit||''}`;
    }
    if(['box','arrow'].includes(action.type)){
      const node=target.querySelector('[data-hotspot]');if(node){node.hidden=false;
        Object.assign(node.style,{left:`${(action.x||0)*100}%`,top:`${(action.y||0)*100}%`,width:`${(action.width||.2)*100}%`,height:`${(action.height||.2)*100}%`});
        node.classList.toggle('nar-arrow',action.type==='arrow');}
    }
  }
  root.querySelectorAll('[data-latex]').forEach(node=>window.katex?.render(node.dataset.latex,node,{throwOnError:false,trust:false,strict:'ignore'}));
  root.querySelectorAll('img[data-asset]').forEach(node=>{const url=images[node.dataset.asset];if(url)node.src=url;});
  const subtitle=root.querySelector('[data-nar-subtitle]');subtitle.hidden=false;
  root.querySelector('[data-nar-caption]').textContent=scene.sentences[sentenceIndex].caption;
  root.querySelector('[data-nar-big-play]').hidden=true;
  const body=slide.querySelector('.nar-slide-body');
  const overlapsSubtitle=()=>{
    const subRect=subtitle.getBoundingClientRect();
    if(!subRect.height)return false;
    const children=[...body.children];
    if(!children.length)return false;
    const lastBottom=Math.max(...children.map(el=>el.getBoundingClientRect().bottom));
    return lastBottom>subRect.top-12;
  };
  let fit=1;
  while(fit>.55&&(slide.scrollHeight>slide.clientHeight+1||body.scrollHeight>body.clientHeight+2||body.scrollWidth>body.clientWidth+1||overlapsSubtitle())){
    fit=Math.max(.55,Number((fit-.05).toFixed(2)));
    slide.style.setProperty('--fit',String(fit));
  }
}
