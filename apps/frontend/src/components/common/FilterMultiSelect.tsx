import { useEffect, useId, useRef, useState } from 'react';
import { Check, ChevronDown, Search } from 'lucide-react';

/**
 * Multi-select filter dropdown with the Analyse & Practice PYQs look: a "Select All" / "Clear" header,
 * a search box, and a ticked checkbox list. Nothing selected means everything.
 */

export interface FilterOption {
  value: string;
  label: string;
  /** Shown after the label, e.g. a question count */
  count?: number;
}

interface Props {
  label: string;
  /** Selected values; empty means all */
  value: string[];
  options: FilterOption[];
  onChange: (next: string[]) => void;
  /** Trigger text when nothing is selected, e.g. "All Subjects" */
  allLabel: string;
  /** Plural noun for the "3 Subjects Selected" summary */
  pluralNoun: string;
  searchPlaceholder?: string;
  width?: number | string;
}

export function FilterMultiSelect({ label, value, options, onChange, allLabel, pluralNoun, searchPlaceholder = 'Search...', width = 230 }: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listId = useId();

  useEffect(() => {
    if (!open) { setQuery(''); return; }
    const onPointer = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.stopPropagation(); setOpen(false); triggerRef.current?.focus(); }
    };
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('keydown', onKey, true);
    return () => {
      document.removeEventListener('mousedown', onPointer);
      document.removeEventListener('keydown', onKey, true);
    };
  }, [open]);

  const q = query.trim().toLowerCase();
  const visible = q ? options.filter((o) => o.label.toLowerCase().includes(q)) : options;
  const selected = options.filter((o) => value.includes(o.value));
  const summary = selected.length === 0
    ? allLabel
    : selected.length === 1
      ? selected[0].label
      : `${selected.length} ${pluralNoun} Selected`;

  const toggle = (v: string) => onChange(value.includes(v) ? value.filter((x) => x !== v) : [...value, v]);

  return (
    <div ref={rootRef} style={{ position: 'relative', width, maxWidth: '100%' }}>
      <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6 }}>
        {label}
      </span>
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-label={`${label}: ${summary}`}
        onClick={() => setOpen((o) => !o)}
        style={{
          width: '100%', height: 42, padding: '0 14px', borderRadius: 'var(--radius)',
          border: open ? '1px solid var(--primary-red)' : '1px solid var(--border-color)',
          backgroundColor: open ? 'var(--bg-card)' : 'var(--bg-subtle)',
          color: 'var(--text-primary)', fontSize: 13, fontWeight: 600, outline: 'none',
          display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8,
          cursor: 'pointer', boxShadow: open ? '0 0 0 3px rgba(23, 32, 51, 0.12)' : 'none',
          transition: 'all 0.15s ease',
        }}
      >
        <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{summary}</span>
        <ChevronDown size={14} color="var(--text-muted)" style={{ transform: open ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s ease', flexShrink: 0 }} />
      </button>

      {open && (
        <div
          style={{
            position: 'absolute', top: 'calc(100% + 6px)', left: 0, width: Math.max(250, typeof width === 'number' ? width : 0),
            maxWidth: 'calc(100vw - 32px)', backgroundColor: 'var(--bg-card)', border: '1px solid var(--border-color)',
            borderRadius: 'var(--radius)', boxShadow: '0 12px 32px rgba(15, 23, 42, 0.14)', padding: 10, zIndex: 100,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', paddingBottom: 6, marginBottom: 6, borderBottom: '1px solid var(--border-light)' }}>
            <button type="button" onClick={() => onChange(options.map((o) => o.value))} style={{ background: 'none', border: 'none', color: 'var(--primary-red)', fontSize: 11, fontWeight: 700, cursor: 'pointer' }}>
              Select All
            </button>
            <button type="button" onClick={() => onChange([])} style={{ background: 'none', border: 'none', color: 'var(--text-muted)', fontSize: 11, fontWeight: 600, cursor: 'pointer' }}>
              Clear
            </button>
          </div>

          <div style={{ position: 'relative', marginBottom: 8 }}>
            <Search size={14} color="var(--text-disabled)" style={{ position: 'absolute', left: 10, top: 10, pointerEvents: 'none' }} />
            <input
              type="text"
              autoFocus
              placeholder={searchPlaceholder}
              aria-label={`Search ${label.toLowerCase()}`}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              style={{
                width: '100%', padding: '7px 10px 7px 30px', borderRadius: 'var(--radius)', border: '1px solid var(--border-color)',
                fontSize: 12, outline: 'none', boxSizing: 'border-box', backgroundColor: 'var(--bg-subtle)', color: 'var(--text-primary)',
              }}
            />
          </div>

          <div id={listId} role="listbox" aria-multiselectable aria-label={label} style={{ maxHeight: 220, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 2 }}>
            {visible.map((o) => {
              const isSelected = value.includes(o.value);
              return (
                <div
                  key={o.value}
                  role="option"
                  aria-selected={isSelected}
                  tabIndex={0}
                  onClick={() => toggle(o.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(o.value); } }}
                  style={{
                    padding: '8px 10px', borderRadius: 'var(--radius)', fontSize: 12.5,
                    fontWeight: isSelected ? 700 : 500,
                    color: isSelected ? 'var(--primary-red)' : 'var(--text-secondary)',
                    backgroundColor: isSelected ? 'var(--bg-hover)' : 'transparent',
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, cursor: 'pointer',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                    <input type="checkbox" checked={isSelected} readOnly tabIndex={-1} aria-hidden style={{ cursor: 'pointer', accentColor: 'var(--primary-red)', flexShrink: 0 }} />
                    <span style={{ overflowWrap: 'anywhere' }}>
                      {o.label}
                      {o.count != null && <span style={{ color: 'var(--text-muted)', fontWeight: 500 }}> ({o.count})</span>}
                    </span>
                  </div>
                  {isSelected && <Check size={14} color="var(--primary-red)" style={{ flexShrink: 0 }} />}
                </div>
              );
            })}
            {visible.length === 0 && <div style={{ padding: '8px 10px', fontSize: 12.5, color: 'var(--text-muted)' }}>No matches</div>}
          </div>
        </div>
      )}
    </div>
  );
}
