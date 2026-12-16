import {api,type User} from './api';
import {stores,expiryText,type Ingredient} from './inventory';
import {el,escape as E,errorText,tipLine,type ViewContext} from './common';
import {showStockCheck} from './stock_prompts';
import type {PlanCalendar} from './meal_plans';
import type {FamilySettings} from './household';
/** W1 擴充端點 GET /ingredients/waste-summary 的回應。 */
export interface WasteSummary {days:number;total_ended:number;wasted:number;waste_rate:number;still_expired:number;top_wasted:{name:string;count:number}[]}
/** 浪費統計的顯示文字（純函式）。沒有資料時給鼓勵文字，不顯示 0%。 */
export function wasteHtml(w:WasteSummary):string{
  if(!w.total_ended)return '<p class="muted">最近 '+E(w.days)+' 天還沒有用完或刪除的食材紀錄。</p>'+(w.still_expired?'<p class="warn">目前有 '+E(w.still_expired)+' 樣食材已過期，記得確認。</p>':'');
  const pct=Math.round(w.waste_rate*100);
  return '<p><strong>'+E(pct)+'%</strong>　最近 '+E(w.days)+' 天結束的 '+E(w.total_ended)+' 樣食材中，有 '+E(w.wasted)+' 樣是過期後才處理（可能浪費）。</p>'+
    (w.top_wasted.length?'<p class="muted">最常過期：'+w.top_wasted.map(x=>E(x.name)+' ×'+E(x.count)).join('、')+'</p>':'')+
    (w.still_expired?'<p class="warn">目前還有 '+E(w.still_expired)+' 樣食材已過期，記得確認。</p>':'');
}
interface Dashboard {ingredient_count:number;expiring_count:number;expired_count:number;unknown_expiry_count:number;shopping_pending_count:number;expiring_items:Ingredient[]}
const weekdays=['一','二','三','四','五','六','日'];
export function taipeiDate(now=new Date()):string{
  return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Taipei',year:'numeric',month:'2-digit',day:'2-digit'}).format(now);
}
export function weekDates(offset=0,today=taipeiDate()):string[]{
  const start=new Date(today+'T00:00:00Z');start.setUTCDate(start.getUTCDate()-((start.getUTCDay()+6)%7)+offset*7);
  return Array.from({length:7},(_,i)=>{const d=new Date(start);d.setUTCDate(d.getUTCDate()+i);return d.toISOString().slice(0,10);});
}
/** 首頁到期清單與庫存頁一致：日期後標示「估算」或「標示」。 */
export function expiryCell(x:Pick<Ingredient,'expiry_date'|'expiry_source'>):string{return x.expiry_date?expiryText(x):'效期未知';}
export function createDashboard({root,active,go,toast}:ViewContext,plans:PlanCalendar){
  let days='3',storage='';
  const reset=()=>{days='3';storage='';};
  const row=(x:Ingredient)=>'<a class="stock-row" href="#6/'+E(x.id)+'"><span class="food-icon" aria-hidden="true">🥬</span><span class="stock-name">'+E(x.name)+'</span><span class="stock-state">'+E(stores[x.storage??'unknown'])+'</span><span class="expiry '+(x.status==='expired'?'expired':x.status==='expiring'?'urgent':'')+'">'+expiryCell(x)+'</span></a>';
  async function show(current:number,user:User){
    const today=taipeiDate(),week=weekDates(0,plans.getWeek()),plan=plans.getPlan(week[0]),short=(d:string)=>d.slice(5).replace('-','/');
    root.innerHTML='<section class="dashboard"><div class="dashboard-intro"><h1>首頁總覽</h1><h2>今天，也一起好好吃飯。</h2><div class="muted">'+E(today)+'　｜　你好，'+E(user.display_name)+'</div></div>'+
    '<div id="overview" class="summary-grid"><p>讀取首頁資料中…</p></div>'+
    '<section class="panel"><div class="panel-head"><h3>一週料理計畫</h3><a class="action" href="#16">✧ 規劃一週食譜</a></div><div class="week-toolbar"><button id="prev-week" aria-label="上一週">‹</button><span>'+short(week[0])+' — '+short(week[6])+'</span><button id="next-week" aria-label="下一週">›</button><button id="this-week">回本週</button></div><div class="week-grid">'+week.map((d,i)=>{
      const meal=plan?.days.find(x=>x.day===i+1);
      return '<a class="week-day '+(d===today?'today':'')+'" href="#16"><span class="day-date">週'+weekdays[i]+'　'+d.slice(-2)+'</span><span class="meal-icon" aria-hidden="true">'+(meal?'🍳':'＋')+'</span><span class="week-meal">'+E(meal?.title??'尚未選定')+'</span><span class="week-state">'+(meal?'晚餐 · '+E(meal.tool):'規劃晚餐')+'</span></a>';
    }).join('')+'</div><div class="week-foot"><span id="week-family">讀取家庭人數中…</span><span>'+(plan?'計畫 #'+E(plan.id)+' · '+plan.people+' 人 · '+(plan.purchases.some(x=>x.offer.source_type==='demo')?'含合成估價':'觀測估價'):'本分頁未選定此週計畫')+' · 顯示週僅供安排</span>'+(plan?'<a class="mini-link" href="#17/'+E(plan.id)+'">查看整週採買</a>':'')+'</div></section>'+
    '<section id="stock-check" class="panel stock-check" hidden aria-live="polite"></section>'+
    '<div class="dashboard-mid"><section class="panel"><div class="panel-head"><h3>我的食材</h3><a class="action primary-link" href="#5">＋ 新增食材</a></div><div class="inventory-tabs">'+[['','全部'],['refrigerated','冷藏'],['frozen','冷凍'],['room_temperature','常溫']].map(([v,label])=>'<button data-storage="'+v+'" class="'+(storage===v?'active':'')+'" aria-pressed="'+(storage===v)+'">'+label+'</button>').join('')+'</div><div id="food-preview" class="food-list">讀取中…</div><a class="mini-link" href="#4">查看所有食材 ›</a></section><section class="panel recommend"><h3>今日智慧料理推薦</h3><div class="rec-body"><span class="rec-icon" aria-hidden="true">🍳</span><span class="rec-name">一起準備下一餐</span><span class="rec-note">依庫存與家庭限制生成（須設定 AI）</span></div><a class="action" href="#8">智慧料理推薦 ›</a></section></div>'+
    '<div class="dashboard-bottom"><section class="panel mini-panel"><h3>採買清單</h3><div class="mini-content" id="shopping-preview">讀取待採買筆數…</div><a class="mini-link" href="#12">採買清單 ›</a></section><section class="panel mini-panel"><h3>賣場比價</h3><div class="mini-content"><p class="mini-note">資料庫報價；展示與有來源報價分列，非即時</p></div><a class="mini-link" href="#13">查看完整比價 ›</a></section><section class="panel mini-panel"><h3>健康生活</h3><div class="mini-content" id="family-preview">讀取家庭設定中…</div><a class="mini-link" href="#19">家庭及飲食限制設定 ›</a><a class="mini-link" href="#15">健康專區 · 食材營養 ›</a></section></div>'+
    '<section class="panel"><div class="panel-head"><h3>即將到期食材</h3><div class="bar"><label for="days">提醒範圍</label><select id="days">'+[1,3,5].map(n=>'<option value="'+n+'" '+(String(n)===days?'selected':'')+'>'+n+' 天內</option>').join('')+'</select><button id="refresh">重新整理</button><a class="text-link" href="#4/expiring">查看全部</a></div></div><div id="expiring-preview">讀取中…</div></section>'+
    '<section class="panel"><div class="panel-head"><h3>食材浪費統計</h3><span class="muted">過期後才用完或刪除</span></div><div id="waste-preview">讀取中…</div></section></section>';
    el<HTMLSelectElement>('days').onchange=()=>{days=el<HTMLSelectElement>('days').value;go(3);};el('refresh').onclick=()=>go(3);
    for(const [id,next] of [['prev-week',weekDates(-1,week[0])[0]],['next-week',weekDates(1,week[0])[0]],['this-week',weekDates(0,today)[0]]] as const)el(id).onclick=()=>{try{plans.selectWeek(next);go(3);}catch{plans.selectWeek(today);go(3);}};
    root.querySelectorAll<HTMLButtonElement>('[data-storage]').forEach(b=>b.onclick=()=>{storage=b.dataset.storage??'';go(3);});
    const update=async<T>(id:string,promise:Promise<T>,fn:(v:T)=>void)=>{
      try{const v=await promise;if(active(current))fn(v);}
      catch(e){if(active(current)){el(id).textContent=errorText(e);el(id).classList.add('dash-error');if(id==='overview')el('shopping-preview').textContent='統計讀取失敗';}}
    };
    const stats=api<Dashboard>('member','/dashboard?days='+days);
    const family=api<FamilySettings>('member','/family/settings');
    await Promise.all([
      update('week-family',family,f=>{el('week-family').textContent='家庭 '+f.servings+' 人';}),
      update('family-preview',family,f=>{el('family-preview').textContent='預設用餐 '+f.servings+' 人；可設定成員過敏、忌口與不喜歡的食材。';}),
      update('overview',stats,d=>{el('overview').innerHTML=[['庫存食材',d.ingredient_count,'4'],['即將到期',d.expiring_count,'4/expiring'],['待採買',d.shopping_pending_count,'12'],['顯示週預估差額',plan?'NT$ '+(Math.round((plan.budget-plan.estimated_total)*100)/100).toLocaleString('zh-TW'):'未選定','16']].map(([label,v,path],i)=>'<a class="metric '+(i===1?'alert':'')+'" href="#'+path+'"><span>'+label+'</span><strong>'+E(v)+'</strong></a>').join('');el('shopping-preview').textContent='待採買 '+d.shopping_pending_count+' 筆（統計由 API 取得）';}),
      update('expiring-preview',stats,d=>{el('expiring-preview').innerHTML='<p class="muted">已過期 '+E(d.expired_count)+' 筆　｜　效期未知 '+E(d.unknown_expiry_count)+' 筆</p>'+(d.expiring_items.length?d.expiring_items.map(x=>row(x)+tipLine(x.tip)).join(''):'<p class="empty">目前沒有符合範圍的即將到期食材。</p>');}),
      update('waste-preview',api<WasteSummary>('member','/ingredients/waste-summary?days=30'),w=>{el('waste-preview').innerHTML=wasteHtml(w);}),
      update('stock-check',api<Ingredient[]>('member','/ingredients?'+new URLSearchParams({days:'3',sort_by:'purchase_date',order:'asc',include_depleted:'false'})),items=>{showStockCheck(el('stock-check'),items,today,()=>active(current),toast);}),
      update('food-preview',api<Ingredient[]>('member','/ingredients?'+new URLSearchParams({days,sort_by:'expiry_date',order:'asc',include_depleted:'false',...(storage?{storage}:{})})),items=>{el('food-preview').innerHTML=items.length?items.slice(0,4).map(row).join(''):'<p class="empty">目前沒有剩餘食材。</p>';})
    ]);
  }
  return {show,reset};
}
