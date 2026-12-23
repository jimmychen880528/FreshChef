/** UI-008～011、021：料理推薦、詳細、完成確認與日記。 */
import {api,ApiError} from './api';
import {ratingWidget,updateRating,type Rated,type RatingResult} from './ratings';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import {quantity,safeSource} from './market_rules';
import type {Ingredient} from './inventory';
/** 數量最多顯示三位小數，去掉多餘的 0。 */
function num(n:number):string{return String(Math.round(n*1000)/1000);}
import type {FamilyMember,FamilySettings} from './household';
/** quantity 已依使用者人數換算；unit 是「適量」時 quantity 為 null。 */
export interface RecipeIngredient {ingredient_id:number|null;name:string;quantity:number|null;unit:string;available:boolean;
  /** 只在推薦與對話的回應：冰箱有、只是這次沒勾（available 仍是 false，missing_ingredients 也仍列出）。 */
  in_stock_unselected?:boolean}
export interface Recipe extends Rated {cooked?:boolean;cooked_count?:number;id:number;title:string;image_url:string|null;servings:number;
  /** 原食譜人份；外部食譜為 null。和 servings 不同時表示份量已換算。 */
  base_servings?:number|null;minutes?:number;difficulty:'easy'|'medium'|'hard';ingredients:RecipeIngredient[];steps:string[];required_kitchenware?:string[];missing_kitchenware?:string[];warnings?:string[];
  /** 暫定欄位（待後端確定）：缺少的食材名稱，不含常備調味料；不存在時不顯示齊全標示。 */
  missing_ingredients?:string[]|null;
  /** 只在 POST /recipes/recommendations 的回應中（不存資料庫）：推薦理由、來源、排序方式。 */
  reason?:string;source?:string|null;source_url?:string|null;ranked_by?:'ai'|'rule';cuisine?:string|null;
  /** 「套用偏好」開關：off 沒開、applied 有套用、no_data 有開但還沒有評分或口味資料。 */
  preferences?:'off'|'applied'|'no_data'}
/** 食材份量：「300 克」；適量或沒有數量時顯示「適量」（呼叫端自行跳脫）。 */
export function recipeAmount(i:{quantity?:unknown;unit?:unknown}):string{
  const u=typeof i.unit==='string'?i.unit.trim():'';
  if(typeof i.quantity!=='number'||!Number.isFinite(i.quantity)||u==='適量')return u||'適量';
  return num(i.quantity)+(u?' '+u:'');
}
/** 「豬五花 300 克」「鹽 適量」（已跳脫）。 */
export function ingredientLine(i:{name:string;quantity?:unknown;unit?:unknown}):string{return E(i.name+' '+recipeAmount(i));}
/** 人份：有換算時「已依 4 人份換算（原食譜 2 人份）」，否則「2 人份」（已跳脫）。 */
export function servingsText(r:{servings:unknown;base_servings?:unknown}):string{
  const b=r.base_servings;
  return typeof b==='number'&&b>0&&b!==r.servings?'已依 '+E(r.servings)+' 人份換算（原食譜 '+E(b)+' 人份）':E(r.servings)+' 人份';
}
/** 冰箱有、只是這次沒勾（只在推薦、對話與詳細頁的回應裡；沒有這個欄位＝false）。 */
const unticked=(i:{available?:unknown;in_stock_unselected?:unknown})=>!i.available&&i.in_stock_unselected===true;
/** 卡片的庫存行：「6 項有庫存（2 項這次沒勾）／9 項食材」；沒勾的算有庫存，K=0 時不加括號。 */
export function stockLine(items:{available?:unknown;in_stock_unselected?:unknown}[]):string{
  const k=items.filter(unticked).length,have=items.filter(i=>i.available===true).length+k;
  return have+' 項有庫存'+(k?'（'+k+' 項這次沒勾）':'')+'／'+items.length+' 項食材';
}
/** 詳細頁每一列食材的標籤：有庫存／冰箱有，這次沒勾／缺少。 */
export function stockTag(i:{available?:unknown;in_stock_unselected?:unknown}):string{
  return i.available===true?'<span class="tag">有庫存</span>':unticked(i)?'<span class="tag in-stock">冰箱有，這次沒勾</span>':'<span class="tag warn">缺少</span>';
}
/** 缺少廚具時顯示「🍳 需要：A、B（你目前沒有）」；空陣列、欄位不存在或格式不符時回傳空字串。 */
export function kitchenwareLine(r:{missing_kitchenware?:unknown}):string{
  const m=r.missing_kitchenware;
  if(!Array.isArray(m)||!m.every(x=>typeof x==='string'))return '';
  const names=[...new Set(m.map(x=>x.trim()).filter(Boolean))];
  return names.length?'<p class="completeness tools"><span class="tag warn">🍳 需要：'+E(names.join('、'))+'（你目前沒有）</span></p>':'';
}
/**
 * 「✅ 食材齊全」「缺 N 項：A、B」「🧊 冰箱有，這次沒勾：C」；欄位不存在或格式不符時回傳空字串。
 * missing_ingredients 也會列出冰箱有、只是這次沒勾的食材，依 ingredients[].in_stock_unselected 分開顯示；
 * 沒有這個標記（例如詳細頁）時全部算缺。
 */
export function completenessBadge(r:{missing_ingredients?:unknown;ingredients?:unknown}):string{
  const m=r.missing_ingredients;
  if(!Array.isArray(m)||!m.every(x=>typeof x==='string'))return '';
  const names=[...new Set(m.map(x=>x.trim()).filter(Boolean))];
  if(!names.length)return '<p class="completeness ok"><span class="tag">✅ 食材齊全</span></p>';
  const inStock=new Set((Array.isArray(r.ingredients)?r.ingredients:[]).filter((i:unknown):i is {name:string}=>
    !!i&&typeof i==='object'&&(i as {in_stock_unselected?:unknown}).in_stock_unselected===true&&typeof (i as {name?:unknown}).name==='string').map(i=>i.name.trim()));
  const missing=names.filter(n=>!inStock.has(n)),unticked=names.filter(n=>inStock.has(n));
  return '<p class="completeness '+(missing.length?'missing':'unticked')+'">'+
    (missing.length?'<span class="tag warn">缺 '+missing.length+' 項：'+E(missing.join('、'))+'</span>':'')+(missing.length&&unticked.length?' ':'')+
    (unticked.length?'<span class="tag in-stock">🧊 冰箱有，這次沒勾：'+E(unticked.join('、'))+'</span>':'')+'</p>';
}
/** 結果頁頂端：ai＝AI（Gemini 或本機 Qwen）排序、rule＝AI 無法使用而依規則排序；舊結果沒有欄位時不顯示。 */
export function rankedBanner(items:{ranked_by?:unknown;preferences?:unknown}[]):string{
  const by=items[0]?.ranked_by;
  if(by==='ai')return '<p class="rank-banner ai">🤖 本次由 AI 依你的庫存與效期排序</p>';
  if(by==='rule')return '<p class="rank-banner rule">📋 '+(items[0]?.preferences==='applied'?'本次依食材條件與個人偏好進行推薦':'本次依食材條件進行推薦')+'</p>';
  return '';
}
/** 「套用偏好」打開時說明有沒有套用；沒開或舊結果沒有欄位時不顯示。 */
export function preferenceBanner(state:unknown):string{
  if(state==='applied')return '<p class="rank-banner ai">⭐ 已套用偏好：喜歡的菜系與 4–5 星的菜優先，1–2 星的菜不顯示</p>';
  if(state==='no_data')return '<p class="rank-banner rule">⭐ 已打開套用偏好，但還沒有評分或喜歡的菜系，這次結果和沒打開時相同</p>';
  return '';
}
/** 「💡 推薦理由：…」；沒有理由時回傳空字串。 */
export function reasonLine(r:{reason?:unknown}):string{
  return typeof r.reason==='string'&&r.reason.trim()?'<p class="reason-line">💡 推薦理由：'+E(r.reason.trim())+'</p>':'';
}
/** 外部食譜（source 不是食譜資料庫）加標籤與來源連結；翻譯失敗時標「英文原文」。 */
export function externalTag(r:{source?:unknown;source_url?:unknown;warnings?:unknown}):string{
  if(typeof r.source!=='string'||!r.source||r.source==='recipe-catalog')return '';
  if(r.source==='web_search')return '<p class="external-line"><span class="tag external">🌐 AI 上網找到的食譜 · 已檢查忌口、廚具與菜系</span> '+sourceLink(r.source_url,'查看原網頁')+'</p>';
  if(r.source==='web_library')return '<p class="external-line"><span class="tag external">🌐 食譜庫收錄的網路食譜</span> '+sourceLink(r.source_url,'查看原網頁')+'</p>';
  const failed=Array.isArray(r.warnings)&&r.warnings.some(w=>typeof w==='string'&&w.startsWith('翻譯暫時無法使用'));
  return '<p class="external-line"><span class="tag external">🌐 外部食譜（TheMealDB）· '+(failed?'英文原文':'AI 翻譯')+'</span> '+sourceLink(r.source_url,r.source)+'</p>';
}
interface CatalogRecipe extends Rated {id:number;title:string;cuisine_tag:string;tags:string[];ingredients:{name:string;quantity:number;unit:string}[];steps:string[];source_text?:string;required_kitchenware:string[];servings:number;minutes?:number;difficulty:'easy'|'medium'|'hard';source:string;source_url:string;source_license:string}
interface Tool {id:number;name:string;owned:boolean}
interface Consumption {ingredient_id:number;stock_status:'remaining'|'depleted'}
interface Complete {request_id:string;consumptions:Consumption[]}
interface Completed {cooking_id:number;updated_ingredients:Ingredient[]}
const difficulty={easy:'簡單',medium:'中等',hard:'困難',all:'不限'};
const link=(page:string|number,label:string)=>'<a class="action" href="#'+E(page)+'">'+label+'</a>';
const check=(name:string,id:number,label:string,selected=true,disabled=false)=>'<label class="check-row"><input type="checkbox" name="'+name+'" value="'+id+'" '+(selected?'checked':'')+' '+(disabled?'disabled':'')+'>'+E(label)+'</label>';
const warn=(r:Recipe)=>'<div class="notice">'+(r.warnings??[]).map(w=>'<p>'+E(w)+'</p>').join('')+'<p>請人工核對食材、調味料及交叉接觸；AI 不保證食用安全或份量。</p></div>';
/** 來源連結僅允許 http(s)；不安全網址只顯示文字。 */
export function sourceLink(url:unknown,label:unknown):string{const href=safeSource(url);return href?'<a href="'+E(href)+'" target="_blank" rel="noreferrer">'+E(label)+'</a>':E(label);}
export const normalized=(s:string)=>s.normalize('NFKC').trim().toLowerCase();
export function usable(x:Ingredient):boolean{return x.stock_status==='remaining'&&(x.status==='fresh'||x.status==='expiring')&&!!x.expiry_date;}
function positiveIDs(f:FormData,name:string):number[]{return [...new Set(f.getAll(name).map(Number))].filter(x=>Number.isSafeInteger(x)&&x>0);}
/** 推薦道數上限，與後端 recipe_schemas.MAX_COUNT 相同。 */
export const MAX_COUNT=10;
/** 固定清單 v2 的 6 個菜系，與後端 master_lists.CUISINES 相同。 */
const CUISINES=['台式','義式','日式','西式','韓式','東南亞'] as const;
export function recipePayload(f:FormData){
  const servings=Number(value(f,'servings')),count=Number(value(f,'count')),diff=value(f,'difficulty');
  const ingredient_ids=positiveIDs(f,'ingredient_ids');
  if(!Number.isInteger(servings)||servings<1||servings>12||!Number.isInteger(count)||count<1||count>MAX_COUNT||!Object.hasOwn(difficulty,diff))throw Error('人數、道數或難度不合法');
  if(!f.has('consent'))throw Error('請確認 AI 資料處理告知');
  return {servings,count,difficulty:diff,ingredient_ids,kitchenware_ids:positiveIDs(f,'kitchenware_ids'),
    member_ids:positiveIDs(f,'member_ids'),exclude_dislikes:f.has('exclude_dislikes'),allow_missing:f.has('allow_missing'),prioritize_expiring:f.has('prioritize_expiring'),low_oil_low_salt:f.has('low_oil_low_salt'),apply_preferences:f.has('apply_preferences')};
}
/** 對話推薦：沿用推薦設定（含同意勾選），加上這次的話與先前最多 5 則使用者訊息（舊→新）。 */
export const CHAT_MAX=200,CHAT_HISTORY=5;
export function chatPayload(f:FormData,message:string,history:string[]){
  const m=message.trim();
  if(!m)throw Error('請輸入想怎麼煮，例如「想吃清淡的湯，不要太辣」');
  if([...m].length>CHAT_MAX)throw Error('一次最多 '+CHAT_MAX+' 個字');
  const {ingredient_ids,...rest}=recipePayload(f);
  // 沒勾食材＝用全部有效庫存：不送空清單，否則後端會當成「一樣食材都沒有」，每道菜都標成缺料。
  return {...rest,...(ingredient_ids.length?{ingredient_ids}:{}),message:m,history:history.slice(-CHAT_HISTORY)};
}
/** 對話的「換一批」：沿用上一句話與先前的描述，設定改用目前表單的。 */
export function morePayload(f:FormData,last:ChatRequest):ChatRequest{return chatPayload(f,last.message,last.history);}
/** 只保留最近 5 則使用者訊息。 */
export function pushHistory(history:string[],message:string):string[]{return [...history,message].slice(-CHAT_HISTORY);}
/** 換一批：記住這幾輪看過的菜名（最多 200 個）送給後端；整批都是看過的（換完一輪了）就從這一批重新算。 */
export const SHOWN_MAX=200;
export function nextShown(shown:string[],titles:string[]):string[]{
  const fresh=titles.filter(t=>!shown.includes(t));
  return fresh.length?[...shown,...fresh].slice(-SHOWN_MAX):[...new Set(titles)];
}
/** 在對話框打「換一批」「換別的」和按按鈕一樣。 */
export function asksMore(message:string):boolean{return /^(?:請|幫我|我想|再|可以)*換(?:一批|一些|一下|一輪|別的|其他的?|幾道)?菜?(?:吧|嗎|好嗎|看看)?[。！!？?]*$/.test(message.trim());}
type ChatRequest=ReturnType<typeof chatPayload>;
/** 少於選的道數時說明原因（對話推薦由後端的 note 說明）。 */
export function fewerNote(found:number,data?:{count:number;allow_missing:boolean}):string{
  return data&&found<data.count?'<p class="notice">只找到 '+found+' 道，少於你選的 '+data.count+' 道'+(data.allow_missing?'':'：沒有勾「允許推薦缺少的食材」，只列食材齊全的菜')+'。</p>':'';
}
/** 看完料理再回到設定頁：把上一次的設定填回去（含這次登入已勾過的同意），「換一批」才不會變成別的條件。 */
export function restoreForm(form:HTMLFormElement,data:ReturnType<typeof recipePayload>|ChatRequest):void{
  const set=data as unknown as Record<string,unknown>;
  for(const x of Array.from(form.elements)){
    if(x instanceof HTMLInputElement&&x.type==='checkbox'){
      const v=set[x.name];
      x.checked=x.name==='consent'||(x.name.endsWith('_ids')?Array.isArray(v)&&v.includes(Number(x.value))&&!x.disabled:v===true);
    }else if((x instanceof HTMLInputElement||x instanceof HTMLSelectElement)&&['servings','count','difficulty'].includes(x.name))x.value=String(set[x.name]);
  }
}
type Asked={path:'/recipes/recommendations';data:ReturnType<typeof recipePayload>}|{path:'/recipes/chat';data:ChatRequest};
const MORE='<button type="button" data-more>🔄 換一批</button>';
export interface ChatReply {recipes:Recipe[];understood:string;note:string;ranked_by:'ai'|'rule';preferences?:'off'|'applied'|'no_data';applied?:{servings?:number;count?:number;ingredient_ids?:number[]}}
/** 對話裡說要用、冰箱有的食材（applied.ingredient_ids）加進這次的勾選；只收表單上有的 id，已勾的順序不變。 */
export function addIngredients(current:number[],added:unknown,known:number[]):number[]{
  const ok=new Set(known),out=[...current];
  for(const id of Array.isArray(added)?added:[])if(Number.isSafeInteger(id)&&ok.has(id)&&!out.includes(id))out.push(id);
  return out;
}
/** 對話裡說了「4人份」「5道」：後端已照著改，把表單也改成一樣，之後的對話與「換一批」才會延續。 */
export function applyAmounts(form:HTMLFormElement,data:ChatRequest,applied:ChatReply['applied']):ChatRequest{
  const next={...data};
  for(const k of ['servings','count'] as const){
    const v=applied?.[k];
    if(typeof v!=='number'||!Number.isInteger(v))continue;
    const x=form.elements.namedItem(k);
    if(x instanceof HTMLInputElement||x instanceof HTMLSelectElement)x.value=String(v);
    next[k]=v;
  }
  // 勾選後存進 data：之後的對話、「換一批」與回到設定頁（restoreForm）都延續。
  const boxes=Array.from(form.querySelectorAll<HTMLInputElement>('input[type=checkbox][name=ingredient_ids]')).filter(x=>!x.disabled);
  const before=data.ingredient_ids??[],ids=addIngredients(before,applied?.ingredient_ids,boxes.map(x=>Number(x.value)));
  if(ids.length>before.length){   // 沒加到任何食材時不動 ingredient_ids（沒勾＝不送這個欄位）
    next.ingredient_ids=ids;
    for(const x of boxes)if(ids.includes(Number(x.value)))x.checked=true;
  }
  return next;
}
export type ChatEntry={role:'user';text:string}|{role:'bot';understood:string;note:string;count:number};
/** 後端回答「我現在勾了什麼」時的 understood；這種回覆沒有食譜，不算「沒有找到」。 */
export const SETTINGS_SAID='你想知道目前的設定';
/** 對話泡泡：使用者在右、系統在左；所有文字都跳脫。 */
export function chatBubble(m:ChatEntry):string{
  if(m.role==='user')return '<div class="bubble user">'+E(m.text)+'</div>';
  const understood=typeof m.understood==='string'?m.understood.trim():'',note=typeof m.note==='string'?m.note.trim():'';
  const lines=[understood?'我理解為：'+E(understood):'',E(note),
    m.count?'找到 '+m.count+' 道，結果在下方':understood===SETTINGS_SAID?'':'沒有找到符合的食譜，可以換個說法，或調整推薦設定'].filter(Boolean);
  return '<div class="bubble bot">'+lines.map(x=>'<p>'+x+'</p>').join('')+'</div>';
}
export function completionPayload(f:FormData,eligible:Ingredient[],request_id:string):Complete{
  const consumptions:Consumption[]=[];
  for(const x of eligible){
    const s=value(f,'status-'+x.id);
    if(s==='remaining'||s==='depleted')consumptions.push({ingredient_id:x.id,stock_status:s});
    else if(s!=='unused')throw Error('確認狀態不合法');
  }
  if(!consumptions.length)throw Error('請至少確認一筆本次實際使用食材；未使用不改庫存。');
  return {request_id,consumptions};
}
export function recipeShoppingPayload(r:Recipe,f:FormData){
  const indices=[...new Set(f.getAll('missing').map(String))];
  if(indices.length<1||indices.length>100)throw Error('請選擇 1～100 項缺料');
  return {recipe_id:r.id,items:indices.map(v=>{
    const i=r.ingredients[Number(v)];
    if(!/^\d+$/.test(v)||!i||i.available)throw Error('僅能加入食譜已保存的缺料');
    return {name:i.name,unit:i.unit,quantity:quantity(value(f,'missing-qty-'+v)),checked:false};
  })};
}
export function createRecipes({root,heading,go,toast,active,bindForm}:ViewContext,userId:()=>number|null){
  let results:Recipe[]|null=null;
  let catalogQuery='',catalogCuisine:string='';
  root.addEventListener('recipe-rating-saved',e=>{const out=(e as CustomEvent<RatingResult>).detail;for(const r of results??[])updateRating(r,out);});
  // 換一批要用的上一次條件與看過的菜；和結果一樣只放記憶體。
  let asked:Asked|null=null,shown:string[]=[];
  const remember=(next:Asked,list:Recipe[],again=false)=>{asked=next;shown=nextShown(again?shown:[],list.map(r=>r.title));results=list;};
  let completed:Completed|null=null,completedRecipe='';
  let pendingMemory=new Map<string,Complete>();
  // 對話推薦：只存在記憶體，重新整理或登出就清空。
  let chatLog:ChatEntry[]=[],chatHistory:string[]=[],chatRound=0;
  const clearChat=()=>{chatLog=[];chatHistory=[];chatRound++;if(asked?.path==='/recipes/chat'){results=null;asked=null;shown=[];}};
  const reset=()=>{catalogQuery='';catalogCuisine='';results=null;asked=null;shown=[];completed=null;completedRecipe='';pendingMemory.clear();clearChat();};
  const key=(id:string)=>'freshchef-modern.recipe-pending.'+userId()+'.'+id;
  function readPending(id:string):Complete|null{
    const k=key(id);if(pendingMemory.has(k))return pendingMemory.get(k)!;
    try{
      const raw=sessionStorage.getItem(k);
      if(raw){const b=JSON.parse(raw) as Complete;if(b.request_id&&Array.isArray(b.consumptions)&&b.consumptions.length)return b;}
    }catch{}
    return null;
  }
  function savePending(id:string,body:Complete|null){
    const k=key(id);
    if(body)pendingMemory.set(k,body);else pendingMemory.delete(k);
    try{if(body)sessionStorage.setItem(k,JSON.stringify(body));else sessionStorage.removeItem(k);}catch{}
  }
  function failure(page:number,n:number,e:unknown){
    if(!active(n))return;
    root.innerHTML=heading(page,'讀取失敗')+'<div class="card">'+errorBlock+link(8,'回智慧推薦')+link(21,'料理日記')+'</div>';
    root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);
  }
  /** toResults：從料理詳細「回推薦結果」（#9）進來時，直接捲到同一頁下方的結果。 */
  async function setup(n:number,toResults=false){
    root.innerHTML=heading(8,'選擇食材、廚具與家庭成員')+'<p>讀取中…</p>';
    try{
      const [all,tools,members,settings]=await Promise.all([api<Ingredient[]>('member','/ingredients'),api<Tool[]>('member','/kitchenware'),
        api<FamilyMember[]>('member','/family/members'),api<FamilySettings>('member','/family/settings')]);
      if(!active(n))return;
      const foods=all.filter(usable);
      root.innerHTML=heading(8,'依有效庫存、廚具、用餐人數及飲食限制推薦')+
        '<div class="recipe-layout"><form id="recipe-form" class="card form"><div class="filter-grid"><label>用餐人數<input name="servings" type="number" min="1" max="12" required value="'+E(settings.servings)+'"></label>'+
        '<label>推薦道數<select name="count">'+Array.from({length:MAX_COUNT},(_,i)=>'<option value="'+(i+1)+'" '+(i===2?'selected':'')+'>'+(i+1)+' 道</option>').join('')+'</select></label>'+
        '<label>料理難度<select name="difficulty">'+Object.entries(difficulty).map(([k,l])=>'<option value="'+k+'" '+(k==='all'?'selected':'')+'>'+l+'</option>').join('')+'</select></label></div>'+
        '<div class="grid"><fieldset><legend>有效食材（只列效期已確認且未過期；勾選要用的食材）</legend><div class="recipe-choices">'+(foods.map(x=>check('ingredient_ids',x.id,x.name+'（'+x.expiry_date+'）',false)).join('')||'無符合食材')+'</div>'+link(4,'管理食材')+'</fieldset>'+
        '<fieldset><legend>可使用的廚具（沒有的廚具也會推薦，但會排在後面並提醒你）</legend><div class="recipe-choices">'+(tools.map(x=>check('kitchenware_ids',x.id,x.name+'（'+(x.owned?'已擁有':'未擁有')+'）',x.owned,!x.owned)).join('')||'沒有廚具主檔')+'</div>'+link(7,'管理廚具')+'</fieldset>'+
        '<fieldset><legend>用餐成員（未選時套用全部）</legend><div class="recipe-choices">'+(members.map(x=>check('member_ids',x.id,x.name)).join('')||'尚無家庭成員')+'</div>'+link(19,'家庭限制設定')+'</fieldset></div>'+
        '<label class="check-row"><input type="checkbox" name="exclude_dislikes" checked>排除忌口與不喜歡食材（選定成員的過敏原始終排除）</label>'+
        '<label class="check-row"><input type="checkbox" name="apply_preferences">套用偏好（喜歡的菜系與 4–5 星的菜優先，1–2 星的菜不出現）</label>'+
        '<label class="check-row"><input type="checkbox" name="allow_missing" checked>允許推薦缺少的食材</label>'+
        '<label class="check-row"><input type="checkbox" name="prioritize_expiring" checked>優先使用即將到期食材</label>'+
        '<label class="check-row"><input type="checkbox" name="low_oil_low_salt">健康選項：少油少鹽</label>'+
        '<p class="notice">送出後，食材名稱、廚具、飲食限制和對話框輸入的文字，會傳給設定的 AI 服務（可能是 Google 等外部供應商）；食譜庫不夠時，也會用菜名或食材名稱上網搜尋。打開套用偏好時，也可能傳送料理星等與偏好分數。不會傳家人姓名或帳密。過敏是用文字比對，可能有漏網之魚，請自行再確認。</p>'+
        '<label class="check-row"><input type="checkbox" name="consent" required>我確認可傳送上述資料給設定的 AI</label>'+errorBlock+
        '<div class="bar"><button class="primary" type="submit">產生料理推薦</button>'+link('8/catalog','查看食譜資料庫')+link(21,'料理日記')+'</div><p id="recipe-progress" class="muted"></p></form>'+chatPanel()+'</div><div id="recipe-results"></div>';
      if(results&&asked)restoreForm(el<HTMLFormElement>('recipe-form'),asked.data);
      renderChat();if(toResults)showResults();
      bindForm('chat-form',async(_,alive)=>{
        const box=el<HTMLTextAreaElement>('chat-message');
        if(asksMore(box.value)){
          if(asked?.path!=='/recipes/chat')throw Error('先說想怎麼煮，看到結果後再「換一批」');
          // 同一句話，但套用畫面上「現在」的勾選與道數；問完才改設定也有效。
          return send(morePayload(new FormData(el<HTMLFormElement>('recipe-form')),asked.data),'換一批',alive,true);
        }
        const data=chatPayload(new FormData(el<HTMLFormElement>('recipe-form')),box.value,chatHistory);
        await send(data,data.message,alive);
      });
      async function send(data:ChatRequest,said:string,alive:()=>boolean,more=false){
        const box=el<HTMLTextAreaElement>('chat-message'),round=chatRound;
        const again=el<HTMLButtonElement>('chat-reset');again.disabled=true;
        el('chat-log').insertAdjacentHTML('beforeend',chatBubble({role:'user',text:said})+'<div class="bubble bot muted">AI 思考中…（約 5–10 秒；要上網找時可能要 1 分鐘）</div>');
        el('chat-log').scrollTop=el('chat-log').scrollHeight;
        try{
          const out=await api<ChatReply>('member','/recipes/chat',{method:'POST',data:more?{...data,exclude_titles:shown}:data});
          if(round!==chatRound)return;
          data=applyAmounts(el<HTMLFormElement>('recipe-form'),data,out.applied);
          const list=(Array.isArray(out.recipes)?out.recipes:[]).map(r=>({ranked_by:out.ranked_by,...r}));
          chatLog=[...chatLog,{role:'user',text:said},{role:'bot',understood:out.understood,note:out.note,count:list.length}];
          // 問設定的回覆沒有食譜：保留上一次的結果，也不把這句話當成想吃什麼的描述。
          if(out.understood!==SETTINGS_SAID){if(!more)chatHistory=pushHistory(chatHistory,data.message);remember({path:'/recipes/chat',data},list,more);}
          if(alive())box.value='';
        }finally{
          // 失敗時拿掉暫時的泡泡，輸入的文字留在框裡，錯誤訊息顯示在送出按鈕上方。
          if(alive()){again.disabled=false;renderChat();}
        }
      }
      // 結果區會重畫，所以監聽外層；送出中表單按鈕是停用的，連按不會重複送。
      el('recipe-results').onclick=e=>{
        const button=(e.target as HTMLElement).closest<HTMLButtonElement>('[data-more]');
        if(!button)return;
        if(asked?.path!=='/recipes/chat'){void more(button);return;}
        el<HTMLTextAreaElement>('chat-message').value='換一批';el<HTMLFormElement>('chat-form').requestSubmit();
      };
      el('chat-reset').onclick=()=>{clearChat();renderChat();};
      bindForm('recipe-form',async(f,alive)=>{
        const data=recipePayload(f);
        if(foods.length&&!data.ingredient_ids.length)throw Error('請至少勾選一樣食材');
        el('recipe-progress').textContent='挑選料理中，請稍候…（食譜庫不夠時會上網找，可能要 1 分鐘）';
        try{const list=await api<Recipe[]>('member','/recipes/recommendations',{method:'POST',data});if(alive()){remember({path:'/recipes/recommendations',data},list);renderResults();showResults();}}
        finally{if(alive())el('recipe-progress').textContent='';}
      });
    }catch(e){failure(8,n,e);}
  }
  function chatPanel():string{
    return '<section class="card chat-panel" aria-label="用說的找食譜"><h3>💬 用說的找食譜</h3><p class="muted">例如「番茄可以做什麼」「想吃清淡的湯，不要太辣」，也可以問「我現在勾了什麼」。會一起套用推薦設定的人數、食材與成員，送出前也要先勾選同意。</p>'+
      '<div id="chat-log" class="chat-log" aria-live="polite"></div>'+
      '<form id="chat-form" class="form"><label>想怎麼煮？<textarea id="chat-message" name="message" maxlength="'+CHAT_MAX+'" rows="3" required></textarea></label>'+errorBlock+
      '<div class="bar"><button class="primary" type="submit">送出</button><button id="chat-reset" type="button">重新開始對話</button></div></form></section>';
  }
  function renderChat(){
    const log=el('chat-log');
    log.innerHTML=chatLog.length?chatLog.map(chatBubble).join(''):'<p class="muted">還沒有對話。</p>';
    log.scrollTop=log.scrollHeight;
    renderResults();
  }
  /** 推薦與對話共用設定頁下方的結果區，顯示最近一次的結果，不跳頁。 */
  function renderResults(){
    const chat=asked?.path==='/recipes/chat',box=el('recipe-results');
    if(!results||(chat&&!results.length)){box.innerHTML='';return;}   // 對話沒找到時，對話框裡已經說明
    box.innerHTML='<h3>'+(chat?'對話推薦結果':'料理推薦結果')+'</h3>'+(results.length
      ?rankedBanner(results)+preferenceBanner(results[0]?.preferences)+(chat?'':fewerNote(results.length,asked?.data))+cards(results)+errorBlock+'<div class="bar">'+MORE+'</div>'
      :'<p class="card">沒有符合條件的食譜。可調整難度或允許缺料；不要放寬過敏限制。</p>');
  }
  const showResults=()=>{if(results)el('recipe-results').scrollIntoView({behavior:'smooth',block:'start'});};
  const PAGE=100;   // 食譜庫有兩千多道，一次全部畫出來會很慢，分批讀
  // 卡片只放名稱、人份時間與食材（最多三行），做法、份量、廚具收進「看做法」，各卡高度才一致
  const amount=(i:CatalogRecipe['ingredients'][number])=>i.unit==='適量'?'適量':E(i.quantity)+' '+E(i.unit);
  const catalogCard=(r:CatalogRecipe):string=>'<article class="card catalog-recipe"><h2 title="'+E(r.title)+'">'+E(r.title)+'</h2><p class="catalog-meta"><span class="tag">'+E(r.cuisine_tag)+'</span> '+E(r.servings)+' 人份 · '+E(r.minutes??'—')+' 分鐘</p><p class="catalog-ingredients"><strong>食材：</strong>'+E(r.ingredients.map(i=>i.name).join('、'))+'</p>'+
    '<details class="catalog-detail"><summary>看做法（'+r.steps.length+' 步）</summary><h3>食材份量</h3><ul class="catalog-amounts">'+r.ingredients.map(i=>'<li><span>'+E(i.name)+'</span><span>'+amount(i)+'</span></li>').join('')+'</ul><h3>製作方法</h3><ol>'+r.steps.map(s=>'<li>'+E(s)+'</li>').join('')+'</ol><p><strong>廚具：</strong>'+E(r.required_kitchenware.join('、')||'未指定')+'</p>'+(r.source_text?'<details><summary>查看來源原文</summary><pre class="recipe-source">'+E(r.source_text)+'</pre></details>':'')+'<p class="muted">來源：'+sourceLink(r.source_url,r.source)+' · '+E(r.source_license)+'</p></details>'+
    '<div class="catalog-rating">'+ratingWidget(r,'/recipe-catalog/'+r.id+'/rating')+'</div></article>';
  async function catalog(n:number,cuisine:string=catalogCuisine){
    catalogCuisine=cuisine;
    root.innerHTML=heading(8,'食譜資料庫')+'<p>讀取食譜與製作方法中…</p>';
    const read=(offset:number)=>api<CatalogRecipe[]>('member','/recipe-catalog?limit='+PAGE+'&offset='+offset+'&cuisine='+encodeURIComponent(cuisine)+'&q='+encodeURIComponent(catalogQuery));
    try{
      const rows=await read(0);if(!active(n))return;
      root.innerHTML=heading(8,'查看來源、分類、食材與製作方法')+'<div class="bar">'+link(8,'回推薦設定')+link(21,'料理日記')+'<label class="catalog-cuisine-label">菜系<select id="catalog-cuisine">'+['',...CUISINES].map(c=>'<option value="'+E(c)+'" '+(c===cuisine?'selected':'')+'>'+(c||'全部菜系')+'</option>').join('')+'</select></label><span class="muted" id="catalog-count"></span></div>'+
        '<form class="card form" id="catalog-search"><label>搜尋料理名稱<input name="q" maxlength="80" value="'+E(catalogQuery)+'"></label>'+errorBlock+'<button type="submit">搜尋</button></form>'+
        (rows.length?'<div class="grid" id="catalog-list">'+rows.map(catalogCard).join('')+'</div><div class="bar"><button type="button" class="secondary" id="catalog-more">顯示更多</button></div>':'<div class="card">目前沒有這個菜系的食譜資料。</div>');
      bindForm('catalog-search',async(f,alive)=>{catalogQuery=value(f,'q').trim();if(alive())go('8/catalog');});
      el<HTMLSelectElement>('catalog-cuisine').onchange=e=>{void catalog(n,(e.target as HTMLSelectElement).value);};
      let shownCount=rows.length;
      const update=(last:number)=>{
        el('catalog-count').textContent='已顯示 '+shownCount+' 道'+(last===PAGE?'':'（全部）');
        if(rows.length)el('catalog-more').hidden=last<PAGE;
      };
      update(rows.length);
      if(rows.length)el<HTMLButtonElement>('catalog-more').onclick=async e=>{
        const button=e.currentTarget as HTMLButtonElement;button.disabled=true;
        try{
          const next=await read(shownCount);if(!active(n)||!button.isConnected)return;
          shownCount+=next.length;el('catalog-list').insertAdjacentHTML('beforeend',next.map(catalogCard).join(''));update(next.length);
        }catch{button.textContent='讀取失敗，再試一次';}
        finally{button.disabled=false;}
      };
    }catch(e){failure(8,n,e);}
  }
  function cards(items:Recipe[]):string{
    return '<div class="grid recipe-results">'+items.map(r=>'<article class="card"><div class="recipe-art" aria-hidden="true">🍳</div><h3>'+E(r.title)+'</h3><p>'+E(r.servings)+' 人份 · '+E(r.minutes??'—')+' 分鐘 · '+E(difficulty[r.difficulty])+'</p>'+reasonLine(r)+externalTag(r)+completenessBadge(r)+kitchenwareLine(r)+'<p>'+stockLine(r.ingredients)+'（推薦當時）</p><p class="muted">'+r.ingredients.map(ingredientLine).join('、')+'</p>'+(r.cooked!==undefined?'<p class="muted">'+(r.cooked?'已完成料理'+(r.cooked_count?' · '+E(r.cooked_count)+' 次':''):'僅評價・未記錄完成料理')+'</p>':'')+ratingWidget(r,'/recipes/'+r.id+'/rating')+link('10/'+r.id,'查看料理')+'</article>').join('')+'</div>';
  }
  /** 推薦結果的「換一批」：套用畫面上「現在」的勾選與道數，帶上看過的菜名（對話的「換一批」走 send）。 */
  async function more(button:HTMLButtonElement){
    if(asked?.path!=='/recipes/recommendations'||button.disabled)return;
    const last=asked;button.disabled=true;button.textContent='換菜中…';
    try{
      const data=recipePayload(new FormData(el<HTMLFormElement>('recipe-form')));
      if(!data.ingredient_ids.length)throw Error('請至少勾選一樣食材');
      const list=await api<Recipe[]>('member',last.path,{method:'POST',data:{...data,exclude_titles:shown}});
      if(asked!==last)return;   // 等待時登出或重新推薦過
      remember({path:last.path,data},list,true);
      if(button.isConnected){renderResults();showResults();}
    }catch(e){
      if(button.isConnected){button.disabled=false;button.textContent='🔄 換一批';el('recipe-results').querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);}
    }
  }
  async function detail(n:number,id:string){
    root.innerHTML=heading(10,'讀取料理食譜')+'<p>讀取中…</p>';
    try{
      const r=await api<Recipe>('member','/recipes/'+id);if(!active(n))return;
      const inventory=r.ingredients.some(i=>!i.available)
        ? await api<{name:string;status:string}[]>('member','/ingredients') : [];
      if(!active(n))return;
      const stocked=new Set(inventory.filter(x=>!['expired','depleted'].includes(x.status)).map(x=>x.name));
      root.innerHTML=heading(10,r.title)+'<div class="card"><div class="recipe-art" aria-hidden="true">🍲</div><h2>'+E(r.title)+'</h2><p>'+servingsText(r)+' · '+E(r.minutes??'—')+' 分鐘 · '+E(difficulty[r.difficulty])+'</p>'+completenessBadge(r)+kitchenwareLine(r)+
        '<h3>所需食材（推薦當時）</h3><div class="recipe-ingredients">'+r.ingredients.map(i=>'<div class="listrow"><span>'+E(i.name)+'</span><span>'+E(recipeAmount(i))+'</span>'+stockTag(i)+'</div>').join('')+'</div>'+
        '<h3>所需廚具</h3><p>'+E((r.required_kitchenware??[]).join('、')||'無指定')+'</p>'+(r.missing_kitchenware?.length?'<div class="notice"><strong>提醒：目前缺少必要廚具</strong><p class="tag warn">'+E(r.missing_kitchenware.join('、'))+'</p></div>':'')+'<h3>料理步驟</h3><ol>'+r.steps.map(s=>'<li>'+E(s)+'</li>').join('')+'</ol>'+warn(r)+ratingWidget(r,'/recipes/'+r.id+'/rating')+
        '<div class="bar">'+link('11/'+id,'料理完成確認')+link(9,'回推薦結果')+link(21,'料理日記')+'</div><p class="muted">圖片目前使用原介面圖示，未生成料理照片。</p></div>'+
        (r.ingredients.some(i=>!i.available)?'<form id="recipe-shopping" class="card form"><h2>確認缺料轉採買</h2><p class="muted">依推薦時的缺料紀錄，請核對現有庫存與實際需求。待買同名同單位取較大數量，不累加、不入庫。</p>'+r.ingredients.map((i,k)=>i.available?'':'<div class="filter-grid"><label class="check-row"><input type="checkbox" name="missing" value="'+k+'" '+(stocked.has(i.name)?'':'checked')+'>'+ingredientLine(i)+(stocked.has(i.name)?' · 目前已有，可再買':'')+'</label><label>確認需求（'+E(i.unit)+'）<input type="number" name="missing-qty-'+k+'" min="0.001" max="999999" step="0.001" required value="'+E(i.quantity??1)+'"></label></div>').join('')+errorBlock+'<button type="submit" class="primary">加入採買清單</button>'+link(9,'否，返回推薦')+'</form>':'<p class="card">此食譜推薦時沒有缺料。</p>');
      if(r.ingredients.some(i=>!i.available))bindForm('recipe-shopping',async(f,alive)=>{
        await api('member','/shopping/from-recipe',{method:'POST',data:recipeShoppingPayload(r,f)});
        if(alive()){toast('缺料已加入採買清單');go(12);}
      });
    }catch(e){failure(10,n,e);}
  }
  async function finish(n:number,id:string){
    root.innerHTML=heading(11,'逐筆確認本次使用食材')+'<p>讀取中…</p>';
    const who=userId();
    try{
      const r=await api<Recipe>('member','/recipes/'+id);
      if(!active(n))return;
      if(completed&&completedRecipe===id){
        root.innerHTML=heading(11,'料理完成')+'<div class="card"><h2>已保存料理紀錄 #'+E(completed.cooking_id)+'</h2>'+completed.updated_ingredients.map(x=>'<p>'+E(x.name)+'：'+(x.stock_status==='depleted'?'已用完':'有剩餘')+'</p>').join('')+link(21,'查看料理日記')+'<button id="another" type="button">開始另一次料理</button></div>';
        el('another').onclick=()=>{completed=null;completedRecipe='';go(8);};return;
      }
      const pending=readPending(id);
      const submit=async(body:Complete,alive:()=>boolean)=>{
        if(userId()!==who)return;
        savePending(id,body);
        try{
          const out=await api<Completed>('member','/recipes/'+id+'/complete',{method:'POST',data:body});
          if(userId()===who){savePending(id,null);if(alive()){completed=out;completedRecipe=id;toast('料理紀錄已保存');go('11/'+id);}}
        }catch(e){
          if(userId()===who&&alive()){
            if(e instanceof ApiError&&[400,404].includes(e.status)){savePending(id,null);throw e;}
            toast(errorText(e)+'；保留原請求供安全重送。');go('11/'+id);
          }
        }
      };
      if(pending){
        root.innerHTML=heading(11,'先處理尚未確認結果的料理請求')+'<div class="card"><p>上一筆可能已成功，不要重新建立 UUID。請用相同內容重送，後端會回原結果。</p><p class="muted">請求識別碼：'+E(pending.request_id)+'</p><form id="retry-complete">'+errorBlock+'<button class="primary" type="submit">重送原請求</button></form><div class="bar">'+link(21,'先查看料理日記')+'<button id="discard" type="button">放棄本機重送紀錄</button></div><p>若查驗紀錄後確定不再重送，才放棄；這不會復原資料庫已提交的料理。</p></div>';
        bindForm('retry-complete',(_,alive)=>submit(pending,alive));el('discard').onclick=()=>{if(confirm('已查看料理日記並確認不再重送？放棄不會復原資料庫紀錄。')){savePending(id,null);go('11/'+id);}};return;
      }
      const all=await api<Ingredient[]>('member','/ingredients');if(!active(n))return;
      const names=new Set(r.ingredients.map(x=>normalized(x.name)));
      const eligible=all.filter(x=>usable(x)&&names.has(normalized(x.name)));
      root.innerHTML=heading(11,r.title)+'<div class="card"><h2>這道菜用掉了哪些？</h2><p>請逐項選擇：沒用到的維持「未使用」，庫存不變；用了一些選「用了一些，還有剩」；全部用光選「全部用完」（不可恢復，完成後會詢問是否加入採買清單）。</p>'+warn(r)+
        (eligible.length?'<form id="complete-form" class="form">'+eligible.map(x=>'<label>'+E(x.name)+'（效期 '+E(x.expiry_date)+'，批次 #'+E(x.id)+'）<select name="status-'+x.id+'"><option value="unused">未使用（庫存不變）</option><option value="remaining">用了一些，還有剩</option><option value="depleted">全部用完</option></select></label>').join('')+errorBlock+'<button class="primary" type="submit">確認完成料理</button></form>':'<p>沒有可確認的有效庫存食材，請先登記食材。原契約至少需一筆使用確認。</p>')+
        '<div class="bar">'+link('10/'+id,'回料理詳細')+link(4,'回冰箱')+'</div></div>';
      if(eligible.length)bindForm('complete-form',async(f,alive)=>{
        const body=completionPayload(f,eligible,crypto.randomUUID());
        if(!confirm('確定保存本次料理並依選擇更新庫存？'))return;
        await submit(body,alive);
      });
    }catch(e){failure(11,n,e);}
  }
  async function history(n:number){
    root.innerHTML=heading(21,'已評價與已完成料理')+'<p>讀取中…</p>';
    try{const rows=await api<Recipe[]>('member','/recipes/history');if(active(n))root.innerHTML=heading(21,'已評價料理依最新評價排序，可直接修改星等；已完成料理仍保留。')+link(8,'新增料理推薦')+(rows.length?cards(rows):'<div class="card">尚無料理紀錄。</div>');}
    catch(e){failure(21,n,e);}
  }
  return {setup,detail,finish,history,catalog,reset};
}
