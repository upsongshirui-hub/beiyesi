// Preserve explicit open and closed choices across renders, scoped to the viewed document.
export function createDisclosureState(root){
  const scopes=new Map();
  let currentScope=null;
  function entries(){
    const occurrences=new Map(),keys=new Map();
    return [...root.querySelectorAll('details')].map(node=>{
      const summary=[...node.children].find(child=>child.tagName==='SUMMARY');
      const label=(summary?.textContent||'').replace(/[（(][^）)]*[）)]/g,'').replace(/\d+(?:\.\d+)?/g,'#').replace(/\s+/g,' ').trim();
      const parent=node.parentElement?.closest('details');
      const own=node.dataset.disclosureKey||node.id||`${node.className}|${label}`;
      const base=JSON.stringify([parent?keys.get(parent)||'':'',own]);
      const occurrence=occurrences.get(base)||0;
      occurrences.set(base,occurrence+1);
      const key=JSON.stringify([base,occurrence]);
      keys.set(node,key);
      return {node,key};
    });
  }
  function remember(){
    if(currentScope===null)return;
    const choices=scopes.get(currentScope)||new Map();
    for(const {node,key} of entries())choices.set(key,node.open);
    scopes.set(currentScope,choices);
  }
  function restore(scope){
    currentScope=String(scope);
    const choices=scopes.get(currentScope);
    if(!choices)return;
    for(const {node,key} of entries())if(choices.has(key))node.open=choices.get(key);
  }
  function leave(){remember();currentScope=null;}
  return {remember,restore,leave};
}
