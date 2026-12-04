// FreshChef AI — api.js
// 正式 API 串接入口：預設不呼叫未提供的後端。
async function api(path, method = 'GET', data) {
  const response = await fetch('http://127.0.0.1:5000/api/v1/' + path, {method, headers:{'Content-Type':'application/json'}, ...(data === undefined ? {} : {body:JSON.stringify(data)})});
  if (!response.ok) throw new Error((await response.json()).error || 'HTTP '+response.status);
  return response.status === 204 ? null : response.json();
}
// TODO: 與後端確認 session、CSRF、家庭權限及各模組 API；不可用 email 當授權。
function scopeKey(){return account ? 'freshchef-demo-user-' + account : 'freshchef-scrapbook-v1';}
function save(){try{localStorage.setItem(scopeKey(),JSON.stringify(s));}catch(e){msg('本機儲存失敗');}render();}
function loadState(){try{s=migrateState(JSON.parse(localStorage.getItem(scopeKey()))||fresh());}catch(e){s=fresh();}render();}

