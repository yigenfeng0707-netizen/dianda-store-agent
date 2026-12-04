import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import Icon from '../components/Icon';
import { client } from '../lib/client';
import type { Store } from '../lib/types';
import { useStoreContext } from '../lib/store-context';

const questions = ['你们几点关门？', '宫保鸡丁多少钱？', '可以配送吗？', '在哪里停车？'];
const principles = [
  { icon: 'book', title: '只查自家资料', text: '以已发布知识为事实来源，不靠模型臆造门店信息。' },
  { icon: 'shield', title: '每句都有依据', text: '事实性回答附上引用卡片，来源、内容清晰可追溯。' },
  { icon: 'chat', title: '不懂就交给店主', text: '无依据或高风险问题明确转人工，不替门店乱承诺。' },
  { icon: 'sun', title: '每天少一点重复', text: '高频问题沉淀为知识，晨间一眼看清待办与补充建议。' },
];

export default function Home({ demo = false }: { demo?: boolean }) {
  const { storeId, currentStore } = useStoreContext();
  const [store, setStore] = useState<Store | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const load = () => { setLoading(true); setError(''); client.store().then(setStore).catch((e: Error) => setError(e.message)).finally(() => setLoading(false)); };
  useEffect(() => { load(); }, [storeId]);
  const storeName = store?.name || store?.store_name || currentStore?.name || '当前门店';
  const version = store?.published_version || store?.knowledge_version || store?.version;
  return (
    <>
      <section className="hero page-width">
        <div className="hero-copy">
          <span className="eyebrow"><span className="eyebrow-line"/>为餐饮小店而生的问答智能体</span>
          <h1>小店的好问题，<br/><em>都有据可依。</em></h1>
          <p className="hero-lead">店答把菜单、营业时间与服务规则，变成顾客随时能问、店主随时能管的智能客服。答得准确，也懂得什么时候该交给人。</p>
          <div className="hero-actions"><Link className="button primary" to="/chat">向店答提个问题<Icon name="arrow" size={18}/></Link><Link className="button text-button" to="/dashboard">我是店主，看看工作台<Icon name="arrow" size={17}/></Link></div>
          <div className="trust-row"><span><Icon name="check" size={15}/>回答附引用</span><span><Icon name="check" size={15}/>未知转人工</span><span><Icon name="check" size={15}/>数据可删除</span></div>
        </div>
        <div className="hero-visual" aria-label="店答应答界面预览">
          <div className="preview-top"><span className="preview-avatar"><Icon name="leaf" size={18}/></span><div><strong>{storeName}</strong><small><span className="status-dot"/>{demo ? '店答本地演示 · 依据本机门店资料' : '店答在线 · 依据门店知识回答'}</small></div><span className="preview-label">{demo ? '演示预览' : '问答预览'}</span></div>
          <div className="preview-body"><div className="preview-question">你们几点关门？</div><div className="preview-answer">{storeId === 'store-b' ? '青禾咖啡演示资料：每日 08:30—21:30 营业。' : '巷里小馆演示资料：每日 11:00—22:00 营业。'}<div className="preview-cite"><Icon name="book" size={13}/><span>引用 · 营业时间</span><Icon name="check" size={13}/></div></div><div className="preview-suggestions">{questions.slice(1, 3).map(q => <span key={q}>{q}</span>)}</div></div>
          <div className="preview-note"><Icon name="shield" size={14}/>没有依据时，店答会说“需要店主确认”</div>
          <span className="visual-stamp">可信 · 克制 · 有温度</span>
        </div>
      </section>
      <section className="store-strip page-width">
        <div className="store-identity"><span className="store-icon"><Icon name="pin" size={21}/></span><div>{loading ? <span className="skeleton"/> : <strong>{storeName}</strong>}<small>{store?.address || '正在读取门店资料'}</small></div></div>
        <div className="store-meta"><span>知识版本 <strong>{loading ? '—' : version ? `v${version}` : '已连接'}</strong></span><span className="divider"/><span>服务状态 <strong className="green">{error ? '连接异常' : loading ? '读取中' : '正常'}</strong></span></div>
        {error && <button className="retry-link" onClick={load}>重连</button>}
      </section>
      <section className="page-width home-section">
        <div className="center-heading"><span className="eyebrow">从顾客问题，到经营改进</span><h2>不只是会聊天，更知道边界。</h2><p>把重复交给智能体，把判断留给店主。</p></div>
        <div className="principle-grid">{principles.map((item, i) => <article className="principle-card" key={item.title}><div className="principle-top"><span className="feature-icon"><Icon name={item.icon} size={23}/></span><span className="card-index">0{i + 1}</span></div><h3>{item.title}</h3><p>{item.text}</p></article>)}</div>
      </section>
      <section className="page-width journey-section">
        <div className="journey-intro"><span className="eyebrow">快速，跑通一个闭环</span><h2>从一份菜单，<br/>到一个可信的店员。</h2><p>无需复杂配置。粘贴、确认、发布，然后让顾客直接提问。</p><Link className="button primary" to="/dashboard">开始管理门店知识<Icon name="arrow" size={17}/></Link></div>
        <ol className="journey-list">{['导入菜单、时间与服务规则', '确认草稿并发布知识版本', '顾客自然语言提问，回答带引用', '店主纠正答案，沉淀为新知识'].map((text, i) => <li key={text}><span>{i + 1}</span><div><strong>{text}</strong><small>{['支持分类管理，保留每次版本', '发布后立即成为问答事实来源', '没有依据，不猜测，转人工', '批准后进入草稿，再发布生效'][i]}</small></div><Icon name={i === 3 ? 'check' : 'arrow'} size={18}/></li>)}</ol>
      </section>
      <section className="page-width review-entry-strip"><div><span className="eyebrow">评审与证据</span><h2>六项任务，一次完整体验。</h2><p>知识、问答、纠正、经营数据与时间测算；匿名事件仅保存在本机。</p></div><Link className="button secondary" to="/review">打开评审任务<Icon name="arrow" size={17}/></Link></section>
      <section className="page-width cta-section"><div><span className="eyebrow">给顾客一个答案，给自己一点时间</span><h2>下一句顾客问的话，交给店答。</h2></div><Link className="button gold" to="/chat">现在体验<Icon name="arrow" size={18}/></Link></section>
    </>
  );
}
