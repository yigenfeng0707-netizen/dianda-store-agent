import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import type { StoreSummary } from './types';
import { DEFAULT_STORE_ID, FALLBACK_STORES, STORE_CONTEXT_KEY, getStoreContextSnapshot, migrateLegacyStoreId, normalizeStores, setStoreContextSnapshot } from './store-context-core';

export { STORE_CONTEXT_KEY } from './store-context-core';
interface StoreContextValue {
  stores: StoreSummary[];
  storeId: string;
  currentStore: StoreSummary | null;
  setStoreId: (id: string) => void;
  refreshStores: () => Promise<void>;
  loading: boolean;
  error: string;
  source: 'online' | 'local';
}
const StoreContext = createContext<StoreContextValue | null>(null);
function readStoredId(): string {
  try { return migrateLegacyStoreId(localStorage.getItem(STORE_CONTEXT_KEY)); }
  catch { return DEFAULT_STORE_ID; }
}

export function StoreProvider({ children, online }: { children: ReactNode; online: boolean }) {
  const [stores, setStores] = useState<StoreSummary[]>(FALLBACK_STORES);
  const [storeId, setStoreIdState] = useState(readStoredId);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [source, setSource] = useState<'online' | 'local'>('local');

  const refreshStores = useCallback(async () => {
    setLoading(true); setError('');
    if (!online) { setStores(FALLBACK_STORES); setSource('local'); setLoading(false); return; }
    try {
      const response = await fetch(`${(import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')}/api/stores`);
      if (!response.ok) throw new Error(`门店列表请求失败（${response.status}）`);
      const list = normalizeStores(await response.json());
      if (!list.length) throw new Error('门店列表为空，请检查后端门店初始化');
      const stored = migrateLegacyStoreId(localStorage.getItem(STORE_CONTEXT_KEY));
      const resolved = list.some(store => store.id === stored) ? stored : list[0].id;
      setStoreContextSnapshot(resolved); setStoreIdState(resolved);
      try { localStorage.setItem(STORE_CONTEXT_KEY, resolved); } catch { /* storage unavailable */ }
      setStores(list); setSource('online');
    } catch (e) {
      setStores(FALLBACK_STORES); setSource('local');
      setError(`${e instanceof Error ? e.message : '无法读取门店列表'}；暂用演示门店目录，当前门店的接口请求不会被替换为演示数据。`);
    } finally { setLoading(false); }
  }, [online]);

  useEffect(() => { void refreshStores(); }, [refreshStores]);
  useEffect(() => {
    setStoreContextSnapshot(storeId);
    if (loading) return;
    if (!stores.some(store => store.id === storeId)) {
      const next = stores[0]?.id || DEFAULT_STORE_ID;
      setStoreContextSnapshot(next); setStoreIdState(next);
      try { localStorage.setItem(STORE_CONTEXT_KEY, next); } catch { /* storage unavailable */ }
    }
  }, [loading, stores, storeId]);
  const setStoreId = useCallback((id: string) => {
    if (!stores.some(store => store.id === id)) return;
    setStoreContextSnapshot(id); setStoreIdState(id);
    try { localStorage.setItem(STORE_CONTEXT_KEY, id); } catch { /* storage unavailable */ }
  }, [stores]);
  const value = useMemo(() => ({ stores, storeId, currentStore: stores.find(store => store.id === storeId) || null, setStoreId, refreshStores, loading, error, source }), [stores, storeId, setStoreId, refreshStores, loading, error, source]);
  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
}
export function useStoreContext(): StoreContextValue {
  const value = useContext(StoreContext);
  if (!value) throw new Error('useStoreContext must be used inside StoreProvider');
  return value;
}
export { getStoreContextSnapshot };
