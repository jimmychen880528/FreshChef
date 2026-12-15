/** UI-012 採買清單，勾選只表示已買，不會修改庫存。 */
import {createShoppingActions} from './shopping_actions';
import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import {cleanText,quantity,productPage} from './market_rules';
export interface ShoppingDraft {name:string;quantity:number;unit:string;checked:boolean}
export interface ShoppingItem extends ShoppingDraft {id:number}
export function shoppingPayload(f:FormData):ShoppingDraft{
  return {name:cleanText(f.get('name'),80),quantity:quantity(value(f,'quantity')),unit:cleanText(f.get('unit'),30),checked:f.has('checked')};
}
export function shoppingChanges(next:ShoppingDraft,previous:ShoppingItem):Partial<ShoppingDraft>{
  return {...(next.name!==previous.name?{name:next.name}:{}),...(next.quantity!==previous.quantity?{quantity:next.quantity}:{}),
    ...(next.unit!==previous.unit?{unit:next.unit}:{}),...(next.checked!==previous.checked?{checked:next.checked}:{})};
}
export function createShopping(ctx:ViewContext,prefill:(item:ShoppingItem)=>void){
  const {root,heading,go,toast,active,bindForm}=ctx;
  const actions=createShoppingActions(ctx,x=>{prefill(x);go(productPage(x.name));});
  let filter='all',editing:number|null=null;
  const reset=()=>{filter='all';editing=null;actions.reset();};
  async function show(n:number){
    root.innerHTML=heading(12,'管理採買與入庫')+'<p>讀取中…</p>';
    try{
      const rows=await api<ShoppingItem[]>('member','/shopping/items');if(!active(n))return;
      const selected=rows.find(x=>x.id===editing);
      const pending=rows.filter(x=>!x.checked).length,shown=rows.filter(x=>filter==='all'||(filter==='checked')===x.checked);
      root.innerHTML=heading(12,'勾選已買後，再確認入庫')+
        '<div class="summary-grid"><div class="metric"><span>全部</span><strong>'+rows.length+'</strong></div><div class="metric"><span>待採買</span><strong>'+pending+'</strong></div><div class="metric"><span>已採買</span><strong>'+(rows.length-pending)+'</strong></div></div>'+
        '<form id="shopping-form" class="card form"><h2>'+ (selected?'編輯採買項目':'新增採買項目')+'</h2><div class="filter-grid"><label>品名<input required name="name" maxlength="80" value="'+E(selected?.name??'')+'"></label><label>數量<input required name="quantity" type="number" min="0.001" max="999999" step="0.001" value="'+E(selected?.quantity??1)+'"></label><label>單位<input required name="unit" maxlength="30" value="'+E(selected?.unit??'')+'" placeholder="例如：顆、包、g"></label></div><label class="check-row"><input name="checked" type="checkbox" '+(selected?.checked?'checked':'')+'>已採買</label>'+errorBlock+'<div class="bar"><button type="submit" class="primary">'+(selected?'儲存修改':'＋ 新增')+'</button>'+(selected?'<button id="shopping-cancel" type="button">取消編輯</button>':'')+'</div></form>'+
        '<section class="card"><p>線上比價會將食材名稱送至支援搜尋的賣場，報價以單包為單位。</p><div class="bar">'+[['all','全部'],['pending','待採買'],['checked','已採買']].map(([v,l])=>'<button data-shop-filter="'+v+'" aria-pressed="'+(filter===v)+'" class="'+(filter===v?'primary':'')+'">'+l+'</button>').join('')+'<a class="action" href="#13">賣場比價</a><button id="m7-restock" type="button" '+(rows.some(x=>x.checked)?'':'disabled')+'>買完入庫</button></div><p class="muted">勾選不會自動入庫。按「比價」查詢五家賣場的線上價格。</p><p class="error" id="shopping-error" role="alert"></p>'+
        (shown.map(x=>'<div class="listrow shopping-row"><div class="grow"><h3>'+E(x.name)+'</h3><p>'+E(x.quantity)+' '+E(x.unit)+' · '+(x.checked?'已買':'待買')+'</p></div><div class="bar"><button id="shop-toggle-'+x.id+'">'+(x.checked?'改待買':'標記已買')+'</button><button id="shop-edit-'+x.id+'">編輯</button><button id="shop-price-'+x.id+'">比價</button><button class="danger" id="shop-delete-'+x.id+'">刪除</button></div></div><div id="m7-price-'+x.id+'"></div>').join('')||'<p class="empty">目前無符合項目。</p>')+'</section><div id="m7-summary"></div><div id="m7-intake"></div>';

      bindForm('shopping-form',async(f,alive)=>{
        const d=shoppingPayload(f);
        if(selected){
          const data=shoppingChanges(d,selected);
          if(Object.keys(data).length)await api('member','/shopping/items/'+selected.id,{method:'PATCH',data});
        }else await api('member','/shopping/items',{method:'POST',data:d});
        if(alive()){editing=null;toast('採買清單已更新');go(12);}
      });
      if(selected)el('shopping-cancel').onclick=()=>{editing=null;go(12);};
      root.querySelectorAll<HTMLButtonElement>('[data-shop-filter]').forEach(b=>b.onclick=()=>{filter=b.dataset.shopFilter??'all';go(12);});
      const all=root.querySelector<HTMLButtonElement>('[data-shop-filter="all"]');
      if(all)all.id='m7-all';
      actions.bind(n,rows,shown);
      for(const x of shown){
        el('shop-edit-'+x.id).onclick=()=>{editing=x.id;go(12);};
        const action=(id:string,fn:()=>Promise<unknown>)=>{
          const b=el<HTMLButtonElement>(id);b.onclick=async()=>{if(b.disabled)return;b.disabled=true;el('shopping-error').textContent='';try{await fn();if(active(n)){if(editing===x.id)editing=null;toast('採買清單已更新');go(12);}}catch(e){if(active(n))el('shopping-error').textContent=errorText(e);}finally{b.disabled=false;}};
        };
        action('shop-toggle-'+x.id,()=>api('member','/shopping/items/'+x.id,{method:'PATCH',data:{checked:!x.checked}}));
        action('shop-delete-'+x.id,async()=>{if(!confirm('確定刪除此採買項目？庫存不受影響。'))throw Error('已取消刪除');return api('member','/shopping/items/'+x.id,{method:'DELETE'});});
      }
    }catch(e){if(active(n)){root.innerHTML=heading(12,'讀取失敗')+'<div class="card">'+errorBlock+'<button id="shopping-retry">重試</button></div>';root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);el('shopping-retry').onclick=()=>go(12);}}
  }
  return {show,reset};
}
