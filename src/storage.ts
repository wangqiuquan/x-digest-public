import type { CategoryMeta, DigestItem, UserLearningState } from './types';
import { kindLabel } from './types';

const STORAGE_KEY = 'x_digest_learning_state_v1';

const EMPTY_STATE: UserLearningState = {
  readIds: [],
  favoriteIds: [],
  notesById: {},
  streakDates: [],
  customClips: [],
};

export function loadLearningState(): UserLearningState {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return EMPTY_STATE;
    const parsed = JSON.parse(raw) as Partial<UserLearningState>;
    return {
      readIds: Array.isArray(parsed.readIds) ? parsed.readIds : [],
      favoriteIds: Array.isArray(parsed.favoriteIds) ? parsed.favoriteIds : [],
      notesById: parsed.notesById && typeof parsed.notesById === 'object' ? parsed.notesById : {},
      streakDates: Array.isArray(parsed.streakDates) ? parsed.streakDates : [],
      customClips: Array.isArray(parsed.customClips) ? parsed.customClips : [],
    };
  } catch {
    return EMPTY_STATE;
  }
}

export function saveLearningState(state: UserLearningState): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // Ignore storage quota / private mode failures
  }
}

export function todayBjIso(): string {
  const now = new Date();
  const bj = new Date(now.getTime() + 8 * 3600_000);
  return bj.toISOString().slice(0, 10);
}

export function computeStreak(dates: string[]): number {
  if (!dates.length) return 0;
  const set = new Set(dates);
  let cursor = new Date(`${todayBjIso()}T00:00:00Z`);
  if (!set.has(cursor.toISOString().slice(0, 10))) {
    cursor = new Date(cursor.getTime() - 86_400_000);
  }
  let streak = 0;
  for (let i = 0; i < 365; i++) {
    const iso = cursor.toISOString().slice(0, 10);
    if (!set.has(iso)) break;
    streak += 1;
    cursor = new Date(cursor.getTime() - 86_400_000);
  }
  return streak;
}

export function exportNotesAsMarkdown(
  allItems: DigestItem[],
  state: UserLearningState,
  categories: CategoryMeta[],
): string {
  const catMap = new Map(categories.map((c) => [c.id, c.label]));
  const favSet = new Set(state.favoriteIds);
  const chosen = allItems.filter((it) => favSet.has(it.id) || (state.notesById[it.id] || '').trim().length > 0);
  const lines: string[] = [
    `# X 优质文章学习笔记导出`,
    ``,
    `- 导出日期：${todayBjIso()}`,
    `- 收录篇数：${chosen.length} 篇（累计已读 ${state.readIds.length} 篇，连续打卡 ${computeStreak(state.streakDates)} 天）`,
    ``,
    `---`,
    ``,
  ];
  for (const it of chosen) {
    lines.push(`## ${it.title_zh || it.title}`);
    if (it.title_zh && it.title_zh !== it.title) lines.push(`> 原题：${it.title}`);
    lines.push(`- 分类：${catMap.get(it.category) || it.category} | 来源：${kindLabel(it.source_kind)} · ${it.source_name} | 日期：${it.published_date} | 评分：${it.quality_score}`);
    lines.push(`- 链接：${it.url}`);
    if (it.takeaways?.length) {
      lines.push(`- 核心要点：`);
      for (const tk of it.takeaways) lines.push(`  - ${tk}`);
    }
    const note = (state.notesById[it.id] || '').trim();
    if (note) {
      lines.push(`- **我的学习笔记**：`);
      lines.push(``);
      lines.push(note);
    }
    lines.push(``);
  }
  return lines.join('\n');
}
