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
for(const n of ['api','common','inventory','dashboard','household','notifications','recognition','recipes','market_rules','shopping','market','nutrition','meal_plans','admin_prices']){
  const plain=stripTypeScriptTypes(readFileSync(join(src,n+'.ts'),'utf8'),{mode:'transform'})
    .replace(/^import\s+['"][^'"]+\.css['"];?\s*$/gm,'')
    .replace(/from ['"](\.\/[\w-]+)['"]/g,"from '$1.mjs'");
  writeFileSync(join(out,n+'.mjs'),plain);
}
const {listQuery,formPayload,estimateBlocker,estimateRequest,estimatedDate,estimateResultHtml,sourceAfterExpiryInput,expiryText}=await import(pathToFileURL(join(out,'inventory.mjs')));
const {servingsPayload,memberPayload,changedFields}=await import(pathToFileURL(join(out,'household.mjs')));
const {notificationQuery}=await import(pathToFileURL(join(out,'notifications.mjs')));
const {recognitionForm}=await import(pathToFileURL(join(out,'recognition.mjs')));
const {recipePayload,completionPayload,usable,recipeShoppingPayload,sourceLink}=await import(pathToFileURL(join(out,'recipes.mjs')));
const {weekDates,expiryCell}=await import(pathToFileURL(join(out,'dashboard.mjs')));
const {api,setToken,token,onUnauthorized}=await import(pathToFileURL(join(out,'api.mjs')));
const {escape,errorText}=await import(pathToFileURL(join(out,'common.mjs')));
assert.equal(escape('<img onerror="x">&'), '&lt;img onerror=&quot;x&quot;&gt;&amp;');
console.log('PASS 動態 HTML 特殊字元跳脫');
assert.equal(weekDates(0,'2026-12-12').join(','),'2026-12-07,2026-12-08,2026-12-09,2026-12-10,2026-12-11,2026-12-12,2026-12-13');
console.log('PASS 週一至週日日期');
assert.match(expiryCell({expiry_date:'2026-12-20',expiry_source:'estimated'}),/^2026-12-20<span[^>]*expiry-estimated[^>]*>估算<\/span>$/);
assert.match(expiryCell({expiry_date:'2026-12-20',expiry_source:'label'}),/>標示<\/span>$/);
assert.equal(expiryCell({expiry_date:null,expiry_source:'unknown'}),'效期未知');
console.log('PASS 首頁到期清單標示估算／標示');
const q=new URL('https://example.invalid'+listQuery({days:'1',sort_by:'status',order:'asc',include_depleted:false,keyword:'蛋 & 菜',category_id:'1',storage:'frozen',status:'depleted'})).searchParams;
assert.equal(q.get('include_depleted'),'true');assert.equal(q.get('keyword'),'蛋 & 菜');
console.log('PASS 庫存查詢條件');
const f=new FormData();f.set('name','蛋');f.set('storage','frozen');f.set('expiry_source','label');f.set('expiry_date','2026-12-13');f.append('category_ids','2');f.append('category_ids','1');
const original={name:'蛋',storage:'refrigerated',category_ids:[1,2],catalog_id:null,expiry_date:'2026-12-13',expiry_source:'label',notes:''};
assert.deepEqual(formPayload(f,original,null),{storage:'frozen'});
console.log('PASS PATCH 僅送差異、不改有效日期');
const ready={name:' 牛奶 ',storage:'refrigerated',purchase_date:'2026-12-14',opened_date:'',expiry_date:''};
assert.equal(estimateBlocker(ready),'');
assert.equal(estimateBlocker({...ready,name:' ',purchase_date:''}),'估算需先填寫：名稱、購買日');
assert.equal(estimateBlocker({...ready,storage:'unknown'}),'估算需先填寫：保存方式');
assert.match(estimateBlocker({...ready,expiry_date:'2026-12-20'}),/已填有效日期/);
assert.deepEqual(estimateRequest(ready),{name:'牛奶',storage:'refrigerated',purchase_date:'2026-12-14'});
assert.deepEqual(estimateRequest({...ready,opened_date:'2026-12-15'}),{name:'牛奶',storage:'refrigerated',purchase_date:'2026-12-14',opened_date:'2026-12-15'});
assert.throws(()=>estimateRequest({...ready,expiry_date:'2026-12-20'}));
console.log('PASS 效期估算按鈕條件與契約請求（開封日選填）');
const nullEst=estimateResultHtml({estimated_date:null,basis:'尚無規則<script>',warning:'僅供參考'});
assert.ok(nullEst.includes('無法估算，請依包裝標示'));assert.ok(!nullEst.includes('estimate-adopt'));assert.ok(nullEst.includes('尚無規則&lt;script&gt;'));
const dateEst=estimateResultHtml({estimated_date:'2026-12-20',basis:'冷藏規則',warning:'僅供參考'});
assert.ok(dateEst.includes('建議到期日：2026-12-20'));assert.ok(dateEst.includes('estimate-adopt'));
assert.equal(estimatedDate({estimated_date:'2026/12/20',basis:'',warning:''}),null);
assert.ok(estimateResultHtml({estimated_date:'bad"date',basis:'',warning:''}).includes('無法估算'));
console.log('PASS 估算結果：null 顯示無法估算、有日期才可採用');
assert.equal(sourceAfterExpiryInput('2026-12-20'),'label');assert.equal(sourceAfterExpiryInput(''),'unknown');
const ef=new FormData();ef.set('name','牛奶');ef.set('storage','refrigerated');ef.set('expiry_date','2026-12-20');ef.set('expiry_source','estimated');
assert.equal(formPayload(ef,null,null).expiry_source,'estimated');
assert.deepEqual(formPayload(ef,{name:'牛奶',storage:'refrigerated',category_ids:[],catalog_id:null,expiry_date:'2026-12-20',expiry_source:'label',notes:''},null),{expiry_source:'estimated'});
console.log('PASS 採用估算記為 estimated、自行輸入記為 label');
const legacy={name:'牛奶',storage:'refrigerated',category_ids:[],catalog_id:null,expiry_date:'2026-12-20',expiry_source:'unknown',notes:''};
const lf=new FormData();lf.set('name','牛奶');lf.set('storage','refrigerated');lf.set('expiry_date','2026-12-20');lf.set('expiry_source','unknown');lf.set('notes','改備註');
assert.deepEqual(formPayload(lf,legacy,null),{notes:'改備註'});
const {expiry_source:_omit,...noSource}=legacy;assert.deepEqual(formPayload(lf,noSource,null),{notes:'改備註'});
console.log('PASS 舊資料未動日期時不改寫 expiry_source');
assert.ok(expiryText({expiry_date:'2026-12-20',expiry_source:'estimated'}).includes('expiry-estimated'));assert.match(expiryText({expiry_date:'2026-12-20',expiry_source:'estimated'}),/^2026-12-20<span[^>]*>估算<\/span>$/);
assert.ok(expiryText({expiry_date:'2026-12-20',expiry_source:'label'}).includes('expiry-label'));assert.match(expiryText({expiry_date:'2026-12-20',expiry_source:'label'}),/>標示<\/span>$/);
assert.ok(!expiryText({expiry_date:'2026-12-20',expiry_source:'label'}).includes('估算'));
assert.equal(expiryText({expiry_date:null,expiry_source:'estimated'}),'未知');
assert.equal(expiryText({expiry_date:'<x>',expiry_source:'unknown'}),'&lt;x&gt;');
console.log('PASS 庫存日期標示估算／標示可區分');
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
