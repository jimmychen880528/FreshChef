/** UI-013/014：即時賣場比價與既有商品明細。 */
import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import {priceQuery,quantity,quotesFor,totalText,safeSource,cleanText,type PriceOffer} from './market_rules';
type Offer={product_title:string;price:number|null;listed_price?:number|null;url:string;warehouse?:boolean;in_stock:boolean|null;unit:string;per_100g:number|null};
type Live={rows:{store:string;website:string;products:Offer[];offer:Offer|null}[];selected:string|null;basis:string;observed_at:string};

const stores=['全聯福利中心','聖德科斯','萬家福','好市多','愛買'];

type ShoppingEntry={id:number;name:string;checked:boolean};

function storeSection({store,website,products}:Live['rows'][number],group:number){
  const header='<h4><a data-store href="'+E(website)+'" target="_blank" rel="noopener noreferrer">'+E(store)+' ↗</a></h4>';
  if(!products.length)return header+'<p data-no-product>暫無此商品 · 暫無報價</p>';
  return header+products.map(p=>{
    const note=p.warehouse?'賣場限定 · ':p.in_stock===false?'暫停供應 · ':'';
    const price=p.price?'NT$ '+E(p.price):p.listed_price?'標示價 NT$ '+E(p.listed_price):'暫無報價';
    const choice=p.price?'<input type="radio" name="pick-'+group+'" value="'+E(p.price)+'" aria-label="'+E(store+' '+p.product_title)+'"> ':'';
    const unit=p.per_100g?' · 每 100g NT$ '+p.per_100g.toFixed(2):'';
    return '<div class="market-offer listrow"><div class="grow"><a target="_blank" rel="noopener noreferrer" href="'+
      E(p.url)+'">'+E(p.product_title)+' ↗</a><p><label class="check-row">'+choice+note+'<strong>'+price+'</strong>'+unit+'</label></p></div></div>';
  }).join('');
}

const notice='<p class="notice">合成展示報價不是真實售價。具來源報價也是觀測紀錄，非即時價格、庫存或促銷保證；不同來源不混合排名。</p>';
const available=(o:PriceOffer)=>o.availability==='in_stock'?'觀測為有貨':o.availability==='out_of_stock'?'觀測為缺貨':'供貨未知';
function source(o:PriceOffer){
  if(o.source_type==='demo')return '<p class="muted">合成展示・無實際來源與觀測時間</p>';
  const url=safeSource(o.source_url);
  return '<p class="muted">有來源報價 · '+E(o.observed_at??'觀測時間缺漏')+' '+(url?'<a href="'+E(url)+'" target="_blank" rel="noopener noreferrer">查看來源</a>':'（無有效來源連結）')+'</p>';
}
const offerRow=(o:PriceOffer,extra='')=>'<div class="market-offer listrow"><div class="grow"><h3>'+E(o.store)+' · '+E(o.product_name)+'</h3><p>'+E(o.package_quantity)+' '+E(o.unit)+'／包 · '+E(o.currency)+' '+E(o.price)+'／包 · '+available(o)+'</p>'+source(o)+extra+'</div></div>';
export function createMarket({root,heading,go,active,bindForm}:ViewContext){
  let need:{name:string;quantity:number;unit:string}|null=null;
  const reset=()=>{need=null;};
  const prefill=(name:string,quantity:number,unit:string)=>{need={name,quantity,unit};};
  function failure(page:number,n:number,e:unknown){
    if(!active(n))return;root.innerHTML=heading(page,'報價讀取失敗')+'<div class="card">'+errorBlock+'<a class="action" href="#13">回賣場比價</a><button id="market-retry">重試</button></div>';
    root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);el('market-retry').onclick=()=>go(location.hash.slice(1));
  }
  function renderPrices(card:HTMLElement,name:string,data:Live,group:number,store=''){
    const rows=data.rows.filter(row=>!store||row.store===store);
    card.innerHTML='<h2>'+E(name)+'</h2><p class="muted">查詢時間 '+
      E(new Date(data.observed_at).toLocaleString('zh-TW'))+'</p>'+rows.map(row=>storeSection(row,group)).join('');
  }

  function show(n:number,itemId?:string){
    window.scrollTo(0,0);
    root.innerHTML=heading(13,'即時查詢賣場線上價格')+
      '<form id="market-search" class="card filter-grid">'+
      '<label>待採買品項<select id="market-items" disabled><option value="">全部待採買</option></select></label>'+
      '<label>商品關鍵字<input name="keyword" maxlength="80" placeholder="留空查詢待採買食材"></label>'+
      '<label>賣場<select name="store"><option value="">全部賣場</option>'+
      stores.map(store=>'<option>'+E(store)+'</option>').join('')+'</select></label>'+
      '<button type="submit">查詢</button>'+errorBlock+'</form>'+
      '<div class="bar"><a class="action" href="#12">返回採買清單</a></div>'+
      '<p class="muted">查詢時會將食材名稱送至支援搜尋的賣場。價格以各商品標示的包裝為準。</p>'+
      '<p id="market-total" aria-live="polite"></p>'+
      '<div class="grid market-grid" id="live-results" aria-live="polite"></div>';
    const grid=el('live-results');
    const total=el('market-total');
    grid.onchange=()=>{
      const picks=Array.from(grid.querySelectorAll<HTMLInputElement>('input:checked'));
      const sum=picks.reduce((amount,pick)=>amount+Number(pick.value),0);
      total.textContent='已選 '+picks.length+' 項，各一包合計 NT$ '+sum;
    };
    const form=el<HTMLFormElement>('market-search');
    const keyword=form.querySelector<HTMLInputElement>('[name=keyword]')!;
    const storeSelect=form.querySelector<HTMLSelectElement>('[name=store]')!;
    const picker=el<HTMLSelectElement>('market-items');
    const errorBox=form.querySelector<HTMLElement>('[data-error]')!;
    const submit=form.querySelector<HTMLButtonElement>('button[type=submit]')!;
    let pending:string[]=[];
    let revision=0;
    function syncPicker(){
      const name=keyword.value.trim();
      const custom=name&&!pending.includes(name);
      if(picker.options[0].disabled)picker.remove(0);
      if(custom){
        const option=new Option('自訂關鍵字','');
        option.disabled=true;
        picker.add(option,0);
        picker.selectedIndex=0;
      }else picker.value=name;
    }
    async function search(){
      const request=++revision;
      submit.disabled=false;
      const alive=()=>active(n)&&request===revision;
      grid.replaceChildren();
      total.textContent='';
      errorBox.textContent='';
      const store=storeSelect.value;
      const nameInput=keyword.value.trim();
      const names=nameInput?[nameInput]:pending;
      if(!names.length){
        grid.textContent='目前沒有待採買食材，請輸入商品關鍵字。';
        return;
      }
      submit.disabled=true;
      submit.textContent='查詢中…';
      for(const [group,name] of names.entries()){
        if(!alive())return;
        const card=document.createElement('article');
        card.className='card';
        card.innerHTML='<h2>'+E(name)+'</h2><p>正在查詢線上價格…</p>';
        grid.append(card);
        try{
          const data=await api<Live>('member','/shopping/live-prices?keyword='+encodeURIComponent(name));
          if(!alive())return;
          renderPrices(card,name,data,group,store);
        }catch(error){
          card.innerHTML='<h2>'+E(name)+'</h2><p class="error">'+E(errorText(error))+'</p>';
        }
      }
      if(alive()){
        submit.disabled=false;
        submit.textContent='查詢';
      }
    }
    form.onsubmit=event=>{
      event.preventDefault();
      if(!submit.disabled)void search();
    };
    function conditionsChanged(){
      revision++;
      submit.disabled=false;
      submit.textContent='查詢';
      errorBox.textContent='';
      grid.replaceChildren();
      total.textContent='條件已變更，請按「查詢」更新比價結果。';
    }
    keyword.oninput=()=>{
      syncPicker();
      conditionsChanged();
    };
    picker.onchange=()=>{
      keyword.value=picker.value;
      syncPicker();
      conditionsChanged();
    };
    storeSelect.onchange=conditionsChanged;

    async function loadItems(){
      try{
        const items=await api<ShoppingEntry[]>('member','/shopping/items');
        if(!active(n))return;
        pending=[...new Set(items.filter(item=>!item.checked).map(item=>item.name))];
        for(const name of pending)picker.add(new Option(name,name));
        picker.disabled=!pending.length;
        if(itemId&&revision===0){
          const selected=items.find(item=>String(item.id)===itemId);
          if(!selected){
            errorBox.textContent='此品項已移出清單，請選擇其他品項。';
            return;
          }
          keyword.value=selected.name;
          syncPicker();
          void search();
        }else syncPicker();
      }catch(error){
        if(active(n))errorBox.textContent=errorText(error);
      }
    }
    void loadItems();
  }
  async function product(n:number,name:string){
    root.innerHTML=heading(14,'讀取商品報價')+'<p>讀取中…</p>';
    try{
      name=cleanText(name,80);
      const all=await api<PriceOffer[]>('member',priceQuery(name),{auth:false});if(!active(n))return;
      const rows=all.filter(o=>o.product_name===name),units=[...new Set(rows.map(o=>o.unit))];
      const prev=need?.name===name?need:null;
      let chosen=prev?prev.unit:units[0]??'',qty=prev?.quantity??1;
      const renderQuotes=()=>{
        const target=el('quote-results');
        if(!units.includes(chosen)){target.textContent='沒有相同單位的報價，請人工選擇單位與數量；系統不換算。';return;}
        target.innerHTML=(['verified','demo'] as const).map(s=>{
          const ranked=quotesFor(rows.filter(o=>o.currency==='TWD'),name,chosen,qty,s);
          const excluded=rows.filter(o=>o.source_type===s&&o.unit===chosen&&(o.availability==='out_of_stock'||o.currency!=='TWD'));
          return '<section class="card"><h2>'+(s==='verified'?'有來源觀測報價':'合成展示估價（非真實售價）')+'</h2><p class="muted">依整包總額排序；供貨未知亦僅供參考。</p>'+
            (ranked.map((x,i)=>offerRow(x.offer,'<p><strong>'+(i===0?'本來源組最低估價 · ':'')+E(x.packs.toString())+' 包，NT$ '+E(totalText(x.totalCents))+'</strong> · 約 NT$ '+E(x.unitPrice.toFixed(2))+'／'+E(chosen)+'</p>')).join('')||'<p>沒有符合的可估價報價。</p>')+
            excluded.map(o=>offerRow(o,'<p class="muted">缺貨或非 TWD，不列入估價排名。</p>')).join('')+'</section>';
        }).join('');
      };
      root.innerHTML=heading(14,name)+notice+'<div class="bar"><a href="#13" class="action">回賣場比價</a><a href="#12" class="action">回採買清單</a><a href="#15/'+E(encodeURIComponent(name))+'" class="action">查詢營養</a></div>'+
        (!rows.length?'<div class="card">沒有完全同名的報價，無法估價。</div>':'<form id="quote-form" class="card form"><h2>'+E(name)+'・採買需求</h2><div class="filter-grid"><label>需求數量<input type="number" name="quantity" required step="0.001" min="0.001" max="999999" value="'+E(qty)+'"></label><label>單位<select name="unit" required>'+(!units.includes(chosen)?'<option value="" selected>請選擇符合的單位（原需求 '+E(chosen)+'）</option>':'')+units.map(u=>'<option value="'+E(u)+'" '+(u===chosen?'selected':'')+'>'+E(u)+'</option>').join('')+'</select></label><button type="submit">重新估價</button></div><p class="muted">只比較同名、相同單位商品，採用完整包裝進位；不包含運費、折扣或其他商品。</p>'+errorBlock+'</form><div id="quote-results"></div>');
      if(rows.length){
        renderQuotes();
        bindForm('quote-form',async(f,alive)=>{const q=quantity(value(f,'quantity')),u=value(f,'unit');if(!units.includes(u))throw Error('請選擇有效單位');if(alive()){qty=q;chosen=u;prefill(name,q,u);renderQuotes();}});
      }
    }catch(e){failure(14,n,e);}
  }
  return {show,product,prefill,reset};
}
