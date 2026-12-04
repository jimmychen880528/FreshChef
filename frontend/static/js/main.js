// FreshChef AI — main.js
function render() { $('nav').innerHTML = names.map((n, i) => n ? `<button class="${page === i ? 'active' : ''}" onclick="go(${i})">${navIcons[i]}　${n}</button>` : '').join(''); let f = s.food.filter(hasFood), soon = f.filter(x => days(x) >= 0 && days(x) <= 3), expired = f.filter(x => days(x) < 0), h = ''; const views = {0:render_dashboard,1:render_inventory,2:render_reminders,3:render_recipes,4:render_tools,6:render_settings}; h = views[page](page===1?s.food:f,soon,expired); $('app').innerHTML = h; }
enterDemo();

async function syncCategories(){try{await refreshCategories();$('apiStatus').textContent='類別 API 已連線';render();}catch(e){$('apiStatus').textContent='類別 API 未連線（暫用預設類別）';}}
syncCategories();window.addEventListener('focus',syncCategories);

syncTools();window.addEventListener('focus',syncTools);
