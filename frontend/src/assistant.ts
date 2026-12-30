/** 全站助手：右下角聊天框，只查詢和帶路。對話只放記憶體，登出就清空；所有後端文字一律用 textContent 顯示。 */
import './assistant.css';
import {api} from './api';
import {errorText} from './common';
import {asksMore,chatPayload,CHAT_MAX,morePayload,nextShown,pushHistory,SETTINGS_SAID,type ChatReply} from './recipes';
import type {FamilySettings} from './household';

export interface AssistantReply {
  tool:string;text:string;
  items:{title:string;detail:string;page?:string}[];
  links:{label:string;page:string}[];
  handoff:null|'recipes';answered_by:'rule'|'ai';
  /** true：規則聽不懂，要先問使用者同不同意送 AI；這時 text 是「可以問什麼」。 */
  needs_consent?:boolean;
}
export const ASK_MAX=300,ASK_HISTORY=5;
const EXAMPLES=['有哪些快過期的食材？','還有什麼沒買？','這週吃什麼？','怎麼設定家人的過敏？'];
/** 站內頁面代號（# 後面的字串）；含其他字元的一律不做成連結。 */
export function safePage(page:unknown):string|null{return typeof page==='string'&&/^[0-9a-zA-Z/%._-]+$/.test(page)?page:null;}
/** Enter 送出；Shift+Enter 換行；中文輸入法選字時的 Enter 不送出（229 是部分瀏覽器選字中的代碼）。 */
export function sendsOnEnter(e:Pick<KeyboardEvent,'key'|'shiftKey'|'isComposing'|'keyCode'>):boolean{return e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229;}
/** 找食譜的設定，和「智慧料理推薦」頁剛打開時的預設值相同；呼叫前必須已取得同意。 */
export function recipeForm(servings:number,count:number,owned:number[]):FormData{
  const f=new FormData();
  f.set('servings',String(servings));f.set('count',String(count));f.set('difficulty','all');
  for(const id of owned)f.append('kitchenware_ids',String(id));
  for(const k of ['exclude_dislikes','allow_missing','prioritize_expiring','consent'])f.set(k,'on');
  return f;
}
type ChatRequest=ReturnType<typeof chatPayload>;

function make<K extends keyof HTMLElementTagNameMap>(tag:K,cls='',text=''):HTMLElementTagNameMap[K]{
  const node=document.createElement(tag);if(cls)node.className=cls;if(text)node.textContent=text;return node;
}
function makeButton(text:string,run:()=>void,cls=''):HTMLButtonElement{
  const b=make('button',cls,text);b.type='button';b.onclick=run;return b;
}

export function createAssistant(){
  const launcher=makeButton('💬',()=>open(),'assistant-launcher primary');
  launcher.setAttribute('aria-label','開啟小幫手');launcher.setAttribute('aria-controls','assistant-panel');launcher.setAttribute('aria-expanded','false');
  const panel=make('section','assistant-panel');panel.id='assistant-panel';
  panel.setAttribute('role','dialog');panel.setAttribute('aria-labelledby','assistant-title');
  const head=make('div','assistant-head'),title=make('h2','','小幫手');title.id='assistant-title';
  const closeButton=makeButton('✕',()=>close());closeButton.setAttribute('aria-label','關閉小幫手');
  head.append(title,closeButton);
  const log=make('div','assistant-log');log.setAttribute('role','log');log.setAttribute('aria-live','polite');log.setAttribute('aria-label','對話內容');log.tabIndex=0;
  const form=make('form','assistant-form'),box=make('textarea');
  box.rows=2;box.maxLength=ASK_MAX;box.placeholder='問我網站的任何事';box.setAttribute('aria-label','輸入問題');
  const sendButton=make('button','primary','送出');sendButton.type='submit';
  form.append(box,sendButton);panel.append(head,log,form);
  launcher.hidden=panel.hidden=true;
  document.body.append(launcher,panel);

  // round：登出就加一，晚到的回應對不上就丟掉。
  let round=0,busy=false,history:string[]=[];
  // 聽不懂時送不送 AI：null＝還沒問過；選過就記到登出。
  let aiChoice:null|'yes'|'no'=null;
  let consented=false,recipeHistory:string[]=[],diets:string[]=[],last:ChatRequest|null=null,shown:string[]=[],amounts:{servings?:number;count?:number}={};

  function open(){launcher.hidden=true;panel.hidden=false;launcher.setAttribute('aria-expanded','true');box.focus();}
  function close(){panel.hidden=true;launcher.hidden=false;launcher.setAttribute('aria-expanded','false');launcher.focus();}
  function setBusy(on:boolean){busy=on;sendButton.disabled=on;}
  function bubble(who:'user'|'bot',text=''):HTMLElement{
    const node=make('div','bubble '+who);if(text)node.append(make('p','',text));return node;
  }
  /** 加到最後，並捲到這一則的開頭。 */
  function add(node:HTMLElement){log.append(node);log.scrollTop+=node.getBoundingClientRect().top-log.getBoundingClientRect().top-8;}
  function pageLink(page:string,label:string,cls=''):HTMLAnchorElement{
    const a=make('a',cls,label);a.href='#'+page;
    a.onclick=()=>{if(matchMedia('(max-width:560px)').matches)close();};
    return a;
  }
  /** 送出中顯示等待；失敗顯示原因與重試；登出後不管成功失敗都不顯示。work 可回傳做完後的下一步（重試成功也會接著做）。 */
  async function run(waiting:string,work:(alive:()=>boolean)=>Promise<void|(()=>void)>){
    if(busy)return;
    const mine=round,alive=()=>mine===round,wait=bubble('bot',waiting);wait.classList.add('muted');
    setBusy(true);add(wait);
    let next:void|(()=>void)=undefined;
    try{next=await work(alive);}
    catch(e){
      if(!alive())return;
      const failed=bubble('bot');failed.append(make('p','error',errorText(e)));
      const retry=makeButton('重試',()=>{if(busy)return;failed.remove();void run(waiting,work);});retry.dataset.once='';
      failed.append(retry);add(failed);
    }finally{wait.remove();if(alive())setBusy(false);}
    if(alive())next?.();
  }

  async function ask(message:string){
    if(busy)return;
    // 上一輪沒按的「重試」「同意」收起來，避免之後按到舊的。
    log.querySelectorAll('[data-once]').forEach(x=>x.remove());
    add(bubble('user',message));
    await request(message,history,aiChoice==='yes');
  }
  /** before：這句話之前的對話；同意後重送同一句時沿用，history 才不會重複加入同一句。 */
  function request(message:string,before:string[],allowAi:boolean):Promise<void>{
    return run('查詢中…',async alive=>{
      const out=await api<AssistantReply>('member','/assistant/ask',{method:'POST',data:{message,history:before,allow_ai:allowAi}});
      if(!alive())return;
      history=[...before,message].slice(-ASK_HISTORY);
      const useAi=()=>{if(busy)return;aiChoice='yes';log.querySelectorAll('[data-once]').forEach(x=>x.remove());box.focus();void request(message,before,true);};
      if(out.needs_consent&&!allowAi){
        if(aiChoice==='no')add(declined(out,useAi));else askAi(out,useAi);
        return;
      }
      const node=answer(out);if(node.childElementCount)add(node);
      if(out.handoff==='recipes')return ()=>startRecipes(message);
    });
  }
  /** 聽不懂時先問要不要送 AI；和找食譜的同意分開記，因為送出的資料不同。 */
  function askAi(out:AssistantReply,useAi:()=>void){
    const node=bubble('bot','這句我聽不懂。要送給 AI 判斷嗎？會送出這句話和你先前最多 5 句話（可能送到 Google Gemini）；查到的資料不會送出。'),bar=make('div','bar');node.dataset.once='';
    bar.append(makeButton('同意並送出',useAi,'primary'),makeButton('不要送出',()=>{if(busy)return;aiChoice='no';node.remove();box.focus();add(declined(out,useAi));}));
    node.append(bar);add(node);
  }
  /** 選過「不要送出」：直接顯示可以問什麼，並留一個改變主意的按鈕。 */
  function declined(out:AssistantReply,useAi:()=>void):HTMLElement{
    const node=answer(out),bar=make('div','bar');bar.dataset.once='';
    bar.append(makeButton('改用 AI 判斷',useAi));node.append(bar);return node;
  }
  function answer(out:AssistantReply):HTMLElement{
    const node=bubble('bot',out.text);
    if(Array.isArray(out.items)&&out.items.length){
      const list=make('ul','assistant-items');
      for(const x of out.items){
        const li=make('li'),page=safePage(x.page);
        li.append(page?pageLink(page,x.title):make('strong','',x.title));
        if(x.detail)li.append(make('span','muted',x.detail));
        list.append(li);
      }
      node.append(list);
    }
    const links=(Array.isArray(out.links)?out.links:[]).flatMap(x=>{const page=safePage(x.page);return page?[pageLink(page,x.label,'action')]:[];});
    if(links.length){const bar=make('div','bar');bar.append(...links);node.append(bar);}
    return node;
  }

  function startRecipes(message:string){
    if([...message].length>CHAT_MAX){add(bubble('bot','找食譜時一句最多 '+CHAT_MAX+' 個字，請縮短後再問一次。'));return;}
    if(consented){void findRecipes(message);return;}
    // 告知內容與「智慧料理推薦」頁相同；每次登入第一次找食譜時要勾選同意才送出。
    const node=bubble('bot'),label=make('label','check-row'),check=make('input');node.dataset.once='';
    check.type='checkbox';label.append(check,'我確認可傳送上述資料給設定的 AI');
    const go=makeButton('同意並找食譜',()=>{if(busy||!check.checked)return;consented=true;node.remove();box.focus();void findRecipes(message);},'primary');
    go.disabled=true;check.onchange=()=>{go.disabled=!check.checked;};
    node.append(make('p','','找食譜前要先請你確認：食材名稱與剩餘天數、廚具、用餐人數、推薦道數、難度、其他推薦選項（排除忌口、允許缺料、優先用快到期食材、少油少鹽）、候選料理的資料、飲食限制，以及你輸入的文字（包含先前最多 5 句），會傳給設定的 AI 服務（可能是 Google 等外部供應商）；食譜庫不夠時，也會用菜名或食材名稱上網搜尋。不會傳家人姓名或帳密。過敏是用文字比對，可能有漏網之魚，請自行再確認。'),label,go);
    add(node);
  }
  function findRecipes(message:string):Promise<void>{
    return run('AI 思考中…（約 5–10 秒；要上網找時可能要 1 分鐘）',async alive=>{
      const [settings,tools]=await Promise.all([api<FamilySettings>('member','/family/settings'),api<{id:number;owned:boolean}[]>('member','/kitchenware')]);
      if(!alive())return;
      const f=recipeForm(amounts.servings??settings.servings,amounts.count??3,tools.filter(t=>t.owned).map(t=>t.id));
      const again=last!==null&&asksMore(message);
      const data=again&&last?morePayload(f,{...last,diets}):chatPayload(f,message,recipeHistory,diets);
      const out=await api<ChatReply>('member','/recipes/chat',{method:'POST',data:again?{...data,exclude_titles:shown}:data});
      if(!alive())return;
      diets=Array.isArray(out.diets)?out.diets:[];
      const recipes=Array.isArray(out.recipes)?out.recipes:[];
      if(out.understood!==SETTINGS_SAID){
        amounts={...amounts,...out.applied};
        if(!again)recipeHistory=pushHistory(recipeHistory,message);
        last=data;shown=nextShown(again?shown:[],recipes.map(r=>r.title));
      }
      const node=bubble('bot',out.understood?'我理解為：'+out.understood:'');
      if(out.note)node.append(make('p','assistant-note',out.note));
      if(recipes.length){
        const list=make('ul','assistant-items');
        for(const r of recipes){
          const li=make('li'),page=safePage('10/'+r.id);
          li.append(page?pageLink(page,r.title):make('strong','',r.title));
          if(r.reason)li.append(make('span','muted',r.reason));
          list.append(li);
        }
        node.append(list);
      }else if(out.understood!==SETTINGS_SAID)node.append(make('p','','沒有找到符合的食譜，可以換個說法。'));
      add(node);
    });
  }

  function welcome(){
    const node=bubble('bot','你好！可以問我冰箱、採買、食譜，或網站怎麼用。'),bar=make('div','bar');
    bar.append(...EXAMPLES.map(q=>makeButton(q,()=>{void ask(q);})));
    node.append(bar,make('p','muted','聽不懂時，會先問你同不同意，再把這句話和你先前最多 5 句話送給 AI 判斷（可能是 Google Gemini）；查到的資料不會送出。找食譜會另外問你同不同意。'));
    log.replaceChildren(node);
  }
  form.onsubmit=e=>{e.preventDefault();const message=box.value.trim();if(busy||!message)return;box.value='';void ask(message);};
  box.onkeydown=e=>{if(sendsOnEnter(e)){e.preventDefault();form.requestSubmit();}};
  panel.onkeydown=e=>{if(e.key==='Escape'&&!e.isComposing){e.preventDefault();close();}};
  welcome();
  return {
    /** 登入後才顯示按鈕；切換頁面時不動對話。 */
    show(loggedIn:boolean){if(!loggedIn)launcher.hidden=panel.hidden=true;else if(panel.hidden)launcher.hidden=false;},
    /** 登出或登入失效：清空並隱藏，等待中的回應作廢。 */
    reset(){
      round++;setBusy(false);history=[];aiChoice=null;consented=false;recipeHistory=[];diets=[];last=null;shown=[];amounts={};
      box.value='';welcome();launcher.hidden=panel.hidden=true;launcher.setAttribute('aria-expanded','false');
    },
  };
}
