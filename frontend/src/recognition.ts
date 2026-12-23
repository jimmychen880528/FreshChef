/** UI-005：食材與收據共用 M2 辨識與入庫確認。 */
import {api} from './api';
import {el,escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import {openPhotoIntake} from './photo-intake';

export interface FoodCandidate {
  name:string|null;
  alternatives:(string|null)[];
  category:string|null;
  expiry_date:string|null;
  storage_method?:string|null;
  shelf_life:string|null;
}
export interface CategorySuggestion {name:string;categories:string[]}
export type IntakePrefill=Pick<FoodCandidate,'category'|'expiry_date'|'storage_method'|'shelf_life'>&{
  name:string;purchaseDate:string;choices:string[];suggestions?:CategorySuggestion[];
  onSaved?:()=>void
};
export function suggestedCategoryNames(
  selected:string|null, original:string|null, originalCategory:string|null, suggestions?:CategorySuggestion[],
):string[]{
  const match=suggestions?.find(choice=>choice.name===selected);
  if(match)return match.categories;
  return suggestions===undefined&&selected===original&&originalCategory?[originalCategory]:[];
}
interface Recognition {items:FoodCandidate[];purchase_date:string;category_suggestions:CategorySuggestion[][]}

async function photoKey(file:File):Promise<string>{
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2,'0')).join('');
}
const shown=(value:string|null)=>E(value||'-');
const emptyRecognitionMessage = '請重新上傳食材或收據照片';
const maxImageBytes = 5 * 1024 * 1024;

function validateImage(file:FormDataEntryValue|null):asserts file is File{
  if(!(file instanceof File)||!file.size||file.size>maxImageBytes)throw Error('請選擇 5 MiB 以內的 JPEG/PNG 檔案');
}

export function recognitionForm(f:FormData,foodImage?:File|null):{mode:'food'|'receipt';data:FormData;file:File}{
  const mode=value(f,'mode');
  const file=mode==='food'&&foodImage!==undefined ? foodImage : f.get('file');
  validateImage(file);
  if(mode!=='food'&&mode!=='receipt')throw Error('辨識模式不合法');
  if(!f.has('consent'))throw Error('請先確認圖片傳送告知');
  const data=new FormData();
  data.set('file',file);
  data.set('consent','1');
  return {mode,data,file};
}

export function createRecognition(context:ViewContext,choose:(draft:IntakePrefill)=>void){
  const {root,heading,go,active,bindForm}=context;
  // 提示歷史與卡片各自保存，移除或入庫只影響選中的卡片。
  const cards:IntakePrefill[] = [];
  const recognizedPhotos = new Set<string>();
  function reset():void{
    cards.length = 0;
    recognizedPhotos.clear();
  }
  function removeCard(draft:IntakePrefill):void{
    const index = cards.indexOf(draft);
    if (index !== -1) cards.splice(index, 1);
  }
  function show(n:number){
    root.innerHTML=heading(5,'AI 食材／收據圖片辨識')+'<div class="card form"><form id="recognize-form" class="form">'+
      '<label>辨識模式<select name="mode"><option value="food">食材照片</option><option value="receipt">收據照片</option></select></label>'+
      '<label id="native-file-label" hidden>靜態 JPEG / PNG（最多 5 MiB）<input name="file" type="file" accept="image/jpeg,image/png"></label>'+
      '<div id="food-camera"><p class="muted">靜態 JPEG / PNG（最多 5 MiB）</p>'+
      '<div><button type="button" id="choose-photo">選擇檔案</button></div>'+
      '<button type="button" id="take-photo">拍照</button>'+
      '<input id="camera-file" type="file" accept="image/jpeg,image/png" capture="environment" hidden>'+
      '<p id="photo-status" class="muted" role="status" hidden>已偵測到檔案</p>'+
      '<div class="bar" id="photo-actions" hidden><button type="button" id="preview-photo" aria-expanded="false">預覽照片</button>'+
      '<button type="button" id="remove-photo">移除照片</button></div>'+
      '<img id="photo-preview" alt="待辨識照片預覽" hidden></div>'+
      '<p id="photo-repeat-hint" class="muted" role="status" hidden>此圖片曾辨識過，仍可再次辨識。</p>'+
      '<p class="notice">圖片會送給伺服器設定的 AI。請先移除姓名、電話、地址及付款資訊，辨識後再核對食材與包裝日期。</p>'+
      '<label class="check-row"><input type="checkbox" name="consent" required>我確認圖片可交由設定的模型處理</label>'+errorBlock+
      '<div class="bar"><button class="primary" type="submit">辨識候選</button><a class="text-link" href="#5">手動新增食材</a><a class="text-link" href="#4">回冰箱</a></div></form></div>'+
      '<p class="notice">辨識卡片會保留至重新整理、關閉頁面或登出。</p>'+
      '<p id="recognition-status" role="status"></p><div id="recognized"></div>';
    // 拍照與選檔共用這一份待辨識圖片，取消時沒有新檔案就保留現選圖片。
    const form=el<HTMLFormElement>('recognize-form');
    const fileInput=form.elements.namedItem('file') as HTMLInputElement;
    const modeSelect=form.elements.namedItem('mode') as HTMLSelectElement;
    const consent=form.elements.namedItem('consent') as HTMLInputElement;
    const camera=el<HTMLInputElement>('camera-file');
    const choosePhoto=el('choose-photo');
    const photoStatus=el('photo-status');
    const photoActions=el('photo-actions');
    const status=el('recognition-status');
    const repeatHint=el('photo-repeat-hint');
    const preview=el<HTMLImageElement>('photo-preview');
    const previewButton=el<HTMLButtonElement>('preview-photo');
    let foodImage:File|null=null;
    let imageRevision=0;
    const fingerprints = new WeakMap<File, Promise<string|undefined>>();
    function fingerprint(file:File):Promise<string|undefined>{
      let key = fingerprints.get(file);
      if (!key) {
        // 無法取得雜湊時略過提醒，辨識仍可照常送出。
        key = photoKey(file).catch(() => undefined);
        fingerprints.set(file, key);
      }
      return key;
    }
    function refreshRepeatHint(file:File|null|undefined):void{
      repeatHint.hidden = true;
      if (!file?.size || file.size > maxImageBytes) return;
      const revision = imageRevision;
      void fingerprint(file).then(key => {
        if (active(n) && revision === imageRevision && key) {
          repeatHint.hidden = !recognizedPhotos.has(key);
        }
      });
    }
    function clearPreview(){
      preview.hidden=true;
      preview.removeAttribute('src');
      previewButton.textContent='預覽照片';
      previewButton.setAttribute('aria-expanded','false');
    }
    previewButton.onclick=()=>{
      if(!preview.hidden){clearPreview();return;}
      if(!foodImage)return;
      const file=foodImage;
      const revision=imageRevision;
      const reader=new FileReader();
      // 使用者主動開啟才在瀏覽器載入預覽，移除或切換後不回填舊圖。
      reader.onload=()=>{
        if(!active(n)||revision!==imageRevision||foodImage!==file||typeof reader.result!=='string')return;
        preview.src=reader.result;
        preview.hidden=false;
        previewButton.textContent='隱藏預覽';
        previewButton.setAttribute('aria-expanded','true');
      };
      reader.readAsDataURL(file);
    };
    function replaceFoodImage(file:File){
      const error=form.querySelector<HTMLElement>('[data-error]')!;
      try{validateImage(file);}catch(e){error.textContent=errorText(e);return;}
      error.textContent='';
      foodImage=file;
      clearPreview();
      ++imageRevision;
      consent.checked=false;
      status.textContent='';
      photoStatus.hidden=false;
      photoActions.hidden=false;
      refreshRepeatHint(file);
    }
    el('remove-photo').onclick=()=>{
      // 清除兩個來源與辨識狀態，已在辨識的舊圖片不再回填。
      ++imageRevision;
      foodImage=null;
      clearPreview();
      fileInput.value='';
      camera.value='';
      consent.checked=false;
      status.textContent='';
      photoStatus.hidden=true;
      photoActions.hidden=true;
      refreshRepeatHint(null);
      form.querySelector<HTMLElement>('[data-error]')!.textContent='';
      choosePhoto.focus();
    };
    choosePhoto.onclick=()=>fileInput.click();
    fileInput.onchange=()=>{
      const file=fileInput.files?.[0];
      if(modeSelect.value==='food'&&file)replaceFoodImage(file);
      else if(modeSelect.value==='receipt'){
        ++imageRevision;consent.checked=false;status.textContent='';
        refreshRepeatHint(file);
      }
    };
    el('take-photo').onclick=()=>{
      camera.value='';
      camera.click();
    };
    camera.onchange=()=>{
      const file=camera.files?.[0];
      if(modeSelect.value==='food'&&file){
        replaceFoodImage(file);
        if(foodImage===file)fileInput.value='';
      }
    };
    modeSelect.onchange=()=>{
      ++imageRevision;consent.checked=false;status.textContent='';clearPreview();
      const food=modeSelect.value==='food';
      el('food-camera').hidden=!food;
      el('native-file-label').hidden=food;
      fileInput.required=!food;
      if(food&&!foodImage&&fileInput.files?.[0])replaceFoodImage(fileInput.files[0]);
      else refreshRepeatHint(food ? foodImage : fileInput.files?.[0]);
    };
    function results(){
      const region = el('recognized');
      region.replaceChildren();
      if (!cards.length) return;

      region.innerHTML = '<div class="section-title"><h2>辨識候選</h2><span>共 '+cards.length+' 項</span></div>';
      const grid = document.createElement('div');
      grid.className = 'grid';
      region.append(grid);
      for (const draft of cards) {
        const card = document.createElement('article');
        card.className = 'card';
        card.innerHTML = '<h3>食材名稱：' + shown(draft.name) + '</h3>' +
          '<p>購買日期：' + shown(draft.purchaseDate) + '</p>' +
          '<p>食材分類：' + shown(draft.category) + '</p>' +
          '<p>有效日期：' + shown(draft.expiry_date) + '</p>';

        const confirm = document.createElement('button');
        confirm.type = 'button';
        confirm.textContent = '核對後入庫';
        confirm.onclick = () => {
          choose({...draft, onSaved: () => removeCard(draft)});
          go(5);
        };
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.textContent = '移除';
        remove.setAttribute('aria-label', '移除' + draft.name);
        remove.onclick = () => { removeCard(draft); results(); };
        card.append(confirm, remove);
        grid.append(card);
      }
    }

    results();
    bindForm('recognize-form', async (formData, alive) => {
      const {mode, data, file} = recognitionForm(formData, foodImage);
      const revision = imageRevision;
      const current = () => alive() && revision === imageRevision && mode === modeSelect.value;
      status.textContent = '辨識中，請稍候…';

      try {
        const next = await api<Recognition>('member', '/ingredients/recognize?mode=' + mode, {method:'POST',data});
        if (!alive()) return;

        // 逐項保留回覆順序及證據，依辨識完成順序追加，包含同圖或同名項目。
        const drafts = next.items.map((item, index) => {
          const suggestions = next.category_suggestions?.[index];
          const category = suggestedCategoryNames(item.name,item.name,item.category,suggestions).join('、') || null;
          const choices = [item.name, ...item.alternatives].filter((name): name is string => Boolean(name));
          return {...item, name:item.name || '', category, choices, suggestions, purchaseDate:next.purchase_date};
        }).filter(draft => draft.name.trim());
        cards.push(...drafts);
        if (drafts.length) results();
        if (current()) {
          status.textContent = drafts.length ? '' : emptyRecognitionMessage;
        }
        void fingerprint(file).then(key => {
          if (alive() && key) {
            recognizedPhotos.add(key);
            refreshRepeatHint(modeSelect.value === 'food' ? foodImage : fileInput.files?.[0]);
          }
        });
        // 只開啟這次送出的單張照片結果。既有待確認卡片仍可從清單逐一核對。
        if(current()&&drafts.length){
          await openPhotoIntake(context,current,drafts,saved=>{
            for(const draft of saved)removeCard(draft);
            if(active(n))results();
          });
        }
      } catch (error) {
        if (!current()) return;
        status.textContent = '';
        throw error;
      }
    });
  }
  return {show,reset};
}
