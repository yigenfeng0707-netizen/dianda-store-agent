import type {
  Brief, BusinessImportError, BusinessImportResult, BusinessInsight, ChatResponse, Conversation,
  Correction, ImpactAssumptions, ImpactEstimate, Knowledge, KnowledgeHealth, Privacy, Store, StoreSummary,
} from './types';
import { DEFAULT_STORE_ID, FALLBACK_STORES, getStoreContextSnapshot } from './store-context-core.ts';

const baseKnowledge: Knowledge[] = [
  { id: 'demo-k1', title: '营业时间', category: 'hours', status: 'published', version: 1, expires_at: null, conflict_key: 'business-hours', content: '巷里小馆每日11:00—22:00营业，22:00停止接单。', snippet: '每日11:00—22:00营业' },
  { id: 'demo-k2', title: '门店地址', category: 'address', status: 'published', version: 1, expires_at: null, conflict_key: 'address', content: '演示门店地址：示例路18号（仅用于产品演示，不是真实商户地址）。', snippet: '示例路18号（演示地址）' },
  { id: 'demo-k3', title: '宫保鸡丁', category: 'menu', status: 'published', version: 1, expires_at: null, conflict_key: 'menu-kungpao', content: '宫保鸡丁售价38元。菜品含花生和辣椒，不能承诺不辣；如需要不放辣，请人工确认。', snippet: '宫保鸡丁售价38元' },
  { id: 'demo-k6', title: '番茄炒蛋', category: 'menu', status: 'published', version: 1, expires_at: null, conflict_key: 'menu-tomato-egg', content: '番茄炒蛋售价22元。', snippet: '番茄炒蛋售价22元' },
  { id: 'demo-k7', title: '米饭', category: 'menu', status: 'published', version: 1, expires_at: null, conflict_key: 'menu-rice', content: '米饭售价3元一碗。', snippet: '米饭售价3元一碗' },
  { id: 'demo-k4', title: '配送范围与费用', category: 'delivery', status: 'published', version: 1, expires_at: null, conflict_key: 'delivery', content: '配送范围3公里，20元起送，配送费3元。超出配送范围或地址是否可送需人工确认。', snippet: '配送范围3公里，20元起送，配送费3元' },
  { id: 'demo-k5', title: '预订与排队', category: 'reservation', status: 'published', version: 1, expires_at: null, conflict_key: 'reservation', content: '支持电话预订，高峰时段建议提前预订；是否有位需店主人工确认。', snippet: '支持电话预订，高峰时段建议提前预订' },
  { id: 'demo-k8', title: '节假日营业（待复核）', category: 'hours', status: 'published', version: 1, expires_at: '2026-11-30', conflict_key: 'holiday-hours', content: '本地模拟示例：节假日营业安排尚未复核，已过期，不参与自动回答。', snippet: '本地模拟过期知识示例' },
];
const qingheKnowledge: Knowledge[] = [
  { id: 'qinghe-k1', title: '营业时间', category: 'hours', status: 'published', version: 1, expires_at: null, conflict_key: null, content: '青禾咖啡演示店每日08:30—21:30营业，21:30停止接单。', snippet: '每日08:30—21:30营业' },
  { id: 'qinghe-k2', title: '门店地址', category: 'address', status: 'published', version: 1, expires_at: null, conflict_key: null, content: '青禾咖啡演示地址：演示街66号（非真实商户地址）。', snippet: '演示街66号（演示地址）' },
  { id: 'qinghe-k3', title: '桂花拿铁', category: 'menu', status: 'published', version: 1, expires_at: null, conflict_key: null, content: '桂花拿铁演示售价28元，可选热饮或冰饮。', snippet: '桂花拿铁演示售价28元' },
  { id: 'qinghe-k4', title: '手冲咖啡', category: 'menu', status: 'published', version: 1, expires_at: null, conflict_key: null, content: '手冲咖啡演示售价32元，咖啡豆每日轮换，具体豆种需人工确认。', snippet: '手冲咖啡演示售价32元' },
  { id: 'qinghe-k5', title: '配送范围与费用', category: 'delivery', status: 'published', version: 1, expires_at: null, conflict_key: null, content: '青禾咖啡演示店配送范围2公里，25元起送，配送费4元。', snippet: '配送范围2公里，25元起送，配送费4元' },
  { id: 'qinghe-k6', title: '过敏与高风险边界', category: 'policy', status: 'published', version: 1, expires_at: null, conflict_key: null, content: '乳糖、过敏与食品安全问题需人工核实，不自动承诺。', snippet: '乳糖、过敏与食品安全问题需人工核实' },
];
const storeDescriptions: Record<string, Store> = {
  [DEFAULT_STORE_ID]: { id: DEFAULT_STORE_ID, name: '巷里小馆', description: '产品演示门店，非真实商户。所有信息仅用于功能演示。', published_version: 1, draft_version: 1, is_demo: true, mode: 'demo' },
  'store-b': { id: 'store-b', name: '青禾咖啡', description: '第二个演示门店，非真实商户；菜单与营业时间独立配置，仅用于多门店演示。', published_version: 1, draft_version: 1, is_demo: true, mode: 'demo' },
};
const privacy: Privacy = {
  title: '店答隐私与数据说明', is_demo: true,
  data_stored: ['本机演示会话', '本机知识草稿', '匿名评审事件'],
  purpose: '静态演示包只在本机展示功能，不发起业务网络请求。',
  retention: '本机数据仅保存在当前浏览器；删除会话或清除浏览器存储即可移除。',
  deletion: '静态包清除本机演示状态，不会影响任何线上商户。',
  external_model: { enabled: false, description: '静态演示包不调用外部模型服务。', variables: [] },
  commitments: ['不把本地评审事件称为真实用户行为。', '不把演示门店称为客户。', '不把时间测算称为收益承诺。'],
};

export interface BusinessRow { date: string; item: string; revenue: number; orders: number; reviews: number; rating: number }
export interface DemoBusinessState { rows: BusinessRow[]; importedAt: string; filename: string }
interface DemoState {
  knowledge: Record<string, Knowledge[]>;
  corrections: Record<string, Correction[]>;
  conversations: Record<string, Conversation[]>;
  business: Record<string, DemoBusinessState | undefined>;
}
const stateKey = 'dianda-static-demo-state-v3';
const defaultConversation = (): Conversation[] => [{ id: 'demo-c1', store_id: DEFAULT_STORE_ID, title: '营业时间咨询（示例）', status: 'needs_human', message_count: 2, is_demo: true, messages: [{ role: 'user', content: '你们几点关门？' }, { role: 'assistant', content: '演示门店每日 11:00—22:00 营业。' }] }];
const conversationFallback = () => getStoreContextSnapshot() === DEFAULT_STORE_ID ? defaultConversation() : [];
function freshState(): DemoState {
  return {
    knowledge: { [DEFAULT_STORE_ID]: baseKnowledge.map(item => ({ ...item })), qinghe: qingheKnowledge.map(item => ({ ...item })) },
    corrections: { [DEFAULT_STORE_ID]: [], 'store-b': [] },
    conversations: { [DEFAULT_STORE_ID]: defaultConversation(), 'store-b': [] },
    business: { [DEFAULT_STORE_ID]: undefined, 'store-b': undefined },
  };
}
let state: DemoState = freshState();
try {
  const saved = JSON.parse(localStorage.getItem(stateKey) || 'null') as Partial<DemoState> | null;
  if (saved?.knowledge && saved.knowledge[DEFAULT_STORE_ID] && saved.knowledge['store-b']) {
    state = { knowledge: saved.knowledge, corrections: saved.corrections || {}, conversations: saved.conversations || {}, business: saved.business || {} };
    state.corrections[DEFAULT_STORE_ID] ||= []; state.corrections['store-b'] ||= [];
    state.conversations[DEFAULT_STORE_ID] ||= []; state.conversations['store-b'] ||= [];
  }
} catch { /* malformed local state starts from a clean local simulation */ }
const persist = () => { try { localStorage.setItem(stateKey, JSON.stringify(state)); } catch { /* private mode may not allow storage */ } };
const bucket = <T,>(groups: Record<string, T[]>, fallback?: () => T[]): T[] => (groups[getStoreContextSnapshot()] ||= fallback ? fallback() : []);
const items = (): Knowledge[] => bucket(state.knowledge, () => (getStoreContextSnapshot() === 'store-b' ? qingheKnowledge : baseKnowledge).map(item => ({ ...item })));
const uid = () => typeof crypto.randomUUID === 'function' ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
const isExpired = (item: Knowledge): boolean => Boolean(item.expires_at && !Number.isNaN(new Date(item.expires_at).getTime()) && new Date(item.expires_at).getTime() < Date.now());
export const cite = (item: Knowledge) => ({ id: item.id, title: item.title, snippet: item.snippet || item.content });

export function localTimeSaved(assumptions: ImpactAssumptions): ImpactEstimate {
  const daily = Math.max(0, Math.min(100000, Number(assumptions.daily_questions) || 0));
  const minutes = Math.max(0, Math.min(1440, Number(assumptions.minutes_per_question) || 0));
  const rate = Math.max(0, Math.min(1, Number(assumptions.automation_rate) || 0));
  const review = Math.max(0, Math.min(1440, Number(assumptions.review_minutes) || 0));
  const days = Math.max(0, Math.min(366, Number(assumptions.working_days) || 0));
  const monthlyQuestions = daily * days;
  const automated = monthlyQuestions * rate;
  const minutesSaved = automated * Math.max(0, minutes - review);
  return {
    monthly_questions: Math.round(monthlyQuestions), automated_questions: Math.round(automated),
    minutes_saved: Math.round(minutesSaved), hours_saved: Math.round(minutesSaved / 6) / 10,
    assumptions: { daily_questions: daily, minutes_per_question: minutes, automation_rate: rate, review_minutes: review, working_days: days }, is_demo: true, mode: 'local-calculation',
    disclaimer: '测算，非收益承诺。基于您输入的假设，不代表已验证的营收或实际节省。',
  };
}

export function parseBusinessCsv(text: string): { rows: BusinessRow[]; errors: BusinessImportError[] } {
  const lines = text.replace(/^\uFEFF/, '').split(/\r?\n/).filter(line => line.trim());
  if (!lines.length) return { rows: [], errors: [{ row: 1, field: 'file', message: 'CSV 文件为空' }] };
  const split = (line: string): string[] => {
    const cells: string[] = []; let cell = ''; let quoted = false;
    for (let i = 0; i < line.length; i++) {
      const char = line[i];
      if (char === '"') { if (quoted && line[i + 1] === '"') { cell += '"'; i++; } else quoted = !quoted; }
      else if (char === ',' && !quoted) { cells.push(cell.trim()); cell = ''; }
      else cell += char;
    }
    cells.push(cell.trim()); return cells;
  };
  const headers = split(lines[0]).map(value => value.toLowerCase());
  const required = ['date', 'item', 'revenue', 'orders', 'reviews', 'rating'];
  const errors: BusinessImportError[] = [];
  required.forEach(field => { if (!headers.includes(field)) errors.push({ row: 1, field, message: `缺少必需字段 ${field}` }); });
  if (errors.length) return { rows: [], errors };
  const rows: BusinessRow[] = [];
  lines.slice(1).forEach((line, index) => {
    const values = split(line); const rowNumber = index + 2;
    const get = (key: string) => values[headers.indexOf(key)] ?? '';
    const date = get('date'); const item = get('item');
    const revenue = Number(get('revenue')); const orders = Number(get('orders')); const reviews = Number(get('reviews')); const rating = Number(get('rating'));
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || Number.isNaN(new Date(date).getTime())) errors.push({ row: rowNumber, field: 'date', message: '日期需为 YYYY-MM-DD' });
    if (!item) errors.push({ row: rowNumber, field: 'item', message: '菜品名称不能为空' });
    if (!get('revenue') || !Number.isFinite(revenue) || revenue < 0) errors.push({ row: rowNumber, field: 'revenue', message: '营业额需为非负数字' });
    if (!get('orders') || !Number.isInteger(orders) || orders < 0) errors.push({ row: rowNumber, field: 'orders', message: '订单量需为非负整数' });
    if (!get('reviews') || !Number.isInteger(reviews) || reviews < 0) errors.push({ row: rowNumber, field: 'reviews', message: '评价数需为非负整数' });
    if (!get('rating') || !Number.isFinite(rating) || rating < 0 || rating > 5) errors.push({ row: rowNumber, field: 'rating', message: '评分需在 0—5 之间' });
    rows.push({ date, item, revenue, orders, reviews, rating });
  });
  return { rows, errors };
}

function demoChatResponse(input: string): ChatResponse {
  const text = input.trim(); const current = getStoreContextSnapshot();
  if (!text) return { answer: '请输入想问的问题。', status: 'error', citations: [], needs_human: false, mode: 'demo' };
  const human = (reason: string): ChatResponse => ({ answer: `抱歉，${reason}。我不能猜测，需要店主确认。`, status: 'needs_human', citations: [], needs_human: true, mode: 'demo' });
  if (/今天|今日|今晚|明天|明日|现在|目前|暂时|当前|待会|稍后|一会儿|马上/.test(text)) return human('本地演示知识无法确认当日或即时状态');
  if (/赔偿|退款|过敏|疗效|违法|投诉/.test(text)) return human('这个问题涉及需要店主确认的事项，我无法替门店作出承诺');
  const available = items().filter(item => item.status === 'published' && !isExpired(item));
  if (/几点|关门|营业|开门/.test(text)) {
    const match = available.find(item => item.category === 'hours');
    return match ? { answer: `根据本地演示资料：${match.content}`, status: 'answered', citations: [cite(match)], needs_human: false, mode: 'demo' } : human('本地演示门店没有可用的营业时间资料');
  }
  if (/在哪|地址|怎么走/.test(text)) {
    const match = available.find(item => item.conflict_key === 'address');
    return match ? { answer: `根据本地演示资料：${match.content}`, status: 'answered', citations: [cite(match)], needs_human: false, mode: 'demo' } : human('本地演示门店没有可用地址资料');
  }
  const knownMenu = available.filter(item => item.category === 'menu').map(item => ({ item, pattern: new RegExp(item.title) }));
  const match = knownMenu.find(entry => entry.pattern.test(text));
  if (match) return { answer: `根据本地演示菜单：${match.item.content}`, status: 'answered', citations: [cite(match.item)], needs_human: false, mode: 'demo' };
  const unknownMenu = /[\u4e00-\u9fff]{2,12}(?:牛肉面|炒饭|盖饭|拉面|水饺|火锅|披萨|汉堡|咖啡|奶茶|沙拉|汤|面|饭|鸡|鱼|肉|菜)/;
  if (unknownMenu.test(text)) return human('本地演示知识库中没有这份菜品的资料');
  if (/多少钱|价格|价钱|售价/.test(text)) return human('问题没有明确命中本地演示知识库中的菜品或服务，无法确定价格对象');
  const unknownServices = ['wifi', '会员', '包间', '停车', '发票'].filter(service => text.toLowerCase().includes(service));
  if (unknownServices.length) return human(`本地演示知识库没有${unknownServices.join('、')}的服务规则`);
  if (/配送|外卖|起送/.test(text)) {
    const delivery = available.find(item => item.category === 'delivery');
    return delivery ? { answer: `根据本地演示资料：${delivery.content}`, status: 'answered', citations: [cite(delivery)], needs_human: false, mode: 'demo' } : human('本地演示门店没有可用配送资料');
  }
  if (/预订|订位|预约|排队|等位/.test(text)) {
    const reservation = available.find(item => item.conflict_key === 'reservation');
    return reservation ? { answer: `根据本地演示资料：${reservation.content}`, status: 'answered', citations: [cite(reservation)], needs_human: false, mode: 'demo' } : human('本地演示门店没有可用预订资料');
  }
  // 清河演示门店没有鸡肉菜品，不能串用巷里小馆菜单。
  if (current === 'store-b' && /宫保鸡丁|番茄炒蛋|米饭/.test(text)) return human('青禾咖啡本地演示知识库没有巷里小馆的菜品资料');
  return human('本地演示知识库中没有找到可靠依据');
}

function businessBrief(): Brief {
  const store = storeDescriptions[getStoreContextSnapshot()] || storeDescriptions[DEFAULT_STORE_ID];
  const imported = state.business[getStoreContextSnapshot()];
  if (!imported?.rows.length) return {
    title: `${store.name}晨间经营简报（演示）`, is_demo: true, mode: 'demo',
    data_source: '静态演示包内置示例，不是真实经营数据', period: '演示周期',
    metrics: { total_questions: 18, human_handled: 4, pending_corrections: 2 },
    top_questions: [{ category: '营业时间', count: 6 }, { category: '配送', count: 4 }],
    action_items: ['导入本机模拟 CSV 后，可体验经营数据简报与自然语言分析。'],
    disclaimer: '统计仅用于展示产品结构，不代表营收、客流或真实商家效果。',
  };
  const rows = imported.rows;
  const revenue = rows.reduce((sum, row) => sum + row.revenue, 0);
  const orders = rows.reduce((sum, row) => sum + row.orders, 0);
  const reviews = rows.reduce((sum, row) => sum + row.reviews, 0);
  return {
    title: `${store.name}晨间经营简报（本机导入）`, is_demo: true, mode: 'local-import',
    data_source: `来自本机模拟导入文件「${imported.filename}」，不是线上真实经营数据`, period: `${rows[0].date} — ${rows[rows.length - 1].date}`,
    metrics: { revenue: Math.round(revenue * 100) / 100, orders, reviews, avg_order_value: orders ? Math.round(revenue / orders * 100) / 100 : 0, avg_rating: reviews ? Math.round(rows.reduce((sum, row) => sum + row.rating * row.reviews, 0) / reviews * 100) / 100 : 0 },
    top_questions: [], action_items: ['本机模拟导入仅保存在当前浏览器，刷新经营分析可复核数字。'],
    disclaimer: '本机模拟导入数据，仅用于功能演示；测算，非收益承诺。',
  };
}

export const demo = {
  correctionsState: [] as Correction[],
  conversationState: [] as Conversation[],
  stores: async (): Promise<StoreSummary[]> => FALLBACK_STORES.map(store => ({ ...store })),
  health: async (): Promise<{ status: string; mode: string; version: string }> => ({ status: 'demo', mode: 'demo', version: 'static-demo' }),
  store: async (): Promise<Store> => ({ ...(storeDescriptions[getStoreContextSnapshot()] || storeDescriptions[DEFAULT_STORE_ID]), is_demo: true }),
  knowledge: async (_draft = false): Promise<Knowledge[]> => items().map(item => ({ ...item })),
  createKnowledge: async (data: Partial<Knowledge>): Promise<Knowledge> => {
    const item = { id: `demo-${uid()}`, status: 'draft', version: 1, expires_at: null, conflict_key: null, store_id: getStoreContextSnapshot(), ...data } as Knowledge;
    items().unshift(item); persist(); return item;
  },
  updateKnowledge: async (id: string | number, data: Partial<Knowledge>): Promise<Knowledge> => {
    const index = items().findIndex(item => String(item.id) === String(id));
    const updated = { ...(index >= 0 ? items()[index] : { id }), ...data, id, status: data.status || (index >= 0 ? items()[index].status : 'draft') } as Knowledge;
    if (index >= 0) items()[index] = updated; else items().unshift(updated);
    persist(); return updated;
  },
  publish: async () => {
    items().forEach(item => { if (item.status === 'draft') { item.status = 'published'; item.version = Number(item.version || 1) + 1; } });
    persist(); return { ok: true, message: '本地模拟：草稿已在本机标记为已发布，数据未上传。' };
  },
  exportKnowledge: async (): Promise<Knowledge[]> => items().map(item => ({ ...item, is_demo: true })),
  chat: async (message: string, _sessionId: string): Promise<ChatResponse> => {
    const response = demoChatResponse(message);
    const current = getStoreContextSnapshot();
    bucket(state.conversations, conversationFallback).unshift({ id: `demo-${uid()}`, session_id: _sessionId, store_id: current, title: message, status: response.status, message_count: 2, is_demo: true, messages: [{ role: 'user', content: message }, { role: 'assistant', content: response.answer }] });
    demo.conversationState = bucket(state.conversations);
    demo.correctionsState = bucket(state.corrections);
    persist(); return response;
  },
  conversations: async (): Promise<Conversation[]> => bucket(state.conversations, conversationFallback).map(item => ({ ...item, is_demo: true })),
  corrections: async (): Promise<Correction[]> => bucket(state.corrections).map(item => ({ ...item })),
  correctConversation: async (conversationId: string | number, correction: string): Promise<Correction> => {
    const conversation = bucket(state.conversations).find(item => String(item.id) === String(conversationId));
    const item: Correction = { id: `demo-correction-${uid()}`, conversation_id: conversationId, question: conversation?.title, original_answer: conversation?.messages?.find(message => message.role === 'assistant')?.content, correction, status: 'pending', is_demo: true };
    bucket(state.corrections).unshift(item); persist(); return item;
  },
  approveCorrection: async (id: string | number) => {
    const corrections = bucket(state.corrections);
    const correction = corrections.find(item => String(item.id) === String(id));
    if (correction) {
      items().unshift({ id: `demo-approved-${uid()}`, title: correction.question || '店主纠正知识', category: '其他', content: correction.correction || '', status: 'draft', version: 1, is_demo: true });
      state.corrections[getStoreContextSnapshot()] = corrections.filter(item => String(item.id) !== String(id)); persist();
    }
    return { ok: true, message: '本地模拟：已批准为本机知识草稿，发布后生效。' };
  },
  brief: async (): Promise<Brief> => businessBrief(),
  privacy: async (): Promise<Privacy> => ({ ...privacy }),
  deleteData: async (sessionId: string) => {
    const current = getStoreContextSnapshot();
    state.conversations[current] = bucket(state.conversations).filter(item => String(item.id) !== sessionId && item.session_id !== sessionId);
    persist();
    localStorage.removeItem(`dianda-messages-${current}`); localStorage.removeItem(`dianda-session-${current}`);
    return { ok: true, message: '本地模拟：当前门店会话已从本机清除。' };
  },
  knowledgeHealth: async (): Promise<KnowledgeHealth> => {
    const list = items();
    const expired = list.filter(item => item.status === 'published' && isExpired(item));
    const expiringSoon = list.filter(item => item.status === 'published' && item.expires_at && !isExpired(item) && new Date(item.expires_at).getTime() - Date.now() <= 30 * 86400000);
    const missingExpiry = list.filter(item => item.status === 'published' && !item.expires_at);
    const groups = new Map<string, Knowledge[]>();
    list.forEach(item => { if (item.conflict_key && item.status === 'published') groups.set(item.conflict_key, [...(groups.get(item.conflict_key) || []), item]); });
    const conflicts = [...groups.entries()].filter(([, entries]) => entries.length > 1).map(([key, entries]) => ({ id: key, type: 'conflict', severity: 'warning', conflict_key: key, title: entries.map(item => item.title).join(' / '), message: `${entries.length} 条已发布知识使用相同 conflict_key，需人工复核。` }));
    const issues = [
      ...expired.map(item => ({ id: String(item.id), knowledge_id: item.id, title: item.title, type: 'expired', severity: 'error', message: `已于 ${item.expires_at} 过期，不参与本地自动回答。` })),
      ...expiringSoon.map(item => ({ id: `soon-${item.id}`, knowledge_id: item.id, title: item.title, type: 'expiring_soon', severity: 'warning', message: '将在 30 天内过期。' })),
      ...missingExpiry.map(item => ({ id: `missing-${item.id}`, knowledge_id: item.id, title: item.title, type: 'missing_expiry', severity: 'info', message: '未设置有效期；长期有效知识可保留为空。' })),
      ...conflicts,
    ];
    const penalty = Math.min(100, expired.length * 25 + conflicts.length * 20 + expiringSoon.length * 5);
    return { score: Math.max(0, 100 - penalty), total: list.length, published: list.filter(item => item.status === 'published').length, draft: list.filter(item => item.status === 'draft').length, expired: expired.length, expiring_soon: expiringSoon.length, missing_expiry: missingExpiry.length, conflicts: conflicts.length, issues, summary: '本地模拟健康检查：过期与冲突会扣分，无有效期仅作提醒。', is_demo: true, mode: 'local-calculation' };
  },
  businessTemplate: async (): Promise<void> => {
    const csv = 'date,item,revenue,orders,reviews,rating\n2026-12-01,宫保鸡丁,380,10,3,4.8\n2026-12-01,米饭,30,10,1,5.0\n';
    const url = URL.createObjectURL(new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a'); link.href = url; link.download = 'dianda-business-template-demo.csv'; link.click(); URL.revokeObjectURL(url);
  },
  businessImport: async (file: File): Promise<BusinessImportResult> => {
    if (!file.name.toLowerCase().endsWith('.csv')) return { ok: false, errors: [{ row: 1, field: 'file', message: '仅支持 CSV 文件' }] };
    if (file.size > 5 * 1024 * 1024) return { ok: false, errors: [{ row: 1, field: 'file', message: '本地模拟文件不能超过 5MB' }] };
    const parsed = parseBusinessCsv(await file.text());
    if (!parsed.rows.length) return { ok: false, imported: 0, errors: parsed.errors.length ? parsed.errors : [{ row: 1, message: '没有可导入的数据行' }] };
    if (parsed.errors.length) return { ok: false, imported: 0, rejected: parsed.rows.length, errors: parsed.errors };
    const current = getStoreContextSnapshot();
    state.business[current] = { rows: parsed.rows, importedAt: new Date().toISOString(), filename: file.name };
    persist();
    return { ok: true, imported: parsed.rows.length, message: '本地模拟导入成功，仅保存在当前浏览器。', is_demo: true };
  },
  businessInsights: async (question: string): Promise<BusinessInsight> => {
    const imported = state.business[getStoreContextSnapshot()];
    if (!imported?.rows.length) return { status: 'needs_data', answer: '当前门店没有导入经营数据。请先下载 CSV 模板并在本机模拟导入；不会用演示数字编造分析。', data_source: '无导入数据', is_demo: true, mode: 'local-demo' };
    const rows = imported.rows;
    const totalRevenue = rows.reduce((sum, row) => sum + row.revenue, 0);
    const totalOrders = rows.reduce((sum, row) => sum + row.orders, 0);
    const itemTotals = new Map<string, { revenue: number; orders: number; reviews: number }>();
    rows.forEach(row => { const item = itemTotals.get(row.item) || { revenue: 0, orders: 0, reviews: 0 }; item.revenue += row.revenue; item.orders += row.orders; item.reviews += row.reviews; itemTotals.set(row.item, item); });
    const top = [...itemTotals.entries()].sort((a, b) => b[1].revenue - a[1].revenue)[0];
    const reviewTotal = rows.reduce((sum, row) => sum + row.reviews, 0);
    const avgRating = reviewTotal ? rows.reduce((sum, row) => sum + row.rating * row.reviews, 0) / reviewTotal : 0;
    const lowRated = [...itemTotals.entries()].sort((a, b) => a[1].reviews - b[1].reviews).find(([, value]) => value.reviews > 0);
    let answer = `本机模拟导入的 ${rows.length} 行数据显示：营业额 ${totalRevenue.toFixed(2)} 元，订单 ${totalOrders} 单，客单价 ${(totalOrders ? totalRevenue / totalOrders : 0).toFixed(2)} 元，平均评分 ${avgRating.toFixed(2)}。`;
    if (/菜|商品|卖|哪些|关注/.test(question)) answer += ` 营业额最高的是「${top?.[0] || '无'}」${top ? `（${top[1].revenue.toFixed(2)} 元）` : ''}；${lowRated ? `评价样本较少的是「${lowRated[0]}」（${lowRated[1].reviews} 条），建议先补充样本再判断。` : '暂无可比较的评价数据。'}`;
    if (/昨天|今日|今天/.test(question)) {
      const dates = [...new Set(rows.map(row => row.date))].sort();
      answer += ` 数据最新日期为 ${dates[dates.length - 1] || '无'}；本地分析不把历史日期冒充“昨天”。`;
    }
    return { status: 'answered', answer: `${answer} 以上仅为本地模拟导入数据的确定性计算，不是线上经营结果，也不构成收益承诺。`, data_source: `本机模拟导入：${imported.filename}`, metrics: { revenue: totalRevenue, orders: totalOrders, avg_rating: Math.round(avgRating * 100) / 100 }, is_demo: true, mode: 'local-calculation' };
  },
  impactEstimate: async (assumptions: ImpactAssumptions): Promise<ImpactEstimate> => localTimeSaved(assumptions),
  resetLocalData: () => { state = freshState(); persist(); },
};
