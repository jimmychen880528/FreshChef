/** 原 V1.3.5 庫存畫面及操作邏輯；資料全部由 FastAPI 取得。 */
import {api as request} from './api';
import {el,escape as E,errorBlock,errorText,value,tipLine,type ViewContext} from './common';
import {showShoppingPrompts} from './stock_prompts';
export type Storage='refrigerated'|'frozen'|'room_temperature';
export type Status='expired'|'expiring'|'fresh'|'unknown'|'depleted';
export interface Category {id:number;name:string;active:boolean}
export interface Catalog {id:number;name:string;category_ids?:number[];default_unit?:string}
export interface Ingredient {
  id:number;name:string;storage:Storage|null;category_ids?:number[];catalog_id?:number|null;
  purchase_date?:string|null;expiry_date?:string|null;opened_date?:string|null;
  expiry_source?:string;notes?:string;stock_status:'remaining'|'depleted';status:Status;updated_at?:string;
  /** 選填：到期清單的保存建議（後端擴充）。 */
  tip?:string|null;
  /** 選填（W1 擴充）：更細的到期分級、中文文字與剩餘天數；舊後端沒有這些欄位時畫面照舊。 */
  expiry_level?:ExpiryLevel;expiry_level_label?:string;days_left?:number|null;
  /** 選填：數量與單位，兩者同時有值或同時為 null。 */
  quantity?:number|null;unit?:string|null;
}
export type ExpiryLevel='expired'|'today'|'soon'|'week'|'fresh'|'unknown'|'depleted';
/** 到期分級對應的顏色：過期、今天＝紅；3 天內＝橘；其他用預設灰底。 */
const levelClass:Record<ExpiryLevel,string>={expired:'bad',today:'bad',soon:'warn',week:'',fresh:'',unknown:'',depleted:''};
/**
 * 到期分級標籤（純函式，方便 scripts/check_frontend.py 測試）。
 * 例：「3 天內到期・剩 2 天」。後端沒給 expiry_level 時回空字串，不影響舊畫面。
 */
export function levelTag(x:Pick<Ingredient,'expiry_level'|'expiry_level_label'|'days_left'>):string{
  if(!x.expiry_level||!x.expiry_level_label)return '';
  const d=x.days_left;
  const extra=d==null||d===0?'':d>0?'・剩 '+d+' 天':'・過期 '+(-d)+' 天';
  return ' <span class="tag level-tag '+levelClass[x.expiry_level]+'">'+E(x.expiry_level_label+extra)+'</span>';
}
export const UNITS=['克','公斤','毫升','公升','顆','個','包','盒','瓶','罐','條','片','把','根','塊','份'];
export const OTHER_UNIT='其他',UNIT_MAX=16;
/** 數字去掉多餘的 0：6、4.5、0.125（最多 3 位小數）。 */
export function num(n:number):string{return String(Math.round(n*1000)/1000);}
/** 「6 顆」「300 克」；沒有數量或單位時回傳空字串（呼叫端自行跳脫）。 */
export function amountText(x:{quantity?:unknown;unit?:unknown}):string{
  const u=typeof x.unit==='string'?x.unit.trim():'';
  return typeof x.quantity==='number'&&Number.isFinite(x.quantity)&&u?num(x.quantity)+' '+u:'';
}
/** 表單的數量／單位：都不填＝null；只填一個或數字不合法就丟錯。 */
export function amountFields(form:FormData):{quantity:number|null;unit:string|null}{
  const raw=value(form,'quantity').trim(),pick=value(form,'unit');
  const unit=(pick===OTHER_UNIT?value(form,'unit_other'):pick).trim();
  if(!raw&&!unit)return {quantity:null,unit:null};
  if(!raw||!unit)throw Error('數量和單位要一起填，或兩個都不填');
  const quantity=Number(raw);
  if(!/^\d+(\.\d{1,2})?$/.test(raw)||!Number.isFinite(quantity)||quantity<=0||quantity>999999)throw Error('數量要大於 0（最多 2 位小數）');
  if([...unit].length>UNIT_MAX)throw Error('單位最多 '+UNIT_MAX+' 個字');
  return {quantity,unit};
}
export interface Estimate {estimated_date:string|null;basis:string;warning:string;tip?:string|null}
export interface EstimateFields {name:string;storage:string;purchase_date:string;opened_date:string;expiry_date:string;category_ids?:number[]}
export const stores:Record<string,string>={refrigerated:'冷藏',frozen:'冷凍',room_temperature:'常溫',unknown:'保存方式未知'};
export const statuses:Record<Status,string>={expired:'已過期',expiring:'即將到期',fresh:'新鮮',unknown:'效期未知',depleted:'已用完'};
const sources:Record<string,string>={label:'產品標示',estimated:'估算',unknown:'未知'};
const sorts={status:'效期狀態',category:'分類',purchase_date:'購買日期',expiry_date:'有效日期',opened_date:'開封日期',name:'名稱'};
const api=<T>(path:string,options?:Parameters<typeof request>[2])=>request<T>('member',path,options);
const options=(values:Record<string,string>,selected:unknown)=>Object.entries(values).map(([v,label])=>'<option value="'+E(v)+'"'+(String(v)===String(selected)?' selected':'')+'>'+E(label)+'</option>').join('');
const select=(label:string,name:string,values:Record<string,string>,selected:unknown)=>'<label>'+label+'<select name="'+name+'">'+options(values,selected)+'</select></label>';
const input=(label:string,name:string,type:string,v:unknown='',extra='')=>'<label>'+label+'<input name="'+name+'" type="'+type+'" value="'+E(v)+'" '+extra+'></label>';
const link=(page:string|number,label:string,cls='text-link')=>'<a class="'+cls+'" href="#'+E(page)+'">'+label+'</a>';
const button=(label:string,id:string,cls='')=>'<button type="button" id="'+id+'" class="'+cls+'">'+label+'</button>';
const statusTag=(x:Ingredient)=>'<span class="tag '+(['expired','expiring'].includes(x.status)?'warn':'')+'">'+E(statuses[x.status]||x.status)+'</span>';
interface Filters {days:string;sort_by:string;order:string;include_depleted:boolean;keyword:string;category_id:string;storage:string;status:string}
const defaults=():Filters=>({days:'3',sort_by:'status',order:'asc',include_depleted:false,keyword:'',category_id:'',storage:'',status:''});
export function listQuery(f:Filters):string {
  const q=new URLSearchParams({days:f.days,sort_by:f.sort_by,order:f.order,include_depleted:String(f.include_depleted||f.status==='depleted')});
  for(const k of ['keyword','category_id','storage','status'] as const) if(f[k])q.set(k,f[k]);
  return '/ingredients?'+q.toString();
}
export function formPayload(form:FormData,original:Ingredient|null,catalogId:number|null):Record<string,unknown> {
  const data:Record<string,unknown>={name:value(form,'name').trim(),storage:value(form,'storage'),
    category_ids:form.getAll('category_ids').map(Number).sort((a,b)=>a-b),catalog_id:catalogId,
    purchase_date:value(form,'purchase_date')||null,expiry_date:value(form,'expiry_date')||null,opened_date:value(form,'opened_date')||null,
    expiry_source:value(form,'expiry_source'),notes:value(form,'notes')};
  if(!data.name)throw Error('請輸入食材名稱');
  const amount=amountFields(form);
  if(!original){if(!data.storage||data.storage==='unknown')throw Error('請選擇保存方式');return amount.unit===null?data:{...data,...amount};}
  Object.assign(data,amount);
  if(data.storage==='unknown'&&original.storage==null)delete data.storage;
  const old:Record<string,unknown>={...original,category_ids:[...(original.category_ids||[])].sort((a,b)=>a-b),notes:original.notes||'',catalog_id:original.catalog_id??null,
    purchase_date:original.purchase_date??null,expiry_date:original.expiry_date??null,opened_date:original.opened_date??null,expiry_source:original.expiry_source??'unknown',
    quantity:original.quantity??null,unit:original.unit??null};
  const out=Object.fromEntries(Object.entries(data).filter(([k,v])=>JSON.stringify(v)!==JSON.stringify(old[k])));
  // 數量與單位必須一起送：其中一個有變就兩個都送。
  if('quantity' in out||'unit' in out)Object.assign(out,amount);
  return out;
}
/** 估算按鈕可用條件：未填有效日期，且已填名稱、保存方式、購買日；回傳空字串代表可估算。 */
export function estimateBlocker(f:EstimateFields):string{
  if(f.expiry_date)return '已填有效日期，不需估算；清除有效日期後才可估算。';
  const missing=[!f.name.trim()&&'名稱',(!f.storage||f.storage==='unknown')&&'保存方式',!f.purchase_date&&'購買日'].filter(Boolean);
  return missing.length?'估算需先填寫：'+missing.join('、'):'';
}
/** 契約：{name, storage, purchase_date, opened_date?}；未填開封日則不送。 */
export function estimateRequest(f:EstimateFields):{name:string;storage:string;purchase_date:string;opened_date?:string;category_ids?:number[]}{
  const blocker=estimateBlocker(f);if(blocker)throw Error(blocker);
  const cats=[...new Set((f.category_ids??[]).filter(n=>Number.isSafeInteger(n)&&n>0))].sort((a,b)=>a-b).slice(0,50);
  return {name:f.name.trim(),storage:f.storage,purchase_date:f.purchase_date,...(f.opened_date?{opened_date:f.opened_date}:{}),...(cats.length?{category_ids:cats}:{})};
}
export function estimatedDate(r:Estimate):string|null{return typeof r.estimated_date==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(r.estimated_date)?r.estimated_date:null;}
export function estimateResultHtml(r:Estimate):string{
  const date=estimatedDate(r);
  return (date?'<p><strong>建議到期日：'+E(date)+'</strong></p>':'<p><strong>無法估算，請依包裝標示</strong></p>')+
    (r.basis?'<p>依據：'+E(r.basis)+'</p>':'')+(typeof r.tip==='string'&&r.tip.trim()?'<p>保存建議：'+E(r.tip.trim())+'</p>':'')+(r.warning?'<p class="warn">'+E(r.warning)+'</p>':'')+
    (date?'<div class="bar"><button type="button" id="estimate-adopt" class="primary">採用此日期</button><button type="button" id="estimate-dismiss">不採用</button></div>':'');
}
/** 使用者自行輸入有效日期視為產品標示；清空則回到未知。 */
export function sourceAfterExpiryInput(date:string):'label'|'unknown'{return date?'label':'unknown';}
export function expiryText(x:{expiry_date?:string|null;expiry_source?:string}):string{
  if(!x.expiry_date)return '未知';
  const tag=x.expiry_source==='estimated'?'<span class="tag expiry-tag expiry-estimated" title="系統估算，非產品標示">估算</span>':x.expiry_source==='label'?'<span class="tag expiry-tag expiry-label" title="依產品標示">標示</span>':'';
  return E(x.expiry_date)+tag;
}
export function createInventory({root,heading,go,toast,active,bindForm}:ViewContext){
  let filters=defaults(),draftName="",askShoppingFor:string|null=null;
  const reset=()=>{filters=defaults();draftName="";};
  const fail=(current:number,e:unknown)=>{if(active(current)){root.innerHTML='<div class="card">'+errorBlock+'<p>'+link(4,'返回我的冰箱')+'</p></div>';root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);}};
  const categoriesFor=()=>api<Category[]>('/ingredients/categories');
  const catNames=(ids:number[]|undefined,cats:Category[])=>(ids||[]).map(id=>cats.find(c=>c.id===id)?.name||'分類 #'+id).join('、')||'未分類';
  function actions(current:number,id:string,fn:(alive:()=>boolean)=>Promise<void>){
    const b=el<HTMLButtonElement>(id);
    b.onclick=async()=>{
      if(b.disabled)return;b.disabled=true;const err=root.querySelector<HTMLElement>('[data-error]');if(err)err.textContent='';
      try{await fn(()=>active(current));}catch(e){if(active(current)&&err)err.textContent=errorText(e);}
      finally{b.disabled=false;}
    };
  }
  async function list(current:number,mode?:string){
    root.innerHTML=heading(4,'管理你自己的食材庫存')+'<p>讀取中…</p>';
    try{
      const expiring=mode==='expiring';
      const [cats,items]=await Promise.all([categoriesFor(),api<Ingredient[]>(expiring?'/ingredients/expiring?days='+filters.days:listQuery(filters))]);
      if(!active(current))return;
      const categories=Object.fromEntries(cats.map(c=>[c.id,c.name]));
      const daysSelect=select('效期範圍','days',{'1':'1 天內','3':'3 天內','5':'5 天內'},filters.days);
      const filterForm='<form id="inventory-filter" class="card"><div class="filter-grid">'+daysSelect+(expiring?'':input('搜尋食材','keyword','search',filters.keyword,'maxlength="80"')+select('分類','category_id',{'':'全部',...categories},filters.category_id)+select('保存方式','storage',{'':'全部',...stores},filters.storage)+select('效期狀態','status',{'':'全部',...statuses},filters.status)+select('排序','sort_by',sorts,filters.sort_by)+select('順序','order',{asc:'升冪',desc:'降冪'},filters.order))+'</div>'+(expiring?'':'<label class="check-row"><input name="include_depleted" type="checkbox" '+(filters.include_depleted?'checked':'')+'>包含已用完食材</label>')+'<div class="bar"><button type="submit">套用篩選</button>'+button('清除篩選','reset-filter')+'</div></form>';
      root.innerHTML=heading(4,expiring?'即將到期食材（由 API 查詢）':'管理你自己的食材庫存')+'<div class="bar">'+link(5,'＋ 新增食材','action primary-link')+link(4,'全部庫存','action')+link('4/expiring','即將到期','action')+link('5/recognize','AI 圖片辨識','action')+link(18,'效期通知','action')+'</div>'+filterForm+'<div class="section-title"><h2>食材清單</h2><span class="muted">共 '+items.length+' 筆</span></div><div class="grid inventory-grid">'+(items.length?items.map(x=>'<article class="card"><div class="bar">'+statusTag(x)+levelTag(x)+'<span class="muted">'+E(stores[x.storage??'unknown'])+'</span></div><h3>'+E(x.name)+'</h3><p>'+E(catNames(x.category_ids,cats))+'</p><p>有效日期：'+expiryText(x)+'</p>'+(amountText(x)?'<p>數量：'+E(amountText(x))+'</p>':'')+tipLine(x.tip)+link('6/'+x.id,'詳細資料','action')+'</article>').join(''):'<div class="card">沒有符合條件的食材。 '+link(5,'新增食材')+'</div>')+'</div>';
      const form=el<HTMLFormElement>('inventory-filter');
      form.onsubmit=e=>{
        e.preventDefault();const f=new FormData(form);
        filters=expiring?{...filters,days:value(f,'days')}:{days:value(f,'days'),keyword:value(f,'keyword'),category_id:value(f,'category_id'),storage:value(f,'storage'),status:value(f,'status'),sort_by:value(f,'sort_by'),order:value(f,'order'),include_depleted:f.has('include_depleted')};
        if(filters.status==='depleted')filters.include_depleted=true;go(expiring?'4/expiring':4);
      };
      el('reset-filter').onclick=()=>{reset();go(expiring?'4/expiring':4);};
    }catch(e){fail(current,e);}
  }
  async function editor(current:number,id?:string){
    root.innerHTML=heading(5,id?'修改食材':'新增食材')+'<p>讀取中…</p>';
    try{
      const [cats,original]=await Promise.all([categoriesFor(),id?api<Ingredient>('/ingredients/'+id):Promise.resolve(null)]);
      if(!active(current))return;
      const x:Partial<Ingredient>=original||{name:draftName,storage:'refrigerated',category_ids:[],expiry_source:'unknown',notes:''};
      if(!original)draftName='';
      let catalogId=x.catalog_id??null;
      const missing=(x.category_ids||[]).filter(cid=>!cats.some(c=>c.id===cid)).map(cid=>({id:cid,name:'原分類 #'+cid+'（已停用）',active:false}));
      const unitPick=!x.unit?'':UNITS.includes(x.unit)?x.unit:OTHER_UNIT;
      const categoryChecks=[...cats,...missing].map(c=>'<label class="check-row"><input type="checkbox" name="category_ids" value="'+E(c.id)+'" '+((x.category_ids||[]).includes(c.id)?'checked':'')+'>'+E(c.name)+'</label>').join('');
      root.innerHTML=heading(5,id?'修改食材（未變動欄位不送出）':'新增食材，效期無法確認時可保留未知')+
      '<div class="card"><form id="ingredient-form" class="form inventory-form">'+input('食材名稱','name','text',x.name,'required maxlength="80"')+(id?'':link('5/recognize','圖片辨識候選','action'))+
      '<div class="bar"><button id="catalog-search" type="button">搜尋食材字典</button><button id="catalog-clear" type="button">取消品種連結</button></div><p id="catalog-current" class="muted"></p><div id="catalog-results" aria-live="polite"></div>'+
      '<fieldset><legend>食材分類（可複選）</legend><div class="category-grid">'+(categoryChecks||'目前沒有啟用分類')+'</div></fieldset>'+
      '<div class="filter-grid">'+input('數量（選填）','quantity','number',x.quantity??'','min="0" step="any" max="999999"')+
      '<label>單位（選填）<select name="unit"><option value="">不填</option>'+[...UNITS,OTHER_UNIT].map(u=>'<option'+(u===unitPick?' selected':'')+'>'+E(u)+'</option>').join('')+'</select></label>'+
      '<label id="unit-other-row"'+(unitPick===OTHER_UNIT?'':' hidden')+'>其他單位<input name="unit_other" maxlength="'+UNIT_MAX+'" value="'+E(unitPick===OTHER_UNIT?x.unit:'')+'"></label></div>'+
      select('保存方式','storage',{...(x.storage==null?{unknown:'保存方式未知（舊資料）'}:{}),refrigerated:'冷藏',frozen:'冷凍',room_temperature:'常溫'},x.storage||'unknown')+
      '<div class="filter-grid">'+input('購買日','purchase_date','date',x.purchase_date,'min="1000-01-01" max="9999-12-31"')+input('有效日期','expiry_date','date',x.expiry_date,'min="1000-01-01" max="9999-12-31"')+input('開封日','opened_date','date',x.opened_date,'min="1000-01-01" max="9999-12-31"')+'</div>'+
      '<input type="hidden" name="expiry_source" value="'+E(x.expiry_source||'unknown')+'"><p class="muted">效期來源：<strong id="expiry-source-text"></strong>（自行輸入日期記為「產品標示」，採用估算記為「估算」）</p>'+
      '<div class="estimate-box"><button type="button" id="estimate">估算到期日</button><span id="estimate-hint" class="muted"></span><div id="estimate-result" class="notice" aria-live="polite"></div></div>'+
      '<label>備註<textarea name="notes" rows="3">'+E(x.notes)+'</textarea></label>'+errorBlock+'<div class="bar"><button type="submit" class="primary">儲存食材</button>'+link(id?'6/'+id:4,'取消')+'</div></form></div>';
      const form=el<HTMLFormElement>('ingredient-form');
      const ctrl=(name:string)=>form.elements.namedItem(name) as HTMLInputElement|HTMLSelectElement;
      ctrl('unit').addEventListener('change',()=>{el('unit-other-row').hidden=ctrl('unit').value!==OTHER_UNIT;});
      const renderCatalog=()=>{el('catalog-current').textContent=catalogId==null?'目前未連結品種，可手動輸入。':'已連結品種 ID：'+catalogId;};renderCatalog();
      ctrl('name').addEventListener('input',()=>{catalogId=null;renderCatalog();el('catalog-results').replaceChildren();});
      el('catalog-clear').onclick=()=>{catalogId=null;renderCatalog();};
      actions(current,'catalog-search',async alive=>{
        const keyword=ctrl('name').value.trim(),found=await api<Catalog[]>('/ingredients/catalog?'+new URLSearchParams({keyword}));
        if(!alive()||keyword!==ctrl('name').value.trim())return;
        const region=el('catalog-results');region.replaceChildren();
        if(!found.length){region.textContent='字典沒有符合品種，可繼續手動登記。';return;}
        found.forEach(c=>{
          const b=document.createElement('button');b.type='button';b.textContent=c.name;b.onclick=()=>{
            catalogId=c.id;ctrl('name').value=c.name;
            const ids=new Set((c.category_ids||[]).map(String));
            for(const checkbox of form.querySelectorAll<HTMLInputElement>('[name=category_ids]'))if(ids.has(checkbox.value)&&!missing.some(m=>String(m.id)===checkbox.value))checkbox.checked=true;
            region.replaceChildren();renderCatalog();clearEstimate();refreshEstimate();
          };region.append(b);
        });
      });
      const fields=():EstimateFields=>({name:ctrl('name').value,storage:ctrl('storage').value,purchase_date:ctrl('purchase_date').value,opened_date:ctrl('opened_date').value,expiry_date:ctrl('expiry_date').value,category_ids:[...form.querySelectorAll<HTMLInputElement>('[name=category_ids]:checked')].map(c=>Number(c.value))});
      const estimateButton=el<HTMLButtonElement>('estimate'),estimateOut=el('estimate-result');
      let estimating=false,estimateSeq=0;
      const showSource=()=>{el('expiry-source-text').textContent=sources[ctrl('expiry_source').value]||'未知';};
      const refreshEstimate=()=>{const blocker=estimateBlocker(fields());estimateButton.disabled=estimating||!!blocker;el('estimate-hint').textContent=blocker;};
      const clearEstimate=()=>{estimateSeq++;estimateOut.replaceChildren();};
      for(const name of ['name','storage','purchase_date','opened_date'])for(const type of ['input','change'])ctrl(name).addEventListener(type,()=>{clearEstimate();refreshEstimate();});
      for(const c of form.querySelectorAll<HTMLInputElement>('[name=category_ids]'))c.addEventListener('change',()=>{clearEstimate();refreshEstimate();});
      for(const type of ['input','change'])ctrl('expiry_date').addEventListener(type,()=>{ctrl('expiry_source').value=sourceAfterExpiryInput(ctrl('expiry_date').value);showSource();clearEstimate();refreshEstimate();});
      estimateButton.onclick=async()=>{
        if(estimateButton.disabled)return;
        const seq=++estimateSeq;estimating=true;refreshEstimate();estimateOut.textContent='估算中…';
        try{
          const r=await api<Estimate>('/ingredients/estimate-expiry',{method:'POST',data:estimateRequest(fields())});
          if(!active(current)||seq!==estimateSeq)return;
          estimateOut.innerHTML=estimateResultHtml(r);
          const date=estimatedDate(r);
          if(date){
            el('estimate-adopt').onclick=()=>{
              if(ctrl('expiry_date').value)return;
              ctrl('expiry_date').value=date;ctrl('expiry_source').value='estimated';showSource();clearEstimate();refreshEstimate();toast('已填入估算日期，儲存後生效');
            };
            el('estimate-dismiss').onclick=()=>{clearEstimate();};
          }
        }catch(e){if(active(current)&&seq===estimateSeq)estimateOut.textContent=errorText(e);}
        finally{estimating=false;if(active(current))refreshEstimate();}
      };
      showSource();refreshEstimate();
      bindForm('ingredient-form',async(f,alive)=>{
        const data=formPayload(f,original,catalogId);
        if(original&&!Object.keys(data).length){if(alive())toast('沒有需要更新的欄位');return;}
        const result=await api<Ingredient>(id?'/ingredients/'+id:'/ingredients',{method:id?'PATCH':'POST',data});
        if(alive()){toast('食材已儲存');go('6/'+result.id);}
      });
    }catch(e){fail(current,e);}
  }
  async function detail(current:number,id:string){
    root.innerHTML=heading(6,'食材詳細資訊')+'<p>讀取中…</p>';
    try{
      const [cats,x]=await Promise.all([categoriesFor(),api<Ingredient>('/ingredients/'+id)]);
      if(!active(current))return;
      const rows:[string,string,boolean?][]=[['分類',catNames(x.category_ids,cats)],['保存方式',stores[x.storage??'unknown']],['購買日期',x.purchase_date||'未知'],['有效日期',expiryText(x),true],['開封日期',x.opened_date||'未知'],...(amountText(x)?[['數量',amountText(x)] as [string,string]]:[]),['效期來源',sources[x.expiry_source??'unknown']],['庫存狀態',x.stock_status==='depleted'?'已用完':'有剩餘'],['備註',x.notes||'無']];
      root.innerHTML=heading(6,x.name)+'<div class="card">'+statusTag(x)+levelTag(x)+'<dl class="detail-grid">'+rows.map(([k,v,html])=>'<div><dt>'+E(k)+'</dt><dd>'+(html?v:E(v))+'</dd></div>').join('')+'</dl>'+errorBlock+'<div class="bar">'+link('5/'+id,'修改食材','action')+(x.stock_status==='remaining'?button('確認還有剩','remain')+button('標記已用完','consume','danger'):'')+button('刪除食材','delete','danger')+link('15/'+encodeURIComponent(x.name),'查詢營養')+link(4,'返回冰箱')+'</div><p class="muted">已用完不可恢復有剩餘；需要補貨請新增食材。效期資訊不代表食用安全。</p><div id="shop-prompt-slot"></div></div>';
      if(askShoppingFor===id&&x.stock_status==='depleted'){askShoppingFor=null;showShoppingPrompts(el('shop-prompt-slot'),[x],()=>active(current),toast);}
      for(const [key,v] of [['remain','remaining'],['consume','depleted']])if(document.getElementById(key))actions(current,key,async alive=>{
        if(v==='depleted'&&!confirm('確定標記已用完？此狀態不可恢復。'))return;
        await api('/ingredients/'+id+'/consume',{method:'POST',data:{stock_status:v}});
        if(alive()){toast(v==='depleted'?'已標記用完':'已確認還有剩');if(v==='depleted')askShoppingFor=id;go('6/'+id);}
      });
      actions(current,'delete',async alive=>{
        if(!confirm('確定刪除這筆食材？它將不再出現在庫存。'))return;
        await api('/ingredients/'+id,{method:'DELETE'});if(alive()){toast('食材已刪除');go(4);}
      });
    }catch(e){fail(current,e);}
  }
  return {list,editor,detail,reset,prefill:(name:string)=>{draftName=name;},search:(q:string)=>{filters={...defaults(),keyword:q.trim()};}};
}
