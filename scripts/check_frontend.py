"""離線前端純邏輯驗收（Node.js >=22.13）；不是 Vite build 或瀏覽器 E2E。"""
from pathlib import Path
import subprocess
import tempfile
import json

ROOT=Path(__file__).resolve().parents[1]
script=r'''
import {readFileSync,writeFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const src=process.argv[1],out=process.argv[2];
for(const n of ['api','common','inventory','dashboard','household','notifications','recognition','photo-intake','ingredient-art','ingredient-art-map','intake-storage','recipes','ratings','market_rules','shopping_actions','shopping','market','nutrition','meal_plans','admin_prices']){
  const plain=stripTypeScriptTypes(readFileSync(join(src,n+'.ts'),'utf8'),{mode:'transform'})
    .replace(/^import\s+['"][^'"]+\.css['"];?\s*$/gm,'')
    .replace(/from ['"](\.\/[\w-]+)['"]/g,"from '$1.mjs'");
  writeFileSync(join(out,n+'.mjs'),plain);
}
const {ratingWidget,updateRating}=await import(pathToFileURL(join(out,'ratings.mjs')));
const rating=ratingWidget({preference_key:'test',rating:3},'/recipes/1/rating');
assert.equal((rating.match(/data-star="/g)||[]).length,5);
assert.equal((rating.match(/class="rating-star filled"/g)||[]).length,3);
assert.match(rating,/3 \/ 5 星/);
assert.ok(ratingWidget({preference_key:'<x>'},'/recipe-catalog/2/rating').includes('&lt;x&gt;'));
const obj={preference_key:'test',rating:1};
updateRating(obj,{preference_key:'other',rating:5,recipe_id:1});assert.equal(obj.rating,1);
updateRating(obj,{preference_key:'test',rating:5,recipe_id:1});assert.equal(obj.rating,5);
console.log('PASS 5 顆星、目前星等、同食譜同步與 HTML 跳脫');
const {listQuery,formPayload}=await import(pathToFileURL(join(out,'inventory.mjs')));
const {servingsPayload,memberPayload,changedFields}=await import(pathToFileURL(join(out,'household.mjs')));
const {notificationQuery}=await import(pathToFileURL(join(out,'notifications.mjs')));
const {recognitionForm,suggestedCategoryNames}=await import(pathToFileURL(join(out,'recognition.mjs')));
const {photoPayload,reviewItem}=await import(pathToFileURL(join(out,'photo-intake.mjs')));
const {recognizedStorage}=await import(pathToFileURL(join(out,'intake-storage.mjs')));
const {ingredientArtSources}=await import(pathToFileURL(join(out,'ingredient-art.mjs')));
const {recipePayload,completionPayload,usable,completenessBadge,addIngredients,stockLine,stockTag,kitchenwareLine,recipeShoppingPayload,sourceLink,rankedBanner,reasonLine,externalTag,preferenceBanner,chatPayload,morePayload,fewerNote,pushHistory,chatBubble,nextShown,asksMore,recipeAmount,ingredientLine,servingsText}=await import(pathToFileURL(join(out,'recipes.mjs')));
const {weekDates}=await import(pathToFileURL(join(out,'dashboard.mjs')));
const {api,setToken,token,onUnauthorized}=await import(pathToFileURL(join(out,'api.mjs')));
const {escape,errorText}=await import(pathToFileURL(join(out,'common.mjs')));
assert.equal(escape('<img onerror="x">&'), '&lt;img onerror=&quot;x&quot;&gt;&amp;');
console.log('PASS 動態 HTML 特殊字元跳脫');
assert.equal(weekDates(0,'2026-12-12').join(','),'2026-12-07,2026-12-08,2026-12-09,2026-12-10,2026-12-11,2026-12-12,2026-12-13');
console.log('PASS 週一至週日日期');
const q=new URL('https://example.invalid'+listQuery({days:'1',sort_by:'status',order:'asc',include_depleted:false,keyword:'蛋 & 菜',category_id:'1',storage:'frozen',status:'depleted'})).searchParams;
assert.equal(q.get('include_depleted'),'true');assert.equal(q.get('keyword'),'蛋 & 菜');
console.log('PASS 庫存查詢條件');
const f=new FormData();f.set('name','蛋');f.set('storage','frozen');f.set('expiry_source','label');f.set('expiry_date','2026-12-13');f.append('category_ids','2');f.append('category_ids','1');
const original={name:'蛋',storage:'refrigerated',category_ids:[1,2],catalog_id:null,expiry_date:'2026-12-13',expiry_source:'label',notes:''};
assert.deepEqual(formPayload(f,original,null),{storage:'frozen'});
console.log('PASS PATCH 僅送差異、不改有效日期');
assert.equal(recipeAmount({quantity:300,unit:'克'}),'300 克');assert.equal(recipeAmount({quantity:4.50,unit:'顆'}),'4.5 顆');
assert.equal(recipeAmount({quantity:null,unit:'適量'}),'適量');assert.equal(recipeAmount({quantity:1,unit:'適量'}),'適量');assert.equal(recipeAmount({quantity:null,unit:''}),'適量');
assert.equal(ingredientLine({name:'豬五花',quantity:300,unit:'克'}),'豬五花 300 克');assert.equal(ingredientLine({name:'鹽',quantity:null,unit:'適量'}),'鹽 適量');
assert.equal(ingredientLine({name:'<蛋>',quantity:2,unit:'顆'}),'&lt;蛋&gt; 2 顆');
console.log('PASS 食譜食材份量：去尾零、適量、跳脫');
assert.equal(servingsText({servings:4,base_servings:2}),'已依 4 人份換算（原食譜 2 人份）');
assert.equal(servingsText({servings:2,base_servings:2}),'2 人份');assert.equal(servingsText({servings:3,base_servings:null}),'3 人份');assert.equal(servingsText({servings:3}),'3 人份');
console.log('PASS 人份換算提示：不同才顯示換算');
const sf=new FormData();sf.set('servings','12');assert.deepEqual(servingsPayload(sf),{servings:12});
for(const v of ['','0','13','2.5','1e1']){sf.set('servings',v);assert.throws(()=>servingsPayload(sf));}
console.log('PASS 家庭預設人數限制');
const mf=new FormData();mf.set('name',' 家人 ');mf.set('allergens',' 牛奶\n牛奶\n花生 ');mf.set('avoid_foods','');mf.set('notes','備註');
const draft=memberPayload(mf);assert.deepEqual(draft,{name:'家人',notes:'備註',allergens:['牛奶','花生'],avoid_foods:[],dislikes:[]});
console.log('PASS 飲食限制分行、去重與空陣列');
assert.deepEqual(changedFields({...draft,allergens:[]},{id:1,...draft}),{allergens:[]});
assert.deepEqual(changedFields(draft,{id:2,...draft}),{});
console.log('PASS 家庭 PATCH 欄位差異');
assert.equal(notificationQuery('5',true),'/notifications?days=5&unread_only=true');
assert.equal(notificationQuery('1',false),'/notifications?days=1&unread_only=false');
console.log('PASS 通知查詢篩選');
const rf=new FormData();rf.set('file',new File(['test'],'x.png',{type:'image/png'}));rf.set('mode','receipt');assert.throws(()=>recognitionForm(rf));rf.set('consent','on');
const upload=recognitionForm(rf);assert.equal(upload.mode,'receipt');assert.deepEqual([...upload.data.keys()],['file','consent']);
const cameraPhoto=new File(['camera'],'camera.jpg',{type:'image/jpeg'});
assert.equal(recognitionForm(rf,cameraPhoto).data.get('file').name,'x.png');
rf.set('mode','food');
const foodUpload=recognitionForm(rf,cameraPhoto);
assert.equal(foodUpload.data.get('file').name,'camera.jpg');
assert.deepEqual([...foodUpload.data.keys()],['file','consent']);
assert.throws(()=>recognitionForm(rf,new File([new Uint8Array(5*1024*1024+1)],'big.jpg')));
console.log('PASS 辨識圖片告知與單一 multipart 檔案');
const suggestions=[{name:'雞蛋',categories:['蛋']},{name:'香菇',categories:['蔬菜']}];
assert.deepEqual(suggestedCategoryNames('香菇','雞蛋','蛋',suggestions),['蔬菜']);
assert.deepEqual(suggestedCategoryNames('其他','雞蛋','蛋',suggestions),[]);
assert.deepEqual(suggestedCategoryNames('雞蛋','雞蛋','蛋'),['蛋']);
assert.deepEqual(suggestedCategoryNames('香菇','雞蛋','蛋'),[]);
console.log('PASS 候選分類與確認頁使用相同分類建議');
const photoDraft={name:'番茄',category:'蔬菜',purchaseDate:'2026-12-22',expiry_date:'2026-12-24',
  storage_method:null,shelf_life:'5 天',choices:['番茄']};
assert.deepEqual(photoPayload([reviewItem(photoDraft)], [{id:2,name:'蔬菜',active:true}]).items[0],{
  name:'番茄',purchase_date:'2026-12-22',expiry_date:'2026-12-24',shelf_life:'5 天',storage:null,category_ids:[2],
});
assert.equal(recognizedStorage('請冷藏於2°C至5°C以下'),'refrigerated');
assert.equal(recognizedStorage('請勿冷凍'),null);
assert.equal(recognizedStorage('冷藏或冷凍'),null);
const estimated=reviewItem({...photoDraft,expiry_date:null});
estimated.storage='refrigerated';estimated.date='2026-12-24';
assert.equal(photoPayload([estimated],[]).items[0].expiry_date,null);
assert.equal(photoPayload([estimated],[]).items[0].estimate_expiry,true);
assert.deepEqual(ingredientArtSources('番茄','蔬菜'),ingredientArtSources('牛番茄','蔬菜'));
assert.deepEqual(ingredientArtSources('未收錄品名','蔬菜').map(path=>path.split('/').at(-1)),['vegetable_generic.webp','ingredient_generic.webp']);
assert.equal(ingredientArtSources('constructor')[0],'/assets/ingredients/ingredient_generic.webp');
assert.equal(ingredientArtSources('豬五花肉片','肉')[0],'/assets/ingredients/pork_belly_slice.webp');
assert.equal(ingredientArtSources('鯖魚切片','海鮮')[0],'/assets/ingredients/fish_mackerel_fillet.webp');
assert.deepEqual(ingredientArtSources('胡蘿蔔','蔬菜'),ingredientArtSources('紅蘿蔔','蔬菜'));
console.log('PASS 批次入庫保留購買日、包裝效期及缺值，插圖共用不影響名稱');
const rec=new FormData();rec.set('servings','4');rec.set('count','3');rec.set('difficulty','easy');rec.set('consent','on');rec.append('ingredient_ids','1');rec.append('ingredient_ids','1');rec.set('exclude_dislikes','on');
assert.ok(!('primary_ingredient_id' in recipePayload(rec)));
rec.set('primary_ingredient_id','2');assert.ok(!('primary_ingredient_id' in recipePayload(rec)));rec.delete('primary_ingredient_id');
assert.deepEqual(recipePayload(rec),{servings:4,count:3,difficulty:'easy',ingredient_ids:[1],kitchenware_ids:[],member_ids:[],exclude_dislikes:true,allow_missing:false,prioritize_expiring:false,low_oil_low_salt:false,apply_preferences:false});
for(const n of ['1','8','10']){rec.set('count',n);assert.equal(recipePayload(rec).count,Number(n));}
for(const n of ['0','11','2.5','']){rec.set('count',n);assert.throws(()=>recipePayload(rec));}
rec.set('count','3');rec.set('apply_preferences','on');assert.equal(recipePayload(rec).apply_preferences,true);rec.delete('apply_preferences');
assert.equal(preferenceBanner('off'),'');assert.equal(preferenceBanner(undefined),'');
assert.ok(preferenceBanner('applied').includes('已套用偏好'));assert.ok(preferenceBanner('no_data').includes('還沒有評分'));
console.log('PASS 推薦選擇、人數、難度及布林值');
assert.equal(completenessBadge({}),'');assert.equal(completenessBadge({missing_ingredients:null}),'');assert.equal(completenessBadge({missing_ingredients:[1]}),'');
assert.ok(completenessBadge({missing_ingredients:[]}).includes('✅ 食材齊全'));
assert.ok(completenessBadge({missing_ingredients:['番茄',' 蛋 ','番茄','<b>']}).includes('缺 3 項：番茄、蛋、&lt;b&gt;'));
const ing=(name,flag)=>({name,available:false,...(flag===undefined?{}:{in_stock_unselected:flag})});
const both=completenessBadge({missing_ingredients:['鮭魚','青蔥','<檸檬>'],ingredients:[ing('鮭魚'),ing('青蔥',true),ing('<檸檬>',false)]});
assert.ok(both.includes('<span class="tag warn">缺 2 項：鮭魚、&lt;檸檬&gt;</span>'));assert.ok(both.includes('<span class="tag in-stock">🧊 冰箱有，這次沒勾：青蔥</span>'));
const onlyStock=completenessBadge({missing_ingredients:['青蔥','<蛋>'],ingredients:[ing('青蔥',true),ing('<蛋>',true)]});
assert.ok(!onlyStock.includes('缺 '));assert.ok(!onlyStock.includes('tag warn'));assert.ok(onlyStock.includes('冰箱有，這次沒勾：青蔥、&lt;蛋&gt;'));assert.ok(!onlyStock.includes('食材齊全'));
assert.ok(completenessBadge({missing_ingredients:['青蔥'],ingredients:[ing('青蔥')]}).includes('缺 1 項：青蔥'));
assert.ok(completenessBadge({missing_ingredients:['青蔥']}).includes('缺 1 項：青蔥'));
assert.ok(completenessBadge({missing_ingredients:['青蔥'],ingredients:[ing('青蔥','true')]}).includes('缺 1 項：青蔥'));
assert.ok(completenessBadge({missing_ingredients:[],ingredients:[ing('青蔥',true)]}).includes('✅ 食材齊全'));
console.log('PASS 缺料與「冰箱有，這次沒勾」分開顯示（沒標記時全部算缺）');
const have={available:true},gap={available:false},cold={available:false,in_stock_unselected:true};
assert.equal(stockLine([have,have,have,have,cold,cold,gap,gap,gap]),'6 項有庫存（2 項這次沒勾）／9 項食材');
assert.equal(stockLine([have,gap]),'1 項有庫存／2 項食材');assert.equal(stockLine([]),'0 項有庫存／0 項食材');
assert.equal(stockLine([have,{available:false,in_stock_unselected:'true'}]),'1 項有庫存／2 項食材');
assert.equal(stockTag(have),'<span class="tag">有庫存</span>');assert.equal(stockTag(cold),'<span class="tag in-stock">冰箱有，這次沒勾</span>');
assert.equal(stockTag(gap),'<span class="tag warn">缺少</span>');assert.equal(stockTag({available:true,in_stock_unselected:true}),'<span class="tag">有庫存</span>');
console.log('PASS 庫存行與詳細頁標籤：沒勾的算有庫存（沒標記時照舊）');
assert.deepEqual(addIngredients([3],[5,3,9,'7',1.5,-1],[1,3,5,7]),[3,5]);
assert.deepEqual(addIngredients([3],undefined,[3,5]),[3]);assert.deepEqual(addIngredients([],null,[1]),[]);assert.deepEqual(addIngredients([2],[1],[1,2]),[2,1]);
console.log('PASS 對話自動勾選的食材（applied.ingredient_ids）併入這次的勾選');
console.log('PASS 推薦食材齊全／缺 N 項標示（欄位不存在不顯示）');
assert.equal(kitchenwareLine({}),'');assert.equal(kitchenwareLine({missing_kitchenware:[]}),'');assert.equal(kitchenwareLine({missing_kitchenware:null}),'');assert.equal(kitchenwareLine({missing_kitchenware:[3]}),'');
assert.ok(kitchenwareLine({missing_kitchenware:['烤箱','<鍋>','烤箱']}).includes('🍳 需要：烤箱、&lt;鍋&gt;（你目前沒有）'));
assert.match(rankedBanner([{ranked_by:'ai'}]),/class="rank-banner ai">🤖 本次由 AI 依你的庫存與效期排序</);
assert.match(rankedBanner([{ranked_by:'rule',preferences:'off'}]),/本次依食材條件進行推薦/);
assert.match(rankedBanner([{ranked_by:'rule',preferences:'applied'}]),/本次依食材條件與個人偏好進行推薦/);
assert.match(rankedBanner([{ranked_by:'rule',preferences:'no_data'}]),/本次依食材條件進行推薦/);
assert.equal(rankedBanner([{}]),'');assert.equal(rankedBanner([]),'');assert.equal(rankedBanner([{ranked_by:'x'}]),'');
console.log('PASS 推薦結果橫幅：AI／規則排序，舊結果不顯示');
assert.equal(reasonLine({}),'');assert.equal(reasonLine({reason:'  '}),'');assert.equal(reasonLine({reason:3}),'');
assert.equal(reasonLine({reason:'用掉今天到期的<豆腐>'}),'<p class="reason-line">💡 推薦理由：用掉今天到期的&lt;豆腐&gt;</p>');
console.log('PASS 推薦理由：有值才顯示且跳脫');
const chat=chatPayload(rec,'  想吃清淡的湯  ',['a','b','c','d','e','f']);
assert.equal(chat.message,'想吃清淡的湯');assert.deepEqual(chat.history,['b','c','d','e','f']);assert.equal(chat.servings,4);assert.equal(chat.exclude_dislikes,true);
// 換一批：問完才改的勾選與道數要生效，那句話與先前描述不變
const changed=new FormData();for(const [k,v] of rec)if(k!=='allow_missing'&&k!=='count')changed.append(k,v);changed.append('count','9');
const again=morePayload(changed,chat);assert.equal(again.count,9);assert.equal(again.allow_missing,false);assert.equal(again.message,chat.message);assert.deepEqual(again.history,chat.history);
assert.equal(fewerNote(3,{count:3,allow_missing:false}),'');assert.match(fewerNote(4,{count:9,allow_missing:false}),/只找到 4 道.*只列食材齊全/);
assert.throws(()=>chatPayload(rec,'   ',[]),/請輸入/);assert.throws(()=>chatPayload(rec,'湯'.repeat(201),[]),/最多 200/);assert.equal(chatPayload(rec,'湯'.repeat(200),[]).message.length,200);
const noConsent=new FormData();for(const [k,v] of rec)noConsent.append(k,v);noConsent.delete('consent');assert.throws(()=>chatPayload(noConsent,'湯',[]),/同意|AI 資料處理/);
assert.deepEqual(pushHistory(['1','2','3','4','5'],'6'),['2','3','4','5','6']);assert.deepEqual(pushHistory([],'x'),['x']);
assert.equal(chatBubble({role:'user',text:'<b>辣</b>'}),'<div class="bubble user">&lt;b&gt;辣&lt;/b&gt;</div>');
assert.equal(chatBubble({role:'bot',understood:'清淡<湯>',note:'沒有 & 辣',count:2}),'<div class="bubble bot"><p>我理解為：清淡&lt;湯&gt;</p><p>沒有 &amp; 辣</p><p>找到 2 道，結果在下方</p></div>');
assert.equal(chatBubble({role:'bot',understood:'',note:'',count:0}),'<div class="bubble bot"><p>沒有找到符合的食譜，可以換個說法，或調整推薦設定</p></div>');
assert.equal(chatBubble({role:'bot',understood:'你想知道目前的設定',note:'你目前勾了：排除忌口。',count:0}),'<div class="bubble bot"><p>我理解為：你想知道目前的設定</p><p>你目前勾了：排除忌口。</p></div>');
assert.ok(!chatBubble({role:'bot',understood:null,note:undefined,count:1}).includes('null'));
assert.deepEqual(nextShown([],['a','b']),['a','b']);assert.deepEqual(nextShown(['a','b'],['b','c']),['a','b','c']);
assert.deepEqual(nextShown(['a','b','c'],['b','a']),['b','a']);assert.equal(nextShown(Array.from({length:200},(_,i)=>'n'+i),['x']).length,200);
for(const m of ['換一批','再換一批！','幫我換別的','換一些菜吧'])assert.ok(asksMore(m),m);
for(const m of ['','想喝湯','雞肉換成豆腐','換成豆腐可以嗎'])assert.ok(!asksMore(m),m);
console.log('PASS 換一批：記住看過的菜、認得說法');
console.log('PASS 對話推薦：訊息長度、同意、最近 5 則、泡泡跳脫');
assert.equal(externalTag({}),'');
assert.ok(externalTag({source:'web_search',source_url:'https://a.example/1'}).includes('AI 上網找到'));assert.ok(!externalTag({source:'web_search',source_url:'javascript:alert(1)'}).includes('href'));
assert.ok(externalTag({source:'web_library',source_url:'https://a.example/1'}).includes('食譜庫收錄的網路食譜'));
assert.equal(externalTag({source:'recipe-catalog',source_url:null}),'');
const ext=externalTag({source:'themealdb',source_url:'https://www.themealdb.com/meal/1',warnings:[]});
assert.ok(ext.includes('🌐 外部食譜（TheMealDB）· AI 翻譯'));assert.ok(ext.includes('href="https://www.themealdb.com/meal/1"'));
assert.ok(externalTag({source:'themealdb',source_url:'https://x.invalid/',warnings:['翻譯暫時無法使用，以下為英文原文。']}).includes('· 英文原文'));
assert.ok(!externalTag({source:'themealdb',source_url:'javascript:alert(1)'}).includes('href'));
console.log('PASS 外部食譜標籤與安全來源連結');
console.log('PASS 缺少廚具提示（空陣列或欄位不存在不顯示）');
assert.equal(usable({stock_status:'remaining',status:'unknown',expiry_date:null}),false);
assert.equal(usable({stock_status:'remaining',status:'expired',expiry_date:'2026-12-11'}),false);
assert.equal(usable({stock_status:'remaining',status:'expiring',expiry_date:'2026-12-13'}),true);
console.log('PASS 排除未知效期、過期及用完食材');
const comp=new FormData();comp.set('status-1','unused');comp.set('status-2','remaining');comp.set('status-3','depleted');
const eligible=[{id:1},{id:2},{id:3}],req='123e4567-e89b-42d3-a456-426614174000';
assert.deepEqual(completionPayload(comp,eligible,req),{request_id:req,consumptions:[{ingredient_id:2,stock_status:'remaining'},{ingredient_id:3,stock_status:'depleted'}]});
comp.set('status-2','unused');comp.set('status-3','unused');assert.throws(()=>completionPayload(comp,eligible,req));
console.log('PASS 未使用食材不異動與 UUID 保留');
assert.equal(sourceLink('javascript:alert(1)','維基<教科書>'),'維基&lt;教科書&gt;');
assert.equal(sourceLink(null,'來源'),'來源');
assert.equal(sourceLink('https://zh.wikibooks.org/wiki/x?a=1&b=2','維基教科書'),'<a href="https://zh.wikibooks.org/wiki/x?a=1&amp;b=2" target="_blank" rel="noreferrer">維基教科書</a>');
console.log('PASS 食譜來源連結拒絕 javascript: 網址');

const {shoppingPayload,shoppingChanges}=await import(pathToFileURL(join(out,'shopping.mjs')));
const {priceQuery,quoteMath,quotesFor,totalText,safeSource,quantity}=await import(pathToFileURL(join(out,'market_rules.mjs')));
const sh=new FormData();sh.set('name',' 雞蛋 ');sh.set('quantity','3.125');sh.set('unit',' 顆 ');
const shopping=shoppingPayload(sh);assert.deepEqual(shopping,{name:'雞蛋',quantity:3.125,unit:'顆',checked:false});
for(const q of ['0','-1','1.1234','1000000','1e3'])assert.throws(()=>quantity(q));
console.log('PASS 採買輸入、精度與上限');
assert.deepEqual(shoppingChanges({...shopping,checked:true},{...shopping,id:1}),{checked:true});
assert.deepEqual(shoppingChanges(shopping,{...shopping,id:1}),{});
console.log('PASS 採買 PATCH 只送差異');
const missing=new FormData();missing.append('missing','0');missing.set('missing-qty-0','2.75');
const recipe={id:7,ingredients:[{name:'雞蛋',unit:'顆',available:false},{name:'番茄',unit:'顆',available:true}]};
assert.deepEqual(recipeShoppingPayload(recipe,missing),{recipe_id:7,items:[{name:'雞蛋',unit:'顆',quantity:2.75,checked:false}]});
missing.append('missing','1');missing.set('missing-qty-1','1');assert.throws(()=>recipeShoppingPayload(recipe,missing));
console.log('PASS 食譜缺料確認，不允許非缺料');
const price=new URL('https://example.invalid'+priceQuery('蛋 & 菜','全聯')).searchParams;
assert.equal(price.get('keyword'),'蛋 & 菜');assert.equal(price.get('store'),'全聯');assert.throws(()=>priceQuery('','random'));
console.log('PASS 公開比價查詢與 URL 編碼');
const offer={product_name:'雞蛋',unit:'顆',currency:'TWD',price:65,package_quantity:10,source_type:'demo',availability:'unknown',store:'全聯'};
assert.equal(quoteMath(offer,11).packs,2n);assert.equal(quoteMath(offer,11).totalCents,13000n);
assert.equal(quoteMath({...offer,package_quantity:0.1},0.3).packs,3n);
assert.equal(quoteMath({...offer,package_quantity:0.001,price:999999},999999).totalCents,99999800000100000n);
assert.equal(totalText(13000n),'130.00');
console.log('PASS 整包進位及大數精確金額');
assert.equal(quotesFor([offer,{...offer,source_type:'verified',price:1},{...offer,unit:'盒'},{...offer,availability:'out_of_stock'}],'雞蛋','顆',11,'demo').length,1);
assert.equal(safeSource('javascript:alert(1)'),null);assert.equal(safeSource('https://u:p@example.invalid'),null);
assert.equal(safeSource('https://example.invalid/p'),'https://example.invalid/p');
console.log('PASS 來源分組、單位與缺貨限制及安全連結');

const {nutritionQuery,nutrientText,attributionHtml}=await import(pathToFileURL(join(out,'nutrition.mjs')));
const {planPayload,displayWeek,planID,planShoppingPayload,difference,hasDemo}=await import(pathToFileURL(join(out,'meal_plans.mjs')));
assert.equal(new URL('https://example.invalid'+nutritionQuery('番茄 & 蛋')).searchParams.get('q'),'番茄 & 蛋');
{const a=attributionHtml();for(const t of ['衛生福利部食品藥物管理署 2025 食品營養成分資料庫（2025版UPDATE1）','此開放資料依政府資料開放授權條款（Open Government Data License）進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。','政府資料開放授權條款：<a href="https://data.gov.tw/license"'])assert.ok(a.includes(t),t);}
assert.throws(()=>nutritionQuery(' '));assert.equal(nutrientText(null,'g'),'未提供');assert.equal(nutrientText(0,'g'),'0 g');
console.log('PASS 營養查詢、缺值不等於零');
const pf=new FormData();pf.set('budget','1000000.00');pf.set('people','12');assert.deepEqual(planPayload(pf),{budget:1000000,people:12});
for(const v of ['0.99','1000000.01','1.001','1e3','-1']){pf.set('budget',v);assert.throws(()=>planPayload(pf));}
pf.set('budget','200.10');pf.set('people','2.5');assert.throws(()=>planPayload(pf));
console.log('PASS 七晚餐預算及人數（含上限）');
assert.equal(displayWeek('2026-12-12'),'2026-12-07');assert.throws(()=>displayWeek('2026-02-30'));assert.throws(()=>displayWeek('invalid'));
assert.equal(planID('15'),15);assert.throws(()=>planID('0'));assert.throws(()=>planID('1e2'));
console.log('PASS 顯示週和計畫 ID');
const weekly={id:1,budget:1500,estimated_total:1220.64,purchases:[{name:'雞蛋',unit:'顆',quantity:10,offer:{source_type:'demo'}}]};
const wf=new FormData();wf.append('purchase','0');wf.set('quantity-0','11.5');
assert.deepEqual(planShoppingPayload(weekly,wf),{items:[{name:'雞蛋',unit:'顆',quantity:11.5,checked:false}]});
assert.equal(difference(weekly),279.36);assert.equal(hasDemo(weekly),true);
wf.append('purchase','1');assert.throws(()=>planShoppingPayload(weekly,wf));
console.log('PASS 週採買確認、預算差額及展示來源');

const {toDraft,emptyDraft,demoPayload,demoSignature}=await import(pathToFileURL(join(out,'admin_prices.mjs')));
const baseDemo={store:'全聯',product_name:'測試蛋',price:12.34,currency:'TWD',package_quantity:2.125,unit:'顆',source_type:'demo',source_url:null,observed_at:null,availability:'unknown'};
const priceDraft=toDraft(baseDemo);
assert.deepEqual(demoPayload([priceDraft]),{offers:[baseDemo]});
assert.equal(emptyDraft().availability,'unknown');
assert.throws(()=>toDraft({...baseDemo,source_type:'verified',source_url:'https://example.invalid',observed_at:'2026-12-12T00:00:00Z'}));
assert.throws(()=>demoPayload([{...priceDraft,source_type:'verified'}]));
console.log('PASS 展示草稿、完整十欄及禁止轉換正式報價');
for(const r of [{...priceDraft,price:'0.001'},{...priceDraft,package_quantity:'1.0001'},{...priceDraft,store:'其他'},{...priceDraft,availability:'invalid'},{...priceDraft,unit:''}])assert.throws(()=>demoPayload([r]));
assert.throws(()=>demoPayload([priceDraft,{...priceDraft,product_name:' 測試蛋 ',price:'99'}]));
console.log('PASS 管理者報價精度、枚舉與唯一鍵');
assert.deepEqual(demoPayload([]),{offers:[]});
const many=Array.from({length:501},(_,i)=>({...priceDraft,product_name:'TEST-'+i}));
assert.equal(demoPayload(many.slice(0,500)).offers.length,500);assert.throws(()=>demoPayload(many));
console.log('PASS 清單 0～500 筆邊界');
const second={...baseDemo,product_name:'B'};
assert.equal(demoSignature([baseDemo,second]),demoSignature([second,baseDemo]));
assert.equal(demoSignature([baseDemo]),demoSignature([baseDemo,{...second,source_type:'verified'}]));
assert.notEqual(demoSignature([baseDemo]),demoSignature([{...baseDemo,price:1}]));
console.log('PASS 報價草稿伺服器變更預檢');
const storage=new Map();

globalThis.sessionStorage={getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
setToken('member','member-token');setToken('admin','admin-token');
let captured;
globalThis.fetch=async(url,opts)=>{captured={url,opts};return new Response(JSON.stringify({success:true,data:{}}),{status:200});};
await api('member','/kitchenware/1/ownership',{method:'PUT',data:{owned:true}});
assert.equal(captured.url,'/api/v1/kitchenware/1/ownership');assert.equal(captured.opts.method,'PUT');
assert.equal(captured.opts.headers.get('Authorization'),'Bearer member-token');
await api('member','/shopping/prices',{auth:false});assert.equal(captured.opts.headers.get('Authorization'),null);
await api('admin','/admin/price-offers',{method:'PUT',data:demoPayload([priceDraft])});
assert.equal(captured.opts.headers.get('Authorization'),'Bearer admin-token');assert.equal(captured.opts.method,'PUT');
await api('admin','/admin/tools/1',{method:'DELETE'});
assert.equal(captured.opts.headers.get('Authorization'),'Bearer admin-token');assert.equal(captured.opts.method,'DELETE');
await assert.rejects(()=>api('member','/admin/tools'));
console.log('PASS PUT/DELETE 與會員/管理者憑證隔離');
let called=0;onUnauthorized('member',()=>called++);
globalThis.fetch=async()=>new Response(JSON.stringify({success:false,error:{message:'expired'}}),{status:401});
await assert.rejects(()=>api('member','/ingredients'));assert.equal(token('member'),null);assert.equal(token('admin'),'admin-token');assert.equal(called,1);
console.log('PASS 401 僅清除對應身分');
const rid='a'.repeat(32);
globalThis.fetch=async()=>new Response(JSON.stringify({success:false,error:{message:'error'}}),{status:500,headers:{'X-Request-ID':rid}});
await assert.rejects(()=>api('admin','/admin/system-status'),e=>e.requestId===rid&&errorText(e).includes(rid));
globalThis.fetch=async()=>new Response(JSON.stringify({success:false,error:{message:'error'}}),{status:500,headers:{'X-Request-ID':'UNTRUSTED'}});
await assert.rejects(()=>api('admin','/admin/system-status'),e=>e.requestId===undefined&&!errorText(e).includes('UNTRUSTED'));
console.log('PASS 請求編號只能顯示伺服器產生的格式');
'''
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as temp:
        subprocess.run(["node","--input-type=module","-e",script,str(ROOT/"frontend/src"),temp],check=True)
