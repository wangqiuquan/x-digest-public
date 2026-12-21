import { useEffect, useState } from 'react';
import type { CategoryMeta, DigestItem } from '../types';
import { fmtEngagement, kindLabel } from '../types';

interface Props {
  item: DigestItem | null;
  categories: CategoryMeta[];
  isRead: boolean;
  isFav: boolean;
  note: string;
  onClose: () => void;
  onToggleRead: (id: string) => void;
  onToggleFav: (id: string) => void;
  onChangeNote: (id: string, text: string) => void;
  onDeleteCustom?: (id: string) => void;
}

export function ReaderDrawer({
  item,
  categories,
  isRead,
  isFav,
  note,
  onClose,
  onToggleRead,
  onToggleFav,
  onChangeNote,
  onDeleteCustom,
}: Props) {
  const [showOriginal, setShowOriginal] = useState(false);

  useEffect(() => {
    setShowOriginal(false);
  }, [item?.id]);

  useEffect(() => {
    if (!item) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    const displayTakeaways = (item.takeaways_zh && item.takeaways_zh.length > 0) ? item.takeaways_zh : item.takeaways;
  const displayExcerpt = item.body_excerpt_zh || item.summary_zh || item.body_excerpt || item.summary;
  const hasEnglishOriginal = Boolean(item.lang === 'en' && (item.title_zh || item.summary_zh || item.body_excerpt_zh));

  return () => window.removeEventListener('keydown', onKey);
  }, [item, onClose]);

  if (!item) return null;
  const cat = categories.find((c) => c.id === item.category);
  const eng = fmtEngagement(item.engagement);

  const displayTakeaways = (item.takeaways_zh && item.takeaways_zh.length > 0) ? item.takeaways_zh : item.takeaways;
  const displayExcerpt = item.body_excerpt_zh || item.summary_zh || item.body_excerpt || item.summary;
  const hasEnglishOriginal = Boolean(item.lang === 'en' && (item.title_zh || item.summary_zh || item.body_excerpt_zh));

  return (
    <div className="drawer-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-label="文章精读抽屉">
      <div className="drawer-panel" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <div className="badge-row">
            <span className="cat-badge" style={{ color: cat?.color, borderColor: `${cat?.color}33`, background: `${cat?.color}10` }}>
              {cat?.label || item.category}
            </span>
            <span className={`kind-badge ${item.source_kind}`}>{kindLabel(item.source_kind)}</span>
            <span className="score-pill tabular">{item.quality_score} 分</span>
          </div>
          <button type="button" className="icon-close" onClick={onClose} aria-label="关闭">
            ×
          </button>
        </div>

        <h2 className="drawer-title">{item.title_zh || item.title}</h2>
        {(showOriginal || !item.title_zh) && item.title_zh && (
          <p className="orig-title drawer-orig">{item.title}</p>
        )}
        <div className="drawer-meta tabular">
          {item.author} · {item.source_name} · 发布于 {item.published_date} · 预计 {item.read_minutes} 分钟{eng ? ` · ${eng}` : ''}
        </div>

        <div className="drawer-actions">
          <a className="btn-primary" href={item.url} target="_blank" rel="noopener noreferrer">
            打开原文 ↗
          </a>
          <button type="button" className={`btn-ghost ${isRead ? 'active-green' : ''}`} onClick={() => onToggleRead(item.id)}>
            {isRead ? '✓ 已读（今日已打卡）' : '标记已读'}
          </button>
          <button type="button" className={`btn-ghost ${isFav ? 'active-gold' : ''}`} onClick={() => onToggleFav(item.id)}>
            {isFav ? '★ 已收藏' : '☆ 收藏'}
          </button>
          {hasEnglishOriginal && (
            <button type="button" className={`btn-ghost ${showOriginal ? 'active-green' : ''}`} onClick={() => setShowOriginal((v) => !v)}>
              {showOriginal ? '收起英文原文' : '查看英文原文'}
            </button>
          )}
          {item.source_kind === 'manual_clip' && onDeleteCustom && (
            <button type="button" className="btn-ghost danger" onClick={() => { onDeleteCustom(item.id); onClose(); }}>
              删除剪藏
            </button>
          )}
        </div>

        {displayTakeaways.length > 0 && (
          <div className="takeaway-box">
            <strong>核心要点提炼{item.takeaways_zh?.length ? '（中文译文）' : ''}</strong>
            <ul>
              {displayTakeaways.map((tk, i) => (
                <li key={i}>{tk}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="excerpt-box">
          <strong>正文摘录{item.body_excerpt_zh || item.summary_zh ? '（中文译文）' : ''}</strong>
          <p>{displayExcerpt}</p>
        </div>

        {showOriginal && hasEnglishOriginal && (
          <div className="excerpt-box" style={{ background: '#f8fafc', borderStyle: 'dashed' }}>
            <strong>英文原文对照</strong>
            <p style={{ fontWeight: 600, marginBottom: 6 }}>{item.title}</p>
            <p>{item.body_excerpt || item.summary}</p>
          </div>
        )}

        <div className="note-box">
          <label htmlFor="reader-note">
            <strong>我的学习笔记</strong>（自动保存在本机浏览器，不上传）
          </label>
          <textarea
            id="reader-note"
            rows={5}
            placeholder="记下启发、行动清单，或可迁移到投资/工作里的思考…"
            value={note}
            onChange={(e) => onChangeNote(item.id, e.target.value)}
          />
        </div>
      </div>
    </div>
  );
}
