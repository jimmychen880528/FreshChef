/** 運行狀態：管理者獨有。資料從 API 真實程序統計讀取，無展示假數值。 */
import {api} from './api';
import {el,escape as E,errorBlock,errorText} from './common';

interface Event {
  at:string; method:string; route:string; status:number; duration_ms:number;
  request_id:string; stream_failed:boolean;
}
interface Status {
  scope:'single_process'; uptime_seconds:number;
  database:{status:string; age_seconds:number|null};
  requests:{total:number; status_classes:Record<string,number>; stream_failed:number;
    average_ms:number|null; p95_ms:number|null; p95_sample_size:number};
  recent:Event[];
  services:Record<string,{ok:number;unavailable:number;failed:number;last_outcome:string|null;last_at:string|null}>;
  configuration:Record<string,string>;
}
const name:Record<string,string>={ai_text:'AI 文字模型',ai_vision:'AI 影像模型',smtp:'SMTP 郵件'};
const configLabel:Record<string,string>={configured:'設定通過（未連線測試）',disabled:'已停用',invalid:'未設定或設定不合法'};
const outcomeLabel:Record<string,string>={ok:'成功',unavailable:'不可用',failed:'異常'};
const dbLabel:Record<string,string>={ready:'連線與 migration 檢查通過',unavailable:'不可用',schema_mismatch:'Migration 不符',checking:'檢查中'};
const millis=(v:number|null)=>v===null?'尚無樣本':E(v)+' ms';
const when=(v:string|null)=>v?E(new Date(v).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'})):'尚無紀錄';
const heading='<div class="heading"><h1>系統運行狀態</h1><p class="muted">目前 API 程序的監控資料 · 重新啟動會歸零</p></div>';
function metric(title:string,value:string,detail:string){
  return '<section class="card ops-metric"><p class="muted">'+E(title)+'</p><strong>'+value+'</strong><small>'+E(detail)+'</small></section>';
}
export function createAdminStatus(ctx:{root:HTMLElement;active:(n:number)=>boolean;go:(page:string)=>void}){
  return {async show(n:number){
    ctx.root.innerHTML=heading+'<p role="status">讀取系統狀態中…</p>';
    try {
      const s=await api<Status>('admin','/admin/system-status');
      if(!ctx.active(n))return;
      const count=s.requests.status_classes;
      const services=Object.entries(s.services).map(([key,v])=>'<tr><td>'+E(name[key]??key)+'</td><td>'+E(configLabel[s.configuration[key]]??'未知')+'</td><td>'+E(v.ok)+'</td><td>'+E(v.unavailable+v.failed)+'</td><td>'+E(v.last_outcome?outcomeLabel[v.last_outcome]??'未知':'尚未呼叫')+'</td><td>'+when(v.last_at)+'</td></tr>').join('');
      const recent=s.recent.map(v=>'<tr><td>'+when(v.at)+'</td><td>'+E(v.method)+'</td><td class="ops-route">'+E(v.route)+'</td><td>'+E(v.status===0?'未回應':v.status)+(v.stream_failed?'（串流中斷）':'')+'</td><td>'+millis(v.duration_ms)+'</td><td><code class="ops-id">'+E(v.request_id)+'</code></td></tr>').join('');
      ctx.root.innerHTML=heading+
        '<div class="bar"><span class="muted">更新於 '+when(new Date().toISOString())+'</span><button id="ops-refresh" type="button">重新整理</button></div>'+
        '<div class="ops-grid">'+metric('PostgreSQL',E(dbLabel[s.database.status]??'未知'),'僅連線與 migration；非完整資料驗收')+
        metric('運行時間',E(s.uptime_seconds)+' 秒','單一 Uvicorn 程序')+
        metric('請求總數',E(s.requests.total),'不含健康檢查與本監控頁')+
        metric('5xx 錯誤',E(count['5xx']??0),'串流中斷另計 '+s.requests.stream_failed+' 次')+
        metric('平均回應時間',millis(s.requests.average_ms),'程序啟動後累計')+
        metric('P95 回應時間',millis(s.requests.p95_ms),'最近 '+s.requests.p95_sample_size+' 筆樣本')+'</div>'+
        '<section class="card"><h2>HTTP 狀態分布</h2><div class="bar ops-status-counts">'+Object.entries(count).map(([k,v])=>'<span><strong>'+E(k==='other'?'其他／未回應':k)+'</strong> '+E(v)+'</span>').join('')+'</div></section>'+
        '<section class="card"><h2>外部服務</h2><p class="muted">本機設定檢查不會主動呼叫 AI 或寄信。次數為此程序實際服務嘗試，成功不代表輸出正確。</p><div class="admin-table-wrap"><table class="admin-table"><thead><tr><th scope="col">服務</th><th scope="col">設定</th><th scope="col">成功</th><th scope="col">不可用／失敗</th><th scope="col">最近結果</th><th scope="col">時間（台北）</th></tr></thead><tbody>'+services+'</tbody></table></div></section>'+
        '<section class="card"><h2>最近請求（最多 20 筆）</h2><p class="muted">僅保留路由範本、狀態、時間、耗時、請求編號；不顯示帳號、密碼或原始網址。</p>'+
        (recent?'<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th scope="col">時間（台北）</th><th scope="col">方法</th><th scope="col">路由範本</th><th scope="col">狀態</th><th scope="col">耗時</th><th scope="col">請求編號</th></tr></thead><tbody>'+recent+'</tbody></table></div>':'<p>尚無請求紀錄。</p>')+'</section>';
      el('ops-refresh').onclick=()=>ctx.go('status');
    }catch(e){
      if(!ctx.active(n))return;
      ctx.root.innerHTML=heading+'<div class="card">'+errorBlock+'<button id="ops-refresh" type="button">重新讀取</button></div>';
      ctx.root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);
      el('ops-refresh').onclick=()=>ctx.go('status');
    }
  }};
}
