/** 剩餘／已用完提示：判斷哪些食材需要詢問、已用完後詢問是否加入採買清單。只用既有 API。 */
import {api} from './api';
import {escape as E,errorText} from './common';
import {cleanText,quantity} from './market_rules';
import type {Ingredient} from './inventory';
import type {ShoppingDraft,ShoppingItem} from './shopping';

/** 超過幾天沒有確認或更新、仍標示有剩餘時，首頁詢問「還有剩嗎？」。 */
export const STALE_DAYS=14;
const DEFAULT_UNIT='份';

function taipeiDay(iso:string):string|null{
  const d=new Date(iso);
  if(Number.isNaN(d.getTime()))return null;
  return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Taipei',year:'numeric',month:'2-digit',day:'2-digit'}).format(d);
}
function validDay(v:unknown):v is string{return typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&!Number.isNaN(Date.parse(v+'T00:00:00Z'));}
export function daysBetween(from:string,to:string):number{return Math.round((Date.parse(to+'T00:00:00Z')-Date.parse(from+'T00:00:00Z'))/86400000);}

/** 最後確認日：以 updated_at（台北日期）為準；後端在任何修改、狀態變更或「還有剩」確認時都會更新它。沒有 updated_at 才退回購買日。 */
export function lastTouched(x:Pick<Ingredient,'purchase_date'|'updated_at'>):string|null{
  const updated=x.updated_at?taipeiDay(x.updated_at):null;
  return updated??(validDay(x.purchase_date)?x.purchase_date:null);
}
/** 有剩餘，且已過期或超過 STALE_DAYS 天沒有確認或更新。 */
export function needsStockCheck(x:Ingredient,today:string,days=STALE_DAYS):boolean{
  if(x.stock_status!=='remaining')return false;
  if(x.status==='expired')return true;
  const t=lastTouched(x);
  return !!t&&daysBetween(t,today)>days;
}
export function stockCheckReason(x:Ingredient,today:string):string{
  if(x.status==='expired')return '已過期'+(x.expiry_date?'（'+x.expiry_date+'）':'');
  const t=lastTouched(x);
  return t?'已經 '+daysBetween(t,today)+' 天沒有確認還有沒有剩':'';
}

export type ShoppingPlan={action:'create'}|{action:'raise';id:number;quantity:number}|{action:'exists';id:number;quantity:number};
/** 沿用後端 from-recipe 的合併規則：同名同單位的待買項目只保留一筆，數量取較大值；已勾選（已買）的不合併。 */
export function shoppingPlan(rows:ShoppingItem[],d:ShoppingDraft):ShoppingPlan{
  const same=rows.filter(r=>!r.checked&&r.name===d.name&&r.unit===d.unit).sort((a,b)=>b.quantity-a.quantity||a.id-b.id)[0];
  if(!same)return {action:'create'};
  return d.quantity>same.quantity?{action:'raise',id:same.id,quantity:d.quantity}:{action:'exists',id:same.id,quantity:same.quantity};
}
export function depletedDraft(name:string,f:FormData):ShoppingDraft{
  return {name:cleanText(name,80),quantity:quantity(String(f.get('quantity')??'')),unit:cleanText(f.get('unit'),30),checked:false};
}
export function planMessage(name:string,p:ShoppingPlan,unit:string):string{
  if(p.action==='create')return '已將「'+name+'」加入採買清單';
  if(p.action==='raise')return '採買清單已有待買的「'+name+'」，數量已提高為 '+p.quantity+' '+unit;
  return '採買清單已有待買的「'+name+'」（'+p.quantity+' '+unit+'），未重複新增';
}
async function addToShopping(d:ShoppingDraft):Promise<string>{
  const rows=await api<ShoppingItem[]>('member','/shopping/items');
  const p=shoppingPlan(rows,d);
  if(p.action==='create')await api('member','/shopping/items',{method:'POST',data:d});
  else if(p.action==='raise')await api('member','/shopping/items/'+p.id,{method:'PATCH',data:{quantity:p.quantity}});
  return planMessage(d.name,p,d.unit);
}
async function defaultUnit(x:{name:string;catalog_id?:number|null}):Promise<string|null>{
  if(x.catalog_id==null)return null;
  const found=await api<{id:number;default_unit?:string}[]>('member','/ingredients/catalog?'+new URLSearchParams({keyword:x.name}));
  return found.find(c=>c.id===x.catalog_id)?.default_unit||null;
}

/** 本次開啟頁面期間已回答過的食材，不重複詢問。 */
const answered=new Set<number>();
export interface PromptItem {id:number;name:string;catalog_id?:number|null}
/** 在 container 內為每個已用完食材顯示「要加入採買清單嗎？」；按「否」只關閉提示，不影響已用完狀態。 */
export function showShoppingPrompts(container:HTMLElement,items:PromptItem[],alive:()=>boolean,toast:(m:string)=>void):void{
  for(const x of items){
    if(answered.has(x.id)||container.querySelector('#shop-prompt-'+x.id))continue;
    const card=document.createElement('div');card.className='notice shop-prompt';card.id='shop-prompt-'+x.id;
    card.innerHTML='<p><strong>「'+E(x.name)+'」已用完，要加入採買清單嗎？</strong></p><form class="form shop-prompt-form"><div class="filter-grid"><label>數量<input name="quantity" type="number" min="0.001" max="999999" step="0.001" value="1" required></label><label>單位<input name="unit" maxlength="30" value="'+DEFAULT_UNIT+'" required placeholder="例如：顆、包、g"></label></div><p class="error" role="alert" data-error></p><div class="bar"><button type="submit" class="primary">是，加入採買清單</button><button type="button" data-no>否</button></div></form>';
    container.append(card);
    const form=card.querySelector('form')!,unit=form.elements.namedItem('unit') as HTMLInputElement,error=card.querySelector<HTMLElement>('[data-error]')!;
    let unitEdited=false;unit.addEventListener('input',()=>{unitEdited=true;});
    defaultUnit(x).then(u=>{if(u&&!unitEdited&&alive())unit.value=u;}).catch(()=>{});
    const done=(text:string)=>{answered.add(x.id);card.replaceChildren(Object.assign(document.createElement('p'),{className:'muted',textContent:text}));};
    card.querySelector<HTMLButtonElement>('[data-no]')!.onclick=()=>done('「'+x.name+'」未加入採買清單。');
    form.onsubmit=async e=>{
      e.preventDefault();
      const b=form.querySelector<HTMLButtonElement>('button[type=submit]')!;
      if(b.disabled)return;b.disabled=true;error.textContent='';
      try{const m=await addToShopping(depletedDraft(x.name,new FormData(form)));if(alive()){done(m);toast(m);}}
      catch(err){if(alive())error.textContent=errorText(err);}
      finally{b.disabled=false;}
    };
  }
}

/** 首頁「還有剩嗎？」：按「還有剩」會呼叫 consume remaining，後端記下確認時間，14 天內不再詢問。 */
export function stockCheckItems(items:Ingredient[],today:string):Ingredient[]{
  return items.filter(x=>needsStockCheck(x,today));
}
export function showStockCheck(container:HTMLElement,items:Ingredient[],today:string,alive:()=>boolean,toast:(m:string)=>void):void{
  const list=stockCheckItems(items,today);
  if(!list.length){container.hidden=true;container.replaceChildren();return;}
  container.hidden=false;
  container.innerHTML='<div class="panel-head"><h3>還有剩嗎？</h3><span class="muted">這些食材已過期，或超過 '+STALE_DAYS+' 天沒有確認，看一下冰箱再回答吧</span></div><div class="stock-check-list">'+
    list.map(x=>'<div class="listrow stock-check-row" id="stock-check-'+x.id+'"><div class="grow"><a class="text-link" href="#6/'+E(x.id)+'">'+E(x.name)+'</a><p class="muted">'+E(stockCheckReason(x,today))+'</p><p class="error" role="alert" data-error></p></div><div class="bar"><button type="button" data-act="keep">還有剩</button><button type="button" data-act="depleted" class="danger">已用完</button><button type="button" data-act="delete" class="danger">刪除</button></div></div>').join('')+'</div>';
  const refresh=()=>{if(!container.querySelector('.stock-check-row'))container.hidden=true;};
  for(const x of list){
    const row=container.querySelector<HTMLElement>('#stock-check-'+x.id)!,error=row.querySelector<HTMLElement>('[data-error]')!;
    for(const b of row.querySelectorAll<HTMLButtonElement>('[data-act]'))b.onclick=async()=>{
      const act=b.dataset.act;
      if(act==='depleted'&&!confirm('確定標記「'+x.name+'」已用完？此狀態不可恢復。'))return;
      if(act==='delete'&&!confirm('確定刪除「'+x.name+'」？它將不再出現在庫存。'))return;
      for(const other of row.querySelectorAll<HTMLButtonElement>('button'))other.disabled=true;
      error.textContent='';
      try{
        if(act==='keep'){
          await api('member','/ingredients/'+x.id+'/consume',{method:'POST',data:{stock_status:'remaining'}});
          if(!alive())return;
          toast('已記下「'+x.name+'」還有剩，'+STALE_DAYS+' 天內不會再問');row.remove();refresh();
        }else if(act==='depleted'){
          await api('member','/ingredients/'+x.id+'/consume',{method:'POST',data:{stock_status:'depleted'}});
          if(!alive())return;
          toast('「'+x.name+'」已標記用完');
          const slot=document.createElement('div');row.replaceWith(slot);
          showShoppingPrompts(slot,[x],alive,toast);
        }else{
          await api('member','/ingredients/'+x.id,{method:'DELETE'});
          if(!alive())return;
          toast('「'+x.name+'」已刪除');row.remove();refresh();
        }
      }catch(e){if(alive()){error.textContent=errorText(e);for(const other of row.querySelectorAll<HTMLButtonElement>('button'))other.disabled=false;}}
    };
  }
}
