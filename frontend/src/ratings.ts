/** 五星元件：點擊即存入會員資料庫；失敗不改顯示，可重試。 */
import {api,token} from './api';
import {escape as E,errorText} from './common';
export interface Rated {preference_key?:string;rating?:number|null}
export interface RatingResult extends Rated {preference_key:string;rating:number;recipe_id:number}
export function ratingWidget(r:Rated,path:string):string {
  const stars=r.rating??0;
  return '<div class="recipe-rating" data-rating-key="'+E(r.preference_key??'')+'" data-rating-path="'+E(path)+'">'+
    '<div class="rating-label">我的評價 <span data-rating-label>'+E(stars?stars+' / 5 星':'尚未評價')+'</span></div>'+
    '<div class="rating-stars" role="group" aria-label="料理五星評價">'+Array.from({length:5},(_,i)=>{
      const v=i+1;
      return '<button type="button" data-star="'+v+'" class="rating-star'+(v<=stars?' filled':'')+'" aria-label="評為 '+v+' 星" aria-pressed="'+(v===stars)+'">'+(v<=stars?'★':'☆')+'</button>';
    }).join('')+'</div><small data-rating-status role="status">點擊星星即可儲存，可隨時修改</small></div>';
}
export function updateRating(r:Rated, out:RatingResult):void{
  if(r.preference_key===out.preference_key)r.rating=out.rating;
}
export function installRatingControls(root:HTMLElement,toast:(s:string)=>void){
  const pending=new Set<string>();
  root.addEventListener('click',async e=>{
    if(!(e.target instanceof Element))return;
    const b=e.target.closest<HTMLButtonElement>('button[data-star]');
    const widget=b?.closest<HTMLElement>('[data-rating-path]');
    if(!b||!widget||!root.contains(widget))return;
    const path=widget.dataset.ratingPath,key=widget.dataset.ratingKey||path,stars=Number(b.dataset.star),t=token('member');
    if(!path||!key||!t||!Number.isInteger(stars)||stars<1||stars>5||pending.has(t+key))return;
    const lock=t+key;
    pending.add(lock);
    const matches=()=>Array.from(root.querySelectorAll<HTMLElement>('[data-rating-path]')).filter(x=>
      x.dataset.ratingKey===widget.dataset.ratingKey&&!!widget.dataset.ratingKey||x===widget);
    const status=(x:HTMLElement,msg:string)=>{const node=x.querySelector<HTMLElement>('[data-rating-status]');if(node)node.textContent=msg;};
    for(const x of matches()){x.querySelectorAll('button').forEach(b=>b.disabled=true);status(x,'儲存中…');}
    try{
      const out=await api<RatingResult>('member',path,{method:'PUT',data:{stars}});
      if(token('member')!==t)return;
      const widgets=Array.from(root.querySelectorAll<HTMLElement>('[data-rating-path]')).filter(x=>x===widget||x.dataset.ratingKey===out.preference_key);
      for(const x of widgets){
        x.dataset.ratingKey=out.preference_key;
        x.querySelectorAll<HTMLButtonElement>('button[data-star]').forEach(btn=>{
          const v=Number(btn.dataset.star);btn.classList.toggle('filled',v<=out.rating);
          btn.textContent=v<=out.rating?'★':'☆';btn.setAttribute('aria-pressed',String(v===out.rating));btn.disabled=false;
        });
        const label=x.querySelector<HTMLElement>('[data-rating-label]');if(label)label.textContent=out.rating+' / 5 星';
        status(x,'已儲存 · 可再次點擊修改');
      }
      root.dispatchEvent(new CustomEvent<RatingResult>('recipe-rating-saved',{detail:out}));
      toast('已儲存 '+out.rating+' 星，料理已加入日記');
    }catch(error){
      if(token('member')===t)for(const x of matches())status(x,'儲存失敗：'+errorText(error)+'，請重試');
    }finally{
      pending.delete(lock);
      if(token('member')===t)for(const x of matches())x.querySelectorAll('button').forEach(b=>b.disabled=false);
    }
  });
}
