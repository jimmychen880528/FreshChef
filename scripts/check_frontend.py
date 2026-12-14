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
for(const n of ['api','common','inventory','dashboard','household','notifications','recognition','recipes','market_rules','shopping','market','nutrition','meal_plans','admin_prices','stock_prompts']){
  const plain=stripTypeScriptTypes(readFileSync(join(src,n+'.ts'),'utf8'),{mode:'transform'})
    .replace(/^import\s+['"][^'"]+\.css['"];?\s*$/gm,'')
    .replace(/from ['"](\.\/[\w-]+)['"]/g,"from '$1.mjs'");
  writeFileSync(join(out,n+'.mjs'),plain);
}
const {listQuery,formPayload}=await import(pathToFileURL(join(out,'inventory.mjs')));
const {servingsPayload,memberPayload,changedFields}=await import(pathToFileURL(join(out,'household.mjs')));
const {notificationQuery}=await import(pathToFileURL(join(out,'notifications.mjs')));
const {recognitionForm}=await import(pathToFileURL(join(out,'recognition.mjs')));
const {recipePayload,completionPayload,usable,recipeShoppingPayload}=await import(pathToFileURL(join(out,'recipes.mjs')));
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
const upload=recognitionForm(rf);assert.equal(upload.mode,'receipt');assert.deepEqual([...upload.data.keys()],['file']);
console.log('PASS 辨識圖片告知與單一 multipart 檔案');
const rec=new FormData();rec.set('servings','4');rec.set('count','3');rec.set('difficulty','easy');rec.set('consent','on');rec.append('ingredient_ids','1');rec.append('ingredient_ids','1');rec.set('exclude_dislikes','on');
assert.throws(()=>recipePayload(rec),/主要食材/);
rec.set('primary_ingredient_id','2');assert.throws(()=>recipePayload(rec),/主要食材/);
rec.set('primary_ingredient_id','1');
assert.deepEqual(recipePayload(rec),{servings:4,count:3,difficulty:'easy',ingredient_ids:[1],primary_ingredient_id:1,kitchenware_ids:[],member_ids:[],exclude_dislikes:true,allow_missing:false,prioritize_expiring:false,low_oil_low_salt:false});
console.log('PASS 推薦選擇、人數、難度及布林值');
assert.equal(usable({stock_status:'remaining',status:'unknown',expiry_date:null}),false);
assert.equal(usable({stock_status:'remaining',status:'expired',expiry_date:'2026-12-11'}),false);
assert.equal(usable({stock_status:'remaining',status:'expiring',expiry_date:'2026-12-13'}),true);
console.log('PASS 排除未知效期、過期及用完食材');
const comp=new FormData();comp.set('status-1','unused');comp.set('status-2','remaining');comp.set('status-3','depleted');
const eligible=[{id:1},{id:2},{id:3}],req='123e4567-e89b-42d3-a456-426614174000';
assert.deepEqual(completionPayload(comp,eligible,req),{request_id:req,consumptions:[{ingredient_id:2,stock_status:'remaining'},{ingredient_id:3,stock_status:'depleted'}]});
comp.set('status-2','unused');comp.set('status-3','unused');assert.throws(()=>completionPayload(comp,eligible,req));
console.log('PASS 未使用食材不異動與 UUID 保留');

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

const {nutritionQuery,nutrientText}=await import(pathToFileURL(join(out,'nutrition.mjs')));
const {planPayload,displayWeek,planID,planShoppingPayload,difference,hasDemo}=await import(pathToFileURL(join(out,'meal_plans.mjs')));
assert.equal(new URL('https://example.invalid'+nutritionQuery('番茄 & 蛋')).searchParams.get('q'),'番茄 & 蛋');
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
const {STALE_DAYS,needsStockCheck,stockCheckReason,lastTouched,shoppingPlan,depletedDraft,planMessage,stockCheckItems}=await import(pathToFileURL(join(out,'stock_prompts.mjs')));
assert.equal(STALE_DAYS,14);
const food=(o)=>({id:1,name:'牛奶',storage:'refrigerated',stock_status:'remaining',status:'fresh',expiry_date:null,purchase_date:'2026-12-01',updated_at:'2026-12-01T02:00:00Z',...o});
const day='2026-12-15';
assert.equal(needsStockCheck(food({}),day),false);
assert.equal(needsStockCheck(food({purchase_date:'2026-11-30',updated_at:'2026-11-30T02:00:00Z'}),day),true);
assert.equal(needsStockCheck(food({purchase_date:'2026-11-20',updated_at:'2026-12-10T02:00:00Z'}),day),false);
assert.equal(needsStockCheck(food({purchase_date:'2026-12-10',updated_at:'2026-11-20T02:00:00Z'}),day),true);
assert.equal(needsStockCheck(food({status:'expired',expiry_date:'2026-12-14'}),day),true);
assert.equal(needsStockCheck(food({status:'expired',stock_status:'depleted'}),day),false);
assert.equal(needsStockCheck(food({purchase_date:null,updated_at:'2026-11-01T02:00:00Z'}),day),true);
assert.equal(needsStockCheck(food({purchase_date:null,updated_at:undefined}),day),false);
assert.equal(lastTouched({purchase_date:'2026-11-20',updated_at:'2026-11-30T17:00:00Z'}),'2026-12-01');
assert.equal(lastTouched({purchase_date:'2026-11-20',updated_at:undefined}),'2026-11-20');
assert.equal(stockCheckReason(food({purchase_date:'2026-11-30',updated_at:'2026-11-30T02:00:00Z'}),day),'已經 15 天沒有確認還有沒有剩');
assert.equal(stockCheckReason(food({status:'expired',expiry_date:'2026-12-14'}),day),'已過期（2026-12-14）');
assert.deepEqual(stockCheckItems([food({id:1}),food({id:2,status:'expired'}),food({id:3,stock_status:'depleted',status:'expired'})],day).map(x=>x.id),[2]);
console.log('PASS 還有剩嗎：已過期或超過 14 天未確認（以 updated_at 為準，購買日備援）');
const sd={name:'牛奶',quantity:2,unit:'瓶',checked:false};
assert.deepEqual(shoppingPlan([],sd),{action:'create'});
assert.deepEqual(shoppingPlan([{id:5,name:'牛奶',quantity:1,unit:'瓶',checked:false}],sd),{action:'raise',id:5,quantity:2});
assert.deepEqual(shoppingPlan([{id:5,name:'牛奶',quantity:3,unit:'瓶',checked:false},{id:4,name:'牛奶',quantity:1,unit:'瓶',checked:false}],sd),{action:'exists',id:5,quantity:3});
assert.deepEqual(shoppingPlan([{id:5,name:'牛奶',quantity:3,unit:'瓶',checked:true}],sd),{action:'create'});
assert.deepEqual(shoppingPlan([{id:5,name:'牛奶',quantity:3,unit:'盒',checked:false}],sd),{action:'create'});
const dd=new FormData();dd.set('quantity','1.5');dd.set('unit',' 瓶 ');
assert.deepEqual(depletedDraft(' 牛奶 ',dd),{name:'牛奶',quantity:1.5,unit:'瓶',checked:false});
dd.set('unit','');assert.throws(()=>depletedDraft('牛奶',dd));dd.set('unit','瓶');dd.set('quantity','0');assert.throws(()=>depletedDraft('牛奶',dd));
assert.equal(planMessage('牛奶',{action:'exists',id:5,quantity:3},'瓶'),'採買清單已有待買的「牛奶」（3 瓶），未重複新增');
console.log('PASS 已用完加入採買：沿用同名同單位待買合併規則');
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
