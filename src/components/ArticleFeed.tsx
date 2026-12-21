import { useMemo, useState } from 'react';
import type { CategoryId, CategoryMeta, DigestItem, SourceKind, UserLearningState } from '../types';
import { fmtEngagement, kindLabel } from '../types';

interface Props {
  items: DigestItem[];
  categories: CategoryMeta[];
  selectedCat: CategoryId | 'all';
  onSelectCat: (c: CategoryId | 'all') => void;
  state: UserLearningState;
  defaultStatus?: 'all' | 'unread' | 'fav' | 'noted';
  onOpen: (item: DigestItem) => void;
  onToggleRead: (id: string) => void;
  onToggleFav: (id: string) => void;
}

export function ArticleFeed({
  items,
  categories,
  selectedCat,
  onSelectCat,
  state,
  defaultStatus = 'all',
  onOpen,
  onToggleRead,
  onToggleFav,
}: Props) {
  const [kind, setKind] = useState<SourceKind | 'all'>('all');
  const [lang, setLang] = useState<'all' | 'zh' | 'en'>('all');
  const [status, setStatus] = useState<'all' | 'unread' | 'fav' | 'noted'>(defaultStatus);
  const [sortBy, setSortBy] = useState<'score' | 'latest' | 'engagement'>('score');
  const [bilingual, setBilingual] = useState(false);
  const [query, setQuery] = useState('');

  const readSet = useMemo(() => new Set(state.readIds), [state.readIds]);
  const favSet = useMemo(() => new Set(state.favoriteIds), [state.favoriteIds]);
  const catMap = useMemo(() => new Map(categories.map((c) => [c.id, c])), [categories]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = items.filter((it) => {
      if (selectedCat !== 'all' && it.category !== selectedCat) return false;
      if (kind !== 'all' && it.source_kind !== kind) return false;
      if (lang !== 'all' && it.lang !== lang) return false;
      if (status === 'unread' && readSet.has(it.id)) return false;
      if (status === 'fav' && !favSet.has(it.id)) return false;
      if (status === 'noted' && !(state.notesById[it.id] || '').trim()) return false;
      if (q) {
        const hay = `${it.title} ${it.title_zh || ''} ${it.summary} ${it.summary_zh || ''} ${(it.takeaways_zh || []).join(' ')} ${it.author} ${it.source_name} ${it.tags.join(' ')} ${state.notesById[it.id] || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    return [...list].sort((a, b) => {
      if (sortBy === 'latest') return b.published_at.localeCompare(a.published_at);
      if (sortBy === 'engagement') {
        const ea = (a.engagement.likes || 0) + (a.engagement.retweets || 0) * 2 + (a.engagement.points || 0) * 3;
        const eb = (b.engagement.likes || 0) + (b.engagement.retweets || 0) * 2 + (b.engagement.points || 0) * 3;
        return eb - ea || b.quality_score - a.quality_score;
      }
      return b.quality_score - a.quality_score || b.published_at.localeCompare(a.published_at);
    });
  }, [items, selectedCat, kind, lang, status, sortBy, query, readSet, favSet, state.notesById]);

  return (
    <section className="section-block" aria-label="全部文章与帖子库">
      <div className="filter-panel card">
        <div className="cat-tabs" role="tablist" aria-label="领域分类">
          <button type="button" className={`cat-tab ${selectedCat === 'all' ? 'active' : ''}`} onClick={() => onSelectCat('all')}>
            全部 ({items.length})
          </button>
          {categories.map((c) => (
            <button
              key={c.id}
              type="button"
              className={`cat-tab ${selectedCat === c.id ? 'active' : ''}`}
              onClick={() => onSelectCat(c.id)}
            >
              <i style={{ background: c.color }} />
              {c.label}
            </button>
          ))}
        </div>

        <div className="filter-controls">
          <input
            type="search"
            className="search-input"
            placeholder="搜索标题、作者、关键词或我的笔记…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <select value={kind} onChange={(e) => setKind(e.target.value as SourceKind | 'all')} aria-label="来源类型">
            <option value="all">全部来源</option>
            <option value="x_post">X 原帖</option>
            <option value="author_essay">作者长文</option>
            <option value="community">社区精选</option>
            <option value="manual_clip">手动剪藏</option>
          </select>
          <select value={lang} onChange={(e) => setLang(e.target.value as 'all' | 'zh' | 'en')} aria-label="语言筛选">
            <option value="all">中/英全部</option>
            <option value="zh">中文优先</option>
            <option value="en">英文原版</option>
          </select>
          <select value={status} onChange={(e) => setStatus(e.target.value as 'all' | 'unread' | 'fav' | 'noted')} aria-label="学习状态">
            <option value="all">全部状态</option>
            <option value="unread">仅看未读</option>
            <option value="fav">我的收藏</option>
            <option value="noted">已有笔记</option>
          </select>
          <select value={sortBy} onChange={(e) => setSortBy(e.target.value as 'score' | 'latest' | 'engagement')} aria-label="排序方式">
            <option value="score">综合质量优先</option>
            <option value="latest">最新发布优先</option>
            <option value="engagement">互动热度优先</option>
          </select>
          <button
            type="button"
            className={`mini-btn ${bilingual ? 'done' : ''}`}
            onClick={() => setBilingual((v) => !v)}
          >
            {bilingual ? '中英双语' : '中文优先'}
          </button>
        </div>
        <div className="filter-meta tabular">共筛选出 <strong>{filtered.length}</strong> 条内容</div>
      </div>

      {filtered.length === 0 ? (
        <div className="empty-box card">当前筛选条件下没有内容，试试清空关键词或切换分类。</div>
      ) : (
        <div className="feed-grid">
          {filtered.slice(0, 120).map((it) => {
            const cat = catMap.get(it.category);
            const isRead = readSet.has(it.id);
            const isFav = favSet.has(it.id);
            const hasNote = Boolean((state.notesById[it.id] || '').trim());
            const eng = fmtEngagement(it.engagement);
            return (
              <article key={it.id} className={`feed-card ${isRead ? 'is-read' : ''}`} onClick={() => onOpen(it)}>
                <div className="pick-top">
                  <div className="badge-row">
                    <span className="cat-badge" style={{ color: cat?.color, borderColor: `${cat?.color}33`, background: `${cat?.color}10` }}>
                      {cat?.label || it.category}
                    </span>
                    <span className={`kind-badge ${it.source_kind}`}>{kindLabel(it.source_kind)}</span>
                    {hasNote && <span className="note-dot">笔记</span>}
                  </div>
                  <span className="score-pill tabular">{it.quality_score}</span>
                </div>

                <h3>{it.title_zh || it.title}</h3>
                {bilingual && it.title_zh && it.title_zh !== it.title && (
                  <div className="orig-title">{it.title}</div>
                )}
                <p className="feed-summary">{it.summary_zh || it.summary}</p>
                {bilingual && it.summary_zh && it.summary_zh !== it.summary && (
                  <p className="orig-title" style={{ marginTop: 4 }}>{it.summary.slice(0, 180)}{it.summary.length > 180 ? '…' : ''}</p>
                )}

                <div className="tag-row">
                  {it.tags.slice(0, 3).map((t) => (
                    <span key={t} className="tag-chip">#{t}</span>
                  ))}
                </div>

                <div className="feed-foot tabular">
                  <span className="meta-text">
                    {it.source_name} · {it.published_date} · {it.read_minutes}分{eng ? ` · ${eng}` : ''}
                  </span>
                  <div className="card-actions">
                    <button
                      type="button"
                      className={`mini-btn ${isRead ? 'done' : ''}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        onToggleRead(it.id);
                      }}
                    >
                      {isRead ? '已读' : '标已读'}
                    </button>
                    <button
                      type="button"
                      className={`mini-btn star ${isFav ? 'active' : ''}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        onToggleFav(it.id);
                      }}
                      aria-label={isFav ? '取消收藏' : '收藏'}
                    >
                      {isFav ? '★' : '☆'}
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
