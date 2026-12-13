/** 比價以千分位數量、分為單位計算，避免浮點數造成多買一包。 */
export interface PriceOffer {
  store:string;product_name:string;price:number;currency:string;package_quantity:number;unit:string;
  source_type:'demo'|'verified';source_url:string|null;observed_at:string|null;availability:'in_stock'|'out_of_stock'|'unknown';
}
export const marketStores=['全聯','家樂福','愛買','大全聯','好市多'] as const;
export function scaled(v:unknown,places:number):bigint {
  const s=String(v).trim();
  if(!/^\d+(?:\.\d+)?$/.test(s)||s.length>40)throw Error('請輸入有效正數');
  const [a,b='']=s.split('.');
  if(b.replace(/0+$/,'').length>places)throw Error('數量精度不符');
  const factor=10n**BigInt(places),n=BigInt(a)*factor+BigInt(b.slice(0,places).padEnd(places,'0'));
  if(n<=0n||n>999999n*factor)throw Error('數值必須大於 0 且不超過 999999');
  return n;
}
export function quantity(v:unknown){return Number(scaled(v,3))/1000;}
export function cleanText(v:unknown,max:number){const s=String(v??'').trim();if(!s||Array.from(s).length>max||s.includes('\0'))throw Error('文字欄位長度不合法');return s;}
export function priceQuery(keyword='',store=''){
  const q=new URLSearchParams();
  if(keyword.trim())q.set('keyword',cleanText(keyword,80));
  if(store){if(!marketStores.some(s=>s===store))throw Error('賣場不合法');q.set('store',store);}
  return '/shopping/prices'+(q.size?'?'+q.toString():'');
}
export function quoteMath(o:PriceOffer,need:unknown){
  const n=scaled(need,3),p=scaled(o.package_quantity,3),c=scaled(o.price,2);
  const packs=(n+p-1n)/p;
  return {offer:o,packs,totalCents:packs*c,unitPrice:Number(c)*10/Number(p)};
}
export function quotesFor(offers:PriceOffer[],name:string,unit:string,need:unknown,source:PriceOffer['source_type']){
  return offers.filter(o=>o.product_name===name&&o.unit===unit&&o.currency==='TWD'&&o.source_type===source&&o.availability!=='out_of_stock')
    .map(o=>quoteMath(o,need)).sort((a,b)=>a.totalCents<b.totalCents?-1:a.totalCents>b.totalCents?1:a.unitPrice-b.unitPrice||a.offer.store.localeCompare(b.offer.store));
}
export function totalText(c:bigint){return (c/100n).toLocaleString('zh-TW')+'.'+String(c%100n).padStart(2,'0');}
export function safeSource(v:unknown){if(typeof v!=='string')return null;try{const u=new URL(v);return (u.protocol==='https:'||u.protocol==='http:')&&!u.username&&!u.password?u.href:null;}catch{return null;}}
export const productPage=(name:string)=>'14/'+encodeURIComponent(name);
