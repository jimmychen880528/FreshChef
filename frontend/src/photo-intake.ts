/** 把辨識頁的現有卡片分批確認，只有成功入庫的卡片才從工作階段移除。 */
import {api} from './api';
import {el,escape as E,errorText,type ViewContext} from './common';
import {setIngredientArt} from './ingredient-art';
import {recognizedStorage,storageLabels,type Storage} from './intake-storage';
import type {IntakePrefill} from './recognition';

interface Category {id:number;name:string;active:boolean}
const pageSize=6;

interface ReviewItem {
  draft:IntakePrefill;
  storage:Storage|null;
  date:string|null;
  dateSource:'label'|'estimate'|'manual';
  revision:number;
  pending:boolean;
}

interface Estimate {estimated_date:string|null;recommended_storage:Storage|null}

export function reviewItem(draft:IntakePrefill):ReviewItem{
  return {draft,storage:recognizedStorage(draft.storage_method),date:draft.expiry_date,
    dateSource:draft.expiry_date?'label':'estimate',revision:0,pending:false};
}

function shelfLife({shelf_life}:IntakePrefill):string|null{
  const shelf=shelf_life?.trim();
  return shelf&&shelf.length<=40?shelf:null;
}

function classification(item:IntakePrefill):string|null{
  return item.suggestions?.find(choice=>choice.name===item.name)?.categories[0]??item.category;
}

export function photoPayload(items:readonly ReviewItem[],categories:readonly Category[]){
  return {items:items.map(({draft,storage,date,dateSource})=>{
    const expiry=dateSource==='estimate'?null:date;
    return {name:draft.name,purchase_date:draft.purchaseDate,expiry_date:expiry,
      ...(dateSource==='label'?{}:{estimate_expiry:dateSource==='estimate'&&date!==null}),
      shelf_life:shelfLife(draft),storage,
      category_ids:categories.filter(c=>c.active&&c.name===classification(draft)).map(c=>c.id)};
  })};
}

function card({draft:item,storage,date}:ReviewItem):string{
  const category=classification(item);
  const options=Object.entries(storageLabels).map(([value,label])=>
    '<option value="'+value+'"'+(value===storage?' selected':'')+'>'+label+'</option>').join('');
  return '<article class="photo-intake-card"><div class="ingredient-art-frame"><img alt=""></div>'+
    '<div class="photo-intake-name"><h3>'+E(item.name)+'</h3>'+
    (category?'<span class="intake-category" data-category="'+E(category)+'">'+E(category)+'</span>':'')+
    '</div><label>保存方式<select name="storage"><option value="" disabled'+(storage?'':' selected')+
    '>待確認</option>'+options+'</select></label>'+
    '<label>有效日期<input name="expiry_date" type="date" min="1000-01-01" max="9999-12-31" value="'+E(date)+'"></label>'+
    '<p class="muted intake-expiry-status" aria-live="polite"></p></article>';
}

function bindStorageReview(
  node:Element,state:ReviewItem,live:()=>boolean,refreshSave:()=>void,
):void{
  const storage=node.querySelector<HTMLSelectElement>('select')!;
  const date=node.querySelector<HTMLInputElement>('input[type=date]')!;
  const status=node.querySelector<HTMLElement>('.intake-expiry-status')!;
  function showStatus(message=''):void{
    const label=state.dateSource==='estimate'?'M3 估算':state.dateSource==='label'?'包裝標示':'手動確認';
    status.textContent=message||(state.date?state.date+' · '+label:'');
  }
  async function fetchEstimate():Promise<void>{
    const revision=++state.revision;
    state.pending=true;
    refreshSave();
    showStatus('正在讀取保存建議…');
    const {draft}=state;
    try{
      const result=await api<Estimate>('member','/ingredients/estimate-expiry',{method:'POST',data:{
        name:draft.name,storage:state.storage,purchase_date:draft.purchaseDate,shelf_life:shelfLife(draft),
      }});
      if(!live()||revision!==state.revision)return;
      if(!state.storage&&result.recommended_storage){
        state.storage=result.recommended_storage;
        storage.value=state.storage;
      }
      if(state.dateSource==='estimate'){
        state.date=result.estimated_date;
        date.value=state.date??'';
      }
      showStatus(state.date?'':'目前無效期估算，可手動選擇日期。');
    }catch{
      if(live()&&revision===state.revision)showStatus('暫時無法讀取保存建議，可手動填寫。');
    }finally{
      if(live()&&revision===state.revision){
        state.pending=false;
        refreshSave();
      }
    }
  }
  storage.onchange=()=>{
    state.storage=storage.value as Storage;
    if(state.dateSource==='label'){showStatus();return;}
    state.dateSource='estimate';
    state.date=null;
    date.value='';
    void fetchEstimate();
  };
  date.oninput=()=>{
    state.dateSource='manual';
    state.date=date.value||null;
    showStatus();
  };
  showStatus();
  if(!state.storage||state.dateSource==='estimate')void fetchEstimate();
}

export async function openPhotoIntake(
  {root,toast}:ViewContext,isCurrent:()=>boolean,items:readonly IntakePrefill[],
  onSaved:(saved:readonly IntakePrefill[])=>void,
):Promise<void>{
  const categories=await api<Category[]>('member','/ingredients/categories?scope=recognition');
  if(!isCurrent()||root.querySelector('.photo-intake-dialog'))return;
  const dialog=document.createElement('dialog');
  dialog.className='photo-intake-dialog';
  dialog.setAttribute('aria-labelledby','photo-intake-title');
  dialog.addEventListener('close',()=>dialog.remove());
  root.append(dialog);
  const reviews=items.map(reviewItem);
  let offset=0,saving=false;
  dialog.addEventListener('cancel',event=>{if(saving)event.preventDefault();});

  function render():void{
    const page=reviews.slice(offset,offset+pageSize);
    dialog.innerHTML='<header class="intake-heading"><h2 id="photo-intake-title">確認辨識食材</h2>'+
      '<span class="tag">第 '+(offset+1)+'–'+(offset+page.length)+' 項，共 '+items.length+' 項</span></header>'+
      '<div class="photo-intake-grid">'+page.map(card).join('')+'</div>'+
      '<p class="error" id="photo-intake-error" role="alert"></p>'+
      '<footer class="photo-intake-actions">'+(offset+page.length<items.length?
        '<span class="muted">儲存本批後將顯示下一批。</span>':'')+
      '<button type="button" id="photo-intake-cancel">取消</button>'+
      '<button type="button" class="primary" id="photo-intake-save">儲存</button></footer>';
    dialog.querySelectorAll<HTMLImageElement>('img').forEach((image,index)=>
      setIngredientArt(image,page[index].draft.name,classification(page[index].draft)));
    const cancel=el<HTMLButtonElement>('photo-intake-cancel');
    const save=el<HTMLButtonElement>('photo-intake-save');
    const refreshSave=()=>{save.disabled=saving||page.some(item=>item.pending);};
    dialog.querySelectorAll('.photo-intake-card').forEach((node,index)=>
      bindStorageReview(node,page[index],()=>isCurrent()&&node.isConnected,refreshSave));
    cancel.onclick=()=>{if(!saving)dialog.close();};
    save.onclick=async()=>{
      if(save.disabled||page.some(item=>item.pending))return;
      saving=true;
      save.disabled=cancel.disabled=true;
      const inputs=dialog.querySelectorAll<HTMLInputElement|HTMLSelectElement>('input,select');
      inputs.forEach(input=>{input.disabled=true;});
      save.textContent='儲存中…';
      el('photo-intake-error').textContent='';
      try{
        await api('member','/ingredients/photo-intake',{method:'POST',data:photoPayload(page,categories)});
        onSaved(page.map(item=>item.draft));
        offset+=page.length;
        if(!isCurrent()||!dialog.isConnected)return;
        toast('已儲存 '+offset+' 項食材');
        if(offset===items.length)dialog.close();
        else{render();dialog.scrollTop=0;el('photo-intake-save').focus();}
      }catch(error){
        if(!isCurrent()||!dialog.isConnected)return;
        el('photo-intake-error').textContent=errorText(error);
        save.disabled=cancel.disabled=false;
        inputs.forEach(input=>{input.disabled=false;});
        save.textContent='儲存';
      }finally{saving=false;}
    };
  }

  render();
  dialog.showModal();
}
