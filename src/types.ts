export type CategoryId = 'growth' | 'wealth' | 'personal_finance' | 'finance' | 'tech';
export type SourceKind = 'x_post' | 'author_essay' | 'community' | 'manual_clip';

export interface CategoryMeta {
  id: CategoryId;
  label: string;
  color: string;
}

export interface DigestItem {
  id: string;
  title: string;
  title_zh?: string;
  summary: string;
  summary_zh?: string;
  body_excerpt: string;
  body_excerpt_zh?: string;
  url: string;
  author: string;
  source_name: string;
  source_id: string;
  source_kind: SourceKind;
  category: CategoryId;
  tags: string[];
  lang: 'zh' | 'en';
  published_at: string;
  published_date: string;
  ingested_date: string;
  read_minutes: number;
  quality_score: number;
  engagement: {
    likes?: number;
    retweets?: number;
    replies?: number;
    points?: number;
  };
  takeaways: string[];
  takeaways_zh?: string[];
}

export interface SourceHealthItem {
  name: string;
  kind: string;
  status: 'ok' | 'error' | 'empty';
  count: number;
  failed_handles?: number;
  fx_enriched?: number;
  error?: string;
}

export interface DigestSnapshot {
  meta: {
    generated_at: string;
    latest_date: string;
    x_engine: string;
    llm_enriched: number;
    translated_count?: number;
    new_this_run: number;
    version: string;
  };
  categories: CategoryMeta[];
  stats: {
    total_items: number;
    new_today: number;
    x_post_count: number;
    essay_count: number;
    community_count: number;
    by_category: Record<CategoryId, number>;
    daily_14d: Array<{ date: string; count: number }>;
    source_health: Record<string, SourceHealthItem>;
    today_picks: string[];
  };
  items: DigestItem[];
}

export interface UserLearningState {
  readIds: string[];
  favoriteIds: string[];
  notesById: Record<string, string>;
  streakDates: string[];
  customClips: DigestItem[];
}

export function kindLabel(kind: SourceKind): string {
  switch (kind) {
    case 'x_post':
      return 'X 原帖';
    case 'author_essay':
      return '作者长文';
    case 'community':
      return '社区精选';
    case 'manual_clip':
      return '手动剪藏';
  }
}

export function fmtEngagement(eng: DigestItem['engagement']): string {
  if (!eng) return '';
  if (eng.likes && eng.likes > 0) {
    const lk = eng.likes >= 1000 ? `${(eng.likes / 1000).toFixed(1)}k` : String(eng.likes);
    const rt = eng.retweets ? ` · ${eng.retweets >= 1000 ? `${(eng.retweets / 1000).toFixed(1)}k` : eng.retweets} 转` : '';
    return `${lk} 赞${rt}`;
  }
  if (eng.points && eng.points > 0) {
    return `${eng.points} HN 分`;
  }
  return '';
}
