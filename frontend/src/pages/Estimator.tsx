import { useEffect, useState } from 'react';
import Icon from '../components/Icon';
import { SectionTitle } from '../components/Common';
import { client } from '../lib/client';
import { localTimeSaved } from '../lib/demo';
import { useStoreContext } from '../lib/store-context';
import type { ImpactAssumptions, ImpactEstimate } from '../lib/types';

const defaults: ImpactAssumptions = { daily_questions: 30, minutes_per_question: 3, automation_rate: 0.5, review_minutes: 0.5, working_days: 26 };
const fields: Array<{ key: keyof ImpactAssumptions; label: string; min: number; max: number; step: number; suffix: string }> = [
  { key: 'daily_questions', label: '每日重复咨询量', min: 0, max: 100000, step: 1, suffix: '次/天' },
  { key: 'minutes_per_question', label: '原人工处理单次耗时', min: 0, max: 1440, step: 0.5, suffix: '分钟' },
  { key: 'automation_rate', label: '可自动回答比例', min: 0, max: 1, step: 0.05, suffix: '比例 0—1' },
  { key: 'review_minutes', label: '自动回答后复核耗时', min: 0, max: 1440, step: 0.5, suffix: '分钟/次' },
  { key: 'working_days', label: '每月营业天数', min: 0, max: 366, step: 1, suffix: '天/月' },
];
export default function Estimator({ demo }: { demo: boolean }) {
  const { storeId, currentStore } = useStoreContext();
  const [assumptions, setAssumptions] = useState(defaults);
  const [result, setResult] = useState<ImpactEstimate>(() => localTimeSaved(defaults));
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [source, setSource] = useState<'online' | 'local'>('local');
  useEffect(() => { if (!demo) setResult(localTimeSaved(assumptions)); }, [storeId, demo]);
  function update(key: keyof ImpactAssumptions, raw: string) {
    const next = { ...assumptions, [key]: raw === '' ? 0 : Number(raw) };
    setAssumptions(next); setResult(localTimeSaved(next));
  }
  async function calculate() {
    setLoading(true); setError('');
    try {
      const response = await client.impactEstimate({ ...assumptions });
      if (typeof response.hours_saved === 'number') { setResult({ ...response, disclaimer: '测算，非收益承诺。接口结果仍需结合实际流程验证。', is_demo: response.is_demo ?? demo }); setSource(response.is_demo ? 'local' : 'online'); }
      else { setResult({ ...localTimeSaved(assumptions), mode: 'local-fallback', disclaimer: '后端未返回可读的 hours_saved，当前展示本机公式测算。测算，非收益承诺。' }); setSource('local'); }
    } catch (e) { setError(`${e instanceof Error ? e.message : '估算接口不可用'}。当前数字为本机公式测算，未使用后端结果。`); setSource('local'); setResult(localTimeSaved(assumptions)); }
    finally { setLoading(false); }
  }
  const hours = typeof result.hours_saved === 'number' ? result.hours_saved : 0;
  return (
    <div className="dashboard page-width estimator-page">
      <section className="dashboard-heading"><div><span className="eyebrow">TIME SAVED ESTIMATOR</span><h1>时间节省，透明测算。</h1><p>当前门店：{currentStore?.name || storeId}。修改所有假设，公式与结果同步可见。</p></div></section>
      <div className="estimate-disclaimer"><Icon name="alert" size={19}/><div><strong>测算，非收益承诺</strong><p>以下是条件计算，不是已实现收益，也不代表营收提升。请用实际咨询量、处理时长和人工复核成本替换假设。</p></div></div>
      {error && <div className="data-warning"><Icon name="alert" size={16}/>{error}</div>}
      <div className="estimator-grid"><section className="panel"><SectionTitle eyebrow="EDITABLE ASSUMPTIONS" title="编辑公式假设" description="自动回答量 = 每日咨询量 × 可自动回答比例 × 营业天数"/><form onSubmit={event => { event.preventDefault(); void calculate(); }}><div className="assumption-grid">{fields.map(field => <label key={field.key}>{field.label}<div className="input-suffix"><input type="number" min={field.min} max={field.max} step={field.step} value={assumptions[field.key]} onChange={event => update(field.key, event.target.value)}/><span>{field.suffix}</span></div></label>)}</div><div className="formula-box">每月节省分钟 = 每日咨询量 × 营业天数 × 自动回答比例 ×（原单次耗时 − 自动回答后复核耗时）<br/>每月节省小时 = 每月节省分钟 ÷ 60</div><button className="button primary" disabled={loading}>{loading ? '正在请求测算接口…' : '调用测算接口并核对'}</button><small className="estimate-source">{source === 'online' ? '当前数字来自后端测算接口，仍不是收益承诺。' : '当前数字为本机公式测算；后端不可用时明确降级，不冒充接口结果。'}</small></form></section>
        <section className="estimate-result" aria-live="polite"><span className="eyebrow">ESTIMATED RESULT</span><strong>{hours.toLocaleString('zh-CN', { maximumFractionDigits: 1 })}</strong><span>小时 / 月</span><div className="estimate-result-detail"><p>覆盖咨询 <b>{Number(result.monthly_questions || 0).toLocaleString('zh-CN')}</b> 次</p><p>自动回答 <b>{Number(result.automated_questions || 0).toLocaleString('zh-CN')}</b> 次</p><p>节省 <b>{Number(result.minutes_saved || 0).toLocaleString('zh-CN')}</b> 分钟</p></div><div className="estimate-stamp">测算，非收益承诺</div><small>{result.disclaimer || '所有假设由用户输入，结果仅作流程测算。'}</small></section>
      </div>
    </div>
  );
}
