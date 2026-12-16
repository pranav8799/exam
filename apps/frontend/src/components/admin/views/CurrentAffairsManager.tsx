import React, { useState, useEffect } from 'react';
import { Loader2, Newspaper, Pencil, Trash2, Upload } from 'lucide-react';
import { CurrentAffairsPdfUploads } from './CurrentAffairsPdfUploads';
import { useBreakpoint } from '../../../hooks/useBreakpoint';
import { BORDER, PageHeader, Segmented, Toast, btn, card, input, label, pageWrap, stamp, td, th } from './currentAffairsAdminUi';

type ManagerTab = 'news' | 'pdf';

/** Admin → Current Affairs: the PDF pipeline (Prelims Facts, Mains Analysis, One-liners) and
    hand-written daily news articles, in the look of the "Exam Paper Pipeline". */
export function CurrentAffairsManager() {
  const [tab, setTab] = useState<ManagerTab>('pdf');
  const switcher = (
    <Segmented<ManagerTab>
      ariaLabel="What to manage"
      value={tab}
      onChange={setTab}
      options={[
        { value: 'pdf', label: 'PDF Uploads', hint: 'Prelims Facts · Mains Analysis · One-liners' },
        { value: 'news', label: 'Daily News Articles', hint: 'Write and edit single articles' },
      ]}
    />
  );
  return tab === 'pdf' ? <CurrentAffairsPdfUploads switcher={switcher} /> : <NewsArticlesManager switcher={switcher} />;
}

const TOPICS = [
  'Indian Polity & Governance',
  'Modern Indian History',
  'Indian Economy',
  'Geography & Environment',
  'Science & Technology',
  'Current Affairs',
];

interface NewsArticle {
  id: number;
  title: string;
  content: string;
  topic?: string | null;
  subtopic?: string | null;
  date: string;
  created_at?: string | null;
  updated_at?: string | null;
  published_at?: string | null;
}

function NewsArticlesManager({ switcher }: { switcher: React.ReactNode }) {
  const { isMobile } = useBreakpoint();
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [message, setMessage] = useState<{ text: string; type: 'success' | 'error' } | null>(null);
  const [topic, setTopic] = useState('');
  const [subtopic, setSubtopic] = useState('');
  const [date, setDate] = useState('');
  const [affairs, setAffairs] = useState<NewsArticle[] | null>(null);

  const showMessage = (text: string, type: 'success' | 'error') => {
    setMessage({ text, type });
    setTimeout(() => setMessage(null), 3000);
  };

  const fetchAffairs = async () => {
    try {
      const token = localStorage.getItem('access_token');
      const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
      const res = await fetch('/api/v1/current-affairs/', { headers });
      if (res.ok) setAffairs(await res.json());
      else setAffairs([]);
    } catch (err) {
      console.error(err);
      setAffairs([]);
    }
  };

  useEffect(() => {
    fetchAffairs();
  }, []);

  const resetForm = () => {
    setEditingId(null);
    setTitle('');
    setContent('');
    setTopic('');
    setSubtopic('');
    setDate('');
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSubmitting) return;
    setIsSubmitting(true);
    try {
      const token = localStorage.getItem('access_token');
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (token) headers['Authorization'] = `Bearer ${token}`;
      const url = editingId ? `/api/v1/current-affairs/${editingId}` : '/api/v1/current-affairs/';
      const res = await fetch(url, {
        method: editingId ? 'PUT' : 'POST',
        headers,
        body: JSON.stringify({ title, content, topic, subtopic, date: date || null }),
      });
      if (res.ok) {
        showMessage(editingId ? 'Article updated successfully!' : 'Article published successfully!', 'success');
        resetForm();
        fetchAffairs();
      } else {
        showMessage(editingId ? 'Failed to update' : 'Failed to publish', 'error');
      }
    } catch (err) {
      console.error(err);
      showMessage('Error occurred while saving', 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleEdit = (a: NewsArticle) => {
    setEditingId(a.id);
    setTitle(a.title);
    setContent(a.content);
    setTopic(a.topic || '');
    setSubtopic(a.subtopic || '');
    setDate(a.date ? new Date(a.date).toISOString().split('T')[0] : '');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleDelete = async (id: number) => {
    try {
      const token = localStorage.getItem('access_token');
      const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
      const res = await fetch(`/api/v1/current-affairs/${id}`, { method: 'DELETE', headers });
      if (res.ok) {
        showMessage('Article deleted successfully!', 'success');
        setConfirmDeleteId(null);
        fetchAffairs();
      } else {
        showMessage('Failed to delete article', 'error');
      }
    } catch (err) {
      console.error(err);
      showMessage('Error occurred while deleting', 'error');
    }
  };

  const list = affairs || [];

  return (
    <div style={pageWrap}>
      {message && <Toast text={message.text} tone={message.type} />}
      <PageHeader
        title="Current Affairs Pipeline"
        subtitle="Write daily news articles by hand. They appear in the students' Current Affairs feed with related PYQs."
        isMobile={isMobile}
      />
      <div style={{ marginBottom: isMobile ? 16 : 20, maxWidth: 520 }}>{switcher}</div>

      <div style={{ ...card, overflow: 'visible', padding: isMobile ? '18px 14px' : 24, marginBottom: 24 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 18 }}>
          <div style={{ width: 4, height: 20, backgroundColor: 'var(--primary-red)', borderRadius: 'var(--radius)' }} />
          <h2 style={{ fontSize: 17, fontWeight: 700, color: 'var(--deep-navy)', margin: 0 }}>{editingId ? 'Edit Article' : 'Publish New Article'}</h2>
        </div>
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div>
            <label htmlFor="ca-news-title" style={label}>Title</label>
            <input id="ca-news-title" required type="text" value={title} onChange={(e) => setTitle(e.target.value)} style={input} />
          </div>
          <div>
            <label htmlFor="ca-news-content" style={label}>Content (Markdown)</label>
            <textarea
              id="ca-news-content"
              required
              rows={6}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              style={{ ...input, resize: 'vertical', fontFamily: 'inherit', lineHeight: 1.5 }}
            />
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : 'repeat(3, minmax(0, 1fr))', gap: 16 }}>
            <div>
              <label htmlFor="ca-news-topic" style={label}>Topic (Optional)</label>
              <select id="ca-news-topic" value={topic} onChange={(e) => setTopic(e.target.value)} style={{ ...input, cursor: 'pointer' }}>
                <option value="">-- Select Topic --</option>
                {TOPICS.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="ca-news-subtopic" style={label}>Subtopic (Optional)</label>
              <input id="ca-news-subtopic" type="text" value={subtopic} onChange={(e) => setSubtopic(e.target.value)} placeholder="e.g. Fundamental Rights" style={input} />
            </div>
            <div>
              <label htmlFor="ca-news-date" style={label}>Date (Optional)</label>
              <input id="ca-news-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} style={input} />
            </div>
          </div>
          <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
            {editingId && (
              <button type="button" onClick={resetForm} disabled={isSubmitting} style={btn('white', isSubmitting)}>
                Cancel
              </button>
            )}
            <button type="submit" disabled={isSubmitting} style={{ ...btn('red', isSubmitting), padding: '10px 22px', fontSize: 13.5, gap: 8 }}>
              {isSubmitting ? <Loader2 size={16} className="animate-spin" /> : <Upload size={16} />}
              {isSubmitting ? (editingId ? 'Updating…' : 'Publishing…') : editingId ? 'Update Article' : 'Publish Article'}
            </button>
          </div>
        </form>
      </div>

      <div style={card}>
        <div style={{ padding: isMobile ? 12 : '14px 16px', borderBottom: `1px solid ${BORDER}`, backgroundColor: 'var(--bg-subtle)', display: 'flex', alignItems: 'center', gap: 8 }}>
          <Newspaper size={16} color="var(--primary-red)" />
          <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--deep-navy)' }}>Published Articles</span>
          <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>{affairs ? list.length : '…'}</span>
        </div>
        <div style={{ overflowX: 'auto', WebkitOverflowScrolling: 'touch' }}>
          <table style={{ width: '100%', minWidth: 760, borderCollapse: 'collapse', textAlign: 'left', fontSize: 13.5 }}>
            <thead>
              <tr style={{ borderBottom: `1px solid ${BORDER}`, backgroundColor: 'var(--bg-subtle)' }}>
                <th style={th}>DATE</th>
                <th style={th}>TITLE</th>
                <th style={th}>TOPIC</th>
                <th style={th}>TIMESTAMPS</th>
                <th style={{ ...th, textAlign: 'right' }}>ACTIONS</th>
              </tr>
            </thead>
            <tbody>
              {affairs === null ? (
                <tr>
                  <td colSpan={5} style={{ ...td, textAlign: 'center', padding: 32, color: 'var(--text-muted)' }}>
                    Loading articles…
                  </td>
                </tr>
              ) : list.length === 0 ? (
                <tr>
                  <td colSpan={5} style={{ ...td, textAlign: 'center', padding: 32, color: 'var(--text-muted)' }}>
                    No news articles yet.
                  </td>
                </tr>
              ) : (
                list.map((a) => (
                  <tr key={a.id} style={{ borderBottom: `1px solid ${BORDER}` }}>
                    <td style={{ ...td, whiteSpace: 'nowrap' }}>
                      {new Date(a.date).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}
                    </td>
                    <td style={{ ...td, fontWeight: 600 }}>{a.title}</td>
                    <td style={{ ...td, color: 'var(--text-secondary)' }}>
                      {a.topic || '—'}
                      {a.subtopic && <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{a.subtopic}</div>}
                    </td>
                    <td style={{ ...td, fontSize: 12, color: 'var(--text-muted)', whiteSpace: 'nowrap', lineHeight: 1.6 }}>
                      <div>Published {stamp(a.published_at || a.created_at)}</div>
                      {a.updated_at && a.created_at && Math.abs(new Date(a.updated_at).getTime() - new Date(a.created_at).getTime()) > 60_000 && (
                        <div>Edited {stamp(a.updated_at)}</div>
                      )}
                    </td>
                    <td style={{ ...td, textAlign: 'right', whiteSpace: 'nowrap' }}>
                      {confirmDeleteId === a.id ? (
                        <div style={{ display: 'inline-flex', gap: 8, alignItems: 'center' }}>
                          <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>Delete for good?</span>
                          <button type="button" onClick={() => handleDelete(a.id)} style={btn('red', false, true)}>Yes, delete</button>
                          <button type="button" onClick={() => setConfirmDeleteId(null)} style={btn('white', false, true)}>Cancel</button>
                        </div>
                      ) : (
                        <div style={{ display: 'inline-flex', gap: 8 }}>
                          <button type="button" onClick={() => handleEdit(a)} style={btn('white', false, true)}>
                            <Pencil size={12} /> Edit
                          </button>
                          <button type="button" onClick={() => setConfirmDeleteId(a.id)} style={btn('danger', false, true)}>
                            <Trash2 size={12} /> Delete
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
