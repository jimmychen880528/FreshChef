/** 共用插圖索引。名稱共用只套用於圖片，個別資產可逐步更換。 */
import {ingredientArtMap} from './ingredient-art-map';

const mapped=new Map(Object.entries(ingredientArtMap.names));
// 保留原先已確認的手動輸入別名。正式辨識名稱以映射表為準。
const editorAliases=new Map([['胡蘿蔔','紅蘿蔔']]);
const defaults=new Map(Object.entries(ingredientArtMap.categoryDefaults));
const folder='/assets/ingredients/';

export function ingredientArtSources(name:string,category?:string|null):string[]{
  const key=name.normalize('NFKC').trim().toLowerCase();
  const names=[mapped.get(key),mapped.get(editorAliases.get(key)??''),defaults.get(category??''),ingredientArtMap.fallback];
  return [...new Set(names.filter(Boolean))].map(image=>folder+image+'.webp');
}

export function setIngredientArt(image:HTMLImageElement,name:string,category?:string|null):void{
  const sources=ingredientArtSources(name,category);
  let index=0;
  image.hidden=false;
  image.onerror=()=>{
    index++;
    if(index<sources.length)image.src=sources[index];
    else{image.onerror=null;image.hidden=true;}
  };
  image.src=sources[0];
}
