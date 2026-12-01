import type { StoreSummary } from './types';

export const STORE_CONTEXT_KEY = 'dianda-current-store-id';
export const DEFAULT_STORE_ID = 'store-demo';
export const SECOND_STORE_ID = 'store-b';
export const FALLBACK_STORES: StoreSummary[] = [
  { id: DEFAULT_STORE_ID, name: '巷里小馆', description: '产品演示门店，非真实商户。所有信息仅用于功能演示。', is_demo: true },
  { id: SECOND_STORE_ID, name: '青禾咖啡', description: '第二个演示门店，非真实商户；菜单与营业时间独立配置，仅用于多门店演示。', is_demo: true },
];
const LEGACY_IDS: Record<string, string> = { xiangli: DEFAULT_STORE_ID, qinghe: SECOND_STORE_ID };
export function migrateLegacyStoreId(value: string | null): string {
  if (!value) return DEFAULT_STORE_ID;
  return LEGACY_IDS[value] || value;
}
let activeStoreId: string | null = null;
export function getStoreContextSnapshot(): string {
  if (activeStoreId) return activeStoreId;
  try { return migrateLegacyStoreId(localStorage.getItem(STORE_CONTEXT_KEY)); }
  catch { return DEFAULT_STORE_ID; }
}
export function setStoreContextSnapshot(id: string): void { activeStoreId = migrateLegacyStoreId(id); }
export function normalizeStores(value: unknown): StoreSummary[] {
  if (!Array.isArray(value)) return [];
  return value.filter(item => item && typeof item === 'object' && item.id != null).map(item => {
    const row = item as Record<string, unknown>;
    return { ...row, id: String(row.id), name: String(row.name || row.store_name || `门店 ${String(row.id)}`), is_demo: row.is_demo !== false };
  });
}
