import type { CategoryMeta, DigestItem } from '../types';
import { fmtEngagement, kindLabel } from '../types';

interface Props {
  picks: DigestItem[];
  categories: CategoryMeta[];
  readSet: Set<string>;
  favSet: Set<string>;
  onOpen: (item: DigestItem) => void;
  onToggleFav: (id: string) => void;
}

export function TodayPicks({ picks, categories, readSet, favSet, onOpen, onToggleFav }: Props) {
  if (!picks.length) return null;
  const catMap = new Map(categories.map((c) => [c.id, c]));

  return (
    <section className="section-block" aria-label="今日必读精选">
      <div className="section-head">
        <div>
          <h2>今日必读 · 高信噪比 Top {picks.length}</h2>
          <p className="sub-copy">跨人生成长、财富、理财、金融、科技五大领域平衡精选，综合权威度、深度、互动与时效排序。</p>
        </div>
      </div>
      <div className="picks-grid">
        {picks.map((it, idx) => {
          const cat = catMap.get(it.category);
          const eng = fmtEngagement(it.engagement);
          const isRead = readSet.has(it.id);
          const isFav = favSet.has(it.id);
          return (
            <article
              key={it.id}
              className={`pick-card ${idx === 0 ? 'lead' : ''} ${isRead ? 'is-read' : ''}`}
              onClick={() => onOpen(it)}
            >
              <div className="pick-top">
                <div className="badge-row">
                  <span className="cat-badge" style={{ color: cat?.color, borderColor: `${cat?.color}33`, background: `${cat?.color}10` }}>
                    {cat?.label || it.category}
                  </span>
                  <span className={`kind-badge ${it.source_kind}`}>{kindLabel(it.source_kind)}</span>
                </div>
                <span className="score-pill tabular">{it.quality_score} 分</span>
              </div>

              <h3>{it.title_zh || it.title}</h3>
              {it.title_zh && <div className="orig-title">{it.title}</div>}

              <p className="pick-summary">{it.takeaways_zh?.[0] || it.summary_zh || it.takeaways[0] || it.summary}</p>

              <div className="pick-foot tabular">
                <span className="meta-text">
                  {it.source_name} · {it.read_minutes} 分钟{eng ? ` · ${eng}` : ''}
                </span>
                <button
                  type="button"
                  className={`star-btn ${isFav ? 'active' : ''}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onToggleFav(it.id);
                  }}
                  aria-label={isFav ? '取消收藏' : '收藏'}
                >
                  {isFav ? '★ 已藏' : '☆ 收藏'}
                </button>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
