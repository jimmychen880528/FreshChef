import { apiOrigin } from './api';
/** 原版日系生活風單頁導覽，已遷移頁面只讀寫真正的 API。 */
import {api,token,setToken,onUnauthorized,type User,type Token} from './api';
import {el,escape as E,toast,bindForm,initTheme,errorBlock,errorText,value,type Page,type ViewContext} from './common';
import {createInventory} from './inventory';
import {createDashboard} from './dashboard';
import {createHousehold} from './household';
import {createNotifications} from './notifications';
import {createRecognition} from './recognition';
import {createRecipes} from './recipes';
import {installRatingControls} from './ratings';
import {createShopping} from './shopping';
import {createMarket} from './market';
import {createNutrition} from './nutrition';
import {createMealPlans} from './meal_plans';
import {createAssistant} from './assistant';
const role='member' as const;
const titles:Record<string,string>={1:'登入',2:'會員註冊',3:'首頁總覽',4:'我的冰箱',5:'食材登記',6:'食材詳細資料',7:'我的廚具',8:'智慧料理推薦',9:'料理推薦結果',10:'料理詳細頁',11:'料理完成確認',12:'採買清單',13:'賣場比價',14:'商品詳細資訊',15:'健康專區',16:'一週食譜規劃',17:'一週食材採買',18:'效期通知中心',19:'家庭成員管理',20:'個人資料設定',21:'料理日記',22:'AI 料理 Q 版生成',23:'管理者後台',forgot:'忘記密碼',reset:'重設密碼'};
const navs:[number,string][]=[[3,'⌂'],[16,'📅'],[4,'🥬'],[8,'🍳'],[12,'🛒'],[13,'🏷️'],[15,'♡'],[18,'🔔'],[19,'👥'],[7,'🍲'],[21,'📔'],[20,'⚙']];
const migrated=[3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21];
const publicPages=['1','2','forgot','reset'];
const root=el('app');
installRatingControls(root,toast);
let user:User|null=null,epoch=0,ready=false,loginEmail='';
let toolQuery='',toolOwned='';
function go(page:Page):void{const hash='#'+page;if(location.hash===hash)render();else location.hash=hash;}
function heading(page:Page,sub=''):string{
  const num=/^\d+$/.test(String(page))?' · UI-'+String(page).padStart(3,'0'):'';
  return '<div class="heading"><div class="eyebrow">FRESHCHEF'+num+'</div><h1>'+E(titles[String(page)]||page)+'</h1><p class="muted">'+E(sub)+'</p></div>';
}
const ctx:ViewContext={root,heading,go,toast,active:n=>n===epoch,bindForm:(id,fn)=>{const n=epoch;bindForm(id,()=>n===epoch,fn);}};
const plans=createMealPlans(ctx),nutrition=createNutrition(ctx);
const inventory=createInventory(ctx),home=createDashboard(ctx,plans),household=createHousehold(ctx),notifications=createNotifications(ctx);
const recognition=createRecognition(ctx,name=>inventory.prefill(name)),recipes=createRecipes(ctx,()=>user?.id??null);
const market=createMarket(ctx),shopping=createShopping(ctx),assistant=createAssistant();
function shell(page:string){
  el('who').textContent='👤 '+(user?.display_name||'訪客');
  for(const id of ['alerts','family-link','search'])el<HTMLButtonElement>(id).disabled=!user;
  const links:[number,string][]=user?navs:[[1,'👤'],[2,'🌱']];
  el('nav').innerHTML=links.map(([n,icon])=>'<a href="#'+n+'" '+(String(n)===(['5','6'].includes(page)?'4':['9','10','11'].includes(page)?'8':page==='14'?'13':page==='17'?'16':page)?'class="active" aria-current="page"':'')+'>'+icon+' '+titles[n]+(user&&!migrated.includes(n)?'<span class="pending">尚未串接</span>':'')+'</a>').join('')+'<a href="./admin.html">🔧 管理者後台（獨立登入）</a>';
}
function clearSession(msg:string){
  setToken(role,null);user=null;inventory.reset();home.reset();household.reset();notifications.reset();recognition.reset();recipes.reset();shopping.reset();market.reset();plans.reset();assistant.reset();toolQuery='';toolOwned='';epoch++;
  const dialog=el<HTMLDialogElement>('search-dialog');if(dialog.open)dialog.close();if(msg)toast(msg);ready=true;go(1);
}
onUnauthorized(role,()=>clearSession('登入已失效，請重新登入。'));
async function bootstrap(){
  if(token(role)){
    root.textContent='正在確認登入狀態…';
    try{user=await api<User>(role,'/users/me');}
    catch(e){
      if(token(role)){
        root.innerHTML='<div class="card"><h2>無法取得會員資料</h2><p class="error" id="boot-error"></p><div class="bar"><button id="retry">重試</button><button id="local-signout">清除本機登入</button></div></div>';
        el('boot-error').textContent=errorText(e);el('retry').onclick=()=>void bootstrap();el('local-signout').onclick=()=>clearSession('已清除本機登入');return;
      }
    }
  }
  ready=true;render();
}
function render(){
  if(!ready)return;
  const current=++epoch;
  let [page,sub,...extra]=(location.hash.slice(1)||'3').split('/');
  if(extra.length||(sub&&!((['5','6','10','11','13','16','17'].includes(page)&&/^[1-9]\d*$/.test(sub))||(page==='4'&&sub==='expiring')||(page==='5'&&sub==='recognize')||(page==='8'&&sub==='catalog')||(['14','15'].includes(page)&&sub.length<=1000)))){go(3);return;}
  if(!Object.hasOwn(titles,page))page='3';
  if(!user&&!publicPages.includes(page)){go(1);return;}
  if(user&&publicPages.includes(page)){go(3);return;}
  shell(page);assistant.show(!!user);
  if(publicPages.includes(page))authPage(page);
  else if(page==='3'&&user)void home.show(current,user);
  else if(page==='4')void inventory.list(current,sub);
  else if(page==='5'&&sub==='recognize')recognition.show(current);
  else if(page==='5')void inventory.editor(current,sub);
  else if(page==='6'&&sub)void inventory.detail(current,sub);
  else if(page==='6')go(4);
  else if(page==='7')void toolsPage(current);
  else if(page==='8'&&sub==='catalog')void recipes.catalog(current);
  else if(page==='8')void recipes.setup(current);
  else if(page==='9')void recipes.setup(current,true);
  else if(page==='10'&&sub)void recipes.detail(current,sub);
  else if(page==='11'&&sub)void recipes.finish(current,sub);
  else if(page==='10'||page==='11')go(8);
  else if(page==='12')void shopping.show(current);
  else if(page==='13')market.show(current,sub);
  else if(page==='14'&&sub){try{void market.product(current,decodeURIComponent(sub));}catch{go(13);}}
  else if(page==='14')go(13);
  else if(page==='15'){try{void nutrition.show(current,sub?decodeURIComponent(sub):'');}catch{go(15);}}
  else if(page==='16')void plans.planning(current,sub);
  else if(page==='17'&&sub)void plans.weeklyShopping(current,sub);
  else if(page==='17')go(16);
  else if(page==='21')void recipes.history(current);
  else if(page==='18')void notifications.show(current);
  else if(page==='19')void household.show(current);
  else if(page==='20'&&user)profile(user);
  else root.innerHTML=heading(page,'此模組尚未遷移到 Modern 版本')+'<div class="card"><h2>保留原功能入口</h2><p>本批不會載入模擬資料，也不會執行尚未遷移的 API。請繼續使用已開放的首頁、庫存、廚具、家庭、通知、智慧料理、採買、比價、營養及一週晚餐、個人設定。</p><a class="action" href="#3">回首頁</a></div>';
}
const input=(label:string,name:string,type='text',v='',extra='')=>'<label>'+label+'<input required name="'+name+'" type="'+type+'" value="'+E(v)+'" '+extra+'></label>';
const emailField=()=>input('Email','email','email',loginEmail,'maxlength="254" autocomplete="email"');
const pw=(label:string,name:string,auto='new-password')=>input(label,name,'password','','minlength="8" maxlength="128" autocomplete="'+auto+'"');
const nameField=(v='')=>input('顯示名稱','display_name','text',v,'maxlength="100" autocomplete="nickname"');
const link=(page:Page,label:string)=>'<a class="text-link" href="#'+page+'">'+label+'</a>';
const submit=(label:string)=>'<button class="primary" type="submit">'+label+'</button>';
function authPage(page:string){
  let fields='',actions='',button='';
  if(page==='1'){fields=emailField()+pw('密碼','password','current-password');button='登入';actions=link(2,'註冊新會員')+' · '+link('forgot','忘記密碼');}
  if(page==='2'){fields=emailField()+nameField()+pw('密碼（至少 8 字元）','password');button='註冊';actions=link(1,'返回登入');}
  if(page==='forgot'){fields=emailField();button='寄送重設通知';actions=link('reset','已有重設憑證')+' · '+link(1,'返回登入');}
  if(page==='reset'){fields=input('重設憑證','reset_token','password','','maxlength="512" autocomplete="off"')+pw('新密碼','new_password');button='重設密碼';actions=link(1,'返回登入');}
  root.innerHTML='<div class="card auth-card"><div class="hero"><div><div class="eyebrow">FRESHCHEF AI</div><h2>把新鮮留在每一天</h2></div><img src="./assets/cat.svg" alt="FreshChef 貓咪"></div>'+heading(page)+'<form id="auth-form" class="form">'+fields+(page==='forgot'?'<p class="notice">需要伺服器配置 SMTP；未配置時會顯示 API 錯誤。</p>':'')+errorBlock+submit(button)+'</form><div class="bar">'+actions+'</div></div>';
  ctx.bindForm('auth-form',async(f,alive)=>{
    const data=Object.fromEntries(f);
    if(page==='1'){
      const r=await api<Token>(role,'/auth/login',{method:'POST',data,auth:false});
      if(!alive())return;setToken(role,r.access_token);
      try{const profile=await api<User>(role,'/users/me');if(token(role)!==r.access_token||!alive())return;user=profile;}
      catch(e){if(token(role)===r.access_token)setToken(role,null);throw e;}
      loginEmail='';go(3);toast('登入成功');
    }else if(page==='2'){
      await api<User>(role,'/auth/register',{method:'POST',data,auth:false});
      if(alive()){loginEmail=value(f,'email');go(1);toast('註冊成功，請登入');}
    }else if(page==='forgot'){
      const r=await api<{message:string}>(role,'/auth/forgot-password',{method:'POST',data,auth:false});if(alive())toast(r.message);
    }else{
      await api(role,'/auth/reset-password',{method:'POST',data,auth:false});if(alive()){go(1);toast('密碼重設成功，請重新登入');}
    }
  });
}
function avatarMarkup(u:User){
  try{const url=new URL(u.avatar_url??'',location.origin);if(/^\/media\/avatars\/[a-f0-9]{48}\.jpg$/.test(url.pathname))return '<img class="avatar" src="'+E(apiOrigin+url.pathname)+'" alt="會員頭像">';}catch{}
  return '<div class="avatar" aria-label="預設頭像">👤</div>';
}
function profile(u:User){
  root.innerHTML=heading(20,'管理你的會員資料與登入安全。')+'<div class="profile-grid"><div class="card">'+avatarMarkup(u)+'<h2>個人資料</h2><p class="muted">Email：'+E(u.email)+'</p><form id="profile-form" class="form">'+nameField(u.display_name)+errorBlock+submit('儲存名稱')+'</form></div><div class="card"><h2>上傳頭像</h2><form id="avatar-form" class="form"><label>JPEG / PNG（最多 5 MiB）<input required type="file" name="file" accept="image/jpeg,image/png"></label>'+errorBlock+submit('上傳')+'</form></div><div class="card"><h2>修改密碼</h2><form id="password-form" class="form">'+pw('目前密碼','current_password','current-password')+pw('新密碼','new_password')+errorBlock+submit('修改密碼')+'</form><p class="muted">修改成功後需要重新登入。</p></div><div class="card"><h2>登入狀態</h2><p>登出將撤銷目前登入憑證。</p><button id="logout" class="danger">登出</button></div></div>';
  ctx.bindForm('profile-form',async(f,alive)=>{const r=await api<User>(role,'/users/me',{method:'PATCH',data:Object.fromEntries(f)});if(alive()){user=r;render();toast('名稱已更新');}});
  ctx.bindForm('avatar-form',async(f,alive)=>{const file=f.get('file');if(!(file instanceof File)||file.size>5*1024*1024)throw Error('請選擇不超過 5 MiB 的圖片');const r=await api<User>(role,'/users/me/avatar',{method:'POST',data:f});if(alive()){user=r;render();toast('頭像已更新');}});
  ctx.bindForm('password-form',async(f)=>{const t=token(role);await api(role,'/users/me/password',{method:'PATCH',data:Object.fromEntries(f)});if(t===token(role))clearSession('密碼修改成功，請重新登入。');});
  el('logout').onclick=async()=>{const t=token(role);el<HTMLButtonElement>('logout').disabled=true;try{await api(role,'/auth/logout',{method:'POST'});if(t===token(role))clearSession('已登出');}catch(e){if(t===token(role))clearSession('本機已登出；未確認伺服器撤銷：'+errorText(e));}};
}
interface Tool {id:number;name:string;owned:boolean}
async function toolsPage(n:number){
  root.innerHTML=heading(7,'從共用廚具主檔選擇你擁有的廚具')+'<p>讀取中…</p>';
  try{
    const q=new URLSearchParams();if(toolQuery)q.set('q',toolQuery);if(toolOwned)q.set('owned',toolOwned);
    const rows=await api<Tool[]>(role,'/kitchenware?'+q);
    if(!ctx.active(n))return;
    root.innerHTML=heading(7,'僅變更自己的廚具關聯；新增主檔由管理員操作。')+'<form class="card filter-grid" id="tool-filter"><label>廚具搜尋<input name="q" maxlength="40" value="'+E(toolQuery)+'"></label><label>擁有狀態<select name="owned">'+[['','全部'],['true','已擁有'],['false','未擁有']].map(([v,l])=>'<option value="'+v+'" '+(toolOwned===v?'selected':'')+'>'+l+'</option>').join('')+'</select></label><button type="submit">查詢</button></form><div class="card">'+errorBlock+(rows.length?rows.map(x=>'<div class="listrow"><div class="grow"><h3>🍲 '+E(x.name)+'</h3><span class="tag">'+(x.owned?'已擁有':'未擁有')+'</span></div><button id="tool-'+E(x.id)+'" type="button">'+(x.owned?'取消擁有':'標記擁有')+'</button></div>').join(''):'沒有符合條件的廚具')+'</div>';
    const form=el<HTMLFormElement>('tool-filter');form.onsubmit=e=>{e.preventDefault();const f=new FormData(form);toolQuery=value(f,'q');toolOwned=value(f,'owned');go(7);};
    for(const x of rows){const b=el<HTMLButtonElement>('tool-'+x.id);b.onclick=async()=>{if(b.disabled)return;b.disabled=true;try{await api(role,'/kitchenware/'+x.id+'/ownership',{method:'PUT',data:{owned:!x.owned}});if(ctx.active(n)){toast('廚具狀態已更新');go(7);}}catch(e){if(ctx.active(n))root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);}finally{b.disabled=false;}};}
  }catch(e){if(ctx.active(n)){root.innerHTML=heading(7,'讀取失敗')+'<div class="card">'+errorBlock+'<button id="retry-tools">重試</button></div>';root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);el('retry-tools').onclick=()=>go(7);}}
}
el('alerts').onclick=()=>go(18);el('who').onclick=()=>go(user?20:1);el('family-link').onclick=()=>go(19);
el('search').onclick=()=>el<HTMLDialogElement>('search-dialog').showModal();el('search-close').onclick=()=>el<HTMLDialogElement>('search-dialog').close();
const search=el<HTMLFormElement>('search-form');search.onsubmit=e=>{e.preventDefault();inventory.search(value(new FormData(search),'keyword'));el<HTMLDialogElement>('search-dialog').close();go(4);};
window.addEventListener('hashchange',render);initTheme();void bootstrap();
