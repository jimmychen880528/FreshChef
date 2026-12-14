/** UI-015：只查詢後端已匯入樣品，不推估個人熱量或醫療需求。 */
import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import {cleanText,safeSource} from './market_rules';
const nutrients={energy:['熱量','kcal'],protein:['蛋白質','g'],carbs:['碳水化合物','g'],fat:['脂肪','g'],sugar:['糖','g'],sodium:['鈉','mg'],fiber:['膳食纖維','g']} as const;
type Nutrient=keyof typeof nutrients;
interface Sample {id:string;name:string;aliases:string;description:string;nutrients:Record<Nutrient,number|null>}
interface Result {items:Sample[];source:string;basis_g:100}
export const nutritionQuery=(q:string)=>'/nutrition?'+new URLSearchParams({q:cleanText(q,80)});
/** 政府資料開放授權條款第1版附件「顯名聲明」格式：提供機關 [年份] [資料名稱與版本]＋授權聲明＋條款網址。換版匯入時一併更新。 */
export const NUTRITION_ATTRIBUTION={agency:'衛生福利部食品藥物管理署',year:'2025',dataset:'食品營養成分資料庫（2025版UPDATE1）',license:'https://data.gov.tw/license'} as const;
export const attributionHtml=()=>'<p class="muted attribution">資料來源：'+E(NUTRITION_ATTRIBUTION.agency)+' '+E(NUTRITION_ATTRIBUTION.year)+' '+E(NUTRITION_ATTRIBUTION.dataset)+'。此開放資料依政府資料開放授權條款（Open Government Data License）進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。政府資料開放授權條款：<a href="'+E(NUTRITION_ATTRIBUTION.license)+'" target="_blank" rel="noopener noreferrer">'+E(NUTRITION_ATTRIBUTION.license)+'</a></p>';
export const nutrientText=(n:number|null,unit:string)=>n===null?'未提供':String(n)+' '+unit;
export function createNutrition({root,heading,go,active,bindForm}:ViewContext){
  async function show(n:number,q=''){
    root.innerHTML=heading(15,'食材營養資訊查詢')+'<form id="nutrition-form" class="card form"><label>食材名稱或俗名<input name="q" required maxlength="80" value="'+E(q)+'"></label>'+errorBlock+'<button type="submit" class="primary">查詢營養資訊</button></form><p class="notice">每 100 公克的樣品成分，非每日飲食處方。品種、加工及烹調方式可能影響成分；未提供的數值不等於零。請自行核對樣品。</p><div id="nutrition-results" aria-live="polite"></div>'+attributionHtml();
    bindForm('nutrition-form',async(f,alive)=>{const query=cleanText(value(f,'q'),80);if(alive())go('15/'+encodeURIComponent(query));});
    if(!q)return;
    el('nutrition-results').textContent='讀取中…';
    try{
      const r=await api<Result>('member',nutritionQuery(q));if(!active(n))return;
      const src=safeSource(r.source);
      el('nutrition-results').innerHTML='<p class="muted">基準：每 '+E(r.basis_g)+' 公克 · '+(src?'<a href="'+E(src)+'" target="_blank" rel="noopener noreferrer">查看資料來源</a>':'來源未提供')+'</p>'+
        (r.items.length?'<div class="grid market-grid">'+r.items.map(x=>'<article class="card nutrition-card"><h3>'+E(x.name)+'</h3><p class="muted">樣品 ID：'+E(x.id)+' · '+E(x.aliases||'無俗名')+'</p><p>'+E(x.description)+'</p><dl class="detail-grid">'+(Object.keys(nutrients) as Nutrient[]).map(k=>'<div><dt>'+nutrients[k][0]+'</dt><dd>'+E(nutrientText(x.nutrients[k],nutrients[k][1]))+'</dd></div>').join('')+'</dl></article>').join('')+'</div>':'<div class="card">未找到符合的樣品，可嘗試其他品名。</div>');
    }catch(e){if(active(n)){el('nutrition-results').textContent=errorText(e);el('nutrition-results').className='error';}}
  }
  return {show};
}
