import {useState} from "react";
import {useSession} from "@/yingyong/huihua";

export function stored(key:string){try{return key?sessionStorage.getItem(key):null;}catch{return null;}}
export function store(key:string,value:string|null){
  if(!key)return;
  try{if(value===null)sessionStorage.removeItem(key);else sessionStorage.setItem(key,value);}catch{/* 标签页限制存储时仍保留当前输入 */}
}
// 只在同一标签页按成员、任务单和状态恢复输入；封存后不自动重放写请求。
export function useDraftKey(name:string){
  const {user}=useSession();
  return `town-input:${user?.id}:${name}`;
}
export function useDraft<T>(key:string, initial:T){
  const [value,setValue]=useState<T>(()=>{
    try {const raw=stored(key);return raw?JSON.parse(raw,(_,v)=>v==="__empty_number__"?NaN:v):initial;}catch{return initial;}
  });
  function set(next:T){setValue(next);store(key,JSON.stringify(next,(_,v)=>Number.isNaN(v)?"__empty_number__":v));}
  function clear(){store(key,null);setValue(initial);}
  return [value,set,clear] as const;
}
