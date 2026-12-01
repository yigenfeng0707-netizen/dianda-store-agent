import { useCallback, useEffect, useRef, useState } from 'react';
import Icon from '../components/Icon';
import { EmptyState, ErrorState, Loading, SectionTitle } from '../components/Common';
import { client } from '../lib/client';
import { useStoreContext } from '../lib/store-context';
import type { BusinessImportResult, BusinessInsight } from '../lib/types';
import { completeReviewTask, useReviewTask } from './Review';

const examples = ['昨天卖得怎样？', '哪些菜该关注？'];
export default function Business({ demo, online }: { demo: boolean; online: boolean }) {
  const { storeId, currentStore } = useStoreContext();
  const [question, setQuestion] = useState('昨天卖得怎样？');
  const [result, setResult] = useState<BusinessInsight | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [importResult, setImportResult] = useState<BusinessImportResult | null>(null);
  const [uploading, setUploading] = useState(false);
  const [templateError, setTemplateError] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  const [completedTasks, setCompletedTasks] = useState<string[]>([]);
  useReviewTask(online);
  const load = useCallback(async () => {
    setLoading(true); setError(''); setResult(null);
    try { setResult(await client.businessInsights(question)); }
    catch (e) { setError(e instanceof Error ? e.message : '经营分析暂时不可用'); }
    finally { setLoading(false); }
  }, [question]);
  useEffect(() => { setImportResult(null); void load(); }, [storeId, load]);
  async function upload(file: File | undefined) {
    if (!file) return;
    setUploading(true); setError(''); setImportResult(null);
    try {
      const response = await client.businessImport(file);
      setImportResult(response);
      if (response.ok === true) {
        setCompletedTasks(completeReviewTask('csv-import', online).map(event => event.task_id));
        setQuestion('昨天卖得怎样？'); setResult(null);
      } else if (response.ok === undefined && !response.errors?.length && response.success !== false) {
        setCompletedTasks(completeReviewTask('csv-import', online).map(event => event.task_id));
      }
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : '上传失败'); }
    finally { setUploading(false); if (fileRef.current) fileRef.current.value = ''; }
  }
  const sourceLabel = result?.is_demo === true || demo ? '本地/演示数据' : result?.data_source || '后端未声明数据来源';
  const insightErrors = importResult?.errors?.map((item, index) => typeof item === 'string' ? { key: index, message: item } : { key: index, ...item }) || [];
  return (
    <div className="dashboard page-width business-page">
      <section className="dashboard-heading"><div><span className="eyebrow">BUSINESS DATA</span><h1>用数据复盘经营。</h1><p>当前门店：{currentStore?.name || storeId}。只分析已导入数据；没有数据时明确提示，不编造数字。</p></div><button className="button secondary" onClick={async () => { setTemplateError(''); try { await client.businessTemplate(); } catch (e) { setTemplateError(e instanceof Error ? e.message : '模板下载失败'); } }}><Icon name="download" size={16}/>下载 CSV 模板</button></section>
      {demo && <div className="data-warning"><Icon name="alert" size={17}/><span><strong>本地模拟导入</strong> · 文件只在当前浏览器解析，不会上传；不可作为线上经营数据。</span></div>}
      {templateError && <div className="inline-notice"><Icon name="alert" size={15}/>{templateError}</div>}
      <div className="business-grid">
        <section className="panel upload-panel"><SectionTitle eyebrow="STEP 01" title="导入经营数据" description="支持 UTF-8 CSV。必需字段：date、item、revenue、orders、reviews、rating。"/>
          <input ref={fileRef} className="file-input" type="file" accept=".csv,text/csv" aria-label="选择经营数据 CSV" onChange={event => upload(event.target.files?.[0])}/>
          <button className="button primary full" disabled={uploading} onClick={() => fileRef.current?.click()}><Icon name="plus" size={17}/>{uploading ? '正在校验与导入…' : '选择 CSV 文件'}</button>
          {importResult && <div className={importResult.ok === false ? 'import-result error' : 'import-result'} role="status"><strong>{importResult.ok === false ? '导入未完成' : importResult.ok === true ? `已导入 ${importResult.imported ?? importResult.imported_rows ?? importResult.row_count ?? '—'} 行` : '请求已返回，请以下游数据为准'}</strong>{importResult.message && <p>{importResult.message}</p>}{importResult.is_demo && <small>本地模拟结果，不是后端真实数据。</small>}
            {insightErrors.length > 0 && <div className="import-errors"><p>请修正以下问题后重新上传：</p><ul>{insightErrors.slice(0, 50).map(item => <li key={item.key}>第 {item.row ?? item.line ?? '—'} 行{item.field ? ` · ${item.field}` : ''}：{item.message || item.error || '字段无效'}</li>)}</ul>{insightErrors.length > 50 && <small>仅展示前 50 条错误。</small>}</div>}
          </div>}
          <div className="editor-note"><Icon name="shield" size={16}/>请勿在 CSV 中填写顾客姓名、手机号等个人信息。空文件、缺列、负数和越界评分都会被拦截。</div>
        </section>
        <section className="panel insight-panel"><SectionTitle eyebrow="STEP 02" title="自然语言经营分析" description={`数据来源：${sourceLabel}`}/>
          <form className="insight-form" onSubmit={event => { event.preventDefault(); if (question.trim()) void load(); }}><label htmlFor="business-question">你的问题</label><div><input id="business-question" value={question} maxLength={300} onChange={event => setQuestion(event.target.value)} placeholder="例如：哪些菜该关注？"/><button className="button primary" disabled={loading || !question.trim()}>{loading ? '分析中…' : '分析'}</button></div></form>
          <div className="filter-pills insight-examples">{examples.map(text => <button key={text} onClick={() => { setQuestion(text); setResult(null); setLoading(true); client.businessInsights(text).then(setResult).catch(e => setError(e.message)).finally(() => setLoading(false)); }}>{text}</button>)}</div>
          {loading ? <Loading label="正在基于导入数据计算"/> : error ? <ErrorState message={error} onRetry={load}/> : result?.status === 'needs_data' ? <EmptyState title="当前门店还没有导入数据" description={result.answer || '请先下载模板并导入 CSV，不会用演示数字代替真实分析。'}/> : result ? <div className="insight-answer"><span className={`status-tag ${result.is_demo ? 'draft' : 'published'}`}>{result.is_demo ? '演示/本地计算' : result.mode === 'demo' ? '后端演示模式' : '导入数据分析'}</span><p>{result.answer || result.summary || '接口未返回分析正文。'}</p>{result.metrics && <div className="metric-grid">{Object.entries(result.metrics).map(([key, value]) => <div key={key}><small>{key}</small><strong>{String(value)}</strong></div>)}</div>}<small>来源：{result.data_source || '接口未声明'} · 分析不构成收益承诺</small><button className="button secondary small" onClick={() => setCompletedTasks(completeReviewTask('business-insight', online).map(event => event.task_id))}>{completedTasks.includes('business-insight') ? '经营分析已标记完成' : '标记经营分析已完成'}</button></div> : <EmptyState title="暂无分析结果" description="输入问题并点击分析。"/>}
        </section>
      </div>
    </div>
  );
}
