const configuredOrigin = import.meta.env?.VITE_API_ORIGIN || '';
export const apiOrigin = configuredOrigin ? (() => {
  const u = new URL(configuredOrigin);
  if (u.protocol !== 'https:' || u.origin !== configuredOrigin) throw new Error('VITE_API_ORIGIN 必須為 HTTPS origin');
  return u.origin;
})() : '';
export type Role = 'member' | 'admin';
export interface Token { access_token: string; token_type: 'Bearer'; expires_in: number; }
export interface User { id: number; email: string; display_name: string; avatar_url: string | null; }
export interface Member { id: number; name: string; email: string; created_at: string; last_login: string | null; }
export interface Audit { id: number; actor: string; action: string; result: string; detail: string; created_at: string; }
const key = (role: Role): string => 'freshchef-modern.' + role + '.token';
export function token(role: Role): string | null { return sessionStorage.getItem(key(role)); }
export function setToken(role: Role, value: string | null): void {
  if (value) sessionStorage.setItem(key(role), value); else sessionStorage.removeItem(key(role));
}
const unauthorizedHandlers: Partial<Record<Role, () => void>> = {};
export function onUnauthorized(role: Role, fn: () => void): void { unauthorizedHandlers[role] = fn; }
export class ApiError extends Error {
  constructor(message: string, public readonly status: number, public readonly requestId?: string) { super(message); }
}
interface Options { method?: 'GET'|'POST'|'PATCH'|'PUT'|'DELETE'; data?: object | FormData; auth?: boolean; }
type Envelope<T> = {success: true; data: T} | {success: false; error: {code: string; message: string}};
export async function api<T>(role: Role, path: string, options: Options = {}): Promise<T> {
  if (!path.startsWith('/') || path.startsWith('//') || (role === 'admin') !== path.startsWith('/admin/')) {
    throw new Error('API 路徑與身分不相符');
  }
  const current = options.auth === false ? null : token(role);
  const headers = new Headers({Accept:'application/json'});
  if (current) headers.set('Authorization', 'Bearer '+current);
  let body: BodyInit | undefined;
  if (options.data instanceof FormData) body = options.data;
  else if (options.data !== undefined) { headers.set('Content-Type','application/json'); body = JSON.stringify(options.data); }
  let response: Response;
  try { response = await fetch(apiOrigin+'/api/v1'+path, {method: options.method ?? 'GET', headers, body, cache:'no-store'}); }
  catch { throw new ApiError('無法連線 FastAPI，請確認後端服務與 CORS 設定。',0); }
  let result: Envelope<T> | null = null;
  try { result = await response.json() as Envelope<T>; } catch { /* 格式異常，統一處理 */ }
  if ((response.status===401 || response.status===403) && current && current===token(role)) { setToken(role,null); unauthorizedHandlers[role]?.(); }
  if (!response.ok || !result?.success) {
    const id=response.headers.get('x-request-id');
    throw new ApiError(result && !result.success ? result.error.message : 'API 回應異常', response.status, id && /^[a-f0-9]{32}$/.test(id) ? id : undefined);
  }
  return result.data;
}
