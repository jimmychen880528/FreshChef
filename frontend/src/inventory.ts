/** 原 V1.3.5 庫存畫面及操作邏輯；資料全部由 FastAPI 取得。 */
import {api as request} from './api';
import {suggestedCategoryNames,type IntakePrefill} from './recognition';
import {setIngredientArt} from './ingredient-art';
import {recognizedStorage} from './intake-storage';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
export type Storage='refrigerated'|'frozen'|'room_temperature';
export type Status='expired'|'expiring'|'fresh'|'unknown'|'depleted';
export interface Category {id:number;name:string;active:boolean}
export interface Catalog {id:number;name:string;category_ids?:number[];default_unit?:string}
export interface Ingredient {
  id:number;name:string;storage:Storage|null;category_ids?:number[];catalog_id?:number|null;
  purchase_date?:string|null;expiry_date?:string|null;opened_date?:string|null;
  expiry_source?:string;notes?:string;review_pending?:boolean;shelf_life?:string|null;stock_status:'remaining'|'depleted';status:Status;updated_at?:string;
}
interface Estimate {recommended_storage?:Storage|null;estimated_date:string|null;basis?:string;warning:string}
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
const todayTaipei=()=>new Date(Date.now()+8*3600000).toISOString().slice(0,10);
const reviewTag=(x:Ingredient)=>x.review_pending?'<a href="#5/'+E(x.id)+'" class="tag review-tag" aria-label="未修改：修改 '+E(x.name)+'">未修改</a>':'';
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
  if(!original){if(!data.storage||data.storage==='unknown')throw Error('請選擇保存方式');return data;}
  if(data.storage==='unknown'&&original.storage==null)delete data.storage;
  const old:Record<string,unknown>={...original,category_ids:[...(original.category_ids||[])].sort((a,b)=>a-b),notes:original.notes||'',catalog_id:original.catalog_id??null,
    purchase_date:original.purchase_date??null,expiry_date:original.expiry_date??null,opened_date:original.opened_date??null,expiry_source:original.expiry_source??'unknown'};
  return Object.fromEntries(Object.entries(data).filter(([k,v])=>JSON.stringify(v)!==JSON.stringify(old[k])));
}
export function createInventory({root,heading,go,toast,active,bindForm}:ViewContext){
  let filters=defaults(),draft:string|IntakePrefill="";
  const reset=()=>{filters=defaults();draft="";};
  const fail=(current:number,e:unknown)=>{if(active(current)){root.innerHTML='<div class="card">'+errorBlock+'<p>'+link(4,'返回我的冰箱')+'</p></div>';root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);}};
  const categoriesFor=(recognitionOnly=false)=>api<Category[]>('/ingredients/categories'+(recognitionOnly?'?scope=recognition':''));
  const catNames=(ids:number[]|undefined,cats:Category[])=>(ids||[]).map(id=>cats.find(c=>c.id===id)?.name||'既有分類 #'+id).join('、')||'未分類';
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
      root.innerHTML=heading(4,expiring?'即將到期食材（由 API 查詢）':'管理你自己的食材庫存')+'<div class="bar">'+link(5,'＋ 新增食材','action primary-link')+link(4,'全部庫存','action')+link('4/expiring','即將到期','action')+link('5/recognize','AI 圖片辨識','action')+link(18,'效期通知','action')+'</div>'+filterForm+'<div class="section-title"><h2>食材清單</h2><span class="muted">共 '+items.length+' 筆</span></div><div class="grid inventory-grid">'+(items.length?items.map(x=>'<article class="card"><div class="bar">'+statusTag(x)+reviewTag(x)+'<span class="muted">'+E(stores[x.storage??'unknown'])+'</span></div><h3>'+E(x.name)+'</h3><p>'+E(catNames(x.category_ids,cats))+'</p><p>有效日期：'+E(x.expiry_date||'未知')+'</p>'+link('6/'+x.id,'詳細資料','action')+'</article>').join(''):'<div class="card">沒有符合條件的食材。 '+link(5,'新增食材')+'</div>')+'</div>';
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
      const original=id?await api<Ingredient>('/ingredients/'+id):null;
      if(!active(current))return;
      const evidence=!original&&typeof draft!=='string'?draft:null;
      const recognitionOnly=!!(evidence||original?.review_pending);
      // 六格入庫後的首次核對沿用辨識五類，日常庫存編輯仍使用完整主站分類。
      const cats=await categoriesFor(recognitionOnly);
      if(!active(current))return;
      const name=typeof draft==='string'?draft:draft.name;
      // 只預填可確定的保存方式與正式分類；其餘提示交給使用者核對。
      const storage=recognizedStorage(evidence?.storage_method);
      const suggestedLabels=(selected:string)=>evidence?
        suggestedCategoryNames(selected,evidence.name,evidence.category,evidence.suggestions):[];
      const suggestedIds=(selected:string)=>{
        const labels=suggestedLabels(selected);
        return new Set(cats.filter(category=>category.active&&labels.includes(category.name)).map(category=>category.id));
      };
      const x:Partial<Ingredient>=original||{name,storage:evidence?storage:'room_temperature',
        category_ids:[...suggestedIds(name)],purchase_date:evidence?.purchaseDate??todayTaipei(),expiry_date:evidence?.expiry_date,
        expiry_source:evidence?.expiry_date?'label':'unknown',notes:''};
      if(!original)draft='';
      let catalogId=x.catalog_id??null;
      const missing=(x.category_ids||[]).filter(cid=>!cats.some(c=>c.id===cid)).map(cid=>({id:cid,name:'既有分類 #'+cid,active:false}));
      // 舊資料如果有不在這五類的既有關聯，保留其 ID 但不在核對表單提示新選項。
      const retainedCategories=recognitionOnly?missing.map(c=>'<input type="hidden" name="category_ids" value="'+E(c.id)+'">').join(''):'';
      const categoryChecks=[...cats,...(recognitionOnly?[]:missing)].map(c=>'<label class="check-row"><input type="checkbox" name="category_ids" value="'+E(c.id)+'" '+((x.category_ids||[]).includes(c.id)?'checked':'')+'>'+E(c.name)+'</label>').join('');
      root.innerHTML=heading(5,id?'修改食材（未變動欄位不送出）':'新增食材，效期無法確認時可保留未知')+
      '<div class="card">'+(original?'<img id="ingredient-editor-art" class="ingredient-editor-art" alt="">':'')+(original?.review_pending?'<p class="notice">未修改：儲存後將移除此標籤。</p>':'')+'<form id="ingredient-form" class="form inventory-form">'+input('食材名稱','name','text',x.name,'required maxlength="80"')+(id?'':link('5/recognize','圖片辨識候選','action'))+
      (evidence&&evidence.choices.length>1?select('改選辨識候選','recognized_name',Object.fromEntries(evidence.choices.map(choice=>[choice,choice])),name):'')+
      '<div class="bar"><button id="catalog-search" type="button">搜尋食材字典</button><button id="catalog-clear" type="button">取消品種連結</button></div><p id="catalog-current" class="muted"></p><div id="catalog-results" aria-live="polite"></div>'+
      '<fieldset><legend>食材分類（可複選）</legend><div class="category-grid">'+(categoryChecks||'目前沒有啟用分類')+'</div>'+retainedCategories+'</fieldset>'+
      select('保存方式','storage',{...(x.storage==null?{unknown:'請選擇保存方式'}:{}),refrigerated:'冷藏',frozen:'冷凍',room_temperature:'常溫'},x.storage||'unknown')+
      '<div class="filter-grid">'+input(evidence?'購買日期':'購買日','purchase_date','date',x.purchase_date,'min="1000-01-01" max="9999-12-31"')+input('有效日期','expiry_date','date',x.expiry_date,'min="1000-01-01" max="9999-12-31"')+input('開封日','opened_date','date',x.opened_date,'min="1000-01-01" max="9999-12-31"')+'</div>'+
      (evidence?'<p class="notice">'+(evidence.storage_method!==undefined?'包裝保存方式：'+E(storage?stores[storage]:'-')+'　':'')+
      '辨識分類建議：<span id="recognized-category">'+E(suggestedLabels(name).join('、')||'-')+'</span></p>'+
      input('包裝保存期限','shelf_life','text',evidence.shelf_life,'maxlength="40"'):original?input('包裝保存期限','shelf_life','text',original.shelf_life,'maxlength="40"'):'')+
      select('效期來源','expiry_source',sources,x.expiry_source||'unknown')+'<button type="button" id="estimate">請求效期估算</button><p id="estimate-result" class="notice" aria-live="polite"></p>'+
      '<label>備註<textarea name="notes" rows="3">'+E(x.notes)+'</textarea></label>'+errorBlock+'<div class="bar"><button type="submit" class="primary">儲存食材</button>'+link(id?'6/'+id:4,'取消')+'</div></form></div>';
      const form=el<HTMLFormElement>('ingredient-form');
      const ctrl=(name:string)=>form.elements.namedItem(name) as HTMLInputElement|HTMLSelectElement;
      const renderCatalog=()=>{el('catalog-current').textContent=catalogId==null?'目前未連結品種，可手動輸入。':'已連結品種 ID：'+catalogId;};renderCatalog();
      const checkboxes=form.querySelectorAll<HTMLInputElement>('input[type=checkbox][name=category_ids]');
      const art=original?el<HTMLImageElement>('ingredient-editor-art'):null;
      function refreshArt():void{
        if(!art)return;
        const selected=new Set([...checkboxes].filter(box=>box.checked).map(box=>Number(box.value)));
        setIngredientArt(art,ctrl('name').value,cats.find(category=>selected.has(category.id))?.name);
      }
      refreshArt();
      for(const box of checkboxes)box.addEventListener('change',refreshArt);
      const manualCategories=new Map<number,boolean>();
      let suggestedExpiry:string|null=null;
      const clearSuggestedExpiry=()=>{
        if(suggestedExpiry===null)return;
        if(ctrl('expiry_date').value===suggestedExpiry&&ctrl('expiry_source').value==='estimated'){
          ctrl('expiry_date').value='';
          ctrl('expiry_source').value='unknown';
        }
        suggestedExpiry=null;
        el('estimate-result').textContent='';
      };
      if(evidence){
        // 改選候選只替換系統建議，保留使用者勾選與取消勾選的紀錄。
        for(const box of checkboxes)box.onchange=()=>{manualCategories.set(Number(box.value),box.checked);};
        const picker=form.elements.namedItem('recognized_name') as HTMLSelectElement|null;
        if(picker)picker.onchange=()=>{
          ctrl('name').value=picker.value;
          catalogId=null;renderCatalog();el('catalog-results').replaceChildren();
          el('recognized-category').textContent=suggestedLabels(picker.value).join('、')||'-';
          const ids=suggestedIds(picker.value);
          for(const box of checkboxes)box.checked=manualCategories.get(Number(box.value))??ids.has(Number(box.value));
          refreshEstimate(true);
        };
        ctrl('purchase_date').addEventListener('change',()=>refreshEstimate());
        ctrl('expiry_date').addEventListener('input',()=>{suggestedExpiry=null;});
      }
      ctrl('name').addEventListener('input',()=>{catalogId=null;renderCatalog();el('catalog-results').replaceChildren();refreshArt();});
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
            for(const checkbox of checkboxes)if(ids.has(checkbox.value)&&!missing.some(m=>String(m.id)===checkbox.value)){
              checkbox.checked=true;
              if(evidence)manualCategories.set(Number(checkbox.value),true);
            }
            region.replaceChildren();renderCatalog();refreshArt();refreshEstimate(true);
          };region.append(b);
        });
      });
      const estimateData=()=>({name:ctrl('name').value.trim(),storage:ctrl('storage').value,
        purchase_date:ctrl('purchase_date').value,opened_date:ctrl('opened_date').value||null,
        ...(evidence||original?{shelf_life:ctrl('shelf_life').value.trim()||null}:{})});
      let estimateRevision=0;
      let suggestedStorage:Storage|null=null;
      let manualExpiry=false;

      // 單筆辨識沿用 M3。晚到的回覆不能蓋掉新候選或使用者已編輯的欄位。
      async function applyEstimate(alive:()=>boolean,allowRecommendation:boolean):Promise<void>{
        const data=estimateData();
        if(!data.name||!data.purchase_date||(!allowRecommendation&&data.storage==='unknown')){
          if(!allowRecommendation)throw Error('請先填名稱、保存方式及購買日期');
          return;
        }
        const revision=++estimateRevision;
        const r=await api<Estimate>('/ingredients/estimate-expiry',{method:'POST',
          data:{...data,storage:data.storage==='unknown'?null:data.storage}});
        if(!alive()||revision!==estimateRevision||JSON.stringify(data)!==JSON.stringify(estimateData()))return;
        if(evidence&&data.storage==='unknown'&&r.recommended_storage){
          suggestedStorage=r.recommended_storage;
          ctrl('storage').value=suggestedStorage;
        }
        el('estimate-result').textContent=[r.estimated_date||'目前無可靠估算日期',r.basis,r.warning].filter(Boolean).join('｜');
        if(r.estimated_date&&!ctrl('expiry_date').value&&(!allowRecommendation||!manualExpiry)){
          ctrl('expiry_date').value=r.estimated_date;
          ctrl('expiry_source').value='estimated';
          suggestedExpiry=r.estimated_date;
        }
      }

      function refreshEstimate(nameChanged=false):void{
        const revision=++estimateRevision;
        if(nameChanged&&suggestedStorage&&ctrl('storage').value===suggestedStorage){
          ctrl('storage').value='unknown';
          suggestedStorage=null;
        }
        clearSuggestedExpiry();
        if(ctrl('storage').value!=='unknown'&&(ctrl('expiry_date').value||manualExpiry))return;
        if(!evidence&&ctrl('storage').value==='unknown')return;
        void applyEstimate(()=>active(current),!!evidence).catch(()=>{
          if(active(current)&&estimateRevision===revision+1){
            el('estimate-result').textContent='目前無法取得 M3 估算，可手動填寫。';
          }
        });
      }

      if(evidence){
        ctrl('storage').addEventListener('change',()=>{
          suggestedStorage=null;
          refreshEstimate();
        });
        ctrl('name').addEventListener('change',()=>refreshEstimate(true));
        for(const field of ['opened_date','shelf_life']){
          ctrl(field).addEventListener('change',()=>refreshEstimate());
        }
      }else{
        for(const field of ['name','storage','purchase_date','opened_date']){
          ctrl(field).addEventListener('change',()=>refreshEstimate());
        }
      }
      ctrl('expiry_date').addEventListener('input',()=>{
        manualExpiry=true;
        ctrl('expiry_source').value=ctrl('expiry_date').value?'label':'unknown';
        suggestedExpiry=null;
        estimateRevision++;
      });
      if(ctrl('expiry_source').value==='estimated')suggestedExpiry=ctrl('expiry_date').value||null;
      refreshEstimate();
      actions(current,'estimate',alive=>{
        clearSuggestedExpiry();
        return applyEstimate(alive,!!evidence);
      });
      bindForm('ingredient-form',async(f,alive)=>{
        const data=formPayload(f,original,catalogId);
        if(evidence&&value(f,'shelf_life').trim())data.shelf_life=value(f,'shelf_life').trim();
        if(original){
          const shelf=value(f,'shelf_life').trim()||null;
          if(shelf!==(original.shelf_life??null))data.shelf_life=shelf;
          if(original.review_pending)data.review_pending=false;
        }
        if(original&&!Object.keys(data).length){if(alive())toast('沒有需要更新的欄位');return;}
        const result=await api<Ingredient>(id?'/ingredients/'+id:'/ingredients',{method:id?'PATCH':'POST',data});
        // 本機原型在儲存成功才清除對應卡片；取消與失敗不執行回呼。
        evidence?.onSaved?.();
        if(alive()){toast('食材已儲存');go('6/'+result.id);}
      });
    }catch(e){fail(current,e);}
  }
  async function detail(current:number,id:string){
    root.innerHTML=heading(6,'食材詳細資訊')+'<p>讀取中…</p>';
    try{
      const [cats,x]=await Promise.all([categoriesFor(),api<Ingredient>('/ingredients/'+id)]);
      if(!active(current))return;
      const rows=[['分類',catNames(x.category_ids,cats)],['保存方式',stores[x.storage??'unknown']],['購買日期',x.purchase_date||'未知'],['有效日期',x.expiry_date||'未知'],['包裝保存期限',x.shelf_life||'未知'],['開封日期',x.opened_date||'未知'],['效期來源',sources[x.expiry_source??'unknown']],['庫存狀態',x.stock_status==='depleted'?'已用完':'有剩餘'],['備註',x.notes||'無']];
      root.innerHTML=heading(6,x.name)+'<div class="card">'+statusTag(x)+reviewTag(x)+'<dl class="detail-grid">'+rows.map(([k,v])=>'<div><dt>'+E(k)+'</dt><dd>'+E(v)+'</dd></div>').join('')+'</dl>'+errorBlock+'<div class="bar">'+link('5/'+id,'修改食材','action')+(x.stock_status==='remaining'?button('標記有剩餘','remain')+button('標記已用完','consume','danger'):'')+button('刪除食材','delete','danger')+link('15/'+encodeURIComponent(x.name),'查詢營養')+link(4,'返回冰箱')+'</div><p class="muted">已用完不可恢復有剩餘；需要補貨請新增食材。效期資訊不代表食用安全。</p></div>';
      for(const [key,v] of [['remain','remaining'],['consume','depleted']])if(document.getElementById(key))actions(current,key,async alive=>{
        if(v==='depleted'&&!confirm('確定標記已用完？此狀態不可恢復。'))return;
        await api('/ingredients/'+id+'/consume',{method:'POST',data:{stock_status:v}});
        if(alive()){toast('使用狀態已更新');go('6/'+id);}
      });
      actions(current,'delete',async alive=>{
        if(!confirm('確定刪除這筆食材？它將不再出現在庫存。'))return;
        await api('/ingredients/'+id,{method:'DELETE'});if(alive()){toast('食材已刪除');go(4);}
      });
    }catch(e){fail(current,e);}
  }
  return {list,editor,detail,reset,prefill:(value:string|IntakePrefill)=>{draft=value;},search:(q:string)=>{filters={...defaults(),keyword:q.trim()};}};
}
