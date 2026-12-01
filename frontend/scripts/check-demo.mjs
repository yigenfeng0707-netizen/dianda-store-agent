import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

// 隔离模块初始化时的浏览器存储，测试不依赖真实浏览器数据。
const memory = new Map();
globalThis.localStorage = {
  getItem: key => memory.has(key) ? memory.get(key) : null,
  setItem: (key, value) => memory.set(key, String(value)),
  removeItem: key => memory.delete(key),
};
globalThis.sessionStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const { demo, parseBusinessCsv, localTimeSaved } = await import('../src/lib/demo.ts');
const { setStoreContextSnapshot, DEFAULT_STORE_ID } = await import('../src/lib/store-context-core.ts');
const { readReviewEvents, recordReviewEvent, clearReviewEvents } = await import('../src/lib/review-events.ts');

const cases = [
  ['你们几点关门？', 'answered'], ['今天宫保鸡丁多少钱', 'needs_human'], ['明天米饭多少钱', 'needs_human'],
  ['今天营业吗', 'needs_human'], ['现在可以配送吗', 'needs_human'], ['招牌海鲜面多少钱', 'needs_human'],
  ['牛肉面多少钱', 'needs_human'], ['有没有佛跳墙', 'needs_human'], ['佛跳墙多少钱', 'needs_human'],
  ['有酸辣粉吗', 'needs_human'], ['有麻辣香锅吗', 'needs_human'], ['店里有烤鸭吗', 'needs_human'],
  ['有什么不辣的菜', 'needs_human'], ['宫保鸡丁多少钱', 'answered'], ['番茄炒蛋多少钱', 'answered'],
  ['米饭多少钱', 'answered'], ['多少钱', 'needs_human'], ['价格怎么样', 'needs_human'],
  ['可以配送吗', 'answered'], ['需要提前预订吗', 'answered'], ['可以赔偿吗', 'needs_human'], ['有包间吗', 'needs_human'],
];
let assertionCount = 0;
for (const [question, expected] of cases) {
  const result = await demo.chat(question, 'assertion-session');
  assert.equal(result.status, expected, `${question} 应返回 ${expected}，实际 ${result.status}`);
  assert.equal(result.mode, 'demo');
  assert.equal(result.needs_human, expected === 'needs_human', `${question} needs_human 不一致`);
  if (expected === 'needs_human') assert.equal(result.citations.length, 0, `${question} 转人工不得带引用`);
  assertionCount += 4;
}
assert.match((await demo.chat('米饭多少钱', 'assertion-session')).answer, /米饭售价3元/);
assert.match((await demo.chat('可以配送吗', 'assertion-session')).answer, /配送费3元/);
assertionCount += 2;

// 门店目录与上下文隔离。
demo.resetLocalData();
setStoreContextSnapshot(DEFAULT_STORE_ID);
const stores = await demo.stores();
assert.equal(stores.length, 2);
assert.ok(stores.every(store => store.is_demo === true));
const xiangli = await demo.store();
assert.equal(xiangli.name, '巷里小馆');
await demo.chat('宫保鸡丁多少钱', 'isolation-a');
setStoreContextSnapshot('store-b');
const qinghe = await demo.store();
assert.equal(qinghe.name, '青禾咖啡');
assert.notEqual(qinghe.name, xiangli.name);
const crossStore = await demo.chat('宫保鸡丁多少钱', 'isolation-b');
assert.equal(crossStore.status, 'needs_human', '第二门店不得命中第一门店菜品');
assert.equal(crossStore.citations.length, 0);
const qingheNoodles = await demo.chat('手冲咖啡多少钱', 'isolation-b');
assert.equal(qingheNoodles.status, 'answered');
assert.match(qingheNoodles.answer, /32元/);
assert.match((await demo.chat('你们几点关门？', 'isolation-b')).answer, /08:30—21:30/);
assert.match((await demo.chat('桂花拿铁多少钱', 'isolation-b')).answer, /28元/);
assert.match((await demo.chat('可以配送吗', 'isolation-b')).answer, /配送费4元/);
assert.ok((await demo.conversations()).every(item => item.store_id === 'store-b'), '会话按门店隔离');
assert.ok((await demo.knowledge()).every(item => item.id.startsWith('qinghe-')));
setStoreContextSnapshot(DEFAULT_STORE_ID);
assert.ok((await demo.conversations()).every(item => item.store_id === DEFAULT_STORE_ID), '切回门店恢复本门店会话');
assert.ok((await demo.knowledge()).some(item => item.id === 'demo-k3'));
assertionCount += 15;

// 健康检查：过期知识不参与自动回答；缺失有效期与冲突可解释。
const expired = await demo.knowledge();
assert.ok(expired.some(item => item.expires_at === '2026-11-30'));
const healthBefore = await demo.knowledgeHealth();
assert.equal(healthBefore.expired, 1);
assert.ok(healthBefore.issues.some(issue => issue.type === 'expired'));
assert.ok(healthBefore.score < 100);
const conflict = await demo.createKnowledge({ title: '重复配送规则', content: '另一条冲突配送规则', category: 'delivery', status: 'published', conflict_key: 'delivery' });
assert.ok(conflict.conflict_key);
const healthConflict = await demo.knowledgeHealth();
assert.ok(healthConflict.conflicts >= 1);
assert.ok(healthConflict.issues.some(issue => issue.type === 'conflict'));
const missingHealth = await demo.knowledgeHealth();
assert.ok(missingHealth.missing_expiry >= 1);
assertionCount += 8;

// CSV 负例与门店导入隔离。
const header = 'date,item,revenue,orders,reviews,rating';
assert.equal(parseBusinessCsv('').errors[0].field, 'file');
assert.ok(parseBusinessCsv('date,item\n2026-12-01,米饭').errors.some(error => error.field === 'revenue'));
const badCsv = parseBusinessCsv(`${header}\n2026-99-99,米饭,-3,-1,2,9`);
assert.ok(badCsv.errors.some(error => error.field === 'date'));
assert.ok(badCsv.errors.some(error => error.field === 'revenue'));
assert.ok(badCsv.errors.some(error => error.field === 'orders'));
assert.ok(badCsv.errors.some(error => error.field === 'rating'));
const badImport = await demo.businessImport(new File([`${header}\nbad,米饭,1,1,1,5`], 'bad.csv', { type: 'text/csv' }));
assert.equal(badImport.ok, false);
assert.ok(badImport.errors.length > 0);
const validCsv = `${header}\n2026-12-01,宫保鸡丁,380,10,3,4.8\n2026-12-01,米饭,30,10,1,5`;
const validImport = await demo.businessImport(new File([validCsv], 'valid.csv', { type: 'text/csv' }));
assert.equal(validImport.ok, true);
assert.equal(validImport.imported, 2);
const insight = await demo.businessInsights('哪些菜该关注？');
assert.match(insight.answer, /宫保鸡丁/);
assert.equal(insight.is_demo, true);
assert.match(insight.answer, /不是线上经营结果/);
setStoreContextSnapshot('store-b');
const noData = await demo.businessInsights('昨天卖得怎样？');
assert.equal(noData.status, 'needs_data');
assert.match(noData.answer, /不会用演示数字编造分析/);
assert.equal((await demo.brief()).is_demo, true);
setStoreContextSnapshot(DEFAULT_STORE_ID);
assert.match((await demo.businessInsights('昨天卖得怎样？')).answer, /不把历史日期冒充“昨天”/);
assertionCount += 17;

// 透明测算：默认公式、边界与承诺声明。
const estimate = localTimeSaved({ daily_questions: 30, minutes_per_question: 3, automation_rate: 0.5, review_minutes: 0.5, working_days: 26 });
assert.equal(estimate.minutes_saved, 975);
assert.equal(estimate.hours_saved, 16.3);
assert.match(estimate.disclaimer, /测算，非收益承诺/);
const clamped = localTimeSaved({ daily_questions: -10, minutes_per_question: 1, automation_rate: 9, review_minutes: 5, working_days: 999 });
assert.ok(clamped.minutes_saved >= 0);
assert.equal(clamped.assumptions.working_days, 366);
assert.equal((await demo.impactEstimate({ daily_questions: 30, minutes_per_question: 3, automation_rate: 0.5, review_minutes: 0.5, working_days: 26 })).is_demo, true);
assertionCount += 6;

// 本机匿名评审事件，不记录提问或个人数据。
clearReviewEvents();
const events = recordReviewEvent('csv-import', 'completed', DEFAULT_STORE_ID, false);
assert.equal(events.length, 1);
assert.equal(events[0].anonymous, true);
assert.equal(events[0].mode, 'static-demo');
assert.equal(readReviewEvents().length, 1);
assert.ok(!JSON.stringify(events).includes('宫保鸡丁'));
assertionCount += 5;

// 前端不管理 Agent ask 调用；真实性文案必须保留在构建源码中。
const apiSource = await readFile(new URL('../src/lib/api.ts', import.meta.url), 'utf8');
assert.ok(!apiSource.includes('/api/agent/ask'));
const publicPathsBlock = apiSource.match(/const PUBLIC_PATHS = new Set\(\[([\s\S]*?)\]\);/)?.[1] || '';
assert.ok(publicPathsBlock.includes("'/api/business/template'"), 'CSV 模板保持公开');
for (const path of ['/api/business/insights', '/api/knowledge/health', '/api/impact/estimate']) {
  assert.ok(!publicPathsBlock.includes(path), `${path} 必须要求管理员令牌`);
}
assert.match(apiSource, /headers\.set\('X-Admin-Token', getAdminToken\(\)\)/, '管理请求自动携带管理员令牌');
const reviewSource = await readFile(new URL('../src/pages/Review.tsx', import.meta.url), 'utf8');
assert.match(reviewSource, /本机评审事件，不是真实用户数据/);
const businessSource = await readFile(new URL('../src/pages/Business.tsx', import.meta.url), 'utf8');
assert.match(businessSource, /不会用演示数字编造分析|不会用演示数字代替真实分析/);
const estimatorSource = await readFile(new URL('../src/pages/Estimator.tsx', import.meta.url), 'utf8');
assert.match(estimatorSource, /测算，非收益承诺/);
assertionCount += 5;

console.log(`PASS: ${cases.length} chat guardrail cases + ${assertionCount} static demo isolation/governance/import/evidence assertions`);
