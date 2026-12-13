/** UI-013/014：公開 DB 報價讀取。同名同單位、來源分組、整包進位。 */
import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import {marketStores,priceQuery,productPage,quantity,quotesFor,totalText,safeSource,cleanText,type PriceOffer} from './market_rules';
const notice='<p class="notice">合成展示報價不是真實售價。具來源報價也是觀測紀錄，非即時價格、庫存或促銷保證；不同來源不混合排名。</p>';
const available=(o:PriceOffer)=>o.availability==='in_stock'?'觀測為有貨':o.availability==='out_of_stock'?'觀測為缺貨':'供貨未知';
function source(o:PriceOffer){
  if(o.source_type==='demo')return '<p class="muted">合成展示・無實際來源與觀測時間</p>';
  const url=safeSource(o.source_url);
  return '<p class="muted">有來源報價 · '+E(o.observed_at??'觀測時間缺漏')+' '+(url?'<a href="'+E(url)+'" target="_blank" rel="noopener noreferrer">查看來源</a>':'（無有效來源連結）')+'</p>';
}
const offerRow=(o:PriceOffer,extra='')=>'<div class="market-offer listrow"><div class="grow"><h3>'+E(o.store)+' · '+E(o.product_name)+'</h3><p>'+E(o.package_quantity)+' '+E(o.unit)+'／包 · '+E(o.currency)+' '+E(o.price)+'／包 · '+available(o)+'</p>'+source(o)+extra+'</div></div>';
export function createMarket({root,heading,go,active,bindForm}:ViewContext){
  let keyword='',store='',need:{name:string;quantity:number;unit:string}|null=null;
  const reset=()=>{keyword='';store='';need=null;};
  const prefill=(name:string,quantity:number,unit:string)=>{need={name,quantity,unit};};
  function failure(page:number,n:number,e:unknown){
    if(!active(n))return;root.innerHTML=heading(page,'報價讀取失敗')+'<div class="card">'+errorBlock+'<a class="action" href="#13">回賣場比價</a><button id="market-retry">重試</button></div>';
    root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);el('market-retry').onclick=()=>go(location.hash.slice(1));
  }
  async function show(n:number){
    root.innerHTML=heading(13,'資料庫報價搜尋')+'<p>讀取中…</p>';
    try{
      const rows=await api<PriceOffer[]>('member',priceQuery(keyword,store),{auth:false});if(!active(n))return;
      const names=[...new Set(rows.map(o=>o.product_name))];
      root.innerHTML=heading(13,'查詢各賣場包裝報價')+notice+'<form id="market-search" class="card filter-grid"><label>商品關鍵字<input name="keyword" maxlength="80" value="'+E(keyword)+'"></label><label>賣場<select name="store">'+['',...marketStores].map(s=>'<option value="'+E(s)+'" '+(store===s?'selected':'')+'>'+E(s||'全部賣場')+'</option>').join('')+'</select></label><button type="submit">查詢</button>'+errorBlock+'</form>'+
        '<div class="grid market-grid">'+(names.map(name=>{
          const group=rows.filter(o=>o.product_name===name);
          return '<article class="card"><h2>'+E(name)+'</h2><p>有來源 '+group.filter(o=>o.source_type==='verified').length+' 筆・展示 '+group.filter(o=>o.source_type==='demo').length+' 筆</p>'+['verified','demo'].map(s=>group.filter(o=>o.source_type===s).map(o=>offerRow(o)).join('')).join('')+'<a class="action" href="#'+E(productPage(name))+'">商品詳細・整包估價</a></article>';
        }).join('')||'<p class="card">沒有符合條件的商品報價。</p>')+'</div>';
      bindForm('market-search',async(f,alive)=>{const k=value(f,'keyword').trim(),s=value(f,'store');priceQuery(k,s);if(alive()){keyword=k;store=s;need=null;go(13);}});
    }catch(e){failure(13,n,e);}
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
