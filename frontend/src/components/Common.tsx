import type { ReactNode } from 'react';
import Icon from './Icon';

export function Loading({ label = '正在加载' }: { label?: string }) {
  return <div className="state-box"><span className="spinner" /><p>{label}…</p></div>;
}
export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return <div className="state-box error"><Icon name="alert" size={28} /><strong>暂时无法完成</strong><p>{message}</p>{onRetry && <button className="button secondary" onClick={onRetry}><Icon name="refresh" size={16} />重试</button>}</div>;
}
export function EmptyState({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="state-box empty"><span className="empty-icon"><Icon name="leaf" size={26} /></span><strong>{title}</strong><p>{description}</p>{action}</div>;
}
export function SectionTitle({ eyebrow, title, description, action }: { eyebrow?: string; title: string; description?: string; action?: ReactNode }) {
  return <div className="section-heading"><div>{eyebrow && <span className="eyebrow">{eyebrow}</span>}<h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</div>;
}
export function Modal({ title, description, children, onClose }: { title: string; description?: string; children: ReactNode; onClose: () => void }) {
  return <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) onClose(); }}><section className="modal" role="dialog" aria-modal="true" aria-label={title}><button className="icon-button modal-close" onClick={onClose} aria-label="关闭"><Icon name="close" /></button><span className="eyebrow">店答 · 店主工作台</span><h2>{title}</h2>{description && <p className="modal-description">{description}</p>}{children}</section></div>;
}
