import './style.css';
import './integration.css';
import {ApiError} from './api';
export function el<T extends HTMLElement=HTMLElement>(id: string): T {
  const node=document.getElementById(id);
  if (!node) throw new Error('缺少 UI: '+id);
  return node as T;
}
export function escape(value: unknown): string {
  return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c] ?? c));
}
export const errorBlock='<p class="error" role="alert" data-error></p>';
export function errorText(e:unknown):string {
  if (!(e instanceof Error)) return '操作失敗';
  if (!(e instanceof ApiError) || !e.requestId) return e.message;
  if (e.status === 422 && e.message.startsWith('預算不足')) return e.message;
  if (e.status === 404 && e.message === '計畫不存在或不可存取') return e.message;
  return e.message+'（請求編號：'+e.requestId+'）';
}
export function value(form:FormData,name:string):string {return String(form.get(name)??'');}
export type Page = string|number;
export interface ViewContext {
  root:HTMLElement;
  heading:(page:Page,sub?:string)=>string;
  go:(page:Page)=>void;
  toast:(message:string)=>void;
  active:(epoch:number)=>boolean;
  bindForm:(id:string,handler:(form:FormData,active:()=>boolean)=>Promise<void>)=>void;
}
let toastTimer:ReturnType<typeof setTimeout>;
export function toast(message:string):void {
  el('toast').textContent=message;el('toast').style.display='block';
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>{el('toast').style.display='none';},4500);
}
export function bindForm(id:string,active:()=>boolean,handler:(form:FormData,active:()=>boolean)=>Promise<void>):void {
  const form=el<HTMLFormElement>(id);
  form.onsubmit=async e=>{
    e.preventDefault();
    const b=form.querySelector<HTMLButtonElement>('button[type=submit]'),error=form.querySelector<HTMLElement>('[data-error]');
    if(b?.disabled)return;if(b)b.disabled=true;if(error)error.textContent='';
    try{await handler(new FormData(form),active);}
    catch(e){if(active()&&error)error.textContent=errorText(e);}
    finally{if(b)b.disabled=false;}
  };
}
export function initTheme():void {
  const choices=el('themeChoices'),label=el('themeName');
  const themes:Record<string,string>={sand:'奶茶米杏',sage:'森系鼠尾草',rose:'柔霧藕粉'};
  function set(key:string):void {
    if(!Object.hasOwn(themes,key))key='sand';
    document.documentElement.dataset.theme=key;
    try{localStorage.setItem('freshchef-ui-theme',key);}catch{}
    choices.replaceChildren();
    for(const [k,name] of Object.entries(themes)){
      const b=document.createElement('button');b.type='button';b.className='theme-choice';b.dataset.choice=k;
      b.setAttribute('aria-label',name);b.title=name;b.setAttribute('aria-pressed',String(key===k));b.append(document.createElement('i'));b.onclick=()=>set(k);choices.append(b);
    }
    label.textContent=themes[key];
  }
  let saved='sand';try{saved=localStorage.getItem('freshchef-ui-theme')??'sand';}catch{}
  set(saved);
}
