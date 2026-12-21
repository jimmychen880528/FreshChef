/** UI-005：食材使用 M2 六欄，收據使用原契約。 */
import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';

export interface FoodCandidate {
  name:string|null;
  alternatives:(string|null)[];
  category:string|null;
  expiry_date:string|null;
  storage_method:string|null;
  shelf_life:string|null;
}
interface ReceiptCandidate {name:string;confidence:number;alternatives:string[];expiry_date:string|null}
export type IntakePrefill=Pick<FoodCandidate,'category'|'expiry_date'|'storage_method'|'shelf_life'>&{name:string};
type Recognition={mode:'food';items:FoodCandidate[]}|{mode:'receipt';items:ReceiptCandidate[]};
const shown=(value:string|null)=>E(value||'-');

export function recognitionForm(f:FormData):{mode:'food'|'receipt';data:FormData}{
  const file=f.get('file'),mode=value(f,'mode');
  if(!(file instanceof File)||!file.size||file.size>5*1024*1024)throw Error('請選擇 5 MiB 以內的 JPEG/PNG 檔案');
  if(mode!=='food'&&mode!=='receipt')throw Error('辨識模式不合法');
  if(!f.has('consent'))throw Error('請先確認圖片傳送告知');
  const data=new FormData();
  data.set('file',file);
  if(mode==='food')data.set('consent','1');
  return {mode,data};
}

export function createRecognition({root,heading,go,active,bindForm}:ViewContext,choose:(draft:string|IntakePrefill)=>void){
  let recognition:Recognition|null=null;
  const reset=()=>{recognition=null;};
  function show(n:number){
    root.innerHTML=heading(5,'AI 食材／收據圖片辨識')+'<div class="card form"><form id="recognize-form" class="form">'+
      '<label>辨識模式<select name="mode"><option value="food">食材照片</option><option value="receipt">收據照片</option></select></label>'+
      '<label>靜態 JPEG / PNG（最多 5 MiB）<input required name="file" type="file" accept="image/jpeg,image/png"></label>'+
      '<p class="notice">圖片會送給伺服器設定的 AI。請先移除姓名、電話、地址及付款資訊，辨識後再核對食材與包裝日期。</p>'+
      '<label class="check-row"><input type="checkbox" name="consent" required>我確認圖片可交由設定的模型處理</label>'+errorBlock+
      '<div class="bar"><button class="primary" type="submit">辨識候選</button><a class="text-link" href="#5">手動新增食材</a><a class="text-link" href="#4">回冰箱</a></div></form></div><div id="recognized"></div>';
    function results(){
      const region=el('recognized');
      if(recognition===null){region.replaceChildren();return;}
      const {mode,items}=recognition;
      region.innerHTML='<div class="section-title"><h2>辨識候選</h2><span>共 '+items.length+' 項</span></div>';
      if(!items.length){region.insertAdjacentHTML('beforeend','<p class="card">沒有可辨識候選，請手動新增。</p>');return;}
      const grid=document.createElement('div');
      grid.className='grid';
      region.append(grid);
      if(mode==='receipt'){
        items.forEach(item=>{
          const card=document.createElement('article');card.className='card';
          card.innerHTML='<h3>'+E(item.name)+'</h3><p>模型自評：'+E(Math.round(item.confidence*100))+'%</p><p>候選效期：'+E(item.expiry_date||'未辨識')+'（必須人工核對）</p>';
          [item.name,...item.alternatives].forEach(name=>{
            const button=document.createElement('button');button.type='button';button.textContent=name;
            button.onclick=()=>{choose(name);go(5);};card.append(button);
          });
          grid.append(card);
        });
        return;
      }
      items.forEach(item=>{
        const card=document.createElement('article');
        card.className='card';
        const choices=[item.name,...item.alternatives].filter((name):name is string=>Boolean(name));
        function render(selected:string|null){
          // 六欄目前只有首選分類；選擇備選後將分類交由人工確認。
          const category=selected===item.name ? item.category : null;
          card.innerHTML='<h3>食材名稱：'+shown(selected)+'</h3>'+
            '<p>食材分類：'+shown(category)+'</p><p>有效日期：'+shown(item.expiry_date)+'</p>'+
            '<p>保存方式：'+shown(item.storage_method)+'</p><p>保存期限：'+shown(item.shelf_life)+'</p>';
          if(choices.some(name=>name!==selected)){
            const details=document.createElement('details');
            const summary=document.createElement('summary');summary.textContent='候選名稱';details.append(summary);
            for(const name of choices.filter(name=>name!==selected)){
              const option=document.createElement('button');option.type='button';option.textContent=name;
              option.onclick=()=>render(name);details.append(option);
            }
            card.append(details);
          }else card.insertAdjacentHTML('beforeend','<p>候選名稱：-</p>');
          const confirm=document.createElement('button');confirm.type='button';confirm.textContent='核對後入庫';
          confirm.onclick=()=>{choose({...item,name:selected||'',category});go(5);};
          card.append(confirm);
        }
        render(item.name);
        grid.append(card);
      });
    }
    results();
    bindForm('recognize-form',async(f,alive)=>{
      const {mode,data}=recognitionForm(f);
      recognition=null;el('recognized').textContent='辨識中，請稍候…';
      try{
        const path='/ingredients/recognize?mode='+mode,options={method:'POST' as const,data};
        const next:Recognition=mode==='food'
          ? {mode,items:(await api<{items:FoodCandidate[]}>('member',path,options)).items}
          : {mode,items:(await api<{items:ReceiptCandidate[]}>('member',path,options)).items};
        if(alive()){recognition=next;results();}
      }catch(e){if(active(n))el('recognized').textContent=errorText(e);throw e;}
    });
  }
  return {show,reset};
}
