// FreshChef AI — dashboard.js
function render_dashboard(f, soon, expired) {
 let h = "";
h = heading('今天想煮點什麼？', '從冰箱裡的小小食材，開始美好的一餐。') + `<div class="hero"><div><h2>先吃快到期的食材！</h2><p>今天有 ${soon.length} 筆食材需要優先使用。</p><button class="primary" onclick="go(3)">幫我推薦料理</button></div><div class="art">🍅🥬</div></div>` + grid([[f.length, '現有食材', 1], [soon.length, '三天內到期', 2], [expired.length, '已過期', 2], [ownedTools().length, '可用廚具', 4]].map(([n, t, p]) => `<button class="card stat" onclick="${p === 2 ? `goExpiry(${t === '已過期'})` : `go(${p})`}"><div class="num">${n}</div>${t}</button>`)) + '<h3>優先使用</h3>' + grid(soon.sort((a, b) => days(a) - days(b)).map(foodCard))
 return h;
}

