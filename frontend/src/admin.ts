/** 原版管理後台主檔版面，角色與會員 API 完全分離。 */
import {api,token,setToken,onUnauthorized,type Token,type Member,type Audit} from './api';
import {createAdminPrices} from './admin_prices';
import {createAdminStatus} from './admin_status';
import {el,escape as E,toast,bindForm,initTheme,errorBlock,errorText,value} from './common';
const role='admin' as const;
type MasterPage='categories'|'tools';
interface Master {id:number;name:string;active:boolean}
const names:Record<string,string>={members:'註冊會員',categories:'食材分類',tools:'廚具主檔',prices:'展示報價',logs:'操作稽核',status:'系統運行狀態'};
const root=el('admin-app'),nav=el('admin-nav'),logout=el<HTMLButtonElement>('admin-logout');
let epoch=0,edit:{page:MasterPage;id:number}|null=null;
const active=(n:number)=>n===epoch;
function go(page:string):void{if(location.hash==='#'+page)render();else location.hash=page;}
function clear(msg:string){setToken(role,null);edit=null;prices.reset();epoch++;go('login');toast(msg);}
onUnauthorized(role,()=>clear('管理者登入失效或無此權限，請重新登入。'));
const title=(page:string,sub:string)=>'<div class="heading"><div class="eyebrow">FRESHCHEF · UI-023</div><h1>'+E(page)+'</h1><p class="muted">'+E(sub)+'</p></div>';
const prices=createAdminPrices({root,title,go,active});
const status=createAdminStatus({root,active,go});
const submit=(label:string)=>'<button type="submit" class="primary">'+label+'</button>';
const input=(name:string,v:unknown,extra='')=>'<input name="'+name+'" value="'+E(v)+'" '+extra+'>';
const date=(v:string|null)=>v?new Date(v).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'}):'未提供';
const table=(headers:string[],rows:string[][])=>'<div class="admin-table-wrap"><table class="admin-table"><thead><tr>'+headers.map(h=>'<th scope="col">'+E(h)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
function shell(page:string){logout.hidden=!token(role);nav.innerHTML=token(role)?Object.entries(names).map(([k,v])=>'<a href="#'+k+'" '+(k===page?'class="active" aria-current="page"':'')+'>'+v+'</a>').join(''):'<a href="#login" class="active">管理者登入</a>';}
function pageError(n:number,page:string,e:unknown){if(active(n)){root.innerHTML=title(names[page]||'管理者後台','讀取失敗')+'<div class="card">'+errorBlock+'<button id="admin-retry">重新讀取</button></div>';root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);el('admin-retry').onclick=()=>go(page);}}
function login(n:number){
  root.innerHTML=title('管理者登入','管理者帳號與會員帳號完全分離')+'<form id="admin-login" class="card form auth-card"><label>管理者帳號'+input('username','','required maxlength="100" autocomplete="username"')+'</label><label>密碼'+input('password','','type="password" required maxlength="128" autocomplete="current-password"')+'</label>'+errorBlock+submit('登入管理者後台')+'<p class="notice">使用 scripts/create_admin.py 建立的管理者；無內建 demo 帳密。</p></form>';
  bindForm('admin-login',()=>active(n),async(f,alive)=>{const r=await api<Token>(role,'/admin/login',{method:'POST',data:{username:value(f,'username').trim(),password:value(f,'password')},auth:false});if(alive()){setToken(role,r.access_token);toast('管理者已登入');go('members');}});
}
async function readOnly(n:number,page:'members'|'logs'){
  root.innerHTML=title(names[page],'從正式 API 讀取')+'<p>讀取中…</p>';
  try{
    let rows:string[][],headers:string[];
    if(page==='members'){const data=await api<Member[]>(role,'/admin/members');headers=['ID','名稱','Email','註冊時間（台北）','最後登入'];rows=data.map(x=>[E(x.id),E(x.name),E(x.email),E(date(x.created_at)),E(date(x.last_login))]);}
    else{const data=await api<Audit[]>(role,'/admin/logs');headers=['ID','管理者','動作','結果','細節','時間（台北）'];rows=data.map(x=>[E(x.id),E(x.actor),E(x.action),E(x.result),'<details><summary>檢視細節</summary><pre>'+E(x.detail||'無')+'</pre></details>',E(date(x.created_at))]);}
    if(!active(n))return;
    root.innerHTML=title(names[page],page==='members'?'契約僅提供會員查詢，沒有停權、刪除或修改會員的端點。':'最近 500 筆管理者操作紀錄（查詢亦會產生稽核）')+'<div class="card"><div class="bar"><span>共 '+rows.length+' 筆</span><button id="admin-refresh">重新整理</button></div>'+(rows.length?table(headers,rows):'<p>沒有資料。</p>')+'</div>';
    el('admin-refresh').onclick=()=>go(page);
  }catch(e){pageError(n,page,e);}
}
async function master(n:number,page:MasterPage){
  root.innerHTML=title(names[page],'讀取主檔中')+'<p>讀取中…</p>';
  try{
    const rows=await api<Master[]>(role,'/admin/'+page);if(!active(n))return;
    const selected=edit?.page===page?rows.find(x=>x.id===edit?.id):undefined;if(!selected)edit=null;
    root.innerHTML=title(names[page],'新增、改名、啟用／停用；停用保留原有關聯，不物理刪除')+
      '<div class="household-grid"><section class="card"><h2>全部主檔</h2><p class="error" role="alert" id="master-error"></p>'+(rows.length?rows.map(x=>'<article class="listrow admin-master-row"><div class="grow"><h3>'+E(x.name)+'</h3><small>#'+E(x.id)+' · '+(x.active?'啟用':'停用')+'</small></div><div class="bar"><button type="button" id="edit-'+E(x.id)+'">編輯</button><button type="button" id="toggle-'+E(x.id)+'" class="'+(x.active?'danger':'')+'">'+(x.active?'停用':'重新啟用')+'</button></div></article>').join(''):'<p>沒有主檔</p>')+'</section>'+
      '<form class="card form" id="master-form"><h2>'+(selected?'編輯主檔':'新增主檔')+'</h2><label>名稱'+input('name',selected?.name||'','required maxlength="40"')+'</label>'+(selected?'<label class="check-row"><input name="active" type="checkbox" '+(selected.active?'checked':'')+'>啟用</label>':'')+errorBlock+'<div class="bar">'+submit(selected?'儲存修改':'新增')+(selected?'<button type="button" id="cancel-master">取消編輯</button>':'')+'</div></form></div>';
    for(const x of rows){
      el('edit-'+x.id).onclick=()=>{edit={page,id:x.id};go(page);};
      const b=el<HTMLButtonElement>('toggle-'+x.id);b.onclick=async()=>{if(b.disabled||!confirm((x.active?'停用':'重新啟用')+'「'+x.name+'」？'))return;b.disabled=true;
        try{await api(role,'/admin/'+page+'/'+x.id,x.active?{method:'DELETE'}:{method:'PATCH',data:{active:true}});if(active(n)){toast('主檔狀態已更新');go(page);}}
        catch(e){if(active(n))el('master-error').textContent=errorText(e);}finally{b.disabled=false;}
      };
    }
    if(selected)el('cancel-master').onclick=()=>{edit=null;go(page);};
    bindForm('master-form',()=>active(n),async(f,alive)=>{
      const name=value(f,'name').trim();if(!name||name.length>40)throw Error('名稱須為 1～40 字元');
      const data:{name?:string;active?:boolean}={};if(!selected||name!==selected.name)data.name=name;if(selected&&f.has('active')!==selected.active)data.active=f.has('active');
      if(!Object.keys(data).length){toast('沒有變更');return;}if(data.active===false&&!confirm('確定停用？既有關聯保留。'))return;
      await api(role,'/admin/'+page+(selected?'/'+selected.id:''),{method:selected?'PATCH':'POST',data});
      if(alive()){edit=null;toast('主檔已儲存');go(page);}
    });
  }catch(e){pageError(n,page,e);}
}
function render(){
  const n=++epoch;let page=location.hash.slice(1);
  if(!token(role))page='login';else if(!Object.hasOwn(names,page))page='members';
  shell(page);
  if(page==='login')login(n);else if(page==='members'||page==='logs')void readOnly(n,page);else if(page==='categories'||page==='tools')void master(n,page);else if(page==='status')void status.show(n);else void prices.show(n);
}
logout.onclick=async()=>{if(logout.disabled||!confirm('確認管理者登出？'))return;logout.disabled=true;const t=token(role);try{await api(role,'/admin/logout',{method:'POST'});if(t===token(role))clear('管理者已登出');}catch(e){if(t===token(role))clear('本機已登出，但未確認伺服器撤銷：'+errorText(e));}finally{logout.disabled=false;}};
window.addEventListener('hashchange',render);initTheme();render();
