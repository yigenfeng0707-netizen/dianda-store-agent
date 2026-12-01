import type {
  Brief, BusinessImportResult, BusinessInsight, ChatResponse, Conversation, Correction,
  Health, ImpactEstimate, Knowledge, KnowledgeHealth, Privacy, Store, StoreSummary,
} from './types';
import { getStoreContextSnapshot } from './store-context-core';

function withStoreId(path: string): string {
  const url = new URL(path, 'http://local.invalid');
  if (!url.searchParams.has('store_id')) url.searchParams.set('store_id', getStoreContextSnapshot());
  return `${url.pathname}${url.search}`;
}

const env = import.meta.env as Record<string, string | undefined>;
export const API_BASE = (env.VITE_API_BASE_URL || '').replace(/\/$/, '');
export const STATIC_DEMO_ENABLED = env.VITE_STATIC_DEMO === 'true' || (typeof window !== 'undefined' && window.location.protocol === 'file:');
let demoActive = false;
const ADMIN_TOKEN_KEY = 'dianda-admin-token';
const PUBLIC_PATHS = new Set([
  '/api/health', '/api/store', '/api/stores', '/api/privacy', '/api/chat', '/api/business/template',
]);
const publicAdminToken = env.VITE_ADMIN_TOKEN || '';

export function getAdminToken(): string {
  try { return sessionStorage.getItem(ADMIN_TOKEN_KEY) || publicAdminToken; }
  catch { return publicAdminToken; }
}
export function hasAdminToken(): boolean { return Boolean(getAdminToken()); }
export function setAdminToken(token: string): void {
  const value = token.trim();
  if (value) sessionStorage.setItem(ADMIN_TOKEN_KEY, value);
  else sessionStorage.removeItem(ADMIN_TOKEN_KEY);
}
function requiresAdminToken(path: string, method = 'GET'): boolean {
  const pathname = path.split('?')[0];
  if (PUBLIC_PATHS.has(pathname)) return false;
  if (method === 'DELETE' && pathname.startsWith('/api/data/')) return false;
  return true;
}

export function isDemoActive() { return demoActive; }
export function isStaticProtocol() { return typeof window !== 'undefined' && window.location.protocol === 'file:'; }
export function setDemoActive(value: boolean) { demoActive = value; }

export class ApiError extends Error {
  status: number;
  constructor(message: string, status = 0) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  if (demoActive) throw new ApiError('本地演示模式不会发起网络请求', 0);
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 12000);
  const scopedPath = withStoreId(path);
  try {
    const headers = new Headers(options.headers || {});
    if (options.body !== undefined && !(options.body instanceof FormData) && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
    if (requiresAdminToken(scopedPath, options.method) && getAdminToken()) headers.set('X-Admin-Token', getAdminToken());
    const response = await fetch(`${API_BASE}${scopedPath}`, { ...options, headers, signal: options.signal || controller.signal });
    if (!response.ok) {
      let detail = '';
      try {
        const body = await response.json();
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || body);
      } catch { detail = ''; }
      throw new ApiError(detail || `请求失败（${response.status}）`, response.status);
    }
    if (response.status === 204) return undefined as T;
    return await response.json() as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name === 'AbortError') throw new ApiError('连接超时，请确认后端服务已启动', 0);
    throw new ApiError('无法连接后端服务，请检查服务是否启动', 0);
  } finally { window.clearTimeout(timer); }
}

function jsonOptions(method: string, body?: unknown): RequestInit {
  return { method, body: body === undefined ? undefined : JSON.stringify(body) };
}
export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  if (demoActive) throw new ApiError('本地演示模式不会下载后端文件', 0);
  const response = await fetch(`${API_BASE}${withStoreId(path)}`);
  if (!response.ok) throw new ApiError(`模板下载失败（${response.status}）`, response.status);
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url; link.download = fallbackName; link.click();
  URL.revokeObjectURL(url);
}

export const api = {
  health: () => request<Health>('/api/health'),
  stores: () => request<StoreSummary[]>('/api/stores'),
  store: () => request<Store>(withStoreId('/api/store')),
  knowledge: (draft = false) => request<Knowledge[]>(withStoreId(`/api/knowledge${draft ? '?status=draft' : ''}`)),
  createKnowledge: (data: Partial<Knowledge>) => request<Knowledge>('/api/knowledge', jsonOptions('POST', data)),
  updateKnowledge: (id: string | number, data: Partial<Knowledge>) => request<Knowledge>(`/api/knowledge/${encodeURIComponent(id)}`, jsonOptions('PATCH', data)),
  publish: () => request<unknown>('/api/knowledge/publish', jsonOptions('POST', { store_id: getStoreContextSnapshot() })),
  exportKnowledge: async (): Promise<unknown> => {
    const result = await request<unknown>(withStoreId('/api/knowledge/export'));
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `dianda-knowledge-${new Date().toISOString().slice(0, 10)}.json`;
    link.click();
    URL.revokeObjectURL(url);
    return result;
  },
  chat: (message: string, sessionId: string) => request<ChatResponse>('/api/chat', jsonOptions('POST', { message, session_id: sessionId, store_id: getStoreContextSnapshot() })),
  conversations: () => request<Conversation[]>(withStoreId('/api/conversations')),
  correctConversation: (id: string | number, correction: string) => request<Correction>(`/api/conversations/${encodeURIComponent(id)}/correction`, jsonOptions('POST', { corrected_answer: correction, store_id: getStoreContextSnapshot() })),
  corrections: () => request<Correction[]>(withStoreId('/api/corrections')),
  approveCorrection: (id: string | number) => request<unknown>(`/api/corrections/${encodeURIComponent(id)}/approve`, jsonOptions('POST', { store_id: getStoreContextSnapshot() })),
  brief: () => request<Brief>(withStoreId('/api/brief')),
  privacy: () => request<Privacy>(withStoreId('/api/privacy')),
  deleteData: (sessionId: string) => request<unknown>(withStoreId(`/api/data/${encodeURIComponent(sessionId)}`), { method: 'DELETE' }),
  knowledgeHealth: () => request<KnowledgeHealth>(withStoreId('/api/knowledge/health')),
  businessTemplate: () => downloadFile('/api/business/template', 'dianda-business-template.csv'),
  businessImport: (file: File) => {
    const body = new FormData();
    body.append('file', file);
    body.append('store_id', getStoreContextSnapshot());
    return request<BusinessImportResult>('/api/business/import', { method: 'POST', body });
  },
  businessInsights: (question: string) => request<BusinessInsight>(withStoreId(`/api/business/insights?question=${encodeURIComponent(question)}`)),
  impactEstimate: (assumptions: Record<string, unknown>) => request<ImpactEstimate>('/api/impact/estimate', jsonOptions('POST', { ...assumptions, store_id: getStoreContextSnapshot() })),
};
