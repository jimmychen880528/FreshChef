/** UI-019：家庭設定、成員與飲食限制；每個操作皆由本人 API 儲存。 */
import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
export interface FamilySettings {servings:number}
export interface MemberDraft {name:string;notes:string;allergens:string[];avoid_foods:string[];dislikes:string[]}
export interface FamilyMember extends MemberDraft {id:number}
const keys=['allergens','avoid_foods','dislikes'] as const;
const textarea=(label:string,name:string,v='')=>'<label>'+label+'<textarea rows="3" name="'+name+'">'+E(v)+'</textarea></label>';
const button=(label:string,id:string,cls='')=>'<button id="'+id+'" type="button" class="'+cls+'">'+label+'</button>';
const submit=(label:string)=>'<button type="submit" class="primary">'+label+'</button>';
export function servingsPayload(f:FormData):FamilySettings{
  const raw=value(f,'servings').trim(),n=Number(raw);
  if(!/^\d+$/.test(raw)||!Number.isInteger(n)||n<1||n>12)throw Error('用餐人數須為 1～12 的整數');
  return {servings:n};
}
export function memberPayload(f:FormData):MemberDraft{
  const name=value(f,'name').trim();
  if(!name||name.length>100)throw Error('請填寫 1～100 字元的成員名稱');
  const result:MemberDraft={name,notes:value(f,'notes'),allergens:[],avoid_foods:[],dislikes:[]};
  for(const k of keys){
    result[k]=[...new Set(value(f,k).split(/\r?\n/).map(x=>x.trim()).filter(Boolean))];
    if(result[k].some(v=>v.length>100))throw Error('每項飲食限制最多 100 字元');
  }
  return result;
}
export function changedFields(next:MemberDraft,old:FamilyMember):Partial<MemberDraft>{
  return Object.fromEntries((Object.keys(next) as (keyof MemberDraft)[])
    .filter(k=>JSON.stringify(next[k])!==JSON.stringify(old[k])).map(k=>[k,next[k]]));
}
function memberEditor(x:FamilyMember|null):string{
  return '<form id="member-form" class="card form"><h2>'+(x?'編輯家庭成員':'新增家庭成員')+'</h2>'+
    '<label>成員名稱<input name="name" value="'+E(x?.name??'')+'" required maxlength="100"></label>'+
    textarea('過敏食材（每行一項）','allergens',(x?.allergens??[]).join('\n'))+
    textarea('忌口食材（每行一項）','avoid_foods',(x?.avoid_foods??[]).join('\n'))+
    textarea('不喜歡的食材（每行一項）','dislikes',(x?.dislikes??[]).join('\n'))+
    textarea('備註','notes',x?.notes??'')+errorBlock+'<div class="bar">'+submit(x?'儲存變更':'新增成員')+
    (x?button('取消編輯','member-cancel'):'')+'</div></form>';
}
export function createHousehold({root,heading,go,toast,active,bindForm}:ViewContext){
  let edit:number|null=null;
  const reset=()=>{edit=null;};
  async function show(n:number){
    root.innerHTML=heading(19,'家庭用餐人數與飲食限制')+'<p>讀取中…</p>';
    try{
      const [settings,members]=await Promise.all([
        api<FamilySettings>('member','/family/settings'),
        api<FamilyMember[]>('member','/family/members')
      ]);
      if(!active(n))return;
      const x=members.find(m=>m.id===edit)??null;if(!x)edit=null;
      root.innerHTML=heading(19,'設定預設用餐人數與每位成員的飲食限制；用餐人數與成員筆數是不同設定。')+
        '<form id="servings-form" class="card form"><h2>預設用餐人數</h2><label>人數（1～12 人）<input name="servings" type="number" min="1" max="12" step="1" required value="'+E(settings.servings)+'"></label>'+errorBlock+submit('儲存用餐人數')+'</form>'+
        '<div class="section-title"><h2>家庭成員</h2><span class="muted">已登記 '+members.length+' 位</span></div><p class="error" id="family-action-error" role="alert"></p><div class="household-grid">'+
        '<div class="card">'+(members.length?members.map(m=>'<article class="member-row"><h3>'+E(m.name)+'</h3><p>過敏：'+E((m.allergens??[]).join('、')||'未設定')+'</p><p>忌口：'+E((m.avoid_foods??[]).join('、')||'未設定')+'</p><p>不喜歡：'+E((m.dislikes??[]).join('、')||'未設定')+'</p><p class="muted">'+E(m.notes)+'</p><div class="bar">'+button('編輯','member-edit-'+m.id)+button('刪除','member-delete-'+m.id,'danger')+'</div></article>').join(''):'<p>尚未登記家庭成員。</p>')+'</div>'+memberEditor(x)+'</div>'+
        '<p class="notice">飲食限制已保存，已接入 Batch 04 AI 推薦；過敏食材及交叉接觸仍須自行核對，不保證食用安全。</p>';
      bindForm('servings-form',async(f,alive)=>{
        await api('member','/family/settings',{method:'PUT',data:servingsPayload(f)});
        if(alive()){
          // 不重畫成員表單，避免只修改人數時遺失尚未提交的成員草稿。
          toast('用餐人數已儲存');
        }
      });
      bindForm('member-form',async(f,alive)=>{
        const next=memberPayload(f),data=x?changedFields(next,x):next;
        if(x&&!Object.keys(data).length){toast('未修改成員資料');return;}
        await api('member',x?'/family/members/'+x.id:'/family/members',{method:x?'PATCH':'POST',data});
        if(alive()){edit=null;toast('家庭成員已儲存');go(19);}
      });
      if(x)el('member-cancel').onclick=()=>{edit=null;go(19);};
      for(const m of members){
        el('member-edit-'+m.id).onclick=()=>{edit=m.id;go(19);};
        const b=el<HTMLButtonElement>('member-delete-'+m.id);
        b.onclick=async()=>{
          if(b.disabled||!confirm('確定刪除這位成員及其飲食限制？'))return;
          b.disabled=true;el('family-action-error').textContent='';
          try{
            await api('member','/family/members/'+m.id,{method:'DELETE'});
            if(active(n)){if(edit===m.id)edit=null;toast('家庭成員已刪除');go(19);}
          }catch(e){if(active(n))el('family-action-error').textContent=errorText(e);}
          finally{b.disabled=false;}
        };
      }
    }catch(e){
      if(active(n)){
        root.innerHTML=heading(19,'家庭資料讀取失敗')+'<div class="card">'+errorBlock+button('重新整理','family-retry')+'</div>';
        root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);
        el('family-retry').onclick=()=>go(19);
      }
    }
  }
  return {show,reset};
}
