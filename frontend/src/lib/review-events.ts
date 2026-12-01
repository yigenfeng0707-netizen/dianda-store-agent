export const REVIEW_EVENTS_KEY = 'dianda-review-events';
export type ReviewTaskId = 'import-knowledge' | 'citations' | 'human-handoff' | 'correction-publish' | 'csv-import' | 'business-insight';
export interface ReviewEvent {
  id: string;
  task_id: ReviewTaskId;
  event: 'opened' | 'completed';
  store_id: string;
  timestamp: string;
  mode: 'online' | 'static-demo';
  anonymous: true;
}
const uid = () => typeof crypto.randomUUID === 'function' ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
export function readReviewEvents(): ReviewEvent[] {
  try {
    const value = JSON.parse(localStorage.getItem(REVIEW_EVENTS_KEY) || '[]');
    return Array.isArray(value) ? value.filter(item => item && typeof item.id === 'string' && typeof item.task_id === 'string' && item.anonymous === true) : [];
  } catch { return []; }
}
export function recordReviewEvent(taskId: ReviewTaskId, event: ReviewEvent['event'], storeId: string, online: boolean): ReviewEvent[] {
  const item: ReviewEvent = { id: uid(), task_id: taskId, event, store_id: storeId, timestamp: new Date().toISOString(), mode: online ? 'online' : 'static-demo', anonymous: true };
  const next = [...readReviewEvents(), item].slice(-1000);
  try { localStorage.setItem(REVIEW_EVENTS_KEY, JSON.stringify(next)); } catch { /* storage unavailable: event remains exportable in memory */ }
  return next;
}
export function clearReviewEvents(): void {
  try { localStorage.removeItem(REVIEW_EVENTS_KEY); } catch { /* storage unavailable */ }
}
export function exportReviewEvents(events: ReviewEvent[]): void {
  const payload = { notice: '本机评审事件，不是真实用户数据。仅包含匿名任务标识、门店演示标识、时间与运行模式，不包含提问原文或个人信息。', exported_at: new Date().toISOString(), events };
  const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }));
  const link = document.createElement('a'); link.href = url; link.download = 'dianda-review-events.json'; link.click(); URL.revokeObjectURL(url);
}
