import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import type {ShoppingItem} from './shopping';

type Offer={product_title:string;price:number|null;listed_price?:number|null;url:string;warehouse?:boolean;in_stock:boolean|null;unit:string;per_100g:number|null};
type Live={rows:{store:string;website:string;products:Offer[];offer:Offer|null}[];selected:string|null;basis:string;observed_at:string};
type Saved={name:string;data:Live};

function day(offset=0){
  return new Date(Date.now()+(offset*24+8)*3600000).toISOString().slice(0,10);
}

export function createShoppingActions({active,bindForm,go,toast}:ViewContext,openDatabase:(item:ShoppingItem)=>void){
  const results=new Map<number,Saved>();
  let recent:ShoppingItem[]=[],auto:number|null=null;
  const reset=()=>{results.clear();recent=[];auto=null;};

  function bind(epoch:number,rows:ShoppingItem[],shown:ShoppingItem[]){
    for(const [id,saved] of results){
      if(!rows.some(x=>x.id===id&&x.name===saved.name))results.delete(id);
    }
    function summary(){
      const totals=new Map<string,number>();
      for(const {data} of results.values()){
        const pick=data.rows.find(r=>r.store===data.selected);
        if(pick?.offer?.price)totals.set(pick.store,(totals.get(pick.store)??0)+pick.offer.price);
      }
      el('m7-summary').innerHTML=totals.size?
        '<section class="card"><h3>已選商品各一包 · NT$ '+[...totals.values()].reduce((a,b)=>a+b,0)+'</h3>'+
        [...totals].map(([store,cost])=>E(store)+' NT$ '+cost).join(' ／ ')+'</section>':'';
    }
    function render(item:ShoppingItem,data:Live){
      const box=el('m7-price-'+item.id);
      box.innerHTML='<section class="card"><p class="muted">線上單包價格 · '+E(data.basis)+' · '+E(new Date(data.observed_at).toLocaleString('zh-TW'))+'</p>'+
        data.rows.map(({store,website,offer,products},i)=>{
          const header='<h4><a data-store href="'+E(website)+'" target="_blank" rel="noopener noreferrer">'+E(store)+' ↗</a></h4>';
          if(!products)products=offer?[{...offer,url:website}]:[];
          if(!products.length)return header+'<div class="listrow" data-no-product><div class="grow">暫無此商品</div><span>暫無報價</span></div>';
          return header+products.map((p,j)=>{
            const link='<a href="'+E(p.url)+'" target="_blank" rel="noopener noreferrer">'+E(p.product_title)+' ↗</a>';
            const unit=p.per_100g?' · 每 100g $'+p.per_100g.toFixed(2):'';
            const note=p.warehouse?' · 賣場限定（官網型錄）':p.in_stock===false?' · 暫停供應':'';
            const selected=data.selected===store&&offer?.url===p.url&&offer.product_title===p.product_title&&offer.price===p.price;
            const price=p.price?'<label class="check-row"><input type="radio" name="offer-'+item.id+'" value="'+i+'-'+j+'" '+(selected?'checked':'')+'>NT$ '+E(p.price)+'</label>':p.listed_price?'<span>標示價 NT$ '+E(p.listed_price)+'</span>':'<span>暫無報價</span>';
            return '<div class="listrow"><div class="grow">'+link+unit+note+'</div>'+price+'</div>';
          }).join('');
        }).join('')+'<button type="button" data-db-price>查看資料庫報價</button></section>';
      box.querySelector<HTMLButtonElement>('[data-db-price]')!.onclick=()=>openDatabase(item);
      box.querySelectorAll<HTMLInputElement>('input').forEach(r=>r.onchange=()=>{
        const [i,j]=r.value.split('-').map(Number);
        const row=data.rows[i];
        if(row.products)row.offer=row.products[j];
        data.selected=row.store;
        summary();
      });
      summary();
    }
    for(const item of shown){
      const button=el<HTMLButtonElement>('shop-price-'+item.id);
      const saved=results.get(item.id);
      if(saved)render(item,saved.data);
      button.onclick=async()=>{
        button.disabled=true;
        const box=el('m7-price-'+item.id);
        results.delete(item.id);summary();
        box.textContent='查詢五家線上價格中…';
        try{
          const data=await api<Live>('member','/shopping/items/'+item.id+'/live-prices');
          if(!active(epoch))return;
          results.set(item.id,{name:item.name,data});
          render(item,data);
        }catch(e){if(active(epoch))box.textContent=errorText(e);}
        finally{button.disabled=false;}
      };
      if(auto===item.id){auto=null;button.click();}
    }
    summary();
    const panel=el('m7-intake');
    if(recent.length){
      panel.innerHTML='<section class="card"><h3>已入庫</h3>'+recent.map(x=>'<div class="listrow">'+E(x.name)+'<button id="again-'+x.id+'">再次採買並比價</button></div>').join('')+'</section>';
      for(const x of recent){
        const button=el<HTMLButtonElement>('again-'+x.id);
        button.onclick=async()=>{
          button.disabled=true;
          try{
            const items=await api<ShoppingItem[]>('member','/shopping/repurchase',{method:'POST',data:{name:x.name,quantity:x.quantity,unit:x.unit,checked:false}});
            if(!active(epoch))return;
            auto=items.find(i=>!i.checked&&i.name===x.name&&i.unit===x.unit)?.id??null;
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
          '<label>保存方式<select required name="storage-'+x.id+'"><option value="refrigerated">冷藏</option><option value="frozen">冷凍</option><option value="room_temperature">常溫</option></select></label>'+
          '<label>購買日<input required name="date-'+x.id+'" type="date" value="'+day()+'"></label>'+
          '<label>有效日期（選填）<input name="expiry-'+x.id+'" type="date" value="'+(x.name==='雞蛋'?day(21):'')+'"></label></div>').join('')+
        (pending.length?'<label class="check-row"><input type="checkbox" name="remove">同時移除 '+pending.length+' 筆未買項目（預設保留）</label>':'')+
        errorBlock+'<div class="bar"><button type="submit" class="primary">確認入庫</button><button type="button" id="m7-cancel">暫不入庫</button></div></form>';
      panel.scrollIntoView({block:'start'});
      el('m7-cancel').onclick=()=>go(12);
      bindForm('m7-form',async(f,alive)=>{
        const items=checked.map(x=>{
          const expiry=value(f,'expiry-'+x.id)||null;
          return {item_id:x.id,name:x.name,storage:value(f,'storage-'+x.id),purchase_date:value(f,'date-'+x.id),
            expiry_date:expiry,expiry_source:!expiry?'unknown':x.name==='雞蛋'&&expiry===day(21)?'estimated':'label'};
        });
        await api('member','/shopping/restock',{method:'POST',data:{items,remove_pending:f.has('remove')?pending.map(x=>x.id):[]}});
        if(alive()){recent=checked;toast('已將 '+items.length+' 批食材加入冰箱');go(12);}
      });
    };
  }
  return {bind,reset};
}
