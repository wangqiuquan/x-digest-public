import type { CategoryId, CategoryMeta, DigestSnapshot, UserLearningState } from '../types';
import { computeStreak } from '../storage';

interface Props {
  snapshot: DigestSnapshot;
  totalWithClips: number;
  state: UserLearningState;
  onSelectCategory: (cat: CategoryId | 'all') => void;
}

export function StatsHeader({ snapshot, totalWithClips, state, onSelectCategory }: Props) {
  const { stats, categories } = snapshot;
  const streak = computeStreak(state.streakDates);
  const noteCount = Object.values(state.notesById).filter((v) => v.trim().length > 0).length;
  const totalCat = Object.values(stats.by_category).reduce((a, b) => a + b, 0) || 1;
  const maxDay = Math.max(1, ...stats.daily_14d.map((d) => d.count));

  const catColor = (id: CategoryId) => categories.find((c: CategoryMeta) => c.id === id)?.color || '#4f46e5';

  return (
    <section className="stats-panel" aria-label="学习与内容统计总览">
      <div className="kpi-grid tabular">
        <div className="kpi-card">
          <small>累计高质量库</small>
          <strong>{totalWithClips}</strong>
          <span>含 X 原帖 {stats.x_post_count} · 长文 {stats.essay_count}</span>
        </div>
        <div className="kpi-card">
          <small>今日入库 / 最新</small>
          <strong>{stats.new_today}</strong>
          <span>最新日期 {snapshot.meta.latest_date}</span>
        </div>
        <div className="kpi-card">
          <small>我的已读</small>
          <strong>{state.readIds.length}</strong>
          <span>收藏 {state.favoriteIds.length} · 笔记 {noteCount}</span>
        </div>
        <div className="kpi-card accent">
          <small>连续学习打卡</small>
          <strong>{streak} 天</strong>
          <span>标记已读自动累计</span>
        </div>
      </div>

      <div className="stats-bottom">
        <div className="card compact-card">
          <div className="mini-head">
            <strong>五大领域内容分布</strong>
            <span>点击快速筛选</span>
          </div>
          <div className="stacked-bar" aria-label="领域占比条">
            {categories.map((c) => {
              const cnt = stats.by_category[c.id] || 0;
              const pct = (cnt / totalCat) * 100;
              if (pct <= 0) return null;
              return (
                <button
                  key={c.id}
                  type="button"
                  title={`${c.label}: ${cnt} 篇 (${pct.toFixed(0)}%)`}
                  style={{ width: `${pct}%`, background: c.color }}
                  onClick={() => onSelectCategory(c.id)}
                />
              );
            })}
          </div>
          <div className="cat-legend tabular">
            {categories.map((c) => {
              const cnt = stats.by_category[c.id] || 0;
              return (
                <button key={c.id} type="button" className="legend-pill" onClick={() => onSelectCategory(c.id)}>
                  <i style={{ background: catColor(c.id) }} />
                  <span>{c.label}</span>
                  <strong>{cnt}</strong>
                </button>
              );
            })}
          </div>
        </div>

        <div className="card compact-card">
          <div className="mini-head">
            <strong>近 14 天文章发布分布</strong>
            <span>峰值 {maxDay} 篇/日</span>
          </div>
          <div className="spark-bars" role="img" aria-label="近14天文章更新柱状图">
            {stats.daily_14d.map((d) => {
              const hPct = Math.max(6, (d.count / maxDay) * 100);
              return (
                <div key={d.date} className="spark-col" title={`${d.date}: ${d.count} 篇`}>
                  <div className="spark-fill" style={{ height: `${hPct}%`, opacity: d.count ? 1 : 0.25 }} />
                </div>
              );
            })}
          </div>
          <div className="spark-axis tabular">
            <span>{stats.daily_14d[0]?.date.slice(5)}</span>
            <span>{stats.daily_14d[stats.daily_14d.length - 1]?.date.slice(5)}</span>
          </div>
        </div>
      </div>
    </section>
  );
}
