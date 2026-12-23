import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import type {ShoppingItem} from './shopping';

function day(offset=0){
  return new Date(Date.now()+(offset*24+8)*3600000).toISOString().slice(0,10);
}

export function createShoppingActions({active,bindForm,go,toast}:ViewContext){
  let recent:ShoppingItem[]=[];
  const reset=()=>{recent=[];};
  function bind(epoch:number,rows:ShoppingItem[]){
    const panel=el('m7-intake');
    if(recent.length){
      panel.innerHTML='<section class="card"><h3>已入庫</h3>'+recent.map(x=>'<div class="listrow">'+E(x.name)+'<button id="again-'+x.id+'">再次採買</button></div>').join('')+'</section>';
      for(const x of recent){
        const button=el<HTMLButtonElement>('again-'+x.id);
        button.onclick=async()=>{
          button.disabled=true;
          try{
            await api<ShoppingItem[]>('member','/shopping/repurchase',{method:'POST',data:{name:x.name,quantity:x.quantity,unit:x.unit,checked:false}});
            if(!active(epoch))return;
            recent=recent.filter(i=>i.id!==x.id);
            el('m7-all').click();
          }catch(e){if(active(epoch))el('shopping-error').textContent=errorText(e);}
          finally{button.disabled=false;}
        };
      }
    }
    el('m7-restock').onclick=()=>{
      const checked=rows.filter(x=>x.checked),pending=rows.filter(x=>!x.checked);
      if(!checked.length)return;
      panel.innerHTML='<form class="card form" id="m7-form"><h2>確認入庫</h2><p>包含所有篩選頁面的已買項目。每項建立一批，效期請依外包裝調整。</p>'+
        checked.map(x=>'<h3>'+E(x.name)+' · '+E(x.quantity)+' '+E(x.unit)+'</h3><div class="filter-grid">'+
          '<label>保存方式<select required name="storage-'+x.id+'"><option value="room_temperature" selected>常溫</option><option value="refrigerated">冷藏</option><option value="frozen">冷凍</option></select></label>'+
          '<label>購買日<input required name="date-'+x.id+'" type="date" value="'+day()+'"></label>'+
          '<label>有效日期<input name="expiry-'+x.id+'" type="date" value=""></label></div>'+
          '<input type="hidden" name="expiry-source-'+x.id+'" value="unknown"><p class="muted" id="expiry-note-'+x.id+'">正在依保存規則估算…</p>').join('')+
        (pending.length?'<label class="check-row"><input type="checkbox" name="remove">同時移除 '+pending.length+' 筆未買項目（預設保留）</label>':'')+
        errorBlock+'<div class="bar"><button type="submit" class="primary">確認入庫</button><button type="button" id="m7-cancel">暫不入庫</button></div></form>';
      panel.scrollIntoView({block:'start'});
      el('m7-cancel').onclick=()=>go(12);
      const form=el<HTMLFormElement>('m7-form');
      const estimate=(x:ShoppingItem,force=false,chooseRecommended=false)=>{
        const storage=form.elements.namedItem('storage-'+x.id) as HTMLSelectElement;
        const purchase=form.elements.namedItem('date-'+x.id) as HTMLInputElement;
        const expiry=form.elements.namedItem('expiry-'+x.id) as HTMLInputElement;
        const source=form.elements.namedItem('expiry-source-'+x.id) as HTMLInputElement;
        const note=el('expiry-note-'+x.id);
        if(!force&&source.value==='label')return;
        const requested={name:x.name,storage:storage.value,purchase_date:purchase.value};
        if(source.value==='estimated')expiry.value='';
        source.value='unknown';
        void api<{estimated_date:string|null;recommended_storage:string|null;basis?:string;warning:string}>('member','/ingredients/estimate-expiry',{method:'POST',data:requested})
          .then(result=>{
            if(!active(epoch)||storage.value!==requested.storage||purchase.value!==requested.purchase_date)return;
            if(chooseRecommended&&result.recommended_storage&&result.recommended_storage!==storage.value){
              storage.value=result.recommended_storage;
              estimate(x,true,false);
              return;
            }
            if(result.estimated_date){expiry.value=result.estimated_date;source.value='estimated';}
            note.textContent=[result.basis,result.warning].filter(Boolean).join('｜')||'目前沒有可用的保存建議，請依包裝填寫。';
          })
          .catch(error=>{if(active(epoch))note.textContent='無法取得估算，請依包裝填寫；'+errorText(error);});
      };
      for(const x of checked){
        const storage=form.elements.namedItem('storage-'+x.id) as HTMLSelectElement;
        const purchase=form.elements.namedItem('date-'+x.id) as HTMLInputElement;
        const expiry=form.elements.namedItem('expiry-'+x.id) as HTMLInputElement;
        storage.addEventListener('change',()=>estimate(x,true));
        purchase.addEventListener('change',()=>estimate(x,true));
        expiry.addEventListener('change',()=>{
          const source=form.elements.namedItem('expiry-source-'+x.id) as HTMLInputElement;
          source.value=expiry.value?'label':'unknown';
        });
        estimate(x,false,true);
      }
      bindForm('m7-form',async(f,alive)=>{
        const items=checked.map(x=>{
          const expiry=value(f,'expiry-'+x.id)||null;
          return {item_id:x.id,name:x.name,storage:value(f,'storage-'+x.id),purchase_date:value(f,'date-'+x.id),
            expiry_date:expiry,expiry_source:expiry?value(f,'expiry-source-'+x.id)||'label':'unknown'};
        });
        await api('member','/shopping/restock',{method:'POST',data:{items,remove_pending:f.has('remove')?pending.map(x=>x.id):[]}});
        if(alive()){recent=checked;toast('已將 '+items.length+' 批食材加入冰箱');go(12);}
      });
    };
  }
  return {bind,reset};
}
