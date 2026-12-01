import { useStoreContext } from '../lib/store-context';

export default function StoreSwitcher() {
  const { stores, storeId, setStoreId, loading, source } = useStoreContext();
  return (
    <label className="store-switcher">
      <span>当前门店</span>
      <select aria-label="切换当前门店" value={storeId} disabled={loading || stores.length < 2} onChange={event => setStoreId(event.target.value)}>
        {stores.map(store => <option key={store.id} value={store.id}>{store.name}{store.is_demo !== false ? '（演示）' : ''}</option>)}
      </select>
      <small>{source === 'local' ? '演示门店目录' : '接口门店目录'}</small>
    </label>
  );
}
