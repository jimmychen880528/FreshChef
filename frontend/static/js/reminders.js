// FreshChef AI — reminders.js
function render_reminders(f, soon, expired) {
 let h = "";
h = heading('保鮮提醒', '包含已過期食材；效期不代表食品安全保證。') + `<div class="bar">${[1, 3, 5].map(n => `<button class="${limit === n ? 'primary' : ''}" onclick="expiredOnly=false;limit=${n};render()">${n} 天內</button>`).join('')}</div>` + grid(f.filter(x => expiredOnly ? days(x) < 0 : days(x) <= limit).sort((a, b) => days(a) - days(b)).map(foodCard));
 return h;
}

