import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Icon from '../components/Icon';
import { Modal, SectionTitle } from '../components/Common';
import { useStoreContext } from '../lib/store-context';
import { clearReviewEvents, exportReviewEvents, readReviewEvents, recordReviewEvent, type ReviewEvent, type ReviewTaskId } from '../lib/review-events';

const tasks: Array<{ id: ReviewTaskId; title: string; description: string; path: string; action?: string }> = [
  { id: 'import-knowledge', title: '导入知识', description: '新增一条门店知识，保存草稿并发布。', path: '/dashboard?task=import-knowledge' },
  { id: 'citations', title: '问答引用', description: '提问菜单价格，展开引用并核对知识来源。', path: '/chat?task=citations' },
  { id: 'human-handoff', title: '未知转人工', description: '询问未收录菜品，确认不猜测、不带引用。', path: '/chat?task=human-handoff' },
  { id: 'correction-publish', title: '纠正发布', description: '打开顾客会话，提交纠正、批准并发布。', path: '/dashboard?task=correction-publish' },
  { id: 'csv-import', title: 'CSV 导入', description: '下载模板、上传 CSV，查看字段错误或导入结果。', path: '/business?task=csv-import' },
  { id: 'business-insight', title: '经营分析', description: '基于导入数据提问，核对数字与来源说明。', path: '/business?task=business-insight' },
];
export function useReviewTask(online: boolean) {
  const { storeId } = useStoreContext();
  useEffect(() => {
    const task = new URLSearchParams(window.location.hash.split('?')[1] || '').get('task');
    if (tasks.some(item => item.id === task)) recordReviewEvent(task as ReviewTaskId, 'opened', storeId, online);
  }, [storeId, online]);
}
export function completeReviewTask(task: ReviewTaskId, online: boolean) {
  const { storeId } = { storeId: localStorage.getItem('dianda-current-store-id') || 'xiangli' };
  return recordReviewEvent(task, 'completed', storeId, online);
}
export default function Review({ online }: { online: boolean }) {
  const navigate = useNavigate();
  const { storeId, currentStore } = useStoreContext();
  const [events, setEvents] = useState<ReviewEvent[]>(readReviewEvents);
  const [active, setActive] = useState<ReviewTaskId | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);
  useEffect(() => { window.addEventListener('review-events-updated', refresh); return () => window.removeEventListener('review-events-updated', refresh); }, []);
  function refresh() { setEvents(readReviewEvents()); }
  function finish(task: ReviewTaskId) { setEvents(recordReviewEvent(task, 'completed', storeId, online)); setActive(null); }
  const completed = new Set(events.filter(event => event.event === 'completed').map(event => event.task_id));
  return (
    <div className="dashboard page-width review-page">
      <section className="dashboard-heading"><div><span className="eyebrow">REVIEW GUIDE</span><h1>六步完成评审。</h1><p>按任务逐项体验，事件仅匿名保存在本机，可导出 JSON 复核。</p></div><button className="button secondary" onClick={() => exportReviewEvents(events)}><Icon name="download" size={16}/>导出评审事件</button></section>
      <div className="data-warning review-disclaimer"><Icon name="shield" size={17}/><span><strong>本机评审事件，不是真实用户数据。</strong> 不记录提问原文、不包含个人信息，也不代表真实用户完成率。</span></div>
      <section className="review-grid">{tasks.map((task, index) => <article className="review-card" key={task.id}><div className="review-card-top"><span className="review-number">0{index + 1}</span>{completed.has(task.id) && <span className="status-tag published"><Icon name="check" size={12}/>已标记完成</span>}</div><h2>{task.title}</h2><p>{task.description}</p><button className="button secondary small" onClick={() => setActive(task.id)}>一键开始<Icon name="arrow" size={15}/></button></article>)}</section>
      <section className="review-log"><SectionTitle eyebrow="LOCAL EVIDENCE" title="本机事件记录" description={`${events.length} 条事件 · ${completed.size}/6 个任务已标记完成 · 当前门店：${currentStore?.name || storeId}`} action={<button className="button text-button" onClick={() => setConfirmClear(true)} disabled={!events.length}>清空记录</button>}/>{events.length ? <div className="event-table-wrap"><table className="event-table"><thead><tr><th>任务</th><th>事件</th><th>门店</th><th>模式</th><th>时间</th></tr></thead><tbody>{[...events].reverse().slice(0, 40).map(event => <tr key={event.id}><td>{tasks.find(task => task.id === event.task_id)?.title || event.task_id}</td><td>{event.event === 'completed' ? '标记完成' : '打开任务'}</td><td>{event.store_id}</td><td>{event.mode === 'static-demo' ? '静态演示' : '在线'}</td><td>{new Date(event.timestamp).toLocaleString('zh-CN')}</td></tr>)}</tbody></table></div> : <div className="empty-copy">暂无事件。点击“一键开始”，完成体验后返回此页标记完成。</div>}<small>导出文件会再次包含“本机评审事件，不是真实用户数据”的说明。</small></section>
      {active && <Modal title={tasks.find(task => task.id === active)?.title || '评审任务'} description={tasks.find(task => task.id === active)?.description} onClose={() => setActive(null)}><div className="task-modal-copy"><p>打开任务只记录匿名“打开”事件。请在对应页面实际完成操作后，再返回此处标记完成。</p><p className="editor-note"><Icon name="alert" size={16}/>当前为{online ? '在线服务' : '静态演示'}；演示操作不代表线上真实数据。</p></div><div className="modal-actions"><button className="button secondary" onClick={() => setActive(null)}>暂不开始</button><button className="button primary" onClick={() => { navigate(tasks.find(task => task.id === active)!.path); setActive(null); }}>进入任务<Icon name="arrow" size={16}/></button></div></Modal>}
      {confirmClear && <Modal title="清空本机评审事件？" description="此操作只删除当前浏览器中的匿名评审事件，不影响门店知识或会话。" onClose={() => setConfirmClear(false)}><div className="modal-actions"><button className="button secondary" onClick={() => setConfirmClear(false)}>取消</button><button className="button danger" onClick={() => { clearReviewEvents(); setEvents([]); setConfirmClear(false); }}>确认清空</button></div></Modal>}
      <section className="review-return">{tasks.some(task => task.id === active) && <button className="button secondary" onClick={() => finish(active!)}>我已完成，标记完成</button>}</section>
      <div className="review-quick-finish"><span>已完成任务后，可在此标记</span><div>{tasks.map(task => <button key={task.id} className="button text-button" disabled={completed.has(task.id)} onClick={() => finish(task.id)}>{completed.has(task.id) ? '✓ ' : ''}{task.title}</button>)}</div></div>
    </div>
  );
}
