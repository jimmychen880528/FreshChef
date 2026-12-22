/** UI-016/017：保存報價快照；顯示週僅是前端安排，原契約沒有日期欄位。 */
import {api,token,ApiError} from './api';
import {ratingWidget,updateRating,type Rated,type RatingResult} from './ratings';
import {escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import {quantity,safeSource,type PriceOffer} from './market_rules';
import type {FamilySettings} from './household';
import type {ShoppingDraft} from './shopping';
import {weekDates} from './dashboard';
export interface PlanDay extends Rated {catalog_id?:number;day:number;title:string;tool:string;ingredients:(Omit<ShoppingDraft,"checked">&{checked?:boolean})[];steps:string[]}
export interface PlanPurchase {name:string;quantity:number;unit:string;offer:PriceOffer;packs:number;total:number}
export interface MealPlan {id:number;budget:number;people:number;scope:'dinner';estimated_total:number;days:PlanDay[];purchases:PlanPurchase[];created_at:string}
export function planPayload(f:FormData){
  // 採買數量上限 999999 不等於預算上限 1000000，單獨驗證兩位小數。
  const raw=value(f,'budget').trim(),p=value(f,'people').trim();
  if(!/^\d+(?:\.\d{1,2})?$/.test(raw)||!/^\d+$/.test(p))throw Error('預算最多兩位小數，人數必須整數');
  const [a,b='']=raw.split('.');
  if(a.length>20)throw Error('預算超出上限');
  const cents=BigInt(a)*100n+BigInt(b.padEnd(2,'0')),people=Number(p);
  if(cents<100n||cents>100000000n||!Number.isInteger(people)||people<1||people>12)throw Error('預算 1～1000000 元、人數 1～12');
  return {budget:Number(cents)/100,people};
}
export function displayWeek(v:string){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(v)||v<'0001-01-01')throw Error('請選擇有效日期');
  const d=new Date(v+'T00:00:00Z');
  if(!Number.isFinite(+d)||d.toISOString().slice(0,10)!==v)throw Error('日期不合法');
  const dates=weekDates(0,v);if(dates.some(x=>!/^\d{4}-\d{2}-\d{2}$/.test(x)||x<'0001-01-01'))throw Error('顯示週超出日期範圍');
  return dates[0];
}
export function planID(v:unknown){
  const raw=String(v??''),n=Number(raw);if(!/^[1-9]\d*$/.test(raw)||!Number.isSafeInteger(n))throw Error('計畫編號須為正整數');return n;
}
export function planShoppingPayload(p:MealPlan,f:FormData){
  const indices=[...new Set(f.getAll('purchase').map(String))];
  if(indices.length<1||indices.length>100)throw Error('請勾選 1～100 項採買需求');
  return {items:indices.map(v=>{
    const x=p.purchases[Number(v)];if(!/^\d+$/.test(v)||!x)throw Error('項目不在此計畫');
    return {name:x.name,unit:x.unit,quantity:quantity(value(f,'quantity-'+v)),checked:false};
  })};
}
export const money=(n:number)=>'NT$ '+n.toLocaleString('zh-TW',{maximumFractionDigits:2});
export const difference=(p:MealPlan)=>Math.round((p.budget-p.estimated_total)*100)/100;
export const hasDemo=(p:MealPlan)=>p.purchases.some(x=>x.offer.source_type==='demo');
const disclaimer='<p class="notice">七天七餐晚餐的採買預算估算，非全日飲食、健康或減重計畫。依預算、廚具、家庭限制及你的料理星等規劃；資料庫食譜須有完整同名同單位報價才可納入，不為湊預算縮減份量，不自動扣庫存。請核對食材與調味料成分、交叉接觸，報價及供貨不代表現況。估價不含運費、促銷或其他餐次。</p>';
const link=(p:string|number,label:string)=>'<a class="action" href="#'+E(p)+'">'+E(label)+'</a>';
function summary(p:MealPlan){
  return '<div class="summary-grid plan-metrics">'+[['七餐預算',money(p.budget)],['整包估價',money(p.estimated_total)],['預估預算差額',money(difference(p))],['晚餐人數',p.people+' 人']].map(([k,v])=>'<div class="metric"><span>'+k+'</span><strong>'+E(v)+'</strong></div>').join('')+'</div><p class="notice">'+(hasDemo(p)?'此計畫包含合成展示報價，總額與差額僅為展示估算，不能視為實際省下的金額。':'此計畫使用保存時的有來源觀測報價，不能視為即時價格。')+'</p>';
}
function source(o:PriceOffer){
  if(o.source_type==='demo')return '<p class="muted">合成展示價・無實際來源</p>';
  const href=safeSource(o.source_url);
  return '<p class="muted">有來源觀測價 · '+E(o.observed_at??'時間缺漏')+' '+(href?'<a href="'+E(href)+'" target="_blank" rel="noopener noreferrer">查看來源</a>':'')+'</p>';
}
export interface PlanCalendar {
  getPlan:(week:string)=>MealPlan|null;
  selectWeek:(week:string)=>void;
  getWeek:()=>string;
}
export function createMealPlans({root,heading,go,active,toast,bindForm}:ViewContext){
  let week=weekDates()[0],plans=new Map<string,MealPlan>(),previews=new Map<string,PlanDay[]>(),generation=0,pending=false;
  root.addEventListener('recipe-rating-saved',e=>{const out=(e as CustomEvent<RatingResult>).detail;for(const p of plans.values())for(const d of p.days)updateRating(d,out);for(const p of previews.values())for(const d of p)updateRating(d,out);});
  const reset=()=>{week=weekDates()[0];plans.clear();previews.clear();generation++;pending=false;};
  const selectWeek=(w:string)=>{week=displayWeek(w);};
  const getPlan=(w:string)=>plans.get(w)??null;
  const getWeek=()=>week;
  function failure(page:number,n:number,e:unknown){
    if(!active(n))return;root.innerHTML=heading(page,'讀取失敗')+'<div class="card">'+errorBlock+'<div class="bar">'+link(16,'回一週規劃')+link(3,'回首頁')+'</div></div>';
    root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);
  }
  function displayPlan(p:MealPlan){
    return '<section class="card"><h2>已保存計畫 #'+E(p.id)+'</h2><p class="muted">建立：'+E(new Date(p.created_at).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'}))+' · 顯示週 '+E(week)+'（本分頁安排，非資料庫日期）</p>'+summary(p)+link('17/'+p.id,'確認一週食材採買')+
       '<div class="grid market-grid">'+p.days.map(d=>'<article class="card"><h3>第 '+E(d.day)+' 天 · '+E(d.title)+'</h3><p>廚具：'+E(d.tool)+'</p><ul>'+d.ingredients.map(x=>'<li>'+E(x.name)+' '+E(x.quantity)+' '+E(x.unit)+'</li>').join('')+'</ul><ol>'+d.steps.map(s=>'<li>'+E(s)+'</li>').join('')+'</ol>'+ratingWidget(d,'/meal-plans/'+p.id+'/days/'+d.day+'/rating')+'</article>').join('')+'</div></section>';
  }
  function displayPreview(days:PlanDay[]){
    return '<section class="card"><h2>偏好一週食譜</h2><p class="notice">直接由食譜資料庫依你的評價、廚具及家庭限制推薦。此預覽未估價、不建立預算計畫；星等仍會儲存到料理日記。</p><div class="grid market-grid">'+days.map(d=>'<article class="card"><h3>第 '+E(d.day)+' 天 · '+E(d.title)+'</h3><p>廚具：'+E(d.tool)+'</p><ul>'+d.ingredients.map(x=>'<li>'+E(x.name)+' '+E(x.quantity??'')+' '+E(x.unit)+'</li>').join('')+'</ul><ol>'+d.steps.map(s=>'<li>'+E(s)+'</li>').join('')+'</ol>'+ratingWidget(d,'/recipe-catalog/'+d.catalog_id+'/rating')+'</article>').join('')+'</div></section>';
  }
  async function planning(n:number,ident?:string){
    root.innerHTML=heading(16,'依家庭預算規劃七天晚餐')+'<p>讀取中…</p>';
    try{
      const target=week,[settings,loaded]=await Promise.all([api<FamilySettings>('member','/family/settings'),ident?api<MealPlan>('member','/meal-plans/'+planID(ident)):Promise.resolve(null)]);
      if(!active(n))return;if(loaded)plans.set(target,loaded);
      const existing=getPlan(target);
      root.innerHTML=heading(16,'七天晚餐 · 規則式預算計算與保存')+
        '<form id="week-select" class="card form"><label>顯示週（選任一天，對應周一）<input name="week" type="date" required value="'+E(target)+'"></label>'+errorBlock+'<button type="submit">切換顯示週</button><p class="muted">日期與計畫對應僅留於本頁工作階段；重新整理後請用計畫編號讀取並重新選週。</p></form>'+
        '<div class="household-grid"><form id="plan-form" class="card form"><h2>建立新計畫</h2><label>七餐採買預算（TWD）<input name="budget" type="number" min="1" max="1000000" step="0.01" required placeholder="例如 1500"></label><label>用餐人數<input name="people" type="number" min="1" max="12" step="1" required value="'+E(settings.servings)+'"></label>'+errorBlock+'<button type="submit" class="primary">產生並保存計畫</button><p class="muted">至少需適合的廚具與全部食材報價。<a href="#7">設定我的廚具</a> · <a href="#19">設定家庭限制</a></p></form>'+
        '<form id="restore-plan" class="card form"><h2>取回已保存計畫</h2><label>計畫編號<input name="id" type="number" min="1" step="1" required></label>'+errorBlock+'<button type="submit">讀取並顯示於本週</button><p class="muted">原契約只有依 ID 讀取，沒有歷史列表。請記下建立計畫編號。</p></form></div><form id="preference-preview" class="card form"><h2>不估價・偏好一週食譜</h2><p class="muted">不受報價資料不足影響，直接從匯入的食譜依星等、菜系與食材推薦七天料理。</p><label>人數<input name="people" type="number" min="1" max="12" required value="'+E(settings.servings)+'"></label>'+errorBlock+'<button type="submit" class="primary">產生偏好一週食譜</button></form>'+disclaimer+(previews.has(target)?displayPreview(previews.get(target)!):'')+
        (existing?displayPlan(existing):'<div class="card">本分頁尚未為此週選定計畫。不代表資料庫沒有已存計畫。</div>');
      bindForm('preference-preview',async(f,alive)=>{
        const people=Number(value(f,'people'));if(!Number.isInteger(people)||people<1||people>12)throw Error('人數須為 1～12');
        const days=await api<PlanDay[]>('member','/meal-plans/preference-preview',{method:'POST',data:{people}});
        if(alive()){previews.set(target,days);go(16);}
      });
      bindForm('week-select',async(f,alive)=>{const w=displayWeek(value(f,'week'));if(alive()){selectWeek(w);go(16);}});
      bindForm('restore-plan',async(f,alive)=>{const p=await api<MealPlan>('member','/meal-plans/'+planID(value(f,'id')));if(alive()){plans.set(target,p);toast('已取回計畫 #'+p.id);go(16);}});
      bindForm('plan-form',async(f,alive)=>{
        if(pending)throw Error('已有計畫產生請求正在處理');
        const data=planPayload(f),g=generation,t=token('member');
        if(existing&&!confirm('確認另存新計畫並取代本分頁的顯示？原資料不會刪除。'))return;
        pending=true;
        try{
          const p=await api<MealPlan>('member','/meal-plans',{method:'POST',data});
          if(g!==generation||t!==token('member'))return;
          plans.set(target,p);toast('已保存計畫 #'+p.id+'；請保留編號。');if(alive())go(16);
        }catch(e){
          if(e instanceof ApiError&&(e.status===0||e.status>=500))throw Error(e.message+'；可能已保存，不要盲目重送。契約未提供未知編號找回功能。');
          throw e;
        }finally{if(g===generation)pending=false;}
      });
    }catch(e){failure(16,n,e);}
  }
  async function weeklyShopping(n:number,ident:string){
    root.innerHTML=heading(17,'讀取已保存計畫採買快照')+'<p>讀取中…</p>';
    try{
      const p=await api<MealPlan>('member','/meal-plans/'+planID(ident));if(!active(n))return;
      root.innerHTML=heading(17,'計畫 #'+p.id+' · 整包採買需求')+summary(p)+disclaimer+
        '<form id="weekly-shopping" class="card form"><h2>確認加入採買項目</h2><p class="muted">預設為食譜需求量，不是整包容量；調整需求不會重算已存報價。待買同名同單位取較大需求，不增加或扣減庫存。</p>'+
        p.purchases.map((x,i)=>'<div class="market-offer"><div><label class="check-row"><input type="checkbox" name="purchase" value="'+i+'" checked><strong>'+E(x.name)+'</strong></label><p>需求：'+E(x.quantity)+' '+E(x.unit)+'</p><p>'+E(x.offer.store)+' · '+E(x.packs)+' 包 × '+E(x.offer.package_quantity)+' '+E(x.unit)+' · '+E(money(x.total))+'</p><p class="muted">'+(x.offer.availability==='unknown'?'供貨未知':'觀測時有貨')+'</p>'+source(x.offer)+'</div><label>確認需求（'+E(x.unit)+'）<input name="quantity-'+i+'" type="number" min="0.001" max="999999" step="0.001" required value="'+E(x.quantity)+'"></label></div>').join('')+errorBlock+'<div class="bar"><button class="primary" type="submit">確認加入採買清單</button>'+link('16/'+p.id,'返回計畫')+link(12,'查看採買清單')+'</div></form>';
      bindForm('weekly-shopping',async(f,alive)=>{
        const data=planShoppingPayload(p,f);
        if(!confirm('確定將選定需求加入採買清單？不影響庫存。'))return;
        await api('member','/meal-plans/'+p.id+'/shopping',{method:'POST',data});if(alive()){toast('一週採買已加入');go(12);}
      });
    }catch(e){failure(17,n,e);}
  }
  return {planning,weeklyShopping,getPlan,selectWeek,getWeek,reset};
}
