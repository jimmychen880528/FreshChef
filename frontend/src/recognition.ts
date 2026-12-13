/** UI-005：圖片候選只填入食材名稱，效期須人工核對並手動儲存。 */
import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
export interface Candidate {name:string;confidence:number;alternatives:string[];expiry_date:string|null}
interface Recognition {items:Candidate[]}
export function recognitionForm(f:FormData):{mode:string;data:FormData}{
  const file=f.get('file'),mode=value(f,'mode');
  if(!(file instanceof File)||!file.size||file.size>5*1024*1024)throw Error('請選擇 5 MiB 以內的 JPEG/PNG 檔案');
  if(mode!=='food'&&mode!=='receipt')throw Error('辨識模式不合法');
  if(!f.has('consent'))throw Error('請先確認圖片傳送告知');
  const data=new FormData();data.set('file',file);return {mode,data};
}
export function createRecognition({root,heading,go,active,bindForm}:ViewContext,choose:(name:string)=>void){
  let items:Candidate[]|null=null;
  const reset=()=>{items=null;};
  function show(n:number){
    root.innerHTML=heading(5,'AI 食材／收據圖片辨識')+'<div class="card form"><form id="recognize-form" class="form">'+
      '<label>辨識模式<select name="mode"><option value="food">食材照片</option><option value="receipt">收據照片</option></select></label>'+
      '<label>靜態 JPEG / PNG（最多 5 MiB）<input required name="file" type="file" accept="image/jpeg,image/png"></label>'+
      '<p class="notice">圖片將傳至此伺服器配置的 AI 模型，可能為外部供應商。請裁切掉姓名、電話、地址、付款資訊等個資。模型自評信心度並非準確率；日期可能辨錯，請依實際標示確認。未配置 AI 會回報服務尚未設定。</p>'+
      '<label class="check-row"><input type="checkbox" name="consent" required>我確認圖片可交由設定的模型處理</label>'+errorBlock+
      '<div class="bar"><button class="primary" type="submit">辨識候選</button><a class="text-link" href="#5">手動新增食材</a><a class="text-link" href="#4">回冰箱</a></div></form></div><div id="recognized"></div>';
    function results(){
      const region=el('recognized');
      if(items===null){region.replaceChildren();return;}
      const rows=items;
      region.innerHTML='<div class="section-title"><h2>辨識候選</h2><span>共 '+rows.length+' 項</span></div>'+
        (rows.length?'<div class="grid">'+rows.map((x,i)=>'<article class="card"><h3>'+E(x.name)+'</h3><p>模型自評：'+E(Math.round(x.confidence*100))+'%</p><p>候選效期：'+E(x.expiry_date||'未辨識')+'（必須人工核對）</p>'+
        '<div class="bar">'+[x.name,...x.alternatives].map((name,j)=>'<button id="candidate-'+i+'-'+j+'" type="button">'+E(name)+'</button>').join('')+'</div><p class="muted">點選名稱後進入新增表單，不會自動入庫。</p></article>').join('')+'</div>':'<p class="card">沒有可辨識候選，請手動新增。</p>');
      rows.forEach((r,i)=>[r.name,...r.alternatives].forEach((name,j)=>el('candidate-'+i+'-'+j).onclick=()=>{choose(name);go(5);}));
    }
    results();
    bindForm('recognize-form',async(f,alive)=>{
      const {mode,data}=recognitionForm(f);
      items=null;el('recognized').textContent='辨識中，請稍候…';
      try{const r=await api<Recognition>('member','/ingredients/recognize?mode='+mode,{method:'POST',data});if(alive()){items=r.items;results();}}
      catch(e){if(active(n))el('recognized').textContent=errorText(e);throw e;}
    });
  }
  return {show,reset};
}
