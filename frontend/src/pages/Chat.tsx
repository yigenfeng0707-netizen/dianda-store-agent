import { useEffect, useRef, useState } from 'react';
import Icon from '../components/Icon';
import { Modal } from '../components/Common';
import { client } from '../lib/client';
import type { ChatMessage, Store } from '../lib/types';
import { useStoreContext } from '../lib/store-context';
import { useReviewTask } from './Review';

const sessionKey = (id: string) => `dianda-session-${id}`;
const messageKey = (id: string) => `dianda-messages-${id}`;
const suggestionsByStore: Record<string, string[]> = {
  'store-b': ['你们几点关门？', '桂花拿铁多少钱？', '可以配送吗？', '有手冲咖啡吗？'],
};
const defaultSuggestions = ['你们几点关门？', '宫保鸡丁多少钱？', '可以配送吗？', '需要提前预订吗？'];
const uid = () => typeof crypto.randomUUID === 'function' ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
const time = () => new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
function sessionId(storeId: string) {
  const key = sessionKey(storeId);
  let id = localStorage.getItem(key);
  if (!id || !UUID_PATTERN.test(id)) {
    if (id) localStorage.removeItem(messageKey(storeId));
    id = crypto.randomUUID();
    localStorage.setItem(key, id);
  }
  return id;
}
function loadMessages(storeId: string): ChatMessage[] { try { const raw = localStorage.getItem(messageKey(storeId)); return raw ? JSON.parse(raw) : []; } catch { return []; } }

export default function Chat({ demo = false }: { demo?: boolean }) {
  const { storeId, currentStore } = useStoreContext();
  const suggestions = suggestionsByStore[storeId] || defaultSuggestions;
  useReviewTask(!demo);
  const [messages, setMessages] = useState<ChatMessage[]>(() => loadMessages(storeId));
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [store, setStore] = useState<Store | null>(null);
  const [storeError, setStoreError] = useState('');
  const [notice, setNotice] = useState('');
  const [showPrivacy, setShowPrivacy] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { setMessages(loadMessages(storeId)); setStore(null); setStoreError(''); setNotice(''); }, [storeId]);
  useEffect(() => { localStorage.setItem(messageKey(storeId), JSON.stringify(messages.slice(-60))); bottomRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages, sending, storeId]);
  useEffect(() => { client.store().then(setStore).catch((e: Error) => setStoreError(e.message)); }, []);
  const storeName = store?.name || store?.store_name || currentStore?.name || '当前门店';

  async function send(text: string) {
    const message = text.trim();
    if (!message || sending) return;
    setNotice('');
    const userMessage: ChatMessage = { id: uid(), role: 'user', text: message, time: time() };
    setMessages(prev => [...prev, userMessage]);
    setInput('');
    setSending(true);
    try {
      const response = await client.chat(message, sessionId(storeId));
      if (response.citations?.length) window.dispatchEvent(new CustomEvent('review-events-updated'));
      setMessages(prev => [...prev, { id: uid(), role: 'assistant', text: response.answer, time: time(), response }]);
    } catch (error) {
      const text = error instanceof Error ? error.message : '发送失败，请稍后重试';
      setMessages(prev => [...prev, { id: uid(), role: 'assistant', text: '消息没有成功发送。你可以稍后重试，或联系店主确认。', time: time(), failed: true }]);
      setNotice(text);
    } finally { setSending(false); inputRef.current?.focus(); }
  }

  async function reset() {
    const id = sessionId(storeId);
    setNotice('正在删除会话数据…');
    try {
      const result = await client.deleteData(id) as { deleted?: boolean; deleted_conversations?: number };
      if (result?.deleted === false) throw new Error('后端未确认删除');
      localStorage.removeItem(messageKey(storeId));
      localStorage.removeItem(sessionKey(storeId));
      setMessages([]);
      setNotice(result?.deleted_conversations === 0 ? '本机会话已清除，后端未找到对应记录。' : '本机会话已清除，后端会话数据已删除。');
    } catch (error) {
      setNotice(`本机记录已保留，删除失败：${error instanceof Error ? error.message : '请稍后重试'}。`);
    }
  }

  return (
    <div className="chat-page">
      <aside className="chat-context">
        <span className="eyebrow">顾客问答</span><h1>有什么想问的，<br/>尽管问店答。</h1><p>依据{storeName}已发布的资料回答。遇到不确定的事，会请你找店主确认。</p>
        <div className="context-store"><span className="store-icon"><Icon name="pin" size={20}/></span><div><strong>{storeName}</strong><small>{store?.address || currentStore?.description || (storeError ? '门店资料暂时不可用' : '正在读取门店资料…')}</small>{store?.is_demo !== false && <em className="inline-demo-tag">演示门店 · 非真实商户</em>}</div></div>
        <div className="context-rules"><p><Icon name="book" size={17}/>回答基于门店知识，并标注引用</p><p><Icon name="shield" size={17}/>不猜测价格、库存或赔偿承诺</p><p><Icon name="chat" size={17}/>需要时明确转交店主</p></div>
        <button className="privacy-link" onClick={() => setShowPrivacy(true)}><Icon name="lock" size={15}/>隐私与数据说明</button>
        <small className="context-footnote">原型内测 · 请勿输入敏感个人信息</small>
      </aside>
      <section className="conversation-panel">
        <header className="conversation-header"><span className="preview-avatar"><Icon name="leaf" size={19}/></span><div><strong>店答 · {storeName}</strong><small><span className="status-dot"/>{demo ? '本地模拟问答 · 非真实后端数据' : '依据当前门店知识回答'}</small></div><button className="icon-button" onClick={reset} title="清除并删除本机会话" aria-label="清除会话"><Icon name="trash" size={18}/></button></header>
        <div className="message-scroll" aria-live="polite">
          {messages.length === 0 && <div className="welcome"><span className="welcome-mark"><Icon name="leaf" size={30}/></span><span className="eyebrow">欢迎来到店答</span><h2>你好，我是店答。</h2><p>关于菜单、营业时间、配送或预订，<br/>你可以这样问我。</p><div className="suggestion-grid">{suggestions.map(q => <button key={q} onClick={() => send(q)}>{q}<Icon name="arrow" size={15}/></button>)}</div><small><Icon name="shield" size={13}/>{demo ? '本地模拟：我只根据本机演示门店资料作答' : '我只根据门店已发布的资料作答'}</small></div>}
          {messages.map(message => message.role === 'user' ? <div className="message-row user" key={message.id}><div className="bubble user-bubble">{message.text}</div><time>{message.time}</time></div> : <div className="message-row assistant" key={message.id}><span className="message-avatar"><Icon name="leaf" size={16}/></span><div className="assistant-content"><div className="bubble assistant-bubble">{message.text}</div>{message.response?.citations?.length ? <div className="citations"><span className="citation-title"><Icon name="book" size={13}/>知识依据</span>{message.response.citations.map(citation => <details key={citation.id}><summary><span><strong>{citation.title}</strong><small>{citation.snippet}</small></span><Icon name="arrow" size={14}/></summary><p>{citation.snippet}</p><small>条目 ID：{citation.id}</small></details>)}</div> : null}{message.response?.needs_human && <div className="human-notice"><Icon name="chat" size={18}/><div><strong>已标记为需要店主确认</strong><p>店答不会替门店作出没有依据的承诺。店主可在工作台查看这条会话并纠正回答。</p></div></div>}{message.failed && <span className="failed-label"><Icon name="alert" size={13}/>发送失败</span>}<time>{message.time}{message.response?.mode === 'demo' ? ' · 确定性演示' : message.response?.mode === 'live' ? ' · 真实模型' : ''}</time></div></div>)}
          {sending && <div className="message-row assistant"><span className="message-avatar"><Icon name="leaf" size={16}/></span><div className="typing"><span/><span/><span/><small>正在查阅门店资料</small></div></div>}
          {notice && <div className="inline-notice"><Icon name="alert" size={15}/>{notice}</div>}
          <div ref={bottomRef}/>
        </div>
        <div className="composer-area">{messages.length > 0 && <div className="quick-questions">{suggestions.slice(0, 3).map(q => <button key={q} disabled={sending} onClick={() => send(q)}>{q}</button>)}</div>}<form className="composer" onSubmit={e => { e.preventDefault(); send(input); }}><textarea ref={inputRef} value={input} maxLength={500} rows={1} onChange={e => setInput(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(input); } }} placeholder="问问营业时间、菜单或服务规则…" aria-label="输入问题"/><button type="submit" className="send-button" disabled={!input.trim() || sending} aria-label="发送"><Icon name="send" size={19}/></button></form><div className="composer-hint"><span>Enter 发送 · Shift + Enter 换行</span><span><Icon name="shield" size={12}/>请勿输入身份证、手机号等敏感信息</span></div></div>
      </section>
      {showPrivacy && <Modal title="隐私与数据说明" description="你的提问仅用于门店知识检索。演示包不会上传输入内容。" onClose={() => setShowPrivacy(false)}><div className="privacy-copy"><p>在线服务只保留完成问答所需的会话与回答，不主动索取身份证、手机号或完整住址。</p><p>本机消息保存在浏览器 localStorage 中。点击会话右上角删除按钮，可清除本机记录并请求后端删除对应会话数据。</p><p>当前为产品原型测试阶段，经营简报中的数字均为明确标注的演示数据。</p></div><button className="button primary full" onClick={() => setShowPrivacy(false)}>我知道了</button></Modal>}
    </div>
  );
}
