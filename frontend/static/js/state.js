// FreshChef AI — state.js
const $ = id => document.getElementById(id), esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); const date = n => { let d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }, days = x => Math.round((Date.parse(x.exp) - Date.parse(date(0))) / 86400000); const types = { '茄子': ['長茄', '圓茄', '白茄'], '雞蛋': ['雞蛋'], '番茄': ['牛番茄', '小番茄'], '豆腐': ['板豆腐', '嫩豆腐'], '雞肉': ['雞胸肉', '雞腿肉'], '其他': ['其他'] }, icons = { '茄子': '🍆', '雞蛋': '🥚', '番茄': '🍅', '豆腐': '◻️', '雞肉': '🍗', '其他': '🥬' }, tools = ['炒鍋', '電鍋', '氣炸鍋', '烤箱', '微波爐', '平底鍋', '湯鍋']; let uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 7); function fresh() { return { people: 2, members: [], tools: ['炒鍋', '電鍋', '平底鍋'], shop: [], food: [['茄子', '長茄', 1], ['茄子', '白茄', 4], ['雞蛋', '雞蛋', 8], ['番茄', '牛番茄', 2], ['豆腐', '板豆腐', 0], ['雞肉', '雞胸肉', -1]].map(([cat, name, d]) => ({ id: uid(), cat, name, stock_status: 'remaining', storage: 'refrigerated', buy: date(-3), exp: date(d), open: '' })) } } let s = fresh();
let page = 0, limit = 3, filter = '', sort = 'exp', only = false, focus = '', expiredOnly = false;
const names = ['首頁', '我的食材', '保鮮提醒', '智慧料理', '我的廚具', '', '家庭設定'];
const navIcons = ['🏡', '🥬', '🔔', '🍳', '🍲', '🛒', '⚙️'];
let account = null;


function migrateState(state){state.food=(state.food||[]).map(({q,unit,...x})=>({...x,storage: Object.hasOwn(storageLabels,x.storage)?x.storage:'',stock_status:['remaining','depleted'].includes(x.stock_status)?x.stock_status:(q!==undefined&&Number(q)<=0?'depleted':'remaining')}));return state;}
const hasFood=x=>x.stock_status==='remaining';
let stockFilter='remaining', difficulty='all';
const difficultyLabels={easy:'簡單',medium:'中等',hard:'困難'};

const storageLabels={refrigerated:'冷藏',frozen:'冷凍',room_temperature:'常溫'}; let storageFilter='';
