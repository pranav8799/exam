import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import ReactMarkdown, { Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { StudentLayout } from '../components/student/StudentLayout';
import { MarkdownText } from '../components/common/MarkdownText';
import { Spinner } from '../components/common/Spinner';
import {
  CurrentAffairIndexItem,
  CurrentAffairItem,
  CurrentAffairKind,
  FeedKind,
  MainsData,
  OneLinerData,
  PrelimsData,
  articleSource,
  articleSummary,
  fetchCurrentAffairBookmarks,
  fetchCurrentAffairsIndex,
  fetchCurrentAffairsOn,
  fetchTaggedPyqs,
  addCurrentAffairBookmark,
  removeCurrentAffairBookmark,
  sectionLabel,
} from '../services/currentAffairsService';
import './CurrentAffairsPage.css';

/* Layout follows the "Current Affairs" design: a daily feed with everything published for a day
   (news articles, Prelims Facts, Mains Analysis, One-liners), a tab per section, related PYQs under
   every article, and a month-wise archive. */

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
/** PDF items carry GS paper › Subject › Microtheme › Nano-Theme */
const tagPath = (a: CurrentAffairItem) => [a.topic?.trim(), a.subtopic?.trim(), a.nano_theme?.trim()].filter(Boolean).join(' › ');
const isPdfItem = (a: CurrentAffairItem) => !!a.kind && a.kind !== 'news';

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

type PyqMatch = 'exact' | 'microtheme' | 'none';
const taggedCache = new Map<number, Promise<{ match: PyqMatch; items: MiniQuestion[] }>>();
/** PYQs with the same Subject › Microtheme › Nano-Theme as a Prelims fact / Mains analysis
 *  (or, if none, the same Subject › Microtheme). */
function loadTaggedPyqs(id: number) {
  let p = taggedCache.get(id);
  if (!p) {
    p = fetchTaggedPyqs<MiniQuestion>(id)
      .then((d) => ({ match: d.match, items: (d.items || []).filter((q) => q.text && q.options?.length) }))
      .catch(() => {
        taggedCache.delete(id);
        return { match: 'none' as PyqMatch, items: [] };
      });
    taggedCache.set(id, p);
  }
  return p;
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
const TABLE = /^\s*\|?\s*:?-{3,}:?\s*\|/m;
const MARKDOWN = /\*\*|^\s*[-*+]\s|^#{1,6}\s/m;
/** Section titles standing on their own line in older, plain-text explanations */
const SECTION_TITLE = /^[ \t]*(Concept \/ Background|Question Analysis|Must Know(?: \/ Related Facts)?)[ \t]*$/m;
/** Explanations as markdown. Newer papers already store headings, bold and bullets, so they are kept as they
 *  are. Older ones are plain text broken mid-sentence: one paragraph per section ("◆ …", "Option (A): …"). */
const explanationMarkdown = (t: string) =>
  MARKDOWN.test(t) || TABLE.test(t)
    ? t.replace(/\r\n/g, '\n').trim()
    : t
        .split(SECTION_TITLE)
        .map((part, i) => (i % 2 ? `**${part}**` : part.replace(/\s+/g, ' ').replace(/\s*(◆|Option \([A-D]\):)/g, '\n\n$1').trim()))
        .filter(Boolean)
        .join('\n\n');
/** Longer explanations open folded, with a button to read the rest */
const LONG_EXPLANATION = 500;

const PQ_EXAM_KEY = 'examplanner-ca-pqex';
const examName = (q: MiniQuestion) => q.exam_name || 'Other (exam not tagged)';

function TopicPyqs({ article }: { article: CurrentAffairItem }) {
  const tagged = isPdfItem(article);
  const topic = ((tagged ? article.nano_theme || article.subtopic : article.subtopic) || article.topic || '').trim();
  const [all, setAll] = useState<MiniQuestion[] | null>(null);
  const [match, setMatch] = useState<PyqMatch | null>(null);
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
  const [unfolded, setUnfolded] = useState<Record<string, boolean>>({});
  // A day can hold ~90 cards: look PYQs up only when a card comes near the screen
  const box = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    if (near) return;
    const el = box.current;
    if (!el || typeof IntersectionObserver === 'undefined') {
      setNear(true);
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setNear(true);
          io.disconnect();
        }
      },
      { rootMargin: '600px 0px' },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [near]);

  useEffect(() => {
    if (!topic || !near) return;
    let live = true;
    if (tagged) {
      loadTaggedPyqs(article.id).then((r) => {
        if (!live) return;
        setMatch(r.match);
        setAll(r.items);
      });
    } else loadPyqs(topic).then((r) => live && setAll(r));
    return () => {
      live = false;
    };
  }, [topic, tagged, article.id, near]);

  const heading = !tagged ? 'PYQs on this topic' : match === 'microtheme' ? `PYQs on ${article.subtopic?.trim()}` : 'PYQs with the same tags';
  if (!topic) return null;
  if (all === null) {
    return (
      <div className="ca-pyq" ref={box}>
        <div className="ca-none">{tagged ? 'PYQs with the same tags' : 'PYQs on this topic'} · loading…</div>
      </div>
    );
  }
  if (!all.length) {
    return <div className="ca-pyq"><div className="ca-none">{heading} (0) · none in the question bank yet</div></div>;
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
    const detail = raw ? explanationMarkdown(raw) : '';
    const long = detail.length > LONG_EXPLANATION;
    const full = !!unfolded[q.question_id];
    const hasVerdict = !!ans?.sol && !!right;
    card = (
      <div className="ca-q">
        <div className="ca-qm">
          <span>{[q.subject_name, q.topic_name, q.subtopic_name].filter(Boolean).join(' → ') || topic}</span>
          {(q.exam_name || q.source_year) && <span>{[q.exam_name, q.source_year].filter(Boolean).join(' ')}</span>}
        </div>
        {TABLE.test(q.text) ? <MarkdownText text={q.text} /> : <p>{unwrap(q.text)}</p>}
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
            <b>{gotIt ? 'Correct.' : `Correct answer: ${right!.option_label}.`}</b>
            {detail && (
              <div className={long && !full ? 'ca-ex-t folded' : 'ca-ex-t'}>
                <MarkdownText text={detail} />
              </div>
            )}
            {long && (
              <button
                type="button"
                className="ca-ex-more"
                aria-expanded={full}
                onClick={() => setUnfolded((u) => ({ ...u, [q.question_id]: !full }))}
              >
                {full ? 'Show less ▴' : 'Read full explanation ▾'}
              </button>
            )}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="ca-pyq">
      <div className="ca-pq-top">
        <button type="button" className="ca-pq-t" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {heading} ({filtered ? `${list.length} of ` : ''}{all.length})<small>{open ? 'Hide ▴' : 'Show ▾'}</small>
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
            {tagged && match === 'microtheme' ? (
              <div className="ca-pq-note">
                No PYQ is tagged “{article.nano_theme}” yet. These share its Subject › Microtheme: {[article.topic, article.subtopic].filter(Boolean).join(' › ')}.
              </div>
            ) : (
              <div className="ca-none" style={{ margin: '8px 0 0' }}>{(tagged ? tagPath(article) : topicPath(article)) || topic}</div>
            )}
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
      <div className="ca-agh">Current Affairs</div>
      <h2 className="ca-at">{a.title}</h2>
      {source && (
        <div className="ca-kick">
          <span className="ca-src">Source: {source}</span>
        </div>
      )}
      <SubjectLine a={a} />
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

function SubjectLine({ a }: { a: CurrentAffairItem }) {
  const subject = a.topic?.trim();
  return subject ? (
    <div className="ca-amk">
      <b>Subject:</b> {subject}
    </div>
  ) : null;
}

/* ── Prelims Facts / Mains Analysis / One-liners (from the uploaded PDFs) ── */

/** "Location: Kerala" or "Uniformity – Establishes …" → bold label, like the news articles' key points. */
function Lead({ text }: { text: string }) {
  const colon = /^([^:]{3,60}):\s+(.+)$/s.exec(text);
  if (colon) {
    return (
      <>
        <b>{colon[1]}:</b> {colon[2]}
      </>
    );
  }
  // A short label (at most six words) before a spaced dash
  const dash = /^([^–—]{3,60}?)\s[–—]\s(.+)$/s.exec(text);
  if (dash && dash[1].trim().split(/\s+/).length <= 6) {
    return (
      <>
        <b>{dash[1]}</b> – {dash[2]}
      </>
    );
  }
  return <>{text}</>;
}

function PdfCardFrame({
  a,
  saved,
  busy,
  onToggleSave,
  children,
}: {
  a: CurrentAffairItem;
  saved: boolean;
  busy: boolean;
  onToggleSave: () => void;
  children: React.ReactNode;
}) {
  return (
    <article className="ca-art" id={`ca-art-${a.id}`}>
      <div className="ca-agh">
        <span className={`ca-kind k-${a.kind}`}>{sectionLabel(a.kind)}</span>
        {a.gs_paper}
      </div>
      <h2 className="ca-at">{a.title}</h2>
      {a.source && (
        <div className="ca-kick">
          <span className="ca-src">Source: {a.source}</span>
        </div>
      )}
      <SubjectLine a={a} />
      {children}
      <div className="ca-meta">
        <button
          type="button"
          className="ca-star"
          style={{ marginLeft: 'auto' }}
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

const bulletList = (xs: string[] | undefined) =>
  xs?.length ? (
    <ul className="ca-al">
      {xs.map((x, i) => (
        <li key={i}>
          <Lead text={x} />
        </li>
      ))}
    </ul>
  ) : null;

function PrelimsFactBody({ d }: { d: PrelimsData }) {
  return (
    <>
      {d.why_in_news && (
        <>
          <h4 className="ca-aq">Why in News?</h4>
          <div className="ca-aw">
            <p className="ca-ap">{d.why_in_news}</p>
          </div>
        </>
      )}
      {!!d.background?.length && (
        <>
          <h4 className="ca-aq">Background</h4>
          {bulletList(d.background)}
        </>
      )}
      {!!d.key_facts?.length && (
        <>
          <h4 className="ca-aq">Key Facts</h4>
          {bulletList(d.key_facts)}
        </>
      )}
    </>
  );
}

function MainsAnalysisBody({ d }: { d: MainsData }) {
  return (
    <>
      {!!d.introduction?.length && (
        <>
          <h4 className="ca-aq">Introduction</h4>
          {d.introduction.map((p, i) => (
            <p key={i} className="ca-ap">{p}</p>
          ))}
        </>
      )}
      {d.sections?.map((sec, i) => (
        <React.Fragment key={i}>
          {sec.heading && <h4 className="ca-aq">{sec.heading}</h4>}
          {!!sec.points?.length && (
            <ul className="ca-al">
              {sec.points.map((pt, j) => (
                <li key={j}>
                  <Lead text={pt.text} />
                  {!!pt.sub?.length && (
                    <ul className="ca-al">
                      {pt.sub.map((x, k) => (
                        <li key={k}>{x}</li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          )}
        </React.Fragment>
      ))}
      {!!d.conclusion?.length && (
        <>
          <h4 className="ca-aq">Conclusion</h4>
          {d.conclusion.map((p, i) => (
            <p key={i} className="ca-ap">{p}</p>
          ))}
        </>
      )}
      {!!d.practice_questions?.length && (
        <>
          <h4 className="ca-aq">Practice Questions</h4>
          <ol className="ca-pqs">
            {d.practice_questions.map((q, i) => (
              <li key={i}>
                {q.text}{' '}
                {(q.marks || q.words) && (
                  <small>({[q.marks && `${q.marks} marks`, q.words && `${q.words} words`].filter(Boolean).join(' · ')})</small>
                )}
              </li>
            ))}
          </ol>
        </>
      )}
    </>
  );
}

/** Falls back to the stored markdown if an item has no structured data. */
function PdfItemCard(props: { a: CurrentAffairItem; saved: boolean; busy: boolean; onToggleSave: () => void }) {
  const { a } = props;
  const d = a.data as Record<string, unknown> | null | undefined;
  let body: React.ReactNode;
  if (a.kind === 'prelims' && d && 'key_facts' in d) body = <PrelimsFactBody d={d as unknown as PrelimsData} />;
  else if (a.kind === 'mains' && d && 'sections' in d) body = <MainsAnalysisBody d={d as unknown as MainsData} />;
  else
    body = (
      <div className="ca-arest">
        <ReactMarkdown remarkPlugins={[remarkGfm]} components={MD}>
          {a.content.replace(/^\s*source\s*:.*$/im, '')}
        </ReactMarkdown>
      </div>
    );
  return <PdfCardFrame {...props}>{body}</PdfCardFrame>;
}

/** One-liners of a day, grouped by subject; tap a question to see its answer. */
function OneLiners({
  items,
  savedIds,
  busyId,
  onToggleSave,
}: {
  items: CurrentAffairItem[];
  savedIds: number[];
  busyId: number | null;
  onToggleSave: (id: number) => void;
}) {
  const [shown, setShown] = useState<Set<number>>(new Set());
  const [all, setAll] = useState(false);
  const groups = useMemo(() => {
    const m = new Map<string, CurrentAffairItem[]>();
    items.forEach((a) => {
      const k = a.topic?.trim() || 'Other';
      m.set(k, [...(m.get(k) || []), a]);
    });
    return [...m.entries()];
  }, [items]);

  return (
    <div className="ca-ol">
      <div className="ca-olbar">
        <button
          type="button"
          className="ca-chip"
          aria-pressed={all}
          onClick={() => {
            setAll((v) => !v);
            setShown(new Set());
          }}
        >
          {all ? 'Hide answers' : 'Show all answers'}
        </button>
      </div>
      {groups.map(([subject, rows]) => (
        <section className="ca-olg" key={subject}>
          <h3 className="ca-olh">
            {subject} <span>{rows.length}</span>
          </h3>
          <ol className="ca-oll">
            {rows.map((r) => {
              const d = (r.data || {}) as Partial<OneLinerData>;
              const open = all || shown.has(r.id);
              const saved = savedIds.includes(r.id);
              return (
                <li key={r.id} id={`ca-art-${r.id}`} className="ca-oli" value={d.number ?? undefined}>
                  <div className="ca-oli-row">
                    <button
                      type="button"
                      className="ca-olq"
                      aria-expanded={open}
                      onClick={() =>
                        setShown((s) => {
                          const n = new Set(s);
                          if (n.has(r.id)) n.delete(r.id);
                          else n.add(r.id);
                          return n;
                        })
                      }
                    >
                      {d.question || r.title}
                    </button>
                    <button
                      type="button"
                      className="ca-star"
                      aria-pressed={saved}
                      disabled={busyId === r.id}
                      aria-label={saved ? 'Remove bookmark' : 'Bookmark'}
                      onClick={() => onToggleSave(r.id)}
                    >
                      {busyId === r.id ? '…' : saved ? 'Saved' : 'Save'}
                    </button>
                  </div>
                  {open && <div className="ca-ola">{d.answer || '—'}</div>}
                </li>
              );
            })}
          </ol>
        </section>
      ))}
    </div>
  );
}

type PdfKind = 'prelims' | 'mains' | 'one_liner';
const SECTION: Record<FeedKind | 'news', { label: string; unit: [string, string]; none: string; arch: string; hint?: string }> = {
  all: { label: 'Daily Current Affairs', unit: ['item', 'items'], none: 'Nothing has been published yet.', arch: 'Archives' },
  news: { label: 'News Articles', unit: ['news article', 'news articles'], none: 'No news yet.', arch: 'Archives' },
  prelims: { label: 'Prelims Facts', unit: ['fact', 'facts'], none: 'No Prelims Facts published yet.', arch: 'Prelims Facts Archive' },
  mains: { label: 'Mains Analysis', unit: ['analysis', 'analyses'], none: 'No Mains Analysis published yet.', arch: 'Mains Analysis Archive' },
  one_liner: {
    label: 'Mains One-liners',
    unit: ['one-liner', 'one-liners'],
    none: 'No one-liners published yet.',
    arch: 'One-liners Archive',
    hint: ' · tap a question to see the answer',
  },
};

// Loaded once per visit to the page; cleared when the page opens so new uploads show up.
const indexCache = new Map<FeedKind, Promise<CurrentAffairIndexItem[]>>();
const dayCache = new Map<string, Promise<CurrentAffairItem[]>>();
function cached<K, V>(m: Map<K, Promise<V>>, k: K, load: () => Promise<V>): Promise<V> {
  let p = m.get(k);
  if (!p) {
    p = load().catch((e) => {
      m.delete(k);
      throw e;
    });
    m.set(k, p);
  }
  return p;
}

/** Order of the sections within a day of the "Current Affairs" tab */
const FEED_ORDER: CurrentAffairKind[] = ['news', 'prelims', 'mains', 'one_liner'];

function SectionItems({
  kind,
  rows,
  savedIds,
  busyId,
  onToggleSave,
}: {
  kind: CurrentAffairKind;
  rows: CurrentAffairItem[];
  savedIds: number[];
  busyId: number | null;
  onToggleSave: (id: number) => void;
}) {
  if (kind === 'one_liner') return <OneLiners items={rows} savedIds={savedIds} busyId={busyId} onToggleSave={onToggleSave} />;
  const Card = kind === 'news' ? ArticleCard : PdfItemCard;
  return (
    <>
      {rows.map((a) => (
        <Card key={a.id} a={a} saved={savedIds.includes(a.id)} busy={busyId === a.id} onToggleSave={() => onToggleSave(a.id)} />
      ))}
    </>
  );
}

function SectionFeed({
  kind,
  picked,
  onPick,
  savedIds,
  busyId,
  onToggleSave,
}: {
  kind: FeedKind;
  picked: string | null;
  onPick: (d: string) => void;
  savedIds: number[];
  busyId: number | null;
  onToggleSave: (id: number) => void;
}) {
  const cfg = SECTION[kind];
  const [index, setIndex] = useState<CurrentAffairIndexItem[] | null>(null);
  const [rows, setRows] = useState<CurrentAffairItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const scrollTo = useRef<number | null>(null);

  useEffect(() => {
    let live = true;
    setIndex(null);
    setError(null);
    cached(indexCache, kind, () => fetchCurrentAffairsIndex(kind)).then(
      (r) => live && setIndex(r),
      (e) => live && setError(e?.message || 'Could not load this section'),
    );
    return () => {
      live = false;
    };
  }, [kind]);

  const dates = useMemo(() => [...new Set((index || []).map((i) => day(i.date)))].sort(), [index]);
  const today = isoDay(new Date());
  const cur = picked || dates.filter((x) => x <= today).pop() || dates[dates.length - 1] || null;
  const has = !!cur && dates.includes(cur);

  useEffect(() => {
    if (!cur || !has) {
      setRows([]);
      return;
    }
    let live = true;
    setRows(null);
    cached(dayCache, `${kind}|${cur}`, () => fetchCurrentAffairsOn(kind, cur)).then(
      (r) => live && setRows(r),
      (e) => {
        if (!live) return;
        setRows([]);
        setError(e?.message || 'Could not load this day');
      },
    );
    return () => {
      live = false;
    };
  }, [kind, cur, has]);

  // After jumping to an item from the archive, bring it into view
  useEffect(() => {
    if (scrollTo.current == null || !rows?.length) return;
    const el = document.getElementById(`ca-art-${scrollTo.current}`);
    scrollTo.current = null;
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [rows]);

  const archItems: ArchItem[] = useMemo(
    () =>
      (index || []).map((x) => ({
        id: x.id,
        d: day(x.date),
        h: x.title,
        // The all-sections archive groups by section; a section's archive by subject
        tp: kind === 'all' ? sectionLabel(x.kind) : x.topic?.trim() || 'Other',
      })),
    [index, kind],
  );

  /** The day's items by section, in feed order */
  const groups = useMemo(() => {
    const by = new Map<CurrentAffairKind, CurrentAffairItem[]>();
    (rows || []).forEach((a) => {
      const k = (a.kind || 'news') as CurrentAffairKind;
      by.set(k, [...(by.get(k) || []), a]);
    });
    return FEED_ORDER.filter((k) => by.has(k)).map((k) => [k, by.get(k)!] as const);
  }, [rows]);

  if (error && !index) return <div className="ca-empty">{error}</div>;
  if (!index) return <Spinner size={32} label={`Loading ${cfg.label}…`} />;
  if (!cur) {
    return (
      <>
        <div className="ca-empty">{cfg.none}</div>
        <Archive title={cfg.arch} unit={cfg.unit[1]} items={[]} onPick={() => undefined} />
      </>
    );
  }

  const prev = dates.filter((x) => x < cur).pop();
  const next = dates.find((x) => x > cur);
  const go = (x: string) => {
    onPick(x);
    window.scrollTo(0, 0);
  };
  const nav = (
    <div className="ca-fnav">
      <button type="button" className="ca-chip" disabled={!prev} onClick={() => prev && go(prev)}>‹ Prev day</button>
      <input
        type="date"
        aria-label="Pick a date"
        value={cur}
        min={dates[0]}
        max={dates[dates.length - 1]}
        onChange={(e) => e.target.value && go(e.target.value)}
      />
      <button type="button" className="ca-chip" disabled={!next} onClick={() => next && go(next)}>Next day ›</button>
    </div>
  );
  const n = rows?.length || 0;
  const countText =
    kind === 'all'
      ? groups.map(([k, list]) => plural(list.length, SECTION[k].unit[0], SECTION[k].unit[1])).join(' · ')
      : `${plural(n, cfg.unit[0], cfg.unit[1])}${n ? cfg.hint || '' : ''}`;

  return (
    <div className="ca-feed">
      <div className="ca-fhead">
        <h2 className="ca-fh">
          {cfg.label} · {+cur.slice(8, 10)} {FULL[+cur.slice(5, 7) - 1]} {cur.slice(0, 4)} <small>{weekday(cur)}</small>
        </h2>
        <div className="ca-cnt">
          {rows === null ? 'Loading…' : countText}
        </div>
        {nav}
        {kind === 'all' && groups.length > 1 && (
          <div className="ca-jump" aria-label="Jump to a section">
            {groups.map(([k, list]) => (
              <button
                key={k}
                type="button"
                className="ca-chip"
                onClick={() => document.getElementById(`ca-sec-${k}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
              >
                {SECTION[k].label} · {list.length}
              </button>
            ))}
          </div>
        )}
      </div>
      {rows === null ? (
        <Spinner size={32} label="Loading…" />
      ) : !rows.length ? (
        <div className="ca-empty">
          {error || (kind === 'all' ? 'Nothing was published for this date.' : `No ${cfg.label} for this date.`)}
          {prev && (
            <>
              <br />
              <button type="button" className="ca-chip" style={{ marginTop: 10 }} onClick={() => go(prev)}>Go to {short(prev)}</button>
            </>
          )}
        </div>
      ) : kind === 'all' ? (
        groups.map(([k, list]) => (
          <section key={k} className="ca-sec" id={`ca-sec-${k}`}>
            <h3 className="ca-sech">
              {SECTION[k].label} <span>{list.length}</span>
            </h3>
            <SectionItems kind={k} rows={list} savedIds={savedIds} busyId={busyId} onToggleSave={onToggleSave} />
          </section>
        ))
      ) : (
        <SectionItems kind={kind} rows={rows} savedIds={savedIds} busyId={busyId} onToggleSave={onToggleSave} />
      )}
      {!!rows?.length && nav}
      <Archive
        title={cfg.arch}
        unit={cfg.unit[1]}
        items={archItems}
        onPick={(x) => {
          scrollTo.current = x.id;
          if (x.d === cur) {
            document.getElementById(`ca-art-${x.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            scrollTo.current = null;
          } else onPick(x.d);
        }}
      />
    </div>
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
  const [allIndex, setAllIndex] = useState<CurrentAffairIndexItem[]>([]);
  const [savedIds, setSavedIds] = useState<number[]>([]);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [toast, setToast] = useState<Toast>(null);
  const toastTimer = useRef<number>();
  const [tab, setTab] = useState<Tab>('news');
  const [sectionDay, setSectionDay] = useState<Partial<Record<FeedKind, string>>>({});

  useEffect(() => {
    indexCache.clear();
    dayCache.clear();
    // Shared with the "Current Affairs" tab's feed through the cache
    cached(indexCache, 'all' as FeedKind, () => fetchCurrentAffairsIndex('all')).then(setAllIndex, () => undefined);
    fetchCurrentAffairBookmarks().then((saved) => setSavedIds(saved.map((s) => s.id)), () => undefined);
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
      flash({ text: was ? 'Could not remove this bookmark. Please try again.' : 'Could not save this item. Please try again.', tone: 'bad' });
    } finally {
      setBusyId(null);
    }
  };

  const dates = useMemo(() => [...new Set(allIndex.map((a) => day(a.date)))].sort(), [allIndex]);
  const topics = useMemo(() => new Set(allIndex.map((a) => a.topic?.trim()).filter(Boolean)).size, [allIndex]);
  const today = isoDay(new Date());

  /** Last 12 months up to this month (or the newest item's month, if later). */
  const months = useMemo(() => {
    const last = [today.slice(0, 7), dates[dates.length - 1]?.slice(0, 7) || ''].sort().pop()!;
    const out: string[] = [];
    for (let i = 11; i >= 0; i--) {
      const t = new Date(+last.slice(0, 4), +last.slice(5, 7) - 1 - i, 1);
      out.push(`${t.getFullYear()}-${pad(t.getMonth() + 1)}`);
    }
    return out;
  }, [dates, today]);

  // "Current Affairs" shows every section of a day; the other tabs one section each
  const kind: FeedKind = ({ news: 'all', pf: 'prelims', ma: 'mains', one: 'one_liner' } as const)[tab];
  const view = (
    <SectionFeed
      key={kind}
      kind={kind}
      picked={sectionDay[kind] || null}
      onPick={(d) => setSectionDay((s) => ({ ...s, [kind]: d }))}
      savedIds={savedIds}
      busyId={busyId}
      onToggleSave={toggleSave}
    />
  );

  return (
    <StudentLayout pageTitle="Current Affairs">
      <div className={`ca-page${tab === 'news' ? ' is-home' : ''}`} data-page-align="left">
        <header className="ca-hero">
          <div>
            <h1>Current Affairs for UPSC, UPPSC &amp; CAPF</h1>
            <p>Important issues, daily Prelims facts, Mains analysis and one-liners, with related PYQs for every topic. Read, practise and revise.</p>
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
                onClick={() => setTab(k)}
              >
                {label}
              </button>
            ))}
          </div>

          {view}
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
