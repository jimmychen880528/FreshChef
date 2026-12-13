/** UI-023：管理者展示報價草稿與正式報價唯讀。所有寫入使用整批 PUT。 */
import {api,token,ApiError} from './api';
import {el,escape as E,errorText,errorBlock,bindForm,toast,value} from './common';
import {marketStores,scaled,cleanText,safeSource,type PriceOffer} from './market_rules';

const stocks={unknown:'未知',in_stock:'有貨（報價時）',out_of_stock:'缺貨（報價時）'} as const;
const fields=['store','product_name','price','package_quantity','unit','availability'] as const;
type Field=typeof fields[number];
export type OfferDraft=Record<Field,string>;
export function toDraft(o:PriceOffer):OfferDraft{
  if(o.source_type!=='demo'||o.source_url!==null||o.observed_at!==null||o.currency!=='TWD')throw Error('正式來源報價不可進入編輯草稿');
  return {store:o.store,product_name:o.product_name,price:String(o.price),package_quantity:String(o.package_quantity),unit:o.unit,availability:o.availability};
}
export const emptyDraft=():OfferDraft=>({store:'全聯',product_name:'',price:'',package_quantity:'',unit:'',availability:'unknown'});
export function demoPayload(rows:OfferDraft[]){
  if(!Array.isArray(rows)||rows.length>500)throw Error('展示報價最多 500 筆');
  const keys=new Set<string>();
  const offers=rows.map((r,i):PriceOffer=>{
    try{
      if(Object.keys(r).length!==fields.length||fields.some(k=>typeof r[k]!=='string'))throw Error('草稿欄位不完整或包含不可編輯欄位');
      if(!marketStores.some(s=>s===r.store)||!Object.hasOwn(stocks,r.availability))throw Error('賣場或庫存狀態不合法');
      const o:PriceOffer={store:r.store,product_name:cleanText(r.product_name,80),price:Number(scaled(r.price,2))/100,currency:'TWD',
        package_quantity:Number(scaled(r.package_quantity,3))/1000,unit:cleanText(r.unit,30),source_type:'demo',source_url:null,
        observed_at:null,availability:r.availability as PriceOffer['availability']};
      const key=JSON.stringify([o.store,o.product_name,o.unit,o.package_quantity]);
      if(keys.has(key))throw Error('同賣場、品名、單位、包裝量重複');keys.add(key);
      return o;
    }catch(e){throw Error('第 '+(i+1)+' 筆：'+errorText(e));}
  });
  return {offers};
}
/** 依全欄位比對、不依賴列順序；只是前端預檢，不是 API 版本鎖。 */
export function demoSignature(rows:PriceOffer[]){
  return JSON.stringify(rows.filter(o=>o.source_type==='demo').map(o=>JSON.stringify([
    o.store,o.product_name,o.price,o.currency,o.package_quantity,o.unit,o.source_type,o.source_url,o.observed_at,o.availability
  ])).sort());
}

type Options={root:HTMLElement;title:(page:string,sub:string)=>string;go:(page:string)=>void;active:(n:number)=>boolean};
const opt=(v:string,label:string,chosen:string)=>'<option value="'+E(v)+'" '+(v===chosen?'selected':'')+'>'+E(label)+'</option>';
const input=(k:Field,v:string,extra:string)=>'<input name="'+k+'" value="'+E(v)+'" '+extra+'>';
const source=(o:PriceOffer)=>{
  const u=safeSource(o.source_url);
  return (u?'<a href="'+E(u)+'" target="_blank" rel="noopener noreferrer">來源連結</a>':'來源缺漏／不安全網址不連結')+'<p class="muted">'+E(o.observed_at??'時間缺漏')+'</p>';
};
export function createAdminPrices({root,title,go,active}:Options){
  let draft:OfferDraft[]=[],verified:PriceOffer[]=[],baseline='',loaded=false,dirty=false,busy=false,stale=false,generation=0;
  const reset=()=>{draft=[];verified=[];baseline='';loaded=false;dirty=false;busy=false;stale=false;generation++;};
  function loadRows(rows:PriceOffer[]){
    draft=rows.filter(o=>o.source_type==='demo').map(toDraft);
    verified=rows.filter(o=>o.source_type==='verified');
    baseline=demoSignature(rows);loaded=true;dirty=false;stale=false;
  }
  const row=(r:OfferDraft,i:number)=>'<tr data-offer="'+i+'"><td>'+String(i+1)+'</td><td><select name="store" aria-label="賣場">'+marketStores.map(s=>opt(s,s,r.store)).join('')+'</select></td>'+
    '<td>'+input('product_name',r.product_name,'required maxlength="80" aria-label="品名"')+'</td>'+
    '<td>'+input('price',r.price,'type="number" min="0.01" max="999999" step="0.01" required aria-label="包價"')+'</td>'+
    '<td>'+input('package_quantity',r.package_quantity,'type="number" min="0.001" max="999999" step="0.001" required aria-label="包裝量"')+'</td>'+
    '<td>'+input('unit',r.unit,'required maxlength="30" aria-label="單位"')+'</td>'+
    '<td><select name="availability" aria-label="供貨狀態">'+Object.entries(stocks).map(([k,v])=>opt(k,v,r.availability)).join('')+'</select></td>'+
    '<td><button type="button" class="danger" data-remove="'+i+'">移除</button></td></tr>';
  function draw(n:number){
    if(!active(n))return;
    root.innerHTML=title('展示報價','合成展示價整批維護；有來源報價唯讀')+
      '<p class="notice">展示價不是即時或真實售價。儲存會替換伺服器所有 demo 報價，包括刪除沒有保留的項目，空清單將清除全部 demo。正式有來源報價不修改。契約無版本鎖，請避免多人同時維護。</p>'+
      '<form id="price-form" class="card form"><div class="bar"><h2>展示報價草稿 '+draft.length+'／500 筆</h2><button id="add-offer" type="button" '+(draft.length>=500?'disabled':'')+'>新增一筆</button><button id="clear-offers" type="button" class="danger" '+(!draft.length?'disabled':'')+'>清空草稿</button><button id="reload-offers" type="button">重新載入</button></div>'+
      '<p id="price-dirty" class="muted">'+(stale?'伺服器資料已變更或上次儲存結果未確認，須重新載入才可儲存。':dirty?'有未儲存草稿':'已載入伺服器資料')+'</p>'+
      (draft.length?'<div class="admin-table-wrap"><table class="admin-table price-edit-table"><thead><tr>'+['#','賣場','商品','包價（TWD）','每包量','單位','供貨狀態','動作'].map(h=>'<th scope="col">'+h+'</th>').join('')+'</tr></thead><tbody>'+draft.map(row).join('')+'</tbody></table></div>':'<p>展示草稿為空。</p>')+
      '<p class="notice">可先編輯、多筆新增或移除；草稿不會即時寫入。輸入 REPLACE 並再次確認才整批提交。</p><label>確認字樣<input name="confirmation" required autocomplete="off" placeholder="REPLACE"></label>'+errorBlock+
      '<button type="submit" class="primary" '+(stale?'disabled':'')+'>確認整批儲存展示價</button></form>'+
      '<section class="card"><h2>有來源觀測報價（唯讀） '+verified.length+' 筆</h2><p class="muted">觀測值不代表現況；本頁不提供正式來源寫入。</p>'+
      (verified.length?'<div class="admin-table-wrap"><table class="admin-table"><thead><tr>'+['賣場','品名','包價','每包量','供貨','來源／觀測時間'].map(h=>'<th scope="col">'+h+'</th>').join('')+'</tr></thead><tbody>'+verified.map(o=>'<tr><td>'+E(o.store)+'</td><td>'+E(o.product_name)+'</td><td>'+E(o.currency)+' '+E(o.price)+'</td><td>'+E(o.package_quantity)+' '+E(o.unit)+'</td><td>'+E(stocks[o.availability]??'未知')+'</td><td>'+source(o)+'</td></tr>').join('')+'</tbody></table></div>':'<p>目前沒有有來源報價。</p>')+'</section>';
    const form=el<HTMLFormElement>('price-form');
    const markDirty=()=>{dirty=true;if(!stale)el('price-dirty').textContent='有未儲存草稿';};
    function change(e:Event){
      const target=e.target;
      if(!(target instanceof HTMLInputElement||target instanceof HTMLSelectElement))return;
      const tr=target.closest<HTMLElement>('[data-offer]'),field=target.name as Field;
      if(!tr||!fields.includes(field)||busy)return;
      const current=draft[Number(tr.dataset.offer)];if(current){current[field]=target.value;markDirty();}
    }
    form.oninput=change;form.onchange=change;
    el('add-offer').onclick=()=>{if(busy||draft.length>=500)return;draft.push(emptyDraft());dirty=true;draw(n);};
    el('clear-offers').onclick=()=>{if(busy||!confirm('清空目前草稿？尚未寫入伺服器。'))return;draft=[];dirty=true;draw(n);};
    form.querySelectorAll<HTMLButtonElement>('[data-remove]').forEach(b=>b.onclick=()=>{if(busy)return;draft.splice(Number(b.dataset.remove),1);dirty=true;draw(n);});
    el('reload-offers').onclick=()=>{if(busy||(dirty||stale)&&!confirm('重新載入將捨棄本機未儲存草稿，確定？'))return;loaded=false;go('prices');};
    bindForm('price-form',()=>active(n),async(f,alive)=>{
      if(busy||stale)throw Error('請先確認伺服器最新資料');
      if(value(f,'confirmation')!=='REPLACE')throw Error('請輸入 REPLACE');
      const data=demoPayload(draft);
      if(!confirm(data.offers.length?'確定以 '+data.offers.length+' 筆完整替換所有展示報價？有來源報價不變。':'確定清除全部展示報價？有來源報價不變。'))return;
      const g=generation,t=token('admin'),controls=[...form.querySelectorAll<HTMLInputElement|HTMLSelectElement|HTMLButtonElement>('input,select,button')];
      const state=controls.map(c=>c.disabled);busy=true;controls.forEach(c=>c.disabled=true);
      let sent=false;
      try{
        const latest=await api<PriceOffer[]>('admin','/admin/price-offers');
        if(g!==generation||t!==token('admin')||!alive())return;
        if(demoSignature(latest)!==baseline){stale=true;throw Error('伺服器展示報價已變更，請重新載入後再編輯');}
        sent=true;
        const saved=await api<PriceOffer[]>('admin','/admin/price-offers',{method:'PUT',data});
        if(g!==generation||t!==token('admin'))return;
        loadRows([...saved,...latest.filter(x=>x.source_type==='verified')]);
        toast('展示報價已整批儲存：'+saved.length+' 筆');if(alive())draw(n);
      }catch(e){
        if(g!==generation||t!==token('admin'))return;
        if(sent&&(!(e instanceof ApiError)||e.status===0||e.status>=500)){stale=true;throw Error(errorText(e)+'；儲存結果未確認，請先重新載入再決定是否重送。');}
        throw e;
      }finally{
        if(g===generation){
          busy=false;
          controls.forEach((c,i)=>c.disabled=state[i]);
          if(stale&&alive()&&document.getElementById('price-dirty')){el('price-dirty').textContent='須重新載入伺服器資料才可儲存。';}
        }
      }
    });
  }
  async function show(n:number){
    if(busy){root.innerHTML=title('展示報價','上一筆請求處理中')+'<button id="price-refresh">重新讀取</button>';el('price-refresh').onclick=()=>go('prices');return;}
    if(loaded){draw(n);return;}
    root.innerHTML=title('展示報價','讀取資料中')+'<p>讀取中…</p>';
    try{
      const rows=await api<PriceOffer[]>('admin','/admin/price-offers');
      if(!active(n))return;loadRows(rows);draw(n);
    }catch(e){
      if(!active(n))return;
      root.innerHTML=title('展示報價','讀取失敗')+'<div class="card">'+errorBlock+'<button id="price-refresh">重新讀取</button></div>';
      root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);el('price-refresh').onclick=()=>go('prices');
    }
  }
  return {show,reset};
}
