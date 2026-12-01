import { useCallback, useEffect, useMemo, useState } from 'react';
import Icon from '../components/Icon';
import { EmptyState, Loading, Modal, SectionTitle } from '../components/Common';
import { client } from '../lib/client';
import { getAdminToken, hasAdminToken, setAdminToken } from '../lib/api';
import type { Brief, Conversation, Correction, Knowledge, KnowledgeHealth, Privacy, Store } from '../lib/types';
import { useStoreContext } from '../lib/store-context';
import { useSearchParams } from 'react-router-dom';

type Tab = 'knowledge' | 'corrections' | 'conversations' | 'brief' | 'privacy' | 'health';
const categories = ['全部', '菜单价格', '门店信息', '服务与预订', '其他'];
const categoryLabels: Record<string, string> = { menu: '菜单价格', hours: '门店信息', address: '门店信息', parking: '服务与预订', delivery: '服务与预订', reservation: '服务与预订', invoice: '服务与预订', service: '服务与预订', policy: '其他', other: '其他' };
const categoryValues: Record<string, string> = { '菜单价格': 'menu', '门店信息': 'hours', '服务与预订': 'service', '其他': 'other' };
const displayCategory = (value?: string) => categoryLabels[value || ''] || value || '其他';
const briefMetricLabels: Record<string, string> = { total_questions: '顾客提问', human_handled: '需人工处理', pending_corrections: '待处理纠正' };
const tabs: Array<{ id: Tab; label: string; icon: string }> = [
  { id: 'knowledge', label: '知识库', icon: 'book' }, { id: 'corrections', label: '待纠正', icon: 'edit' },
  { id: 'conversations', label: '顾客会话', icon: 'chat' }, { id: 'brief', label: '晨间简报', icon: 'sun' }, { id: 'health', label: '知识健康', icon: 'shield' }, { id: 'privacy', label: '隐私与数据', icon: 'lock' },
];
const statusLabel = (status?: string) => status === 'published' ? '已发布' : status === 'draft' ? '草稿' : status || '未知';
const formatTime = (value?: string) => { if (!value) return '—'; const date = new Date(value); return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }); };

export default function Dashboard({ demo = false }: { demo?: boolean }) {
  const [tab, setTab] = useState<Tab>('knowledge');
  const [store, setStore] = useState<Store | null>(null);
  const [items, setItems] = useState<Knowledge[]>([]);
  const [corrections, setCorrections] = useState<Correction[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [privacy, setPrivacy] = useState<Privacy | null>(null);
  const [health, setHealth] = useState<KnowledgeHealth | null>(null);
  const [healthError, setHealthError] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [category, setCategory] = useState('全部');
  const [editing, setEditing] = useState<Knowledge | 'new' | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [sessionToDelete, setSessionToDelete] = useState('');
  const [adminToken, setAdminTokenInput] = useState(getAdminToken);
  const [tokenConfigured, setTokenConfigured] = useState(hasAdminToken);
  const { storeId, currentStore } = useStoreContext();
  const [searchParams] = useSearchParams();
  const loadHealth = useCallback(async () => {
    setHealthError('');
    try { setHealth(await client.knowledgeHealth()); }
    catch (e) { setHealth(null); setHealthError(e instanceof Error ? e.message : '健康检查暂时不可用'); }
  }, []);

  const notify = (message: string) => { setToast(message); window.setTimeout(() => setToast(''), 4000); };
  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const results = await Promise.allSettled([client.store(), client.knowledge(false), client.corrections(), client.conversations(), client.brief(), client.privacy()]);
      const failures = results.filter(result => result.status === 'rejected').map(result => result.reason?.message || '请求失败');
      if (results[0].status === 'fulfilled') setStore(results[0].value);
      if (results[1].status === 'fulfilled') setItems(Array.isArray(results[1].value) ? results[1].value : []);
      if (results[2].status === 'fulfilled') setCorrections(Array.isArray(results[2].value) ? results[2].value : []);
      if (results[3].status === 'fulfilled') setConversations(Array.isArray(results[3].value) ? results[3].value : []);
      if (results[4].status === 'fulfilled') setBrief(results[4].value);
      if (results[5].status === 'fulfilled') setPrivacy(results[5].value);
      if (failures.length) setError(`部分数据未能加载：${[...new Set(failures)].join('；')}`);
    } catch (e) { setError(e instanceof Error ? e.message : '加载失败'); }
    finally { setLoading(false); }
  }, [storeId]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    const task = searchParams.get('task');
    if (task === 'import-knowledge' || task === 'correction-publish') setTab(task === 'import-knowledge' ? 'knowledge' : 'corrections');
  }, [searchParams]);
  useEffect(() => { if (tab === 'health') void loadHealth(); }, [tab, loadHealth]);
  useEffect(() => { setCategory('全部'); }, [tab]);
  const filtered = useMemo(() => items.filter(item => category === '全部' || displayCategory(item.category) === category), [items, category]);
  const draftCount = items.filter(item => item.status === 'draft').length;
  const pendingCorrections = corrections.filter(item => !item.status || item.status === 'pending');
  const storeName = store?.name || store?.store_name || currentStore?.name || '当前门店';
  const publishedVersion = store?.published_version || store?.knowledge_version || store?.version;

  async function saveKnowledge(data: Partial<Knowledge>) {
    if (!editing) return;
    const payload = { ...data, category: categoryValues[data.category || '其他'] || data.category };
    if (editing === 'new') delete payload.status;
    if (editing === 'new') await client.createKnowledge({ ...payload, status: 'draft' });
    else await client.updateKnowledge(editing.id, payload);
    setEditing(null); notify('知识已保存为草稿，发布后才会成为顾客回答依据。'); await load();
  }
  async function publish() {
    setPublishing(true);
    try { await client.publish(); notify('发布请求已完成，请确认知识版本已更新。'); await load(); }
    catch (e) { notify(e instanceof Error ? e.message : '发布失败'); }
    finally { setPublishing(false); }
  }
  async function approve(id: string | number) {
    try { await client.approveCorrection(id); notify('已批准为知识草稿，请到知识库确认后发布。'); await load(); }
    catch (e) { notify(e instanceof Error ? e.message : '批准失败'); }
  }
  async function correct(id: string | number, correction: string) {
    await client.correctConversation(id, correction); notify('纠正已保存，店主可在“待纠正”中批准为知识草稿。'); await load();
  }
  async function exportKnowledge() {
    try { await client.exportKnowledge(); notify('知识库 JSON 已导出。'); } catch (e) { notify(e instanceof Error ? e.message : '导出失败'); }
  }
  function saveAdminToken() {
    setAdminToken(adminToken); setTokenConfigured(hasAdminToken());
    notify(adminToken.trim() ? '管理员令牌已保存到当前浏览器标签会话。' : '本地管理员令牌已清除，将使用构建配置中的令牌（如有）。');
  }
  async function deleteData() {
    const id = sessionToDelete.trim(); if (!id) return;
    try {
      const result = await client.deleteData(id) as { deleted?: boolean; deleted_conversations?: number };
      if (result?.deleted === false) { notify('删除失败：后端未确认删除，请检查权限或稍后重试。'); return; }
      if (result?.deleted_conversations === 0) { notify('未找到该会话对应的数据，无需删除。'); return; }
      notify('该会话的数据已删除。'); setSessionToDelete(''); await load();
    } catch (e) { notify(`删除失败：${e instanceof Error ? e.message : '请检查权限或稍后重试'}`); }
  }

  return (
    <div className="dashboard page-width">
      <section className="dashboard-heading"><div><span className="eyebrow">店主工作台</span><h1>早上好，店主。</h1><p>{demo ? '本地模拟模式 · ' : ''}把资料管好，把回答校准。当前操作仅作用于「{storeName}」。</p></div><div className="dashboard-heading-actions"><button className="button secondary" onClick={exportKnowledge}><Icon name="download" size={16}/>导出知识库</button><button className="button primary" onClick={publish} disabled={publishing}><Icon name="check" size={17}/>{publishing ? '发布中…' : '发布新版本'}</button></div></section>
      <div className="dashboard-summary"><div><span className="summary-icon"><Icon name="pin" size={20}/></span><div><small>当前门店</small><strong>{storeName}</strong></div></div><div><span className="summary-icon"><Icon name="book" size={20}/></span><div><small>知识版本</small><strong>v{publishedVersion || '—'}</strong></div></div><div><span className="summary-icon gold"><Icon name="edit" size={20}/></span><div><small>待处理纠正</small><strong>{pendingCorrections.length}<em> 条</em></strong></div></div><div><span className="summary-icon"><Icon name="clock" size={20}/></span><div><small>未发布草稿</small><strong>{draftCount}<em> 条</em></strong></div></div></div>
      <div className="dashboard-body">
        <nav className="dashboard-tabs" aria-label="工作台功能">{tabs.map(item => <button key={item.id} className={tab === item.id ? 'active' : ''} onClick={() => setTab(item.id)}><Icon name={item.icon} size={18}/><span>{item.label}</span>{item.id === 'corrections' && pendingCorrections.length > 0 && <b>{pendingCorrections.length}</b>}{item.id === 'knowledge' && draftCount > 0 && <b className="subtle">{draftCount}</b>}</button>)}</nav>
        <div className="dashboard-content">
          {error && <div className="data-warning"><Icon name="alert" size={17}/><span>{error}</span><button onClick={load}>重新加载</button></div>}
          {loading ? <Loading label="正在读取工作台数据"/> : <>
            {tab === 'knowledge' && <><SectionTitle eyebrow="KNOWLEDGE BASE" title="门店知识库" description="已发布内容才会参与顾客问答。修改先存草稿，确认后再发布。" action={<button className="button primary small" onClick={() => setEditing('new')}><Icon name="plus" size={16}/>新增知识</button>}/><div className="filter-row"><div className="filter-pills">{categories.map(item => <button key={item} className={category === item ? 'active' : ''} onClick={() => setCategory(item)}>{item}</button>)}</div><span className="result-count">共 {filtered.length} 条</span></div>{filtered.length === 0 ? <EmptyState title="这个分类还没有知识" description="新增菜单、营业时间或服务规则，让店答有依据可查。" action={<button className="button primary small" onClick={() => setEditing('new')}>新增第一条知识</button>}/> : <div className="knowledge-list">{filtered.map(item => <article className="knowledge-card" key={item.id}><div className="knowledge-main"><div className="knowledge-title"><span className="category-tag">{displayCategory(item.category)}</span><h3>{item.title}</h3><span className={`status-tag ${item.status || 'published'}`}>{statusLabel(item.status)}</span></div><p>{item.content}</p><small>版本 v{item.version || 1} · 更新于 {formatTime(item.updated_at)}</small></div><button className="icon-button" onClick={() => setEditing(item)} aria-label={`编辑${item.title}`}><Icon name="edit" size={17}/></button></article>)}</div>}</>}
            {tab === 'corrections' && <><SectionTitle eyebrow="ANSWER REVIEW" title="待纠正回答" description="审核顾客会话中的纠正建议。批准后进入知识草稿，发布后才会生效。"/>{pendingCorrections.length === 0 ? <EmptyState title="目前没有待处理纠正" description="当店主在顾客会话中提交纠正后，会出现在这里等待批准。"/> : <div className="correction-list">{pendingCorrections.map(item => <article className="correction-card" key={item.id}><div className="correction-head"><span className="category-tag">待批准</span><small>{formatTime(item.created_at)}</small></div>{item.question && <div className="review-block"><small>顾客问题</small><p>{item.question}</p></div>}{item.original_answer && <div className="review-block muted"><small>原回答</small><p>{item.original_answer}</p></div>}<div className="review-block correction"><small>店主纠正</small><p>{item.corrected_answer || item.correction || '未提供纠正内容'}</p></div><button className="button primary small" onClick={() => approve(item.id)}><Icon name="check" size={16}/>批准为知识草稿</button></article>)}</div>}</>}
            {tab === 'conversations' && <><SectionTitle eyebrow="CONVERSATIONS" title="顾客问题会话" description={demo ? '查看本地模拟问答记录，发现知识缺口；纠正只保存到本机待审核列表。' : '查看后端问答记录，发现知识缺口；纠正会保存到待审核列表。'}/>{conversations.length === 0 ? <EmptyState title="还没有顾客会话" description="顾客开始提问后，会话记录会显示在这里。" action={<a className="button secondary small" href="#/chat">打开顾客问答页</a>}/> : <div className="conversation-list">{conversations.map(conversation => <ConversationCard key={conversation.id} conversation={conversation} onCorrect={correct}/>)}</div>}</>}
            {tab === 'brief' && <><SectionTitle eyebrow="MORNING BRIEF" title="晨间经营简报" description="用一页看清高频问题、知识缺口与今日建议。"/><div className="brief-paper"><div className="brief-watermark">{brief?.is_demo === false ? '导入数据' : '演示数据'}</div><div className="brief-header"><div><span className="eyebrow">DIANDA · MORNING NOTE</span><h3>{brief?.title || '晨间经营简报'}</h3><p>{brief?.period || new Date().toLocaleDateString('zh-CN')} · {storeName}</p></div><Icon name="sun" size={36}/></div>{brief?.is_demo !== false && <div className="demo-data-note"><Icon name="alert" size={16}/><span><strong>演示数据水印</strong> · {brief?.disclaimer || brief?.data_source || '以下统计仅用于产品展示，不代表真实经营结果。'}</span></div>}<p className="brief-summary">{brief?.data_source || '未返回数据来源说明。'} {brief?.period ? `统计周期：${brief.period}。` : ''}</p><div className="metric-grid">{brief?.metrics ? Object.entries(brief.metrics).map(([key, value]) => <div key={key}><small>{briefMetricLabels[key] || key}</small><strong>{String(value)}</strong><span>{brief.is_demo === false ? '导入数据' : '演示/本地数据'}</span></div>) : <p>接口未返回指标数据。</p>}</div><div className="brief-columns"><div><h4><Icon name="spark" size={17}/>高频问题</h4><ul>{brief?.top_questions?.length ? brief.top_questions.map(item => <li key={item.category}>{item.category}：{item.count} 次</li>) : <li>暂无高频问题记录。</li>}</ul></div><div><h4><Icon name="check" size={17}/>行动建议</h4><ul>{brief?.action_items?.length ? brief.action_items.map(text => <li key={text}>{text}</li>) : <li>暂无行动建议。</li>}</ul></div></div></div></>}
            {tab === 'health' && <KnowledgeHealthPanel health={health} error={healthError} onRefresh={loadHealth} onEdit={setEditing} knowledge={items}/>}
            {tab === 'privacy' && <><SectionTitle eyebrow="PRIVACY & CONTROL" title="隐私与数据" description="最少必要地收集，明确地告知，随时可以删除。"/><div className="privacy-grid"><article className="privacy-card"><span className="feature-icon"><Icon name="shield" size={23}/></span><h3>{privacy?.title || '隐私说明'}</h3><p>{privacy?.purpose || '接口未返回用途说明。'}</p><div className="privacy-items"><div><strong>存储的数据</strong><p>{privacy?.data_stored?.join('、') || '接口未返回数据清单。'}</p></div><div><strong>保留期限</strong><p>{privacy?.retention || '接口未返回保留说明。'}</p></div><div><strong>删除方式</strong><p>{privacy?.deletion || '接口未返回删除说明。'}</p></div><div><strong>外部模型</strong><p>{privacy?.external_model ? `${privacy.external_model.enabled ? '已启用' : '未启用'}：${privacy.external_model.description || '未返回说明'}` : '接口未返回外部模型说明。'}</p></div><div><strong>承诺</strong><p>{privacy?.commitments?.join('；') || '接口未返回承诺清单。'}</p></div></div></article><article className="privacy-card delete-card"><span className="feature-icon"><Icon name="lock" size={23}/></span><h3>管理员访问令牌</h3><p>{demo ? '静态演示包无需令牌。' : '用于知识管理、会话查看与纠正批准等管理接口。令牌仅保存在当前标签页的 sessionStorage，不写入 URL，不记录日志。'}</p><label htmlFor="admin-token">管理员令牌</label><input id="admin-token" type="password" autoComplete="off" value={adminToken} onChange={e => setAdminTokenInput(e.target.value)} placeholder={demo ? '静态演示无需令牌' : '输入本次评审会话的管理员令牌'}/><div className="modal-actions"><button className="button secondary" disabled={demo} onClick={saveAdminToken}>保存到本标签会话</button><button className="button text-button" disabled={demo || !adminToken} onClick={() => { setAdminToken(''); setAdminTokenInput(''); setTokenConfigured(hasAdminToken()); notify('本地管理员令牌已清除。'); }}>清除本地令牌</button></div><small>{demo ? '当前为静态演示模式，不发送管理请求。' : tokenConfigured ? '当前已配置令牌，仅显示已配置状态，不回显内容。' : '当前未配置本地令牌；构建环境配置的令牌仍可能生效。'}</small></article><article className="privacy-card delete-card"><span className="feature-icon gold"><Icon name="trash" size={23}/></span><h3>删除指定会话</h3><p>输入顾客会话 ID 或 session_id，请求后端删除对应问答记录。此操作不可撤销。</p><label htmlFor="session-delete">会话 ID</label><input id="session-delete" value={sessionToDelete} onChange={e => setSessionToDelete(e.target.value)} placeholder="例如 session-…"/><button className="button danger" disabled={!sessionToDelete.trim()} onClick={deleteData}>确认删除数据</button><small>本地演示包不会上传会话，删除仅清除本机演示状态。</small></article></div></>}
          </>}
        </div>
      </div>
      {editing && <KnowledgeEditor item={editing} onClose={() => setEditing(null)} onSave={saveKnowledge}/>}
      {toast && <div className="toast" role="status"><Icon name="check" size={17}/>{toast}<button onClick={() => setToast('')} aria-label="关闭提示"><Icon name="close" size={15}/></button></div>}
    </div>
  );
}

function KnowledgeHealthPanel({ health, error, onRefresh, onEdit, knowledge }: { health: KnowledgeHealth | null; error: string; onRefresh: () => Promise<void>; onEdit: (item: Knowledge) => void; knowledge: Knowledge[] }) {
  const score = health?.score ?? health?.health_score;
  return <><SectionTitle eyebrow="KNOWLEDGE HEALTH" title="知识库健康" description="过期、冲突与缺失有效期会形成可解释提醒；健康分用于治理，不代表经营效果。" action={<button className="button secondary small" onClick={onRefresh}><Icon name="refresh" size={15}/>重新检查</button>}/>{error ? <div className="state-box error"><Icon name="alert" size={26}/><strong>健康检查暂时不可用</strong><p>{error}</p><button className="button secondary" onClick={onRefresh}>重试</button></div> : !health ? <div className="state-box"><span className="spinner"/><p>正在检查知识库…</p></div> : <>
    <div className="health-overview"><div className="health-score"><span>健康分</span><strong>{score ?? '—'}</strong><small>{health.is_demo ? '本地模拟检查' : health.mode || '接口检查'}</small></div><div className="health-counts"><div><small>已发布</small><strong>{health.published ?? '—'}</strong></div><div><small>草稿</small><strong>{health.draft ?? '—'}</strong></div><div><small>已过期</small><strong>{health.expired ?? '—'}</strong></div><div><small>30天内过期</small><strong>{health.expiring_soon ?? '—'}</strong></div><div><small>冲突</small><strong>{health.conflicts ?? health.conflict_count ?? '—'}</strong></div></div></div>
    {health.summary && <div className="editor-note"><Icon name="shield" size={16}/>{health.summary}</div>}
    {health.issues?.length ? <div className="health-issues">{health.issues.map((issue, index) => <article key={issue.id || index} className={`health-issue ${issue.severity || 'info'}`}><Icon name={issue.type === 'expired' ? 'alert' : issue.type === 'conflict' ? 'refresh' : 'clock'} size={18}/><div><strong>{issue.title || issue.conflict_key || '知识条目'}</strong><p>{issue.message}</p>{issue.conflict_key && <small>冲突键：{issue.conflict_key}</small>}</div>{issue.knowledge_id != null && <button className="button text-button" onClick={() => { const item = knowledge.find(entry => String(entry.id) === String(issue.knowledge_id)); if (item) onEdit(item); }}>编辑条目</button>}</article>)}</div> : <div className="empty-copy">未发现过期或冲突提醒。仍建议定期复核价格、营业时间与配送规则。</div>}
  </>}</>;
}

function KnowledgeEditor({ item, onClose, onSave }: { item: Knowledge | 'new'; onClose: () => void; onSave: (data: Partial<Knowledge>) => Promise<void> }) {
  const existing = item === 'new' ? null : item;
  const [title, setTitle] = useState(existing?.title || '');
  const [content, setContent] = useState(existing?.content || '');
  const [category, setCategory] = useState(displayCategory(existing?.category));
  const [expiresAt, setExpiresAt] = useState(existing?.expires_at || '');
  const [conflictKey, setConflictKey] = useState(existing?.conflict_key || '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  return <Modal title={existing ? '编辑知识草稿' : '新增门店知识'} description="保存后为草稿状态；点击“发布新版本”后，才会成为顾客回答依据。" onClose={onClose}><form onSubmit={async e => { e.preventDefault(); setSaving(true); setError(''); try { await onSave({ title: title.trim(), content: content.trim(), category, expires_at: expiresAt || null, conflict_key: conflictKey.trim() || null }); } catch (err) { setError(err instanceof Error ? err.message : '保存失败'); setSaving(false); } }}><label>知识标题<input value={title} onChange={e => setTitle(e.target.value)} required maxLength={80} placeholder="例如：营业时间"/></label><label>知识分类<select value={category} onChange={e => setCategory(e.target.value)}>{categories.slice(1).map(value => <option key={value}>{value}</option>)}</select></label><label>具体内容<textarea value={content} onChange={e => setContent(e.target.value)} required maxLength={2000} rows={5} placeholder="写下准确、可追溯的门店事实，避免模糊承诺。"/></label><label>有效期截止日（可选，过期不参与自动回答）<input type="date" value={expiresAt} onChange={e => setExpiresAt(e.target.value)}/></label><label>冲突键（可选，相同键的已发布条目会被检查）<input value={conflictKey} maxLength={80} onChange={e => setConflictKey(e.target.value)} placeholder="例如：menu-kungpao 或 business-hours"/></label><div className="editor-note"><Icon name="shield" size={16}/>请勿填写顾客个人信息。价格、时间、配送规则需确保准确。</div>{error && <p className="form-error">{error}</p>}<div className="modal-actions"><button type="button" className="button secondary" onClick={onClose}>取消</button><button className="button primary" disabled={saving || !title.trim() || !content.trim()}>{saving ? '保存中…' : '保存为草稿'}</button></div></form></Modal>;
}

function ConversationCard({ conversation, onCorrect }: { conversation: Conversation; onCorrect: (id: string | number, correction: string) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [correction, setCorrection] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const messages = conversation.messages || [];
  const firstUser = messages.find(message => message.role === 'user');
  const title = conversation.title || conversation.question || firstUser?.content || firstUser?.message || `会话 ${conversation.id}`;
  const answer = conversation.answer || messages.find(message => message.role === 'assistant')?.content || messages.find(message => message.role === 'assistant')?.message;
  const needsHuman = conversation.needs_human || conversation.status === 'needs_human';
  const statusText = needsHuman ? '待确认' : conversation.status === 'answered' ? '已回答' : conversation.status || '已记录';
  return <article className="conversation-card"><button className="conversation-summary" onClick={() => setOpen(!open)}><span className="conversation-icon"><Icon name="chat" size={19}/></span><div><strong>{title}</strong><small>{conversation.session_id || conversation.id} · {formatTime(conversation.updated_at || conversation.created_at)} · {conversation.message_count || (messages.length || (conversation.question ? 2 : 0))} 条消息</small></div><span className={`status-tag ${needsHuman ? 'draft' : 'published'}`}>{statusText}</span><Icon name="arrow" size={17} className={open ? 'rotated' : ''}/></button>{open && <div className="conversation-detail">{messages.length ? <div className="transcript">{messages.map((message, index) => <div key={index} className={message.role === 'user' ? 'transcript-user' : 'transcript-assistant'}><small>{message.role === 'user' ? '顾客' : '店答'}</small><p>{message.content || message.message}</p></div>)}</div> : <div className="transcript"><div className="transcript-user"><small>顾客</small><p>{conversation.question || title}</p></div><div className="transcript-assistant"><small>店答</small><p>{answer || '此接口未返回回答正文。'}</p></div></div>}<form onSubmit={async e => { e.preventDefault(); setSaving(true); setError(''); try { await onCorrect(conversation.id, correction.trim()); setCorrection(''); } catch (err) { setError(err instanceof Error ? err.message : '保存失败'); } finally { setSaving(false); } }}><label>店主纠正<textarea rows={3} value={correction} onChange={e => setCorrection(e.target.value)} required placeholder="写下更准确的口径，批准后将进入知识草稿。"/></label>{error && <p className="form-error">{error}</p>}<button className="button secondary small" disabled={saving || !correction.trim()}>{saving ? '保存中…' : '保存纠正建议'}</button></form></div>}</article>;
}
