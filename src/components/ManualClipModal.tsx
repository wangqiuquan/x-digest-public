import { useState } from 'react';
import type { CategoryId, CategoryMeta, DigestItem } from '../types';
import { todayBjIso } from '../storage';

interface Props {
  open: boolean;
  categories: CategoryMeta[];
  onClose: () => void;
  onSaveClip: (clip: DigestItem, note: string) => void;
}

const TWEET_RE = /https?:\/\/(?:www\.)?(?:x|twitter)\.com\/([A-Za-z0-9_]+)\/status\/(\d+)/i;

export function ManualClipModal({ open, categories, onClose, onSaveClip }: Props) {
  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [author, setAuthor] = useState('');
  const [body, setBody] = useState('');
  const [category, setCategory] = useState<CategoryId>('growth');
  const [note, setNote] = useState('');
  const [likes, setLikes] = useState(0);
  const [retweets, setRetweets] = useState(0);
  const [fetching, setFetching] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');

  if (!open) return null;

  const handleAutoFetch = async () => {
    const m = url.trim().match(TWEET_RE);
    if (!m) {
      setStatusMsg('请先粘贴包含 /status/数字ID 的 X 推文链接（或直接手动填写标题与摘录）。');
      return;
    }
    setFetching(true);
    setStatusMsg('正在通过 api.fxtwitter.com 拉取推文正文与互动数据…');
    try {
      const resp = await fetch(`https://api.fxtwitter.com/${m[1]}/status/${m[2]}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const json = await resp.json();
      const tw = json?.tweet;
      if (!tw) throw new Error('未返回推文内容');
      const text = String(tw.text || tw.article?.preview_text || '').trim();
      setAuthor(`${tw.author?.name || m[1]} (@${tw.author?.screen_name || m[1]})`);
      setTitle((tw.article?.title || text.split('\n')[0] || `@${m[1]} 的 X 推文`).slice(0, 100));
      setBody(text || tw.article?.title || '');
      setLikes(Number(tw.likes || 0));
      setRetweets(Number(tw.retweets || 0));
      setStatusMsg('已自动填充推文正文、作者与点赞转发数，可直接保存！');
    } catch {
      setStatusMsg('自动拉取暂不可用，请手动填写标题与摘录后保存。');
    } finally {
      setFetching(false);
    }
  };

  const handleSave = () => {
    if (!url.trim() || !title.trim()) {
      setStatusMsg('链接和标题不能为空。');
      return;
    }
    const today = todayBjIso();
    const id = `clip_${Date.now().toString(36)}`;
    const content = body.trim() || title.trim();
    const clip: DigestItem = {
      id,
      title: title.trim(),
      summary: content.slice(0, 400),
      body_excerpt: content.slice(0, 2400),
      url: url.trim(),
      author: author.trim() || '手动剪藏',
      source_name: author.trim() ? `剪藏 · ${author.trim()}` : '手动剪藏',
      source_id: 'manual_clip',
      source_kind: 'manual_clip',
      category,
      tags: ['个人剪藏'],
      lang: /[\u4e00-\u9fff]/.test(content) ? 'zh' : 'en',
      published_at: new Date().toISOString(),
      published_date: today,
      ingested_date: today,
      read_minutes: Math.max(1, Math.ceil(content.length / 400)),
      quality_score: 90,
      engagement: likes || retweets ? { likes, retweets } : {},
      takeaways: [content.slice(0, 150)],
    };
    onSaveClip(clip, note.trim());
    setUrl('');
    setTitle('');
    setAuthor('');
    setBody('');
    setNote('');
    setLikes(0);
    setRetweets(0);
    setStatusMsg('');
    onClose();
  };

  return (
    <div className="drawer-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-label="手动剪藏 X 链接">
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <h3>收藏任意 X 推文 / 文章到学习库</h3>
          <button type="button" className="icon-close" onClick={onClose} aria-label="关闭">×</button>
        </div>

        <div className="modal-form">
          <label>
            原文链接（支持自动拉取 X 推文）
            <div className="url-row">
              <input
                type="url"
                placeholder="https://x.com/naval/status/..."
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
              <button type="button" className="btn-ghost" disabled={fetching} onClick={handleAutoFetch}>
                {fetching ? '抓取中…' : '自动抓取'}
              </button>
            </div>
          </label>
          {statusMsg && <div className="status-hint">{statusMsg}</div>}

          <div className="modal-row-2">
            <label>
              分类
              <select value={category} onChange={(e) => setCategory(e.target.value as CategoryId)}>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>{c.label}</option>
                ))}
              </select>
            </label>
            <label>
              作者（可选）
              <input type="text" placeholder="@naval" value={author} onChange={(e) => setAuthor(e.target.value)} />
            </label>
          </div>

          <label>
            标题
            <input type="text" placeholder="文章或推文主题" value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>

          <label>
            正文摘录（可选）
            <textarea rows={3} placeholder="自动抓取或手动粘贴核心内容…" value={body} onChange={(e) => setBody(e.target.value)} />
          </label>

          <label>
            我的笔记（可选）
            <textarea rows={2} placeholder="为什么想收藏这条？" value={note} onChange={(e) => setNote(e.target.value)} />
          </label>

          <div className="modal-actions">
            <button type="button" className="btn-ghost" onClick={onClose}>取消</button>
            <button type="button" className="btn-primary" onClick={handleSave}>保存到本机学习库</button>
          </div>
        </div>
      </div>
    </div>
  );
}
