import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import ReactMarkdown, { Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { StudentLayout } from '../components/student/StudentLayout';
import { Spinner } from '../components/common/Spinner';
import {
  CurrentAffairItem,
  articleSource,
  articleSummary,
  fetchCurrentAffairBookmarks,
  fetchCurrentAffairs,
  addCurrentAffairBookmark,
  removeCurrentAffairBookmark,
} from '../services/currentAffairsService';
import './CurrentAffairsPage.css';

/* Layout follows the "Current Affairs" design: a daily feed of important issues, Prelims Facts,
   Mains Analysis and One-liners tabs, related PYQs under every article, and a month-wise archive. */

type Tab = 'news' | 'pf' | 'ma' | 'one';
const TABS: [Tab, string][] = [
  ['news', 'Current Affairs'],
  ['pf', 'Prelims Facts'],
  ['ma', 'Mains Analysis'],
  ['one', 'One-liners'],
];

const FULL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const MN = FULL.map((m) => m.slice(0, 3));
const DAYN = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

const day = (iso: string) => iso.slice(0, 10);
const weekday = (d: string) => DAYN[new Date(`${d}T00:00:00`).getDay()];
const pad = (n: number) => String(n).padStart(2, '0');
const isoDay = (t: Date) => `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`;
const short = (d: string) => `${+d.slice(8, 10)} ${MN[+d.slice(5, 7) - 1]}`;
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const topicPath = (a: CurrentAffairItem) => [a.topic?.trim(), a.subtopic?.trim()].filter(Boolean).join(' → ');

/* ── Article text: "Why in News?" + the rest, shaped as headings and bullet points ── */

const BLOCK = /^(#{1,6}\s|[-*+]\s|\d+[.)]\s|>)/;

/** First prose paragraph becomes "Why in News?". Plain paragraphs after it become "Key Points",
 *  with a leading "Label:" set in bold; articles that already use headings or lists keep them. */
function splitArticle(markdown: string): { why: string; rest: string } {
  const body = (markdown || '').replace(/\r\n/g, '\n').replace(/^\s*source\s*:.*$/im, '').trim();
  const paras = body.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
  const wi = paras.findIndex((p) => !BLOCK.test(p));
  if (wi < 0) return { why: '', rest: body };
  const others = paras.filter((_, i) => i !== wi);
  if (others.some((p) => p.split('\n').some((l) => BLOCK.test(l.trim())))) return { why: paras[wi], rest: others.join('\n\n') };
  const lines = others.flatMap((p) => p.split('\n')).map((l) => l.trim()).filter(Boolean);
  if (!lines.length) return { why: paras[wi], rest: '' };
  const bullet = (l: string) => {
    const m = /^([^:*]{3,60}):\s+(.+)$/.exec(l);
    return `- ${m ? `**${m[1]}:** ${m[2]}` : l}`;
  };
  return { why: paras[wi], rest: `#### Key Points\n\n${lines.map(bullet).join('\n')}` };
}

const MD: Components = {
  h1: ({ children }) => <h4 className="ca-aq">{children}</h4>,
  h2: ({ children }) => <h4 className="ca-aq">{children}</h4>,
  h3: ({ children }) => <h4 className="ca-aq">{children}</h4>,
  h4: ({ children }) => <h4 className="ca-aq">{children}</h4>,
  h5: ({ children }) => <h4 className="ca-aq">{children}</h4>,
  h6: ({ children }) => <h4 className="ca-aq">{children}</h4>,
  ul: ({ children }) => <ul className="ca-al">{children}</ul>,
  ol: ({ children }) => <ol className="ca-al">{children}</ol>,
  p: ({ children }) => <p className="ca-ap">{children}</p>,
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ),
};

/* ── PYQs on this topic: one question at a time, with exam filter and search ── */

interface MiniQuestion {
  question_id: string;
  text: string;
  options: { option_id: string; option_label: string; text: string }[];
  exam_name?: string;
  source_year?: number;
  subject_name?: string;
  topic_name?: string;
  subtopic_name?: string;
}
interface MiniSolution {
  correct_option_id?: string;
  correct_option_label?: string;
  explanation?: { detailed_solution?: string } | null;
}

const pyqCache = new Map<string, Promise<MiniQuestion[]>>();
function loadPyqs(topic: string): Promise<MiniQuestion[]> {
  let p = pyqCache.get(topic);
  if (!p) {
    p = fetch(`/api/v1/questions/recommended?topic_name=${encodeURIComponent(topic)}&limit=50`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d) => (d.items || []).filter((q: MiniQuestion) => q.text && q.options?.length))
      .catch(() => {
        pyqCache.delete(topic);
        return [];
      });
    pyqCache.set(topic, p);
  }
  return p;
}

/** Question-bank text keeps the PDF's line wrapping; rejoin wrapped lines but keep breaks
 *  before numbered statements, (a)/(b) items and Assertion/Reason lines. */
const unwrap = (t: string) => {
  let s = t
    .replace(/[ \t]*\n\s*(?=(\d+[.)]\s|\([a-zA-Z0-9]{1,4}\)\s|[A-D][.)]\s|Statement[ -]?[IV\d]|Assertion \(|Reason \())/g, '\n')
    .replace(/[ \t]*\n(?!(\d+[.)]\s|\([a-zA-Z0-9]{1,4}\)\s|[A-D][.)]\s|Statement[ -]?[IV\d]|Assertion \(|Reason \())\s*/g, ' ')
    .trim();
  // "consider the following statements: 1. … 2. … Which of …" → one statement per line
  if (/\b1\.\s+[A-Z]/.test(s) && /\b2\.\s+[A-Z]/.test(s)) {
    s = s
      .replace(/\s+(\d{1,2})\.\s+(?=[A-Z])/g, '\n$1. ')
      .replace(/\s+(Which (?:of the|one of the)|How many of the|Select the correct)/g, '\n$1');
  }
  return s;
};
/** Explanations: one paragraph per section ("◆ …", "Option (A): …"), no mid-sentence breaks. */
const tidyExplanation = (t: string) =>
  t.replace(/\s+/g, ' ').replace(/\s*(◆|Option \([A-D]\):)/g, '\n$1').trim();

const PQ_EXAM_KEY = 'examplanner-ca-pqex';
const examName = (q: MiniQuestion) => q.exam_name || 'Other (exam not tagged)';

function TopicPyqs({ article }: { article: CurrentAffairItem }) {
  const topic = (article.subtopic || article.topic || '').trim();
  const [all, setAll] = useState<MiniQuestion[] | null>(null);
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [exam, setExam] = useState(() => {
    try {
      return localStorage.getItem(PQ_EXAM_KEY) || 'All';
    } catch {
      return 'All';
    }
  });
  const [idx, setIdx] = useState(0);
  const [answers, setAnswers] = useState<Record<string, { picked: string; sol: MiniSolution | null }>>({});

  useEffect(() => {
    if (!topic) return;
    let live = true;
    loadPyqs(topic).then((r) => live && setAll(r));
    return () => {
      live = false;
    };
  }, [topic]);

  if (!topic) return null;
  if (all === null) return <div className="ca-pyq"><div className="ca-none">PYQs on this topic · loading…</div></div>;
  if (!all.length) {
    return <div className="ca-pyq"><div className="ca-none">PYQs on this topic (0) · none in the question bank yet</div></div>;
  }

  const count: Record<string, number> = {};
  all.forEach((q) => (count[examName(q)] = (count[examName(q)] || 0) + 1));
  const exams = Object.keys(count).sort();
  if (exam !== 'All' && !exams.includes(exam)) exams.push(exam);
  const qq = search.trim().toLowerCase();
  const list = all.filter(
    (q) => (exam === 'All' || examName(q) === exam) && (!qq || `${q.text} ${q.options.map((o) => o.text).join(' ')}`.toLowerCase().includes(qq)),
  );
  const i = Math.min(idx, Math.max(0, list.length - 1));
  const filtered = list.length !== all.length;
  const q = list[i];

  const pick = async (question: MiniQuestion, optionId: string) => {
    if (answers[question.question_id]) return;
    setAnswers((a) => ({ ...a, [question.question_id]: { picked: optionId, sol: null } }));
    let sol: MiniSolution = {};
    try {
      const r = await fetch(`/api/v1/questions/${question.question_id}/solution`);
      if (r.ok) sol = await r.json();
    } catch {
      /* show the pick without a verdict */
    }
    setAnswers((a) => ({ ...a, [question.question_id]: { picked: optionId, sol } }));
  };

  let card: React.ReactNode = null;
  if (q) {
    const ans = answers[q.question_id];
    const isRight = (o: MiniQuestion['options'][number]) =>
      (!!ans?.sol?.correct_option_id && String(o.option_id) === String(ans.sol.correct_option_id)) ||
      (!!ans?.sol?.correct_option_label && o.option_label === ans.sol.correct_option_label);
    const right = q.options.find(isRight);
    const gotIt = !!right && String(right.option_id) === ans?.picked;
    const raw = ans?.sol?.explanation?.detailed_solution?.trim();
    const detail = raw ? tidyExplanation(raw) : '';
    const hasVerdict = !!ans?.sol && !!right;
    card = (
      <div className="ca-q">
        <div className="ca-qm">
          <span>{[q.subject_name, q.topic_name, q.subtopic_name].filter(Boolean).join(' → ') || topic}</span>
          {(q.exam_name || q.source_year) && <span>{[q.exam_name, q.source_year].filter(Boolean).join(' ')}</span>}
        </div>
        <p>{unwrap(q.text)}</p>
        {q.options.map((o, j) => {
          let cls = 'ca-o';
          if (hasVerdict) cls += isRight(o) ? ' right' : String(o.option_id) === ans!.picked ? ' wrong' : ' dim';
          return (
            <button key={o.option_id} type="button" className={cls} disabled={!!ans} onClick={() => pick(q, String(o.option_id))}>
              <b>{o.option_label || 'ABCD'[j]}.</b> {o.text}
            </button>
          );
        })}
        {ans && !ans.sol && <div className="ca-none">Checking…</div>}
        {hasVerdict && (
          <div className="ca-ex">
            <b>{gotIt ? 'Correct. ' : `Correct answer: ${right!.option_label}. `}</b>
            {detail ? (detail.length > 500 ? `${detail.slice(0, 500)}…` : detail) : null}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="ca-pyq">
      <div className="ca-pq-top">
        <button type="button" className="ca-pq-t" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          PYQs on this topic ({filtered ? `${list.length} of ` : ''}{all.length})<small>{open ? 'Hide ▴' : 'Show ▾'}</small>
        </button>
        {open && (
          <>
            <input
              className="ca-pq-s"
              type="search"
              placeholder="Search PYQs"
              aria-label="Search PYQs"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setIdx(0);
              }}
            />
            <select
              className="ca-pq-x"
              aria-label="Filter by exam"
              value={exam}
              onChange={(e) => {
                setExam(e.target.value);
                setIdx(0);
                try {
                  localStorage.setItem(PQ_EXAM_KEY, e.target.value);
                } catch {
                  /* storage unavailable */
                }
              }}
            >
              <option value="All">All exams ({all.length})</option>
              {exams.map((x) => (
                <option key={x} value={x}>
                  {x} ({count[x] || 0})
                </option>
              ))}
            </select>
          </>
        )}
      </div>
      {open &&
        (list.length ? (
          <>
            <div className="ca-none" style={{ margin: '8px 0 0' }}>{topicPath(article) || topic}</div>
            {card}
            <div className="ca-pq-nav">
              <button type="button" className="ca-chip" disabled={i <= 0} onClick={() => setIdx(i - 1)}>‹ Prev</button>
              <span>{i + 1} / {list.length}</span>
              <button type="button" className="ca-chip" disabled={i >= list.length - 1} onClick={() => setIdx(i + 1)}>Next ›</button>
            </div>
          </>
        ) : (
          <p className="ca-none">No PYQs match this exam / search. Try another exam or clear the search.</p>
        ))}
    </div>
  );
}

/* ── One important issue, laid out like a newspaper explainer ── */

function ArticleCard({
  a,
  saved,
  busy,
  onToggleSave,
}: {
  a: CurrentAffairItem;
  saved: boolean;
  busy: boolean;
  onToggleSave: () => void;
}) {
  const { why, rest } = useMemo(() => splitArticle(a.content), [a.content]);
  const source = articleSource(a.content);
  const path = topicPath(a);
  const [copied, setCopied] = useState(false);

  const copyPost = () => {
    const tag = (a.topic || 'CurrentAffairs').replace(/\W/g, '');
    const text = `${a.title}\n\n${articleSummary(a.content, 400)}\n\n#${tag} #CurrentAffairs\nLink: ${window.location.origin}/learn/current-affairs/${a.id}`;
    const done = () => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    };
    if (navigator.clipboard) navigator.clipboard.writeText(text).then(done, () => window.prompt('Copy this text:', text));
    else window.prompt('Copy this text:', text);
  };

  return (
    <article className="ca-art" id={`ca-art-${a.id}`}>
      <div className="ca-agh">{a.topic ? `${a.topic.trim()}${a.subtopic ? ` – ${a.subtopic.trim()}` : ''}` : 'Current Affairs'}</div>
      <h2 className="ca-at">{a.title}</h2>
      {source && (
        <div className="ca-kick">
          <span className="ca-src">Source: {source}</span>
        </div>
      )}
      {path && (
        <div className="ca-amk">
          <b>Syllabus:</b> <i>{path}</i>
        </div>
      )}
      {why && (
        <>
          <h4 className="ca-aq">Why in News?</h4>
          <div className="ca-aw">
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={MD}>{why}</ReactMarkdown>
          </div>
        </>
      )}
      {rest && (
        <div className="ca-arest">
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={MD}>{rest}</ReactMarkdown>
        </div>
      )}
      <div className="ca-meta">
        {a.topic && <span className="ca-tag">{a.topic.trim()}</span>}
        {a.subtopic && <span className="ca-tag">{a.subtopic.trim()}</span>}
        <button type="button" className="ca-tg" aria-label="Copy as Telegram post" onClick={copyPost}>
          {copied ? 'Copied' : 'Copy post'}
        </button>
        <button
          type="button"
          className="ca-star"
          aria-pressed={saved}
          disabled={busy}
          aria-label={saved ? 'Remove bookmark' : 'Bookmark'}
          onClick={onToggleSave}
        >
          {busy ? 'Saving…' : saved ? 'Saved' : 'Save'}
        </button>
      </div>
      <TopicPyqs article={a} />
    </article>
  );
}

/* ── Month-wise archive, with a topic breakdown per month or across all months ── */

interface ArchItem {
  id: number;
  d: string;
  h: string;
  tp: string;
}

function Archive({ title, unit, items, onPick }: { title: string; unit: string; items: ArchItem[]; onPick: (x: ArchItem) => void }) {
  const [openMonth, setOpenMonth] = useState<Record<string, boolean>>({});
  const [pickedTopic, setPickedTopic] = useState<Record<string, string | null>>({});
  const [allMonths, setAllMonths] = useState(false);
  const all = useMemo(() => [...items].sort((a, b) => b.d.localeCompare(a.d) || b.id - a.id), [items]);
  const months = [...new Set(all.map((x) => x.d.slice(0, 7)))];

  const li = (x: ArchItem, withYear = false) => (
    <li key={x.id}>
      <button type="button" onClick={() => onPick(x)}>
        <i>{short(x.d)}{withYear ? ` ${x.d.slice(2, 4)}` : ''}</i>
        <span>{x.h}</span>
      </button>
    </li>
  );
  const chips = (group: ArchItem[], key: string) => {
    const n = (t: string) => group.filter((x) => x.tp === t).length;
    const topics = [...new Set(group.map((x) => x.tp))].sort((a, b) => n(b) - n(a) || a.localeCompare(b));
    return (
      <div className="ca-atps">
        {topics.map((t) => (
          <button
            key={t}
            type="button"
            className="ca-atp"
            aria-pressed={pickedTopic[key] === t}
            onClick={() => setPickedTopic((s) => ({ ...s, [key]: s[key] === t ? null : t }))}
          >
            {t} <b>{n(t)}</b>
          </button>
        ))}
      </div>
    );
  };

  if (!all.length) {
    return (
      <aside className="ca-arch">
        <h3 className="ca-ah">{title}</h3>
        <p className="ca-atn">Nothing in the archive yet.</p>
      </aside>
    );
  }

  if (allMonths) {
    const t = pickedTopic['*'];
    const list = t ? all.filter((x) => x.tp === t) : [];
    return (
      <aside className="ca-arch">
        <h3 className="ca-ah">{title}</h3>
        <div className="ca-am">
          <div className="ca-amh">
            <b>All months · topic-wise</b>
            <span>{plural(all.length, unit.replace(/s$/, ''), unit)}</span>
            <button type="button" className="ca-atb" onClick={() => setAllMonths(false)}>‹ Month-wise</button>
          </div>
          {chips(all, '*')}
          {t ? (
            <>
              <p className="ca-atn">{list.length} in {t} · all months</p>
              <ul>{list.map((x) => li(x, true))}</ul>
            </>
          ) : (
            <p className="ca-atn">{plural(new Set(all.map((x) => x.tp)).size, 'topic')} · tap a topic to see its list</p>
          )}
        </div>
      </aside>
    );
  }

  return (
    <aside className="ca-arch">
      <h3 className="ca-ah">{title}</h3>
      {months.map((m) => {
        const group = all.filter((x) => x.d.startsWith(m));
        const isOpen = !!openMonth[m];
        const t = pickedTopic[m];
        const label = `${FULL[+m.slice(5, 7) - 1]} ${m.slice(0, 4)}`;
        return (
          <div className="ca-am" key={m}>
            <div className="ca-amh">
              <b>{label}</b>
              <span>{plural(group.length, unit.replace(/s$/, ''), unit)}</span>
              <button
                type="button"
                className="ca-atg"
                aria-expanded={isOpen}
                onClick={() => {
                  setOpenMonth((s) => ({ ...s, [m]: !isOpen }));
                  if (isOpen) setPickedTopic((s) => ({ ...s, [m]: null }));
                }}
              >
                Topics {isOpen ? '▴' : '▾'}
              </button>
            </div>
            {isOpen ? (
              <>
                {chips(group, m)}
                {t ? (
                  <>
                    <p className="ca-atn">{group.filter((x) => x.tp === t).length} in {t} · {label}</p>
                    <ul>{group.filter((x) => x.tp === t).map((x) => li(x))}</ul>
                  </>
                ) : (
                  <div className="ca-atn ca-atr">
                    <span>{plural(new Set(group.map((x) => x.tp)).size, 'topic')} · tap a topic to see its list</span>
                    <button type="button" className="ca-ata" onClick={() => setAllMonths(true)}>All months topic-wise ›</button>
                  </div>
                )}
              </>
            ) : (
              <ul>{group.map((x) => li(x))}</ul>
            )}
          </div>
        );
      })}
    </aside>
  );
}

/* ── Page ── */

type Toast = { text: string; tone: 'ok' | 'bad'; action?: boolean } | null;

export function CurrentAffairsPage() {
  const navigate = useNavigate();
  const [items, setItems] = useState<CurrentAffairItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [savedIds, setSavedIds] = useState<number[]>([]);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [toast, setToast] = useState<Toast>(null);
  const toastTimer = useRef<number>();
  const [tab, setTab] = useState<Tab>('news');
  const [feedDate, setFeedDate] = useState<string | null>(null);
  const [month, setMonth] = useState<string | null>(null);
  const scrollTo = useRef<number | null>(null);

  useEffect(() => {
    Promise.allSettled([fetchCurrentAffairs(), fetchCurrentAffairBookmarks()]).then(([list, saved]) => {
      if (list.status === 'fulfilled') {
        // One card per article, even if the API ever repeats a row
        const seen = new Set<number>();
        setItems(list.value.filter((a) => !seen.has(a.id) && !!seen.add(a.id)));
      } else setError(list.reason?.message || 'Could not load current affairs');
      if (saved.status === 'fulfilled') setSavedIds(saved.value.map((s) => s.id));
      setLoading(false);
    });
  }, []);

  useEffect(() => () => window.clearTimeout(toastTimer.current), []);
  const flash = (t: NonNullable<Toast>) => {
    setToast(t);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 4000);
  };

  const toggleSave = async (id: number) => {
    if (busyId !== null) return;
    const was = savedIds.includes(id);
    setBusyId(id);
    try {
      if (was) await removeCurrentAffairBookmark(id);
      else await addCurrentAffairBookmark(id);
      setSavedIds((s) => (was ? s.filter((x) => x !== id) : [id, ...s]));
      flash(was ? { text: 'Removed from Bookmarks', tone: 'ok' } : { text: 'Saved to Bookmarks › Current Affairs', tone: 'ok', action: true });
    } catch {
      flash({ text: was ? 'Could not remove this article. Please try again.' : 'Could not save this article. Please try again.', tone: 'bad' });
    } finally {
      setBusyId(null);
    }
  };

  const dates = useMemo(() => [...new Set(items.map((a) => day(a.date)))].sort(), [items]);
  const topics = useMemo(() => new Set(items.map((a) => a.topic?.trim()).filter(Boolean)).size, [items]);
  const today = isoDay(new Date());

  /** Last 12 months up to this month (or the newest article's month, if later). */
  const months = useMemo(() => {
    const last = [today.slice(0, 7), dates[dates.length - 1]?.slice(0, 7) || ''].sort().pop()!;
    const out: string[] = [];
    for (let i = 11; i >= 0; i--) {
      const t = new Date(+last.slice(0, 4), +last.slice(5, 7) - 1 - i, 1);
      out.push(`${t.getFullYear()}-${pad(t.getMonth() + 1)}`);
    }
    return out;
  }, [dates, today]);

  const feedDay = feedDate || dates.filter((x) => x <= today).pop() || dates[dates.length - 1] || null;
  const curMonth = month && months.includes(month) ? month : months[months.length - 1];

  // After jumping to a day from the archive, bring that article into view
  useEffect(() => {
    if (scrollTo.current == null) return;
    const el = document.getElementById(`ca-art-${scrollTo.current}`);
    scrollTo.current = null;
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });

  const archItems: ArchItem[] = useMemo(
    () => items.map((a) => ({ id: a.id, d: day(a.date), h: a.title, tp: topicPath(a) || 'Other' })),
    [items],
  );

  const empty = (text: React.ReactNode) => <div className="ca-empty">{text}</div>;

  const monthNav = (
    <div className="ca-mnav">
      <button type="button" className="ca-mb" aria-label="Previous month" disabled={months.indexOf(curMonth) <= 0} onClick={() => setMonth(months[months.indexOf(curMonth) - 1])}>‹</button>
      <div className="ca-mt">{FULL[+curMonth.slice(5, 7) - 1]} {curMonth.slice(0, 4)}</div>
      <button type="button" className="ca-mb" aria-label="Next month" disabled={months.indexOf(curMonth) >= months.length - 1} onClick={() => setMonth(months[months.indexOf(curMonth) + 1])}>›</button>
    </div>
  );

  let view: React.ReactNode = null;
  if (!loading && !error) {
    if (tab === 'news') {
      if (!feedDay) view = empty('No news added yet.');
      else {
        const list = items.filter((a) => day(a.date) === feedDay).sort((a, b) => b.id - a.id);
        const prev = dates.filter((x) => x < feedDay).pop();
        const next = dates.find((x) => x > feedDay);
        const go = (x: string) => {
          setFeedDate(x);
          window.scrollTo(0, 0);
        };
        view = (
          <div className="ca-feed">
            <div className="ca-fhead">
              <h2 className="ca-fh">
                Daily Current Affairs · {+feedDay.slice(8, 10)} {FULL[+feedDay.slice(5, 7) - 1]} {feedDay.slice(0, 4)} <small>{weekday(feedDay)}</small>
              </h2>
              <div className="ca-cnt">{plural(list.length, 'important issue')}</div>
            </div>
            {list.length
              ? list.map((a) => (
                  <ArticleCard key={a.id} a={a} saved={savedIds.includes(a.id)} busy={busyId === a.id} onToggleSave={() => toggleSave(a.id)} />
                ))
              : empty(
                  <>
                    No news for this date.
                    {prev && (
                      <>
                        <br />
                        <button type="button" className="ca-chip" style={{ marginTop: 10 }} onClick={() => go(prev)}>Go to {short(prev)}</button>
                      </>
                    )}
                  </>,
                )}
            <div className="ca-fnav">
              <button type="button" className="ca-chip" disabled={!prev} onClick={() => prev && go(prev)}>‹ Prev day</button>
              <input
                type="date"
                aria-label="Pick a date"
                value={feedDay}
                min={dates[0]}
                max={dates[dates.length - 1]}
                onChange={(e) => e.target.value && go(e.target.value)}
              />
              <button type="button" className="ca-chip" disabled={!next} onClick={() => next && go(next)}>Next day ›</button>
            </div>
            <Archive
              title="Archives"
              unit="items"
              items={archItems}
              onPick={(x) => {
                setFeedDate(x.d);
                scrollTo.current = x.id;
              }}
            />
          </div>
        );
      }
    } else {
      // Prelims Facts, Mains Analysis and One-liners are separate uploads; none are published yet.
      const kind = {
        pf: { cnt: 'Prelims facts · daily', none: 'No Prelims facts added for this month yet.', arch: 'Prelims Facts Archive', unit: 'facts' },
        ma: { cnt: 'Mains analysis · daily', none: 'No Mains analysis added for this month yet.', arch: 'Mains Analysis Archive', unit: 'items' },
        one: { cnt: 'one-liners · tap a question to see the answer', none: 'No one-liners added for this month yet.', arch: 'One-liners Archive', unit: 'items' },
      }[tab];
      view = (
        <>
          {tab === 'one' && monthNav}
          <div className="ca-cnt">0 {kind.cnt}</div>
          {empty(kind.none)}
          {tab !== 'one' && monthNav}
          <Archive title={kind.arch} unit={kind.unit} items={[]} onPick={() => undefined} />
        </>
      );
    }
  }

  return (
    <StudentLayout pageTitle="Current Affairs">
      <div className={`ca-page${tab === 'news' ? ' is-home' : ''}`} data-page-align="left">
        <header className="ca-hero">
          <div>
            <h1>Current Affairs for UPSC, UPPSC &amp; CAPF</h1>
            <p>Important issues, daily Prelims facts and Mains analysis, with related PYQs for every topic. Read, practise and revise.</p>
            <div className="ca-hs">
              <div><b>{months.length}</b><span>months of archive</span></div>
              <div><b>{topics}</b><span>{topics === 1 ? 'topic' : 'topics'}</span></div>
              <div><b>PYQ</b><span>with every news item</span></div>
            </div>
          </div>
        </header>

        <main className="ca-wrap">
          <div className="ca-modes" role="tablist" aria-label="Section">
            {TABS.map(([k, label]) => (
              <button
                key={k}
                type="button"
                role="tab"
                aria-selected={tab === k}
                className="ca-mode"
                onClick={() => {
                  setTab(k);
                  if (k === 'news') setFeedDate(null);
                }}
              >
                {label}
              </button>
            ))}
          </div>

          {loading ? <Spinner size={36} label="Loading current affairs…" /> : error ? empty(error) : view}
        </main>

        {toast && (
          <div className={`ca-toast ${toast.tone}`} role="status">
            <span>{toast.text}</span>
            {toast.action && (
              <button type="button" onClick={() => navigate('/bookmarks?tab=current-affairs')}>View</button>
            )}
          </div>
        )}
      </div>
    </StudentLayout>
  );
}
