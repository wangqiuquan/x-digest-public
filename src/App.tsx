import { useEffect, useMemo, useState } from 'react';
import type { CategoryId, DigestItem, DigestSnapshot, UserLearningState } from './types';
import { exportNotesAsMarkdown, loadLearningState, saveLearningState, todayBjIso } from './storage';
import { StatsHeader } from './components/StatsHeader';
import { TodayPicks } from './components/TodayPicks';
import { ArticleFeed } from './components/ArticleFeed';
import { ReaderDrawer } from './components/ReaderDrawer';
import { ManualClipModal } from './components/ManualClipModal';

type TabKey = 'today' | 'library' | 'notes';

function initialTab(): TabKey {
  const h = window.location.hash.replace('#', '');
  if (h === 'library' || h === 'notes' || h === 'today') return h;
  return 'today';
}

export function App() {
  const [snapshot, setSnapshot] = useState<DigestSnapshot | null>(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState<TabKey>(initialTab);
  const [selectedCat, setSelectedCat] = useState<CategoryId | 'all'>('all');
  const [state, setState] = useState<UserLearningState>(() => loadLearningState());
  const [activeItem, setActiveItem] = useState<DigestItem | null>(null);
  const [clipOpen, setClipOpen] = useState(false);

  useEffect(() => {
    window.location.hash = tab;
  }, [tab]);

  useEffect(() => {
    fetch('./data/digest-snapshot.json', { cache: 'no-store' })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<DigestSnapshot>;
      })
      .then(setSnapshot)
      .catch((err) => setError(err instanceof Error ? err.message : '数据加载失败'));
  }, []);

  const updateState = (fn: (prev: UserLearningState) => UserLearningState) => {
    setState((prev) => {
      const next = fn(prev);
      saveLearningState(next);
      return next;
    });
  };

  const toggleRead = (id: string) => {
    updateState((prev) => {
      const exists = prev.readIds.includes(id);
      const readIds = exists ? prev.readIds.filter((x) => x !== id) : [...prev.readIds, id];
      const today = todayBjIso();
      const streakDates = exists
        ? prev.streakDates
        : prev.streakDates.includes(today)
          ? prev.streakDates
          : [...prev.streakDates, today];
      return { ...prev, readIds, streakDates };
    });
  };

  const toggleFav = (id: string) => {
    updateState((prev) => ({
      ...prev,
      favoriteIds: prev.favoriteIds.includes(id)
        ? prev.favoriteIds.filter((x) => x !== id)
        : [...prev.favoriteIds, id],
    }));
  };

  const updateNote = (id: string, text: string) => {
    updateState((prev) => ({
      ...prev,
      notesById: { ...prev.notesById, [id]: text },
    }));
  };

  const saveCustomClip = (clip: DigestItem, note: string) => {
    updateState((prev) => ({
      ...prev,
      customClips: [clip, ...prev.customClips],
      favoriteIds: prev.favoriteIds.includes(clip.id) ? prev.favoriteIds : [clip.id, ...prev.favoriteIds],
      notesById: note ? { ...prev.notesById, [clip.id]: note } : prev.notesById,
    }));
  };

  const deleteCustomClip = (id: string) => {
    updateState((prev) => ({
      ...prev,
      customClips: prev.customClips.filter((c) => c.id !== id),
      favoriteIds: prev.favoriteIds.filter((x) => x !== id),
      readIds: prev.readIds.filter((x) => x !== id),
    }));
  };

  const allItems = useMemo(() => {
    if (!snapshot) return [];
    return [...state.customClips, ...snapshot.items];
  }, [snapshot, state.customClips]);

  const picks = useMemo(() => {
    if (!snapshot) return [];
    const byId = new Map(snapshot.items.map((it) => [it.id, it]));
    return snapshot.stats.today_picks.map((id) => byId.get(id)).filter((x): x is DigestItem => Boolean(x));
  }, [snapshot]);

  const handleExport = () => {
    if (!snapshot) return;
    const md = exportNotesAsMarkdown(allItems, state, snapshot.categories);
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `x-digest-notes-${todayBjIso()}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const readSet = useMemo(() => new Set(state.readIds), [state.readIds]);
  const favSet = useMemo(() => new Set(state.favoriteIds), [state.favoriteIds]);

  if (error) {
    return (
      <div className="shell">
        <div className="empty-box card">快照读取失败：{error}</div>
      </div>
    );
  }
  if (!snapshot) {
    return (
      <div className="shell">
        <div className="empty-box card">正在加载今日阅读精选…</div>
      </div>
    );
  }

  const okSources = Object.values(snapshot.stats.source_health).filter((s) => s.status === 'ok').length;
  const totalSources = Object.keys(snapshot.stats.source_health).length;

  return (
    <div className="shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="brand-mark">X</div>
            <div>
              <h1>X 优质文章学习看板</h1>
              <div className="brand-sub">成长 · 财富 · 理财 · 金融 · 科技 | 每日云端自动更新</div>
            </div>
          </div>

          <nav className="nav-tabs" aria-label="视图切换">
            <button type="button" className={tab === 'today' ? 'active' : ''} onClick={() => setTab('today')}>
              今日精选
            </button>
            <button type="button" className={tab === 'library' ? 'active' : ''} onClick={() => setTab('library')}>
              全部文章
            </button>
            <button type="button" className={tab === 'notes' ? 'active' : ''} onClick={() => setTab('notes')}>
              收藏与笔记
            </button>
          </nav>

          <div className="top-actions">
            <button type="button" className="btn-ghost" onClick={() => setClipOpen(true)}>
              + 剪藏 X 链接
            </button>
            <button type="button" className="btn-primary" onClick={handleExport}>
              导出笔记
            </button>
          </div>
        </div>
      </header>

      <main>
        {tab === 'today' && (
          <>
            <StatsHeader
              snapshot={snapshot}
              totalWithClips={allItems.length}
              state={state}
              onSelectCategory={(c) => {
                setSelectedCat(c);
                setTab('library');
              }}
            />
            <TodayPicks
              picks={picks}
              categories={snapshot.categories}
              readSet={readSet}
              favSet={favSet}
              onOpen={setActiveItem}
              onToggleFav={toggleFav}
            />
            <div className="more-cta">
              <button type="button" className="btn-ghost" onClick={() => setTab('library')}>
                浏览全部 {allItems.length} 篇分类内容 →
              </button>
            </div>
          </>
        )}

        {tab === 'library' && (
          <ArticleFeed
            key="library"
            items={allItems}
            categories={snapshot.categories}
            selectedCat={selectedCat}
            onSelectCat={setSelectedCat}
            state={state}
            onOpen={setActiveItem}
            onToggleRead={toggleRead}
            onToggleFav={toggleFav}
          />
        )}

        {tab === 'notes' && (
          <ArticleFeed
            key="notes"
            items={allItems}
            categories={snapshot.categories}
            selectedCat={selectedCat}
            onSelectCat={setSelectedCat}
            state={state}
            defaultStatus="fav"
            onOpen={setActiveItem}
            onToggleRead={toggleRead}
            onToggleFav={toggleFav}
          />
        )}
      </main>

      <footer className="footer">
        <div className="footer-line tabular">
          快照更新：{snapshot.meta.generated_at.slice(0, 16).replace('T', ' ')}（北京时间） · 来源在线 {okSources}/{totalSources} · X 引擎：{snapshot.meta.x_engine}
        </div>
        <details>
          <summary>查看数据源健康明细与接入说明</summary>
          <div className="health-grid tabular">
            {Object.entries(snapshot.stats.source_health).map(([k, s]) => (
              <div key={k} className={`health-item ${s.status}`}>
                <span>{s.name}</span>
                <strong>{s.status === 'ok' ? `${s.count} 条` : s.error || s.status}</strong>
              </div>
            ))}
          </div>
          <p className="sub-copy" style={{ marginTop: 8 }}>
            所有已读、收藏、笔记、打卡均仅存你本机浏览器 localStorage。若想使用更稳定的 X 直抓，可在仓库 Secrets 添加 TWITTERAPI_IO_KEY 或自建 RSSHUB_BASE_URL。
          </p>
        </details>
      </footer>

      <ReaderDrawer
        item={activeItem}
        categories={snapshot.categories}
        isRead={activeItem ? readSet.has(activeItem.id) : false}
        isFav={activeItem ? favSet.has(activeItem.id) : false}
        note={activeItem ? state.notesById[activeItem.id] || '' : ''}
        onClose={() => setActiveItem(null)}
        onToggleRead={toggleRead}
        onToggleFav={toggleFav}
        onChangeNote={updateNote}
        onDeleteCustom={deleteCustomClip}
      />

      <ManualClipModal
        open={clipOpen}
        categories={snapshot.categories}
        onClose={() => setClipOpen(false)}
        onSaveClip={saveCustomClip}
      />
    </div>
  );
}
