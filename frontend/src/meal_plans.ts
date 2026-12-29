import './weekly_history.css';
import {ratingWidget,updateRating,type Rated,type RatingResult} from './ratings';
/** UI-016/017：保存報價快照；W2 先預覽再確認。 */
import {api as request,ApiError,token} from './api';
import {escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import {quantity,safeSource,type PriceOffer} from './market_rules';

import type {ShoppingDraft} from './shopping';
import {weekDates} from './dashboard';
// Keep diagnostic IDs out of M6 messages without changing shared error handling.
async function api<T>(...args:Parameters<typeof request>):Promise<T>{
  try{return await request<T>(...args);}
  catch(error){
    if(error instanceof ApiError)throw new Error(error.message);
    throw error;
  }
}

export interface PlanDay extends Rated {main_group?:string;catalog_id?:number;recipe_id?:number;source_url?:string;license?:string;demo_portions?:boolean;fresh?:string[];missing_groups?:string[];day:number;title:string;tool:string;ingredients:(Omit<ShoppingDraft,"checked">&{checked?:boolean})[];steps:string[]}
type WeeklyOffer=Omit<PriceOffer,'source_type'> & {source_type:PriceOffer['source_type']|'live'|'wholesale'|'reference';product_title?:string};
export interface PlanPurchase {name:string;quantity:number;unit:string;offer:WeeklyOffer;packs:number;total:number}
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
export const money=(n:number)=>'NT$ '+n.toLocaleString('zh-TW',{maximumFractionDigits:0});
export const difference=(p:MealPlan)=>Math.round((p.budget-p.estimated_total)*100)/100;
export const hasDemo=(p:MealPlan)=>p.purchases.some(x=>x.offer.source_type==='demo');
const disclaimer='<p class="notice">七天七餐晚餐的採買預算估算，非全日飲食、健康或減重計畫。依預算、廚具與選用條件排列，不為湊預算縮減份量，只扣抵採買需求，不更動冰箱紀錄。請核對食材與調味料成分、交叉接觸，報價及供貨不代表現況。估價不含運費、促銷或其他餐次。</p>';
const link=(p:string|number,label:string)=>'<a class="action" href="#'+E(p)+'">'+E(label)+'</a>';
function stockSummary(p:MealPlan){
  const net=new Map<string,{name:string,unit:string,q:number,buy:number}>();
  for(const x of p.days.flatMap(d=>d.ingredients)){
    const key=JSON.stringify([x.name,x.unit]);
    net.set(key,{name:x.name,unit:x.unit,q:(net.get(key)?.q??0)+Math.round(x.quantity*1000),buy:0});
  }
  for(const x of p.purchases){
    const line=net.get(JSON.stringify([x.name,x.unit]));
    if(line)line.buy+=Math.round(x.quantity*1000);
  }
  const used=[...net.values()].filter(x=>x.q>x.buy);
  if(!used.length)return '<p class="notice">冰箱扣抵　本計畫無扣抵。請確認食材效期及備註中的庫存數量，例如「庫存：300克」。</p>';
  return '<div class="m6-stock"><table><caption>冰箱扣抵明細</caption><thead><tr><th>食材</th><th>七餐總需求</th><th>冰箱扣抵</th><th>仍需採買</th></tr></thead><tbody>'+
    used.map(x=>'<tr><th scope="row">'+E(x.name)+'</th>'+[x.q,x.q-x.buy,x.buy].map(n=>'<td>'+n/1000+' '+E(x.unit)+'</td>').join('')+'</tr>').join('')+
    '</tbody></table></div><p class="muted">僅列出有扣抵的食材。扣抵後按剩餘需求估價，不會更動冰箱紀錄。</p>';
}
function summary(p:MealPlan){
  return stockSummary(p)+'<div class="summary-grid plan-metrics">'+[['七餐預算',money(p.budget)],['採買估價',money(p.estimated_total)],['預估預算差額',money(difference(p))],['晚餐人數',p.people+' 人']].map(([k,v])=>'<div class="metric"><span>'+k+'</span><strong>'+E(v)+'</strong></div>').join('')+'</div><p class="notice">'+(hasDemo(p)?'此計畫包含合成展示報價，總額與差額僅為展示估算，不能視為實際省下的金額。':'賣場商品按整包計價。'+(p.purchases.some(x=>x.offer.source_type==='wholesale')?'本計畫含農糧署批發均價，依重量估算，零售價可能較高。':'')+'賣場與批發行情每小時嘗試更新，快取最長 24 小時。')+'</p>';
}
function priceDetails(p:MealPlan){
  const rows=p.purchases.map(item=>{
    const o=item.offer;
    if(o.source_type==='wholesale')return '<li><strong>'+E(item.name)+' · '+E(money(item.total))+'</strong> '+E(o.store)+' · '+E(o.product_title)+' · '+E(item.quantity)+' 克 × 每公斤約 '+E(money(o.price))+source(o)+'</li>';
    return '<li><strong>'+E(item.name)+' · '+E(money(item.total))+'</strong> '+E(o.store)+
      '<p>'+E(o.product_title??item.name)+' · 需買 '+E(item.quantity)+' '+E(item.unit)+' · 每包 '+E(o.package_quantity)+' '+E(item.unit)+' · '+item.packs+' 包 × '+E(money(o.price))+'</p>'+source(o)+'</li>';
  });
  return rows.length?'<details class="card m6-quotes"><summary>賣場報價與更新時間（'+rows.length+' 項）</summary><p class="muted">顯示排程當時採用的報價。儲存後保留原價，不隨行情變動。</p><ul>'+rows.join('')+'</ul></details>':'';
}
function source(o:WeeklyOffer){
  if(o.source_type==='demo')return '<p class="muted">合成展示價・無實際來源</p>';
  const href=safeSource(o.source_url);
  if(o.source_type==='reference')return '<p>酒廠公告參考價，非即時售價。'+(href?'<a href="'+E(href)+'" target="_blank" rel="noopener noreferrer">查看官方公告</a>':'')+'</p>';
  if(o.source_type==='wholesale')return '<p>交易日 '+E(o.observed_at?.slice(0,10))+(href?' · <a href="'+E(href)+'" target="_blank" rel="noopener noreferrer">農糧署行情</a>':'')+'</p>';
  return '<p class="muted">報價更新時間（台灣） '+E(o.observed_at?new Date(o.observed_at).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'}):'未提供')+' '+(href?'<a href="'+E(href)+'" target="_blank" rel="noopener noreferrer">查看來源</a>':'')+'</p>';
}
export interface PlanCalendar {
  getPlan:(week:string)=>MealPlan|null;
  selectWeek:(week:string)=>void;
  getWeek:()=>string;
}
export function createMealPlans({root,heading,go,active,toast,bindForm}:ViewContext){
  const weekKey='freshchef.m6.week';
  let week=weekDates()[0],plans=new Map<string,MealPlan>(),generation=0,pending=false;
  root.addEventListener('recipe-rating-saved',e=>{
    const out=(e as CustomEvent<RatingResult>).detail;
    for(const plan of plans.values())for(const day of plan.days)updateRating(day,out);
  });
  const lastWeek=sessionStorage.getItem(weekKey);
  if(lastWeek){
    try{week=displayWeek(lastWeek);}catch{sessionStorage.removeItem(weekKey);}
  }
  const reset=()=>{sessionStorage.removeItem(weekKey);week=weekDates()[0];plans.clear();generation++;pending=false;};
  const selectWeek=(w:string)=>{week=displayWeek(w);sessionStorage.setItem(weekKey,week);};
  const getPlan=(w:string)=>plans.get(w)??null;
  const getWeek=()=>week;
  function failure(page:number,n:number,e:unknown){
    if(!active(n))return;root.innerHTML=heading(page,'讀取失敗')+'<div class="card">'+errorBlock+'<div class="bar">'+link(16,'回一週規劃')+link(3,'回首頁')+'</div></div>';
    root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);
  }
  function displayPreview(days:PlanDay[]){
    return '<section class="card"><h2>偏好一週食譜</h2><p class="notice">直接由食譜資料庫依你的評價、廚具及家庭限制推薦。此預覽未估價、不建立預算計畫；星等仍會儲存到料理日記。</p><div class="grid market-grid">'+days.map(d=>'<article class="card"><h3>第 '+E(d.day)+' 天 · '+E(d.title)+'</h3><p>廚具：'+E(d.tool)+'</p><ul>'+d.ingredients.map(x=>'<li>'+E(x.name)+' '+E(x.quantity??'')+' '+E(x.unit)+'</li>').join('')+'</ul><ol>'+d.steps.map(s=>'<li>'+E(s)+'</li>').join('')+'</ol>'+ratingWidget(d,'/recipe-catalog/'+d.catalog_id+'/rating')+'</article>').join('')+'</div></section>';
  }
  function displayPlan(p:MealPlan,draft=false,shownWeek=week){
    const title=draft?'草稿 · 尚未儲存':'已保存計畫 #'+E(p.id);
    return '<section class="card"><h2>'+title+'</h2><p>顯示週 '+E(shownWeek)+'</p>'+summary(p)+priceDetails(p)+
       (draft?'':p.purchases.length?link('17/'+p.id,'確認一週食材採買'):'<p>庫存足夠，無需採買。</p>')+
       '<div class="grid market-grid">'+p.days.map(d=>'<article class="card"><h3>第 '+E(d.day)+' 天 · '+E(d.title)+'</h3>'+
       (d.recipe_id?'<p>食譜庫 · '+(safeSource(d.source_url)?'<a target="_blank" rel="noopener noreferrer" href="'+E(safeSource(d.source_url))+'">原食譜</a> ':'')+E(d.license??'')+(d.demo_portions?' · 份量含估算換算，水不計價':'')+'</p>':'')+
       (draft?'<button type="button" data-swap="'+E(d.day)+'">換週'+'一二三四五六日'[d.day-1]+'的菜</button>':'')+
       (d.main_group?'<p>主要食材類別 · '+E(d.main_group)+'</p>':'')+
       (d.fresh?.length?'<strong>優先使用 '+E(d.fresh.join('、'))+'</strong>':'')+
       (d.missing_groups?'<p>'+E(d.missing_groups.length?'建議補充 '+d.missing_groups.join('、'):'含主食、蔬菜及蛋白質')+'</p>':'')+
       '<p>廚具：'+E(d.tool)+'</p><ul>'+d.ingredients.map(x=>'<li>'+E(x.name)+' '+E(x.quantity)+' '+E(x.unit)+'</li>').join('')+'</ul><ol>'+d.steps.map(s=>'<li>'+E(s)+'</li>').join('')+'</ol>'+(draft?'':ratingWidget(d,'/meal-plans/'+p.id+'/days/'+d.day+'/rating'))+'</article>').join('')+'</div></section>';
  }
  type SavedPlan=Pick<MealPlan,'id'|'created_at'|'people'|'budget'> & {week_start:string|null};
  function historyForm(history:SavedPlan[]){
    const title='<h2>取回已保存計畫</h2>';
    if(!history.length)return '<section class="card">'+title+'<p>尚無已保存計畫，確認草稿後即可在這裡取回。</p></section>';
    const options=history.map(plan=>{
      const saved=new Date(plan.created_at).toLocaleString('zh-TW',{timeZone:'Asia/Taipei',hour12:false});
      const start=plan.week_start?'週起日 '+plan.week_start:'舊版計畫';
      const label=['#'+plan.id,money(plan.budget),plan.people+' 人',start,saved+' 儲存'].join(' · ');
      return '<option value="'+E(plan.id)+'">'+E(label)+'</option>';
    }).join('');
    return '<form id="restore-plan" class="card form">'+title+
      '<label>已保存計畫（最新在前）<span class="plan-picker"><span aria-hidden="true" class="plan-selection"></span><select name="id" required>'+options+'</select></span></label>'+
      errorBlock+'<button type="submit">讀取計畫</button>'+
      '<p class="muted">每個帳號保留最近 30 筆計畫。超過上限時，系統會刪除最早保存的一筆。</p></form>';
  }
  async function planning(n:number,ident?:string){
    root.innerHTML=heading(16,'依預算規劃七天晚餐')+'<p>讀取中…</p>';
    try{
      const target=week;
      const history=await api<SavedPlan[]>('member','/meal-plans');
      if(!active(n))return;
      const id=ident?planID(ident):history.find(plan=>plan.week_start===target)?.id;
      if(id){
        const loaded=await api<MealPlan>('member','/meal-plans/'+id);
        if(!active(n))return;
        plans.set(target,loaded);
      }else plans.delete(target);
      const existing=getPlan(target);
      root.innerHTML=heading(16,'一週晚餐規劃')+
        '<form id="week-select" class="card form"><label>顯示週（選任一天，對應周一）<input name="week" type="date" required value="'+E(target)+'"></label>'+errorBlock+'<button type="submit">切換顯示週</button><p class="muted">選擇週次即可讀取最近確認的計畫。</p></form>'+
        '<div class="weekly-forms"><form id="plan-form" class="card form"><h2>建立新計畫</h2><label>七餐採買預算（TWD）<input name="budget" type="number" min="1" max="1000000" step="1" required placeholder="例如 1500"></label><label>用餐人數<input name="people" type="number" min="1" max="12" step="1" required placeholder="例如 2"></label><label><input type="checkbox" name="exclude">另排除不喜歡的食材</label><label><input type="checkbox" name="preferences">套用偏好</label><p>一律排除家庭過敏原、忌口與我的 1～2 星料理，仍請自行核對成分。勾選套用偏好後，優先安排高星料理與相似食材。</p>'+errorBlock+'<button type="submit" class="primary">產生一週草稿</button><p class="muted"><a href="#4">冰箱</a>備註請單獨一行填「庫存：300克」、「庫存：0.5公斤」、「庫存：250毫升」或「庫存：6顆」。只抵用標示效期涵蓋用餐日、單位可換算的剩餘食材。只排入廚具符合、待買食材有報價的料理。優先搭配不同主食材，最低預算為本次搜尋找到的最低估價。<a href="#7">設定我的廚具</a> · <a href="#19">設定家庭限制</a></p></form>'+
        historyForm(history)+'</div>'+disclaimer+
        '<form id="preference-preview" class="card form"><h2>偏好一週食譜（不估價）</h2><p>依星等、菜系與食材推薦。可直接評分，不會儲存為預算計畫。</p><label>人數<input name="people" type="number" min="1" max="12" required value="2"></label>'+errorBlock+'<button type="submit">產生偏好一週食譜</button></form><div id="taste-results" aria-live="polite"></div>'+
        '<div id="preview" aria-live="polite"></div>'+
        '<div id="saved-plan">'+(existing?displayPlan(existing):'<div class="card">此週尚無已確認計畫。</div>')+'</div>';
      bindForm('preference-preview',async(f,alive)=>{
        const people=Number(value(f,'people'));
        const days=await api<PlanDay[]>('member','/meal-plans/preference-preview',{method:'POST',data:{people}});
        if(alive())root.querySelector<HTMLElement>('#taste-results')!.innerHTML=displayPreview(days);
      });
      bindForm('week-select',async(f,alive)=>{const w=displayWeek(value(f,'week'));if(alive()){selectWeek(w);go(16);}});
      const picker=root.querySelector<HTMLSelectElement>('#restore-plan select');
      if(picker){
        const display=root.querySelector<HTMLElement>('#restore-plan .plan-selection')!;
        const sync=()=>{display.textContent=picker.selectedOptions[0]?.text??'';};
        sync();
        picker.addEventListener('change',sync);
      }
      if(history.length)bindForm('restore-plan',async(f,alive)=>{
        const selected=planID(value(f,'id'));
        const plan=await api<MealPlan>('member','/meal-plans/'+selected);
        if(!alive())return;
        const start=history.find(row=>row.id===selected)?.week_start;
        const saved=root.querySelector<HTMLElement>('#saved-plan')!;
        saved.innerHTML=displayPlan(plan,false,start??'舊版未指定週次');
        saved.scrollIntoView({block:'start'});
      });
      let revision=0;
      root.querySelector('#plan-form')!.addEventListener('input',()=>{
        revision++;
        root.querySelector('#preview')!.textContent='';
      });
      bindForm('plan-form',async(f,alive)=>{
        if(pending)throw Error('已有計畫產生請求正在處理');
        const data={...planPayload(f),week_start:target,exclude:f.has('exclude'),preferences:f.has('preferences')};
        const version=revision,g=generation,t=token('member'),preview=root.querySelector<HTMLElement>('#preview')!;
        preview.textContent='正在安排七天晚餐…';
        pending=true;
        try{
          type Draft={plan:MealPlan;mode:string;preference_available:boolean;snapshot:string;signature:string};
          const first=await api<Draft>('member','/meal-plans/draft',{method:'POST',data});
          if(version!==revision||!alive()||g!==generation||t!==token('member'))return;
          const renderDraft=(d:Draft,notice='')=>{
          preview.innerHTML='<p role="status">'+E(notice)+'</p><p>'+E(d.mode)+(data.preferences?(d.preference_available?' · 已套用個人星等偏好':' · 尚無評價，可在下方偏好食譜或已保存計畫點星評分'):'')+'</p>'+
            (d.mode==='規則排程'?'<p class="notice" role="alert">AI 未啟用或未能提供可用的排序，已改用規則排程。預算、人數與勾選設定已保留，可直接換菜或重新排週。</p>':'')+
            displayPlan(d.plan,true)+'<form id="confirm-plan" class="card form">'+errorBlock+
            '<p>草稿保留 30 分鐘。確認後儲存至 '+E(target)+' 當週。</p><button type="submit" class="primary">確認並儲存計畫</button></form>';
          for(const button of preview.querySelectorAll<HTMLButtonElement>('[data-swap]')){
            button.onclick=async()=>{
              const controls=preview.querySelectorAll('button');
              controls.forEach(b=>b.disabled=true);
              const day=Number(button.dataset.swap);
              const status=preview.querySelector<HTMLElement>('[role=status]')!;
              status.textContent='正在重新計算七餐預算…';
              try{
                const next=await api<Draft>('member','/meal-plans/swap',{method:'POST',
                  data:{signature:d.signature,snapshot:d.snapshot,day}});
                if(!alive()||version!==revision||!button.isConnected)return;
                const message='已換成 '+next.plan.days[day-1].title+'，整週估價 '+money(next.plan.estimated_total);
                renderDraft(next,message);
                toast(message);
                preview.querySelector<HTMLButtonElement>('[data-swap="'+day+'"]')?.focus();
              }catch(e){status.textContent=errorText(e);toast(errorText(e));}
              finally{controls.forEach(b=>b.disabled=false);}
            };
          }
          bindForm('confirm-plan',async(_,current)=>{
            const saved=await api<{id:number}>('member','/meal-plans/confirm',{method:'POST',data:{signature:d.signature,snapshot:d.snapshot}});
            if(current()){toast('已保存計畫 #'+saved.id);go(16);}
          });
          };
          renderDraft(first);
          preview.scrollIntoView({block:'start'});
        }catch(e){
          preview.textContent='';
          throw e;
        }finally{if(g===generation)pending=false;}
      });
    }catch(e){failure(16,n,e);}
  }
  async function weeklyShopping(n:number,ident:string){
    root.innerHTML=heading(17,'讀取已保存計畫採買快照')+'<p>讀取中…</p>';
    try{
      const p=await api<MealPlan>('member','/meal-plans/'+planID(ident));if(!active(n))return;
      root.innerHTML=heading(17,'計畫 #'+p.id+' · 採買需求')+summary(p)+disclaimer+
        '<form id="weekly-shopping" class="card form"><h2>確認加入採買項目</h2><p class="muted">預設為扣抵庫存後的待買量；調整需求不會重算已存報價。待買同名同單位取較大需求，不增加或扣減庫存。</p>'+
        p.purchases.map((x,i)=>'<div class="market-offer"><div><label class="check-row"><input type="checkbox" name="purchase" value="'+i+'" checked><strong>'+E(x.name)+'</strong></label><p>需求：'+E(x.quantity)+' '+E(x.unit)+'</p><p>'+E(x.offer.store)+' · '+(x.offer.source_type==='wholesale'?'按重量估算':E(x.packs)+' 包 × '+E(x.offer.package_quantity)+' '+E(x.unit))+' · '+E(money(x.total))+'</p><p class="muted">'+(x.offer.availability==='unknown'?'供貨未知':'觀測時有貨')+'</p>'+source(x.offer)+'</div><label>確認需求（'+E(x.unit)+'）<input name="quantity-'+i+'" type="number" min="0.001" max="999999" step="0.001" required value="'+E(x.quantity)+'"></label></div>').join('')+errorBlock+'<div class="bar"><button class="primary" type="submit">確認加入採買清單</button>'+link('16/'+p.id,'返回計畫')+link(12,'查看採買清單')+'</div></form>';
      bindForm('weekly-shopping',async(f,alive)=>{
        const data=planShoppingPayload(p,f);
        if(!confirm('確定將選定需求加入採買清單？不影響庫存。'))return;
        await api('member','/meal-plans/'+p.id+'/shopping',{method:'POST',data});if(alive()){toast('一週採買已加入');go(12);}
      });
    }catch(e){failure(17,n,e);}
  }
  return {planning,weeklyShopping,getPlan,selectWeek,getWeek,reset};
}
