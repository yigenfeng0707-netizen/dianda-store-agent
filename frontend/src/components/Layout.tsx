import { NavLink, useLocation } from 'react-router-dom';
import Icon from './Icon';
import StoreSwitcher from './StoreSwitcher';
import type { ReactNode } from 'react';

interface Props { children: ReactNode; demo: boolean; checking: boolean; onReconnect: () => void; storeError?: string; }
export default function Layout({ children, demo, checking, onReconnect, storeError }: Props) {
  const location = useLocation();
  const isChat = location.pathname === '/chat';
  const isDashboard = location.pathname === '/dashboard';
  return (
    <div className={`app-shell ${isChat ? 'chat-shell' : ''}`}>
      <header className="topbar">
        <NavLink to="/" className="brand" aria-label="店答首页">
          <span className="brand-mark"><Icon name="leaf" size={24} /></span>
          <span className="brand-copy"><strong>店答</strong><small>DIANDA</small></span>
        </NavLink>
        <nav className="desktop-nav" aria-label="主导航">
          <NavLink to="/" end>首页</NavLink>
          <NavLink to="/chat">顾客问答</NavLink>
          <NavLink to="/dashboard">店主工作台</NavLink>
          <NavLink to="/business">经营数据</NavLink>
          <NavLink to="/review">评审任务</NavLink>
          <NavLink to="/estimator">时间估算</NavLink>
        </nav>
        <div className="top-actions">
          {!checking && <StoreSwitcher />}
          {demo && !checking && <button className="mode-badge demo" onClick={onReconnect} title="点击重新连接后端"><span />静态演示包</button>}
          {!demo && !checking && <button className="mode-badge online" onClick={onReconnect} title="点击重新检查连接"><span />在线服务</button>}
          {checking && <span className="mode-badge checking">正在连接</span>}
          <NavLink className={`primary-link ${isChat ? 'compact' : ''}`} to={isDashboard ? '/chat' : '/dashboard'}>{isDashboard ? '查看顾客端' : '进入工作台'}<Icon name="arrow" size={16} /></NavLink>
        </div>
      </header>
      {demo && !checking && <div className="demo-banner"><Icon name="alert" size={15} /><span><strong>静态演示包</strong> · 非实时模型 · 非真实经营数据 · 操作仅在本页与本机存储生效</span><button onClick={onReconnect}>重新连接</button></div>}
      {storeError && !checking && <div className="data-warning store-context-warning"><Icon name="alert" size={15}/><span>{storeError}</span></div>}
      <main>{children}</main>
      <footer className="site-footer"><span>店答 · 只按自家资料回答</span><span>原型内测 / 封闭测试 · 数据可追溯，未知会转人工</span></footer>
    </div>
  );
}
