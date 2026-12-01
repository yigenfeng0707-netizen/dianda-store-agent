import { useCallback, useEffect, useState } from 'react';
import { HashRouter, Navigate, Route, Routes } from 'react-router-dom';
import Layout from './components/Layout';
import Home from './pages/Home';
import Chat from './pages/Chat';
import Dashboard from './pages/Dashboard';
import Business from './pages/Business';
import Review from './pages/Review';
import Estimator from './pages/Estimator';
import { connect } from './lib/client';
import { StoreProvider, useStoreContext } from './lib/store-context';

function AppContent({ onOnline }: { onOnline: (value: boolean) => void }) {
  const [demo, setDemo] = useState(false);
  const [online, setOnline] = useState(false);
  const [checking, setChecking] = useState(true);
  const reconnect = useCallback(async () => {
    setChecking(true);
    const result = await connect();
    setOnline(result.online);
    onOnline(result.online);
    setDemo(!result.online);
    setChecking(false);
  }, [onOnline]);
  useEffect(() => { void reconnect(); }, [reconnect]);
  const { storeId, error } = useStoreContext();
  return <StoreBoundary storeId={storeId} storeError={error}><Layout demo={demo} checking={checking} onReconnect={reconnect} storeError={error}>
    {checking ? <div className="state-box"><span className="spinner"/><p>正在连接店答服务…</p></div> : <Routes>
      <Route path="/" element={<Home demo={demo}/>}/>
      <Route path="/chat" element={<Chat demo={demo}/>}/>
      <Route path="/dashboard" element={<Dashboard demo={demo}/>}/>
      <Route path="/business" element={<Business demo={demo} online={online}/>}/>
      <Route path="/review" element={<Review online={online}/>}/>
      <Route path="/estimator" element={<Estimator demo={demo}/>}/>
      <Route path="*" element={<Navigate to="/" replace/>}/>
    </Routes>}
  </Layout></StoreBoundary>;
}
function StoreBoundary({ children, storeId, storeError }: { children: React.ReactNode; storeId: string; storeError: string }) {
  return <div className="store-boundary" key={storeId} data-store-id={storeId}>{children}<span className="sr-only" role="status">{storeError}</span></div>;
}
export default function App() {
  const [online, setOnline] = useState(false);
  const syncOnline = useCallback((value: boolean) => setOnline(value), []);
  return <HashRouter><StoreProvider online={online}><AppContent onOnline={syncOnline}/></StoreProvider></HashRouter>;
}
