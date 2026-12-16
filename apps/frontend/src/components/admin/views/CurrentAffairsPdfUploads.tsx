import React, { useEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  AlertTriangle,
  ArrowLeft,
  CalendarDays,
  CheckCircle2,
  Clock,
  Cloud,
  FileText,
  Loader2,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from 'lucide-react';
import {
  CaUploadDetail,
  CaUploadError,
  CaUploadItem,
  CaUploadSummary,
  KIND_LABELS,
  deleteCurrentAffairsUpload,
  getCurrentAffairsUpload,
  listCurrentAffairsUploads,
  publishCurrentAffairsUpload,
  unpublishCurrentAffairsUpload,
  updateCurrentAffairsUploadItems,
  uploadCurrentAffairsPdf,
} from '../../../services/currentAffairsService';
import { useBreakpoint } from '../../../hooks/useBreakpoint';
import { BORDER, MetricCard, Modal, PageHeader, Pill, Segmented, Toast, btn, card, input, label, pageWrap, stamp, td, th } from './currentAffairsAdminUi';

/* Upload a Prelims Facts / Mains Analysis / One-liners PDF → every item gets the chosen date →
   check and change dates (one by one or for a selection) → publish. Items stay hidden from
   students until the upload is published. Styled like the admin "Exam Paper Pipeline". */

type Kind = keyof typeof KIND_LABELS;
const KINDS = Object.keys(KIND_LABELS) as Kind[];
const KIND_HINTS: Record<Kind, string> = {
  prelims: 'Tagged facts · why in news, key facts',
  mains: 'Intro, body, conclusion, questions',
  one_liner: 'Question–answer tables by subject',
};
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const pad = (n: number) => String(n).padStart(2, '0');
const todayIso = () => {
  const t = new Date();
  return `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`;
};
const fmtDay = (d: string) => `${+d.slice(8, 10)} ${MON[+d.slice(5, 7) - 1]} ${d.slice(0, 4)}`;
const dateRange = (dates: Record<string, number>) => {
  const ds = Object.keys(dates).sort();
  if (!ds.length) return '—';
  return ds.length === 1 ? fmtDay(ds[0]) : `${fmtDay(ds[0])} – ${fmtDay(ds[ds.length - 1])}`;
};
/** Changed after it was extracted and published (e.g. its date was moved) */
const isEdited = (i: CaUploadItem) => {
  const changed = new Date(i.updated_at).getTime();
  const marks = [i.created_at, i.published_at].filter(Boolean).map((x) => new Date(x as string).getTime());
  return marks.every((m) => Math.abs(changed - m) > 60_000);
};

/** Uploaded → extracted → published, one line each */
function Timeline({ u }: { u: CaUploadSummary }) {
  const rows: [string, string | null][] = [
    ['Uploaded', u.created_at],
    ['Extracted', u.extracted_at],
    ['Published', u.published_at],
  ];
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 8, rowGap: 1, fontSize: 12 }}>
      {rows.map(([k, v]) => (
        <React.Fragment key={k}>
          <span style={{ color: 'var(--text-muted)', fontWeight: 600 }}>{k}</span>
          <span style={{ color: v ? 'var(--deep-navy)' : 'var(--text-disabled)', whiteSpace: 'nowrap' }}>
            {v ? stamp(v) : k === 'Published' ? 'Not yet' : '—'}
          </span>
        </React.Fragment>
      ))}
    </div>
  );
}

type Msg = { text: string; type: 'success' | 'error' } | null;
type StatusFilter = 'all' | 'draft' | 'published';

export function CurrentAffairsPdfUploads({ switcher }: { switcher?: React.ReactNode }) {
  const { isMobile } = useBreakpoint();
  const [uploads, setUploads] = useState<CaUploadSummary[] | null>(null);
  const [loadingList, setLoadingList] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);
  const msgTimer = useRef<number>();

  // List filters
  const [search, setSearch] = useState('');
  const [kindFilter, setKindFilter] = useState<'all' | Kind>('all');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');

  // Upload dialog
  const [uploadOpen, setUploadOpen] = useState(false);
  const [kind, setKind] = useState<Kind>('prelims');
  const [defaultDate, setDefaultDate] = useState(todayIso());
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<{ text: string; uploadId?: number } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // Review
  const [open, setOpen] = useState<CaUploadDetail | null>(null);
  const [edits, setEdits] = useState<Record<number, string>>({}); // item id -> new date
  const [removed, setRemoved] = useState<Set<number>>(new Set());
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const lastClicked = useRef<number | null>(null);
  const [bulkDate, setBulkDate] = useState('');
  const [dayFilter, setDayFilter] = useState<string | null>(null);
  const [preview, setPreview] = useState<number | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const flash = (text: string, type: 'success' | 'error' = 'success') => {
    setMsg({ text, type });
    window.clearTimeout(msgTimer.current);
    msgTimer.current = window.setTimeout(() => setMsg(null), 4500);
  };
  useEffect(() => () => window.clearTimeout(msgTimer.current), []);

  const refreshList = () => {
    setLoadingList(true);
    return listCurrentAffairsUploads()
      .then(setUploads)
      .catch((e) => flash(e.message || 'Could not load uploads', 'error'))
      .finally(() => setLoadingList(false));
  };
  useEffect(() => {
    refreshList();
  }, []);

  const showUpload = (d: CaUploadDetail) => {
    setOpen(d);
    setEdits({});
    setRemoved(new Set());
    setSelected(new Set());
    setDayFilter(null);
    setPreview(null);
    setConfirmDelete(false);
    lastClicked.current = null;
  };

  const openUpload = async (id: number) => {
    setBusy(`open-${id}`);
    try {
      showUpload(await getCurrentAffairsUpload(id));
      setUploadOpen(false);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (e) {
      flash((e as Error).message, 'error');
    } finally {
      setBusy(null);
    }
  };

  const pickFile = (f: File | null | undefined) => {
    if (!f) return;
    setUploadError(null);
    setDuplicate(null);
    if (!/\.pdf$/i.test(f.name) && f.type !== 'application/pdf') {
      setUploadError('Choose a PDF file.');
      return;
    }
    setFile(f);
  };

  const doUpload = async (allowDuplicate = false) => {
    if (!file) return;
    setBusy('upload');
    setDuplicate(null);
    setUploadError(null);
    try {
      const d = await uploadCurrentAffairsPdf(kind, defaultDate, file, allowDuplicate);
      showUpload(d);
      setUploadOpen(false);
      setFile(null);
      flash(`${d.item_count} ${KIND_LABELS[d.kind]} items extracted from ${d.filename}. Check the dates, then publish.`);
      refreshList();
    } catch (e) {
      const err = e as CaUploadError;
      if (err.status === 409) setDuplicate({ text: err.message, uploadId: err.duplicateOf });
      else setUploadError(err.message || 'Upload failed');
    } finally {
      setBusy(null);
    }
  };

  /* ── Review state ── */

  const items = useMemo(() => (open ? open.items.filter((i) => !removed.has(i.id)) : []), [open, removed]);
  const dateOf = (id: number, fallback: string) => edits[id] ?? fallback;
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    items.forEach((i) => {
      const d = dateOf(i.id, i.date);
      c[d] = (c[d] || 0) + 1;
    });
    return Object.fromEntries(Object.entries(c).sort(([a], [b]) => a.localeCompare(b)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, edits]);
  const shown = dayFilter ? items.filter((i) => dateOf(i.id, i.date) === dayFilter) : items;
  const changedIds = open ? open.items.filter((i) => edits[i.id] && edits[i.id] !== i.date).map((i) => i.id) : [];
  const dirty = changedIds.length > 0 || removed.size > 0;

  const toggle = (id: number, shift: boolean) => {
    // Read the anchor now: React may run the updater below after it has moved to this row
    const anchor = lastClicked.current;
    const ids = shown.map((i) => i.id);
    setSelected((prev) => {
      const next = new Set(prev);
      const on = !prev.has(id);
      if (shift && anchor !== null) {
        const [a, b] = [ids.indexOf(anchor), ids.indexOf(id)].sort((x, y) => x - y);
        if (a >= 0 && b >= 0) ids.slice(a, b + 1).forEach((x) => (on ? next.add(x) : next.delete(x)));
      } else if (on) next.add(id);
      else next.delete(id);
      return next;
    });
    lastClicked.current = id;
  };
  const allShownSelected = shown.length > 0 && shown.every((i) => selected.has(i.id));
  const toggleAll = () =>
    setSelected((prev) => {
      const next = new Set(prev);
      shown.forEach((i) => (allShownSelected ? next.delete(i.id) : next.add(i.id)));
      return next;
    });

  const applyBulkDate = () => {
    if (!bulkDate || !selected.size) return;
    setEdits((e) => {
      const next = { ...e };
      selected.forEach((id) => (next[id] = bulkDate));
      return next;
    });
    setSelected(new Set());
  };
  const removeSelected = () => {
    setRemoved((r) => new Set([...r, ...selected]));
    setSelected(new Set());
  };

  const save = async (): Promise<CaUploadDetail | null> => {
    if (!open) return null;
    if (!dirty) return open;
    setBusy('save');
    try {
      const d = await updateCurrentAffairsUploadItems(open.id, changedIds.map((id) => ({ id, date: edits[id] })), [...removed]);
      showUpload(d);
      refreshList();
      flash('Changes saved.');
      return d;
    } catch (e) {
      flash((e as Error).message, 'error');
      return null;
    } finally {
      setBusy(null);
    }
  };

  const publish = async (on: boolean) => {
    if (!open) return;
    const saved = await save();
    if (!saved) return;
    setBusy('publish');
    try {
      const d = on ? await publishCurrentAffairsUpload(saved.id) : await unpublishCurrentAffairsUpload(saved.id);
      showUpload(d);
      refreshList();
      flash(on ? `Published: students can now see these ${d.item_count} items.` : 'Unpublished: these items are hidden from students again.');
    } catch (e) {
      flash((e as Error).message, 'error');
    } finally {
      setBusy(null);
    }
  };

  const removeUpload = async () => {
    if (!open) return;
    setBusy('delete');
    try {
      const r = await deleteCurrentAffairsUpload(open.id);
      setOpen(null);
      setConfirmDelete(false);
      refreshList();
      flash(`Deleted the upload and its ${r.items_deleted} items.`);
    } catch (e) {
      flash((e as Error).message, 'error');
    } finally {
      setBusy(null);
    }
  };

  /* ── List ── */

  const list = uploads || [];
  const drafts = list.filter((u) => u.status === 'draft');
  const published = list.filter((u) => u.status === 'published');
  const liveItems = published.reduce((n, u) => n + u.item_count, 0);
  const q = search.trim().toLowerCase();
  const filtered = list.filter(
    (u) =>
      (kindFilter === 'all' || u.kind === kindFilter) &&
      (statusFilter === 'all' || u.status === statusFilter) &&
      (!q || `${u.filename} ${u.kind_label} ${u.uploaded_by || ''}`.toLowerCase().includes(q)),
  );

  const headerActions = (
    <>
      <button type="button" onClick={() => refreshList()} disabled={loadingList} style={{ ...btn('white', loadingList), flex: isMobile ? 1 : 'none' }}>
        <RefreshCw size={14} className={loadingList ? 'animate-spin' : ''} color="var(--text-muted)" />
        Refresh
      </button>
      <button
        type="button"
        onClick={() => {
          setUploadOpen(true);
          setUploadError(null);
          setDuplicate(null);
        }}
        style={{ ...btn('navy'), flex: isMobile ? 1 : 'none', gap: 8 }}
      >
        <Upload size={15} /> Upload PDF
      </button>
    </>
  );

  const selectStyle: React.CSSProperties = { ...input, width: 'auto', padding: '8px 12px', cursor: 'pointer' };

  /* Review an upload: dates, removals, publish. A render function (not a component) so its
     inputs keep focus while state changes. */
  const renderReview = (up: CaUploadDetail) => {
    const one = up.kind === 'one_liner';
    return (
      <div style={card}>
        <div style={{ padding: isMobile ? 14 : '18px 20px', borderBottom: `1px solid ${BORDER}` }}>
          <button
            type="button"
            onClick={() => setOpen(null)}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6, background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--text-muted)', fontSize: 12.5, fontWeight: 600, marginBottom: 12 }}
          >
            <ArrowLeft size={14} /> All uploads
          </button>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap', alignItems: 'flex-start' }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <div style={{ width: 4, height: 20, backgroundColor: 'var(--primary-red)', borderRadius: 'var(--radius)' }} />
                <h2 style={{ margin: 0, fontSize: isMobile ? 16 : 18, fontWeight: 700, color: 'var(--deep-navy)', wordBreak: 'break-word' }}>{up.filename}</h2>
                {up.status === 'published' ? <Pill tone="green">Published</Pill> : <Pill tone="amber">Pending Review</Pill>}
              </div>
              <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginTop: 6 }}>
                {up.kind_label} · {items.length} items
                {up.pdf_month && ` · PDF titled ${MON[+up.pdf_month.slice(5, 7) - 1]} ${up.pdf_month.slice(0, 4)}`}
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" style={btn('white', !dirty || !!busy)} disabled={!dirty || !!busy} onClick={save}>
                {busy === 'save' && <Loader2 size={13} className="animate-spin" />}
                {dirty ? `Save changes (${changedIds.length + removed.size})` : 'No unsaved changes'}
              </button>
              {up.status === 'published' ? (
                <button type="button" style={btn('white', !!busy)} disabled={!!busy} onClick={() => publish(false)}>
                  Unpublish
                </button>
              ) : (
                <button type="button" style={btn('red', !!busy || !items.length)} disabled={!!busy || !items.length} onClick={() => publish(true)}>
                  {busy === 'publish' ? <Loader2 size={14} className="animate-spin" /> : <CheckCircle2 size={14} />}
                  {dirty ? 'Save & Publish' : 'Publish to Students'}
                </button>
              )}
              <button type="button" style={btn('danger', !!busy)} disabled={!!busy} onClick={() => setConfirmDelete(true)}>
                <Trash2 size={14} /> Delete
              </button>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : 'repeat(3, minmax(0, 1fr))', gap: 12, marginTop: 16 }}>
            {(
              [
                ['Uploaded', up.created_at, up.uploaded_by ? `by ${up.uploaded_by}` : ''],
                ['Extracted', up.extracted_at, `${up.item_count} items read from the PDF`],
                ['Published', up.published_at, up.published_at ? 'Visible to students' : 'Hidden from students'],
              ] as [string, string | null, string][]
            ).map(([k, v, note]) => (
              <div key={k} style={{ padding: '10px 12px', borderRadius: 'var(--radius)', border: `1px solid ${BORDER}`, backgroundColor: 'var(--bg-subtle)' }}>
                <div style={{ fontSize: 11.5, fontWeight: 700, letterSpacing: '0.04em', color: 'var(--text-muted)' }}>{k.toUpperCase()}</div>
                <div style={{ fontSize: 13.5, fontWeight: 700, color: v ? 'var(--deep-navy)' : 'var(--text-disabled)', marginTop: 2 }}>{v ? stamp(v) : 'Not yet'}</div>
                {note && <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 1 }}>{note}</div>}
              </div>
            ))}
          </div>

          {up.warnings.length > 0 && (
            <div
              style={{
                marginTop: 16,
                padding: '10px 12px',
                borderRadius: 'var(--radius)',
                backgroundColor: 'var(--status-warning-bg)',
                border: '1px solid #FDE68A',
                color: 'var(--status-warning)',
                fontSize: 12.5,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700 }}>
                <AlertTriangle size={14} /> Check before publishing ({up.warnings.length})
              </div>
              <ul style={{ margin: '6px 0 0', paddingLeft: 20, lineHeight: 1.5 }}>
                {up.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {/* Items per day + selection tools */}
        <div style={{ padding: isMobile ? 12 : '14px 16px', borderBottom: `1px solid ${BORDER}`, backgroundColor: 'var(--bg-subtle)' }}>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <span style={{ fontSize: 12, fontWeight: 700, letterSpacing: '0.04em', color: 'var(--text-muted)', display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <CalendarDays size={13} /> ITEMS PER DAY
            </span>
            {Object.entries(counts).map(([d, n]) => {
              const on = dayFilter === d;
              return (
                <button
                  key={d}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setDayFilter(on ? null : d)}
                  style={{
                    ...btn('white', false, true),
                    padding: '4px 10px',
                    borderColor: on ? 'var(--primary-red)' : BORDER,
                    color: on ? 'var(--primary-red)' : 'var(--deep-navy)',
                  }}
                >
                  {fmtDay(d)} · {n}
                </button>
              );
            })}
            {dayFilter && (
              <button type="button" onClick={() => setDayFilter(null)} style={{ ...btn('white', false, true), padding: '4px 10px' }}>
                Show all days
              </button>
            )}
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', marginTop: 12 }}>
            <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--deep-navy)' }}>{selected.size} selected</span>
            <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Shift-click a second box to select every item in between.</span>
            <span style={{ flex: 1 }} />
            <input
              type="date"
              aria-label="Date for selected items"
              value={bulkDate}
              onChange={(e) => setBulkDate(e.target.value)}
              style={{ ...input, width: 'auto', padding: '6px 10px' }}
            />
            <button type="button" style={btn('navy', !bulkDate || !selected.size, true)} disabled={!bulkDate || !selected.size} onClick={applyBulkDate}>
              Set date for selected
            </button>
            <button type="button" style={btn('danger', !selected.size, true)} disabled={!selected.size} onClick={removeSelected}>
              Remove selected
            </button>
          </div>
        </div>

        <div style={{ overflowX: 'auto', WebkitOverflowScrolling: 'touch' }}>
          <table style={{ width: '100%', minWidth: 840, borderCollapse: 'collapse', textAlign: 'left', fontSize: 13.5 }}>
            <thead>
              <tr style={{ borderBottom: `1px solid ${BORDER}`, backgroundColor: 'var(--bg-subtle)' }}>
                <th style={{ ...th, width: 36, paddingRight: 0 }}>
                  <input type="checkbox" aria-label="Select all shown" checked={allShownSelected} onChange={toggleAll} />
                </th>
                <th style={{ ...th, width: 40 }}>#</th>
                <th style={th}>{one ? 'QUESTION → ANSWER' : 'ITEM & TAGS'}</th>
                <th style={th}>TIMESTAMPS</th>
                <th style={{ ...th, width: 170 }}>DATE</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((i) => {
                const d = dateOf(i.id, i.date);
                const changed = !!edits[i.id] && edits[i.id] !== i.date;
                const answer = one ? ((i.data as { answer?: string } | null)?.answer ?? '') : '';
                const tags = [i.gs_paper, i.subject, i.microtheme, i.nano_theme].filter(Boolean).join(' › ');
                return (
                  <React.Fragment key={i.id}>
                    <tr style={{ borderBottom: `1px solid ${BORDER}`, backgroundColor: selected.has(i.id) ? 'rgba(var(--primary-red-rgb), 0.05)' : undefined }}>
                      <td style={{ ...td, paddingRight: 0 }}>
                        <input
                          type="checkbox"
                          aria-label={`Select ${i.title}`}
                          checked={selected.has(i.id)}
                          onChange={() => undefined}
                          onClick={(e) => toggle(i.id, (e as React.MouseEvent).shiftKey)}
                        />
                      </td>
                      <td style={{ ...td, color: 'var(--text-muted)' }}>{i.position}</td>
                      <td style={td}>
                        <button
                          type="button"
                          onClick={() => setPreview(preview === i.id ? null : i.id)}
                          aria-expanded={preview === i.id}
                          style={{ background: 'none', border: 'none', padding: 0, textAlign: 'left', cursor: 'pointer', fontWeight: 700, color: 'var(--deep-navy)', fontSize: 13.5 }}
                        >
                          {i.title}
                        </button>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 3 }}>
                          {one ? (
                            <>
                              {i.subject} · <b style={{ color: 'var(--text-secondary)' }}>{answer}</b>
                            </>
                          ) : (
                            tags || <span style={{ color: '#B45309' }}>No tags: PYQs can’t be linked</span>
                          )}
                        </div>
                      </td>
                      <td style={{ ...td, fontSize: 12, color: 'var(--text-muted)', whiteSpace: 'nowrap', lineHeight: 1.6 }}>
                        <div>Extracted {stamp(i.created_at)}</div>
                        <div style={{ color: i.published_at ? '#15803D' : 'var(--text-disabled)' }}>
                          {i.published_at ? `Published ${stamp(i.published_at)}` : 'Not published'}
                        </div>
                        {isEdited(i) && <div>Edited {stamp(i.updated_at)}</div>}
                      </td>
                      <td style={td}>
                        <input
                          type="date"
                          aria-label={`Date of ${i.title}`}
                          value={d}
                          onChange={(e) => e.target.value && setEdits((x) => ({ ...x, [i.id]: e.target.value }))}
                          style={{
                            ...input,
                            width: 150,
                            padding: '6px 8px',
                            borderColor: changed ? '#F59E0B' : '#CBD5E1',
                            backgroundColor: changed ? 'var(--status-warning-bg)' : 'var(--bg-card)',
                          }}
                        />
                        {changed && <div style={{ fontSize: 11, color: 'var(--status-warning)', marginTop: 3 }}>was {fmtDay(i.date)}</div>}
                      </td>
                    </tr>
                    {preview === i.id && (
                      <tr style={{ borderBottom: `1px solid ${BORDER}`, backgroundColor: 'var(--bg-subtle)' }}>
                        <td />
                        <td />
                        <td colSpan={3} style={{ ...td, fontSize: 13.5, lineHeight: 1.6, color: 'var(--text-secondary)' }}>
                          <ReactMarkdown remarkPlugins={[remarkGfm]}>{i.content}</ReactMarkdown>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
              {!shown.length && (
                <tr>
                  <td colSpan={5} style={{ ...td, textAlign: 'center', padding: 32, color: 'var(--text-muted)' }}>
                    No items left in this upload.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    );
  };

  return (
    <div style={pageWrap}>
      {msg && <Toast text={msg.text} tone={msg.type} />}

      <PageHeader
        title="Current Affairs Pipeline"
        subtitle="Upload Prelims Facts, Mains Analysis and One-liners PDFs, check their dates and publish them to students."
        actions={headerActions}
        isMobile={isMobile}
      />
      {switcher && <div style={{ marginBottom: isMobile ? 16 : 20, maxWidth: 520 }}>{switcher}</div>}

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: isMobile ? 'repeat(2, 1fr)' : 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: isMobile ? 10 : 16,
          marginBottom: isMobile ? 16 : 24,
        }}
      >
        <MetricCard
          title="Total PDFs"
          value={uploads ? list.length : '…'}
          supportingText={`${list.reduce((n, u) => n + u.item_count, 0)} items extracted`}
          icon={<FileText size={17} color="var(--primary-red)" />}
          isMobile={isMobile}
          onClick={() => {
            setOpen(null);
            setStatusFilter('all');
          }}
        />
        <MetricCard
          title="Pending Review"
          value={uploads ? drafts.length : '…'}
          supportingText="Drafts: check dates, then publish"
          icon={<Clock size={17} color="var(--primary-red)" />}
          isMobile={isMobile}
          active={!open && statusFilter === 'draft'}
          onClick={() => {
            setOpen(null);
            setStatusFilter(statusFilter === 'draft' ? 'all' : 'draft');
          }}
        />
        <MetricCard
          title="Published"
          value={uploads ? published.length : '…'}
          supportingText={`${liveItems} items live for students`}
          icon={<CheckCircle2 size={17} color="var(--primary-red)" />}
          isMobile={isMobile}
          active={!open && statusFilter === 'published'}
          onClick={() => {
            setOpen(null);
            setStatusFilter(statusFilter === 'published' ? 'all' : 'published');
          }}
        />
      </div>

      {open ? (
        renderReview(open)
      ) : (
        <div style={card}>
          <div
            style={{
              borderBottom: `1px solid ${BORDER}`,
              display: 'flex',
              gap: 10,
              alignItems: 'center',
              flexWrap: 'wrap',
              backgroundColor: 'var(--bg-subtle)',
              padding: isMobile ? 12 : '14px 16px',
            }}
          >
            <div style={{ position: 'relative', flex: isMobile ? '1 1 100%' : 1, minWidth: isMobile ? '100%' : 260 }}>
              <Search size={15} style={{ position: 'absolute', left: 12, top: 11, color: 'var(--text-muted)' }} />
              <input
                type="text"
                aria-label="Search uploads"
                placeholder="Search by file name or uploader..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                style={{ ...input, padding: '8px 12px 8px 36px' }}
              />
            </div>
            <select aria-label="Filter by section" value={kindFilter} onChange={(e) => setKindFilter(e.target.value as 'all' | Kind)} style={selectStyle}>
              <option value="all">All Sections</option>
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {KIND_LABELS[k]}
                </option>
              ))}
            </select>
            <select aria-label="Filter by status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as StatusFilter)} style={selectStyle}>
              <option value="all">All Statuses</option>
              <option value="draft">Pending Review</option>
              <option value="published">Published</option>
            </select>
          </div>

          <div style={{ overflowX: 'auto', WebkitOverflowScrolling: 'touch' }}>
            <table style={{ width: '100%', minWidth: 900, borderCollapse: 'collapse', textAlign: 'left', fontSize: 13.5 }}>
              <thead>
                <tr style={{ borderBottom: `1px solid ${BORDER}`, backgroundColor: 'var(--bg-subtle)' }}>
                  <th style={th}>PDF</th>
                  <th style={th}>STATUS</th>
                  <th style={th}>ITEMS</th>
                  <th style={th}>DATES</th>
                  <th style={th}>TIMELINE</th>
                  <th style={{ ...th, textAlign: 'right' }}>ACTIONS</th>
                </tr>
              </thead>
              <tbody>
                {uploads === null ? (
                  <tr>
                    <td colSpan={6} style={{ ...td, textAlign: 'center', padding: 32, color: 'var(--text-muted)' }}>
                      <Loader2 size={20} className="animate-spin" color="var(--primary-red)" style={{ margin: '0 auto 8px', display: 'block' }} />
                      Loading uploads…
                    </td>
                  </tr>
                ) : filtered.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ ...td, textAlign: 'center', padding: 36, color: 'var(--text-muted)' }}>
                      {list.length ? 'No uploads match these filters.' : 'No PDFs uploaded yet. Use “Upload PDF” to add the first one.'}
                    </td>
                  </tr>
                ) : (
                  filtered.map((u) => (
                    <tr key={u.id} style={{ borderBottom: `1px solid ${BORDER}` }}>
                      <td style={td}>
                        <div style={{ fontWeight: 700, color: 'var(--deep-navy)', wordBreak: 'break-word' }}>{u.filename}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
                          {u.kind_label}
                          {u.uploaded_by ? ` · by ${u.uploaded_by}` : ''}
                        </div>
                      </td>
                      <td style={td}>{u.status === 'published' ? <Pill tone="green">Published</Pill> : <Pill tone="amber">Pending Review</Pill>}</td>
                      <td style={td}>
                        <div style={{ fontWeight: 700 }}>{u.item_count}</div>
                        {u.warnings.length > 0 && (
                          <div title={u.warnings.join('\n')} style={{ fontSize: 12, color: '#B45309', display: 'inline-flex', alignItems: 'center', gap: 4, marginTop: 2 }}>
                            <AlertTriangle size={12} /> {u.warnings.length} warning{u.warnings.length > 1 ? 's' : ''}
                          </div>
                        )}
                      </td>
                      <td style={{ ...td, whiteSpace: 'nowrap' }}>
                        <div>{dateRange(u.dates)}</div>
                        {Object.keys(u.dates).length > 1 && (
                          <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>{Object.keys(u.dates).length} days</div>
                        )}
                      </td>
                      <td style={td}>
                        <Timeline u={u} />
                      </td>
                      <td style={{ ...td, textAlign: 'right', whiteSpace: 'nowrap' }}>
                        <button
                          type="button"
                          onClick={() => openUpload(u.id)}
                          disabled={busy === `open-${u.id}`}
                          style={u.status === 'draft' ? btn('red', false, true) : btn('white', false, true)}
                        >
                          {busy === `open-${u.id}` && <Loader2 size={12} className="animate-spin" />}
                          {u.status === 'draft' ? 'Review & Publish' : 'Details'}
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {uploadOpen && (
        <Modal
          title="Upload Current Affairs PDF"
          subtitle="Pick the section and the date every item should get. Items are extracted at once and stay hidden until you publish."
          onClose={() => busy !== 'upload' && setUploadOpen(false)}
          isMobile={isMobile}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              doUpload(false);
            }}
          >
            <div style={{ marginBottom: 16 }}>
              <span style={label}>Section</span>
              <Segmented
                ariaLabel="Section"
                value={kind}
                onChange={(v) => {
                  setKind(v);
                  setUploadError(null);
                }}
                columns={isMobile ? '1fr' : undefined}
                options={KINDS.map((k) => ({ value: k, label: KIND_LABELS[k], hint: KIND_HINTS[k] }))}
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '240px 1fr', gap: 16, marginBottom: 16, alignItems: 'end' }}>
              <div>
                <label htmlFor="ca-default-date" style={label}>
                  Date for all items
                </label>
                <input id="ca-default-date" type="date" required value={defaultDate} onChange={(e) => setDefaultDate(e.target.value)} style={input} />
              </div>
              <p style={{ margin: 0, fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.5 }}>
                For a PDF that spans days (e.g. 29 Sep – 3 Oct), give the most common date; you can move single items to other days before publishing.
              </p>
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragOver(true);
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragOver(false);
                pickFile(e.dataTransfer.files?.[0]);
              }}
              onClick={() => fileInput.current?.click()}
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), fileInput.current?.click())}
              role="button"
              tabIndex={0}
              aria-label="Choose a PDF file"
              style={{
                border: `2px dashed ${dragOver ? 'var(--primary-red)' : '#93C5FD'}`,
                backgroundColor: dragOver ? 'var(--border-color)' : 'var(--bg-subtle)',
                borderRadius: 'var(--radius)',
                padding: isMobile ? '22px 14px' : '32px 24px',
                textAlign: 'center',
                cursor: 'pointer',
                transition: 'all 200ms ease-out',
                marginBottom: 16,
              }}
            >
              <input
                ref={fileInput}
                type="file"
                accept="application/pdf,.pdf"
                style={{ display: 'none' }}
                onChange={(e) => {
                  pickFile(e.target.files?.[0]);
                  e.target.value = '';
                }}
              />
              <div
                style={{
                  width: isMobile ? 40 : 48,
                  height: isMobile ? 40 : 48,
                  borderRadius: 'var(--radius)',
                  backgroundColor: 'var(--bg-card)',
                  color: 'var(--primary-red)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  margin: '0 auto 12px',
                  boxShadow: '0 2px 8px rgba(var(--primary-red-rgb), 0.15)',
                  transform: dragOver ? 'scale(1.1)' : 'scale(1)',
                  transition: 'transform 200ms ease-out',
                }}
              >
                <Cloud size={isMobile ? 22 : 26} />
              </div>
              <div style={{ fontSize: isMobile ? 13 : 14, fontWeight: 700, color: 'var(--deep-navy)', wordBreak: 'break-word' }}>
                {file ? file.name : isMobile ? `Tap to choose the ${KIND_LABELS[kind]} PDF` : `Click to upload or drag & drop the ${KIND_LABELS[kind]} PDF`}
              </div>
              <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 4 }}>
                {file ? `${(file.size / 1024 / 1024).toFixed(2)} MB · click to choose another file` : 'The monthly PDF in its usual layout (Max 25MB)'}
              </div>
            </div>

            {duplicate && (
              <div
                style={{
                  marginBottom: 16,
                  padding: '10px 12px',
                  borderRadius: 'var(--radius)',
                  backgroundColor: 'var(--status-warning-bg)',
                  border: '1px solid #FDE68A',
                  fontSize: 12.5,
                  color: 'var(--status-warning)',
                  display: 'flex',
                  gap: 10,
                  alignItems: 'center',
                  flexWrap: 'wrap',
                }}
              >
                <AlertTriangle size={14} />
                <span style={{ flex: 1, minWidth: 200 }}>{duplicate.text}</span>
                {duplicate.uploadId && (
                  <button type="button" style={btn('white', false, true)} onClick={() => openUpload(duplicate.uploadId!)}>
                    Open that upload
                  </button>
                )}
                <button type="button" style={btn('white', false, true)} onClick={() => doUpload(true)}>
                  Upload it again anyway
                </button>
              </div>
            )}

            <div style={{ display: 'flex', flexDirection: isMobile ? 'column' : 'row', justifyContent: 'space-between', alignItems: isMobile ? 'stretch' : 'center', gap: 12 }}>
              <div style={{ fontSize: 13 }}>{uploadError && <span style={{ color: '#DC2626', fontWeight: 600 }}>{uploadError}</span>}</div>
              <button
                type="submit"
                disabled={!file || !defaultDate || busy === 'upload'}
                style={{ ...btn('red', !file || !defaultDate || busy === 'upload'), padding: isMobile ? '11px 18px' : '10px 22px', fontSize: 13.5, gap: 8 }}
              >
                {busy === 'upload' ? <Loader2 size={16} className="animate-spin" /> : <Upload size={16} />}
                {busy === 'upload' ? 'Uploading & Extracting…' : 'Upload & Extract Items'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {confirmDelete && open && (
        <Modal title="Delete this upload?" onClose={() => busy !== 'delete' && setConfirmDelete(false)} isMobile={isMobile} maxWidth={460}>
          <p style={{ fontSize: 13.5, color: 'var(--text-secondary)', margin: '0 0 20px', lineHeight: 1.55 }}>
            <b>{open.filename}</b> and its <b>{open.item_count} items</b> will be removed for good
            {open.status === 'published' ? ', including from students’ feeds and bookmarks' : ''}. This can’t be undone.
          </p>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
            <button type="button" style={btn('white')} onClick={() => setConfirmDelete(false)} disabled={busy === 'delete'}>
              Cancel
            </button>
            <button type="button" style={btn('red', busy === 'delete')} onClick={removeUpload} disabled={busy === 'delete'}>
              {busy === 'delete' ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />} Delete upload
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
