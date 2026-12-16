import React, { useEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  CaUploadDetail,
  CaUploadError,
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

/* Upload a Prelims Facts / Mains Analysis / One-liners PDF → every item gets the chosen date →
   check and change dates (one by one or for a selection) → publish. Items stay hidden from
   students until the upload is published. */

type Kind = keyof typeof KIND_LABELS;
const KINDS = Object.keys(KIND_LABELS) as Kind[];
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const pad = (n: number) => String(n).padStart(2, '0');
const todayIso = () => {
  const t = new Date();
  return `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`;
};
const fmtDay = (d: string) => `${+d.slice(8, 10)} ${MON[+d.slice(5, 7) - 1]} ${d.slice(0, 4)}`;
const fmtWhen = (iso: string) => {
  const t = new Date(iso);
  return `${t.getDate()} ${MON[t.getMonth()]} ${t.getFullYear()}, ${pad(t.getHours())}:${pad(t.getMinutes())}`;
};
const dateRange = (dates: Record<string, number>) => {
  const ds = Object.keys(dates).sort();
  if (!ds.length) return '—';
  return ds.length === 1 ? fmtDay(ds[0]) : `${fmtDay(ds[0])} – ${fmtDay(ds[ds.length - 1])} (${ds.length} days)`;
};

const card: React.CSSProperties = { backgroundColor: '#fff', padding: 24, borderRadius: 8, marginBottom: 24, boxShadow: '0 1px 3px rgba(0,0,0,0.1)' };
const input: React.CSSProperties = { padding: '8px 12px', borderRadius: 4, border: '1px solid #ddd', fontSize: 14 };
const label: React.CSSProperties = { display: 'block', marginBottom: 8, fontWeight: 600 };
const btn = (tone: 'primary' | 'plain' | 'danger', disabled = false): React.CSSProperties => ({
  padding: '8px 16px',
  borderRadius: 4,
  border: tone === 'plain' ? '1px solid #d1d5db' : 'none',
  backgroundColor: tone === 'primary' ? 'var(--primary-red)' : tone === 'danger' ? '#fee2e2' : '#fff',
  color: tone === 'primary' ? '#fff' : tone === 'danger' ? '#991B1B' : '#374151',
  fontWeight: 600,
  cursor: disabled ? 'not-allowed' : 'pointer',
  opacity: disabled ? 0.6 : 1,
});
const badge = (published: boolean): React.CSSProperties => ({
  display: 'inline-block',
  padding: '2px 8px',
  borderRadius: 999,
  fontSize: 12,
  fontWeight: 700,
  backgroundColor: published ? '#d1fae5' : '#fef3c7',
  color: published ? '#065F46' : '#92400E',
});

type Msg = { text: string; type: 'success' | 'error' } | null;

export function CurrentAffairsPdfUploads() {
  const [uploads, setUploads] = useState<CaUploadSummary[]>([]);
  const [kind, setKind] = useState<Kind>('prelims');
  const [defaultDate, setDefaultDate] = useState(todayIso());
  const [file, setFile] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<Msg>(null);
  const [duplicate, setDuplicate] = useState<{ text: string; uploadId?: number } | null>(null);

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
    window.setTimeout(() => setMsg((m) => (m?.text === text ? null : m)), 5000);
  };

  const refreshList = () =>
    listCurrentAffairsUploads()
      .then(setUploads)
      .catch((e) => flash(e.message || 'Could not load uploads', 'error'));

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
    setBusy('open');
    try {
      showUpload(await getCurrentAffairsUpload(id));
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (e) {
      flash((e as Error).message, 'error');
    } finally {
      setBusy(null);
    }
  };

  const doUpload = async (allowDuplicate = false) => {
    if (!file) return;
    setBusy('upload');
    setDuplicate(null);
    try {
      const d = await uploadCurrentAffairsPdf(kind, defaultDate, file, allowDuplicate);
      showUpload(d);
      setFile(null);
      if (fileInput.current) fileInput.current.value = '';
      flash(`${d.item_count} ${KIND_LABELS[d.kind]} items read from ${d.filename}. Check the dates, then publish.`);
      refreshList();
    } catch (e) {
      const err = e as CaUploadError;
      if (err.status === 409) setDuplicate({ text: err.message, uploadId: err.duplicateOf });
      else flash(err.message || 'Upload failed', 'error');
    } finally {
      setBusy(null);
    }
  };

  /* ── Review ── */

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
      refreshList();
      flash(`Deleted the upload and its ${r.items_deleted} items.`);
    } catch (e) {
      flash((e as Error).message, 'error');
    } finally {
      setBusy(null);
    }
  };

  const tagLine = (i: CaUploadDetail['items'][number]) =>
    [i.gs_paper, i.subject, i.microtheme, i.nano_theme].filter(Boolean).join(' › ');

  return (
    <div>
      {msg && (
        <div
          role="status"
          style={{
            padding: '12px 16px',
            borderRadius: 6,
            marginBottom: 24,
            backgroundColor: msg.type === 'success' ? 'var(--status-success-bg)' : 'var(--primary-red-bg)',
            color: msg.type === 'success' ? '#065F46' : '#991B1B',
            border: `1px solid ${msg.type === 'success' ? '#34D399' : '#F87171'}`,
            fontWeight: 500,
          }}
        >
          {msg.text}
        </div>
      )}

      {/* ── Upload ── */}
      <div style={card}>
        <h3 style={{ marginTop: 0, marginBottom: 4 }}>Upload a PDF</h3>
        <p style={{ marginTop: 0, color: '#6B7280', fontSize: 14 }}>
          Every item in the PDF gets the date you pick here. You can change single items' dates before publishing.
        </p>
        <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div>
            <label style={label} htmlFor="ca-kind">Section</label>
            <select id="ca-kind" value={kind} onChange={(e) => setKind(e.target.value as Kind)} style={input}>
              {KINDS.map((k) => (
                <option key={k} value={k}>{KIND_LABELS[k]}</option>
              ))}
            </select>
          </div>
          <div>
            <label style={label} htmlFor="ca-date">Date for all items</label>
            <input id="ca-date" type="date" value={defaultDate} onChange={(e) => setDefaultDate(e.target.value)} style={input} />
          </div>
          <div style={{ flex: '1 1 240px' }}>
            <label style={label} htmlFor="ca-file">PDF file</label>
            <input
              id="ca-file"
              ref={fileInput}
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => {
                setFile(e.target.files?.[0] || null);
                setDuplicate(null);
              }}
              style={{ ...input, width: '100%' }}
            />
          </div>
          <button type="button" disabled={!file || !defaultDate || busy === 'upload'} onClick={() => doUpload(false)} style={btn('primary', !file || busy === 'upload')}>
            {busy === 'upload' ? 'Reading PDF…' : 'Upload and read'}
          </button>
        </div>
        {duplicate && (
          <div style={{ marginTop: 16, padding: 12, borderRadius: 6, background: '#fef3c7', color: '#92400E', display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
            <span>{duplicate.text}</span>
            {duplicate.uploadId && (
              <button type="button" style={btn('plain')} onClick={() => openUpload(duplicate.uploadId!)}>Open that upload</button>
            )}
            <button type="button" style={btn('plain')} onClick={() => doUpload(true)}>Upload it again anyway</button>
          </div>
        )}
      </div>

      {/* ── Review ── */}
      {open && (
        <div style={card}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 16, flexWrap: 'wrap' }}>
            <div>
              <h3 style={{ margin: 0 }}>
                {open.kind_label} · {open.filename} <span style={badge(open.status === 'published')}>{open.status === 'published' ? 'Published' : 'Draft'}</span>
              </h3>
              <div style={{ color: '#6B7280', fontSize: 14, marginTop: 4 }}>
                {items.length} items · uploaded {fmtWhen(open.created_at)}
                {open.pdf_month && ` · PDF titled ${MON[+open.pdf_month.slice(5, 7) - 1]} ${open.pdf_month.slice(0, 4)}`}
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" style={btn('plain', !dirty || !!busy)} disabled={!dirty || !!busy} onClick={save}>
                {busy === 'save' ? 'Saving…' : dirty ? `Save changes (${changedIds.length + removed.size})` : 'No unsaved changes'}
              </button>
              {open.status === 'published' ? (
                <button type="button" style={btn('plain', !!busy)} disabled={!!busy} onClick={() => publish(false)}>Unpublish</button>
              ) : (
                <button type="button" style={btn('primary', !!busy || !items.length)} disabled={!!busy || !items.length} onClick={() => publish(true)}>
                  {busy === 'publish' ? 'Publishing…' : dirty ? 'Save and publish' : 'Publish'}
                </button>
              )}
              {confirmDelete ? (
                <span style={{ display: 'inline-flex', gap: 8, alignItems: 'center' }}>
                  <span style={{ fontSize: 13, color: '#6B7280' }}>Delete the upload and all {open.item_count} items?</span>
                  <button type="button" style={btn('danger', !!busy)} disabled={!!busy} onClick={removeUpload}>Yes, delete</button>
                  <button type="button" style={btn('plain')} onClick={() => setConfirmDelete(false)}>Cancel</button>
                </span>
              ) : (
                <button type="button" style={btn('danger')} onClick={() => setConfirmDelete(true)}>Delete upload</button>
              )}
              <button type="button" style={btn('plain')} onClick={() => setOpen(null)}>Close</button>
            </div>
          </div>

          {open.warnings.length > 0 && (
            <div style={{ marginTop: 16, padding: 12, borderRadius: 6, background: '#fef3c7', color: '#92400E', fontSize: 14 }}>
              <b>Check before publishing ({open.warnings.length})</b>
              <ul style={{ margin: '6px 0 0', paddingLeft: 20 }}>
                {open.warnings.map((w, i) => <li key={i}>{w}</li>)}
              </ul>
            </div>
          )}

          <div style={{ marginTop: 16, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <span style={{ fontWeight: 600, fontSize: 14 }}>Items per day:</span>
            {Object.entries(counts).map(([d, n]) => (
              <button
                key={d}
                type="button"
                aria-pressed={dayFilter === d}
                onClick={() => setDayFilter(dayFilter === d ? null : d)}
                style={{ ...btn('plain'), padding: '4px 10px', fontSize: 13, backgroundColor: dayFilter === d ? '#111827' : '#fff', color: dayFilter === d ? '#fff' : '#374151' }}
              >
                {fmtDay(d)} · {n}
              </button>
            ))}
            {dayFilter && <button type="button" style={{ ...btn('plain'), padding: '4px 10px', fontSize: 13 }} onClick={() => setDayFilter(null)}>Show all days</button>}
          </div>

          <div style={{ marginTop: 16, padding: 12, borderRadius: 6, background: '#f9fafb', display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap', fontSize: 14 }}>
            <b>{selected.size} selected</b>
            <span style={{ color: '#6B7280' }}>Tip: Shift-click a second box to select every item in between.</span>
            <span style={{ flex: 1 }} />
            <input type="date" aria-label="Date for selected items" value={bulkDate} onChange={(e) => setBulkDate(e.target.value)} style={input} />
            <button type="button" style={btn('plain', !bulkDate || !selected.size)} disabled={!bulkDate || !selected.size} onClick={applyBulkDate}>
              Set date for selected
            </button>
            <button type="button" style={btn('danger', !selected.size)} disabled={!selected.size} onClick={removeSelected}>Remove selected</button>
          </div>

          <div style={{ overflowX: 'auto', marginTop: 8 }}>
            <table style={{ width: '100%', minWidth: 720, borderCollapse: 'collapse', fontSize: 14 }}>
              <thead>
                <tr style={{ borderBottom: '2px solid #eee', textAlign: 'left' }}>
                  <th style={{ padding: 8, width: 32 }}>
                    <input type="checkbox" aria-label="Select all shown" checked={allShownSelected} onChange={toggleAll} />
                  </th>
                  <th style={{ padding: 8, width: 36 }}>#</th>
                  <th style={{ padding: 8 }}>{open.kind === 'one_liner' ? 'Question → answer' : 'Title and tags'}</th>
                  <th style={{ padding: 8, width: 170 }}>Date</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((i) => {
                  const d = dateOf(i.id, i.date);
                  const changed = edits[i.id] && edits[i.id] !== i.date;
                  const ol = open.kind === 'one_liner' ? (i.data as { answer?: string } | null) : null;
                  return (
                    <React.Fragment key={i.id}>
                      <tr style={{ borderBottom: '1px solid #eee', background: selected.has(i.id) ? '#fef2f2' : undefined }}>
                        <td style={{ padding: 8 }}>
                          <input
                            type="checkbox"
                            aria-label={`Select ${i.title}`}
                            checked={selected.has(i.id)}
                            onChange={() => undefined}
                            onClick={(e) => toggle(i.id, (e as React.MouseEvent).shiftKey)}
                          />
                        </td>
                        <td style={{ padding: 8, color: '#6B7280' }}>{i.position}</td>
                        <td style={{ padding: 8 }}>
                          <button
                            type="button"
                            onClick={() => setPreview(preview === i.id ? null : i.id)}
                            style={{ background: 'none', border: 'none', padding: 0, textAlign: 'left', cursor: 'pointer', fontWeight: 600, color: '#111827' }}
                            aria-expanded={preview === i.id}
                          >
                            {i.title}
                          </button>
                          <div style={{ color: '#6B7280', fontSize: 12, marginTop: 2 }}>
                            {ol ? <>{i.subject} · <b style={{ color: '#374151' }}>{ol.answer}</b></> : tagLine(i) || <span style={{ color: '#B45309' }}>No tags: PYQs can't be linked</span>}
                          </div>
                        </td>
                        <td style={{ padding: 8 }}>
                          <input
                            type="date"
                            aria-label={`Date of ${i.title}`}
                            value={d}
                            onChange={(e) => e.target.value && setEdits((x) => ({ ...x, [i.id]: e.target.value }))}
                            style={{ ...input, padding: '4px 8px', borderColor: changed ? '#f59e0b' : '#ddd', background: changed ? '#fffbeb' : '#fff' }}
                          />
                        </td>
                      </tr>
                      {preview === i.id && (
                        <tr>
                          <td />
                          <td colSpan={3} style={{ padding: '4px 8px 16px', fontSize: 14, color: '#374151' }}>
                            <ReactMarkdown remarkPlugins={[remarkGfm]}>{i.content}</ReactMarkdown>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ── History ── */}
      <div style={card}>
        <h3 style={{ marginTop: 0, marginBottom: 16 }}>Uploaded PDFs</h3>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', minWidth: 640, borderCollapse: 'collapse', fontSize: 14 }}>
            <thead>
              <tr style={{ borderBottom: '2px solid #eee', textAlign: 'left' }}>
                <th style={{ padding: 10 }}>Uploaded</th>
                <th style={{ padding: 10 }}>Section</th>
                <th style={{ padding: 10 }}>File</th>
                <th style={{ padding: 10 }}>Items</th>
                <th style={{ padding: 10 }}>Dates</th>
                <th style={{ padding: 10 }}>Status</th>
                <th style={{ padding: 10 }} />
              </tr>
            </thead>
            <tbody>
              {uploads.map((u) => (
                <tr key={u.id} style={{ borderBottom: '1px solid #eee', background: open?.id === u.id ? '#f9fafb' : undefined }}>
                  <td style={{ padding: 10 }}>{fmtWhen(u.created_at)}</td>
                  <td style={{ padding: 10 }}>{u.kind_label}</td>
                  <td style={{ padding: 10 }}>{u.filename}</td>
                  <td style={{ padding: 10 }}>
                    {u.item_count}
                    {u.warnings.length > 0 && <span title={u.warnings.join('\n')} style={{ marginLeft: 6, color: '#B45309' }}>⚠ {u.warnings.length}</span>}
                  </td>
                  <td style={{ padding: 10 }}>{dateRange(u.dates)}</td>
                  <td style={{ padding: 10 }}><span style={badge(u.status === 'published')}>{u.status === 'published' ? 'Published' : 'Draft'}</span></td>
                  <td style={{ padding: 10 }}>
                    <button type="button" onClick={() => openUpload(u.id)} style={{ color: 'var(--accent-primary)', background: 'none', border: 'none', cursor: 'pointer', fontWeight: 600 }}>
                      {u.status === 'published' ? 'Open' : 'Review'}
                    </button>
                  </td>
                </tr>
              ))}
              {uploads.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ padding: 24, textAlign: 'center', color: '#6B7280' }}>No PDFs uploaded yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
