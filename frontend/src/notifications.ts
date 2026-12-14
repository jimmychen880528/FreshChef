/** UI-018：過期／即將到期通知。由後端計算與生成，沒有假資料。 */
import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,tipLine,type ViewContext} from './common';
export interface Notification {id:number;ingredient_id:number;type:'expired'|'expiring';message:string;read:boolean;created_at:string;tip?:string|null}
export type Days='1'|'3'|'5';
export function notificationQuery(days:Days,unread:boolean):string{
  return '/notifications?'+new URLSearchParams({days,unread_only:String(unread)});
}
const button=(label:string,id:string)=>'<button id="'+id+'" type="button">'+label+'</button>';
export function createNotifications({root,heading,go,toast,active}:ViewContext){
  let days:Days='3',unread=false;
  const reset=()=>{days='3';unread=false;};
  async function show(n:number){
    root.innerHTML=heading(18,'站內效期提醒')+'<p>讀取中…</p>';
    try{
      const items=await api<Notification[]>('member',notificationQuery(days,unread));
      if(!active(n))return;
      root.innerHTML=heading(18,'載入時依現有庫存產生效期提醒；不是背景推播。')+
        '<form id="notice-filter" class="card filter-grid"><label>效期範圍<select name="days">'+
        (['1','3','5'] as const).map(d=>'<option value="'+d+'" '+(d===days?'selected':'')+'>'+d+' 天內</option>').join('')+
        '</select></label><label class="check-row"><input type="checkbox" name="unread" '+(unread?'checked':'')+'>只顯示未讀</label><button type="submit">重新查詢</button></form>'+
        '<div class="bar">'+button('全部標記已讀','read-all')+'<a class="text-link" href="#4/expiring">查看即將到期食材</a></div>'+errorBlock+
        '<div class="section-title"><h2>效期通知</h2><span class="muted">符合 '+items.length+' 筆'+(unread?'（只顯示未讀）':'')+'</span></div><div class="card">'+
        (items.length?items.map(x=>'<div class="listrow notice-row"><div class="grow"><span class="tag '+(x.type==='expired'?'danger':'warn')+'">'+(x.type==='expired'?'已過期':'即將到期')+'</span> <span class="muted">'+(x.read?'已讀':'未讀')+'</span><p>'+E(x.message)+'</p>'+tipLine(x.tip)+'<small>'+E(x.created_at?new Date(x.created_at).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'}):'')+'</small></div><a class="text-link" href="#6/'+E(x.ingredient_id)+'">查看食材</a>'+button(x.read?'標記未讀':'標記已讀','notice-'+x.id)+'</div>').join(''):'沒有符合條件的提醒。')+'</div>'+
        '<p class="muted">全部標記已讀會更新目前帳號已產生的所有通知（包含未顯示的歷史提醒）。效期僅供管理參考，不代表食用安全。</p>';
      const form=el<HTMLFormElement>('notice-filter');
      form.onsubmit=e=>{
        e.preventDefault();const f=new FormData(form),d=value(f,'days');
        if(d==='1'||d==='3'||d==='5')days=d;unread=f.has('unread');go(18);
      };
      const action=(id:string,fn:()=>Promise<unknown>,msg:string)=>{
        const b=el<HTMLButtonElement>(id);
        b.onclick=async()=>{
          if(b.disabled)return;b.disabled=true;
          const err=root.querySelector<HTMLElement>('[data-error]');if(err)err.textContent='';
          try{await fn();if(active(n)){toast(msg);go(18);}}
          catch(e){if(active(n)&&err)err.textContent=errorText(e);}
          finally{b.disabled=false;}
        };
      };
      action('read-all',()=>api('member','/notifications/read-all',{method:'POST'}),'所有既有提醒已標記已讀');
      for(const x of items)action('notice-'+x.id,()=>api('member','/notifications/'+x.id,{method:'PATCH',data:{read:!x.read}}),x.read?'已標記未讀':'已標記已讀');
    }catch(e){
      if(active(n)){
        root.innerHTML=heading(18,'通知讀取失敗')+'<div class="card">'+errorBlock+button('重試','notice-retry')+'</div>';
        root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);el('notice-retry').onclick=()=>go(18);
      }
    }
  }
  return {show,reset};
}
