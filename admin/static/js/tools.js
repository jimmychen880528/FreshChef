let adminTools=[], toolBusy=false;
function drawAdminTools(){$('toolList').innerHTML=adminTools.map((t,i)=>`<div class="card"><h3>${esc(t)}</h3><button onclick="renameAdminTool(${i})">更名</button> <button class="danger" onclick="deleteAdminTool(${i})">刪除</button></div>`).join('');}
async function loadAdminTools(){try{adminTools=(await adminRequest('tool-catalog')).tools;drawAdminTools();$('toolStatus').textContent='共 '+adminTools.length+' 項';}catch(e){$('toolStatus').textContent=e.message;}}
async function commitTools(next){if(toolBusy)return;toolBusy=true;try{adminTools=(await adminRequest('tool-catalog','PUT',{tools:next})).tools;drawAdminTools();$('toolStatus').textContent='已儲存';}catch(e){$('toolStatus').textContent=e.message;}finally{toolBusy=false;}}
function validTool(t,i=-1){return t&&t.length<=40&&!adminTools.some((x,j)=>j!==i&&x===t);}
$('toolForm').onsubmit=e=>{e.preventDefault();const t=$('toolName').value.trim();if(!validTool(t))return $('toolStatus').textContent='名稱不可空白或重複';commitTools([...adminTools,t]);$('toolName').value='';};
function renameAdminTool(i){const t=prompt('新廚具名稱（更名後需重新勾選）',adminTools[i])?.trim();if(validTool(t,i))commitTools(adminTools.map((x,j)=>j===i?t:x));}
function deleteAdminTool(i){if(confirm('確定刪除 '+adminTools[i]+'？'))commitTools(adminTools.filter((x,j)=>j!==i));}
