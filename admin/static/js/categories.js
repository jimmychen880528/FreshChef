// 類別主檔：展示模式共用 localStorage；正式模式改由管理 API 提供。
const categoryKey = 'freshchef-category-master-v1';
const defaultCategories = ['茄子','雞蛋','番茄','豆腐','雞肉','蔬菜','水果','肉類','海鮮','主食','乾貨','其他'];
function readCategories(){try{const a=JSON.parse(localStorage.getItem(categoryKey));return Array.isArray(a)&&a.length?a:defaultCategories.slice();}catch{return defaultCategories.slice();}}
let categories=readCategories();
function categoryOptions(selected, includeHistorical=false){const list=[...categories];if(includeHistorical && typeof s!=='undefined') for(const x of s.food) if(!list.includes(x.cat))list.push(x.cat);return (!includeHistorical&&!list.includes(selected)?'<option value="" selected disabled>請重新選擇類別</option>':'')+list.map(t=>`<option value="${esc(t)}" ${selected===t?'selected':''}>${esc(t)}</option>`).join('');}

const CATEGORY_API = 'http://127.0.0.1:5000/api/v1/categories';
async function refreshCategories(){const r=await fetch(CATEGORY_API);if(!r.ok)throw Error('HTTP '+r.status);categories=(await r.json()).categories;return categories;}
