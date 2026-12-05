import React, { useEffect, useId, useRef, useState } from 'react';
import { Check, ChevronDown, Search } from 'lucide-react';

export interface DropdownOption {
  value: string;
  label: string;
}

interface MultiSelectDropdownProps {
  /** Selected values; `['all']` (or an empty list) means everything. */
  value: string[];
  options: DropdownOption[];
  /** Label of the "everything" row, e.g. "All exams". */
  allLabel: string;
  /** Called with the toggled value, or `'all'` for the "everything" row. */
  onToggle: (value: string) => void;
  ariaLabel: string;
  /** Adds a search box at the top of the list that narrows the options by label. */
  searchable?: boolean;
  searchPlaceholder?: string;
}

const triggerStyle: React.CSSProperties = {
  width: '100%', height: 40, padding: '0 32px 0 12px', position: 'relative',
  border: '1px solid var(--border-default)', borderRadius: 'var(--radius)',
  background: 'var(--bg-subtle)', fontWeight: 600, fontSize: 13.5,
  color: 'var(--text-primary)', outline: 'none', cursor: 'pointer',
  display: 'flex', alignItems: 'center', textAlign: 'left',
};

/** A dropdown that lets the user tick several options, with an "All" row that clears the rest. */
export function MultiSelectDropdown({ value, options, allLabel, onToggle, ariaLabel, searchable = false, searchPlaceholder = 'Search...' }: MultiSelectDropdownProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const q = query.trim().toLowerCase();
  const visibleOptions = q ? options.filter((o) => o.label.toLowerCase().includes(q)) : options;
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listId = useId();

  const isAll = value.length === 0 || value.includes('all');
  const selected = isAll ? [] : options.filter((o) => value.includes(o.value));

  const summary = isAll || selected.length === 0
    ? allLabel
    : selected.length <= 2
      ? selected.map((o) => o.label).join(', ')
      : `${selected.length} selected`;

  useEffect(() => {
    if (!open) { setQuery(''); return; }
    const onPointer = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    };
    // Capture phase + stopPropagation: Escape closes only this list, not a modal the dropdown sits in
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

  const row = (key: string, label: string, checked: boolean) => (
    <button
      type="button"
      key={key}
      role="option"
      aria-selected={checked}
      onClick={() => onToggle(key)}
      onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--bg-subtle)'; }}
      onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}
      style={{
        width: '100%', display: 'flex', alignItems: 'center', gap: 10, padding: '8px 12px',
        border: 'none', background: 'transparent', cursor: 'pointer', textAlign: 'left',
        fontSize: 13.5, fontWeight: checked ? 700 : 500, color: 'var(--text-primary)',
      }}
    >
      <span
        aria-hidden
        style={{
          width: 16, height: 16, flexShrink: 0, borderRadius: 4,
          border: `1.5px solid ${checked ? 'var(--accent-primary)' : 'var(--border-default)'}`,
          background: checked ? 'var(--accent-primary)' : 'var(--bg-card)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }}
      >
        {checked && <Check size={11} color="#fff" strokeWidth={3} />}
      </span>
      {label}
    </button>
  );

  return (
    <div ref={rootRef} style={{ position: 'relative' }}>
      <button
        ref={triggerRef}
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((o) => !o)}
        style={{ ...triggerStyle, borderColor: open ? 'var(--accent-primary)' : 'var(--border-default)' }}
      >
        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{summary}</span>
        <ChevronDown
          size={15}
          color="var(--text-muted)"
          style={{ position: 'absolute', right: 12, top: '50%', transform: `translateY(-50%) rotate(${open ? 180 : 0}deg)`, transition: 'transform 0.15s ease' }}
        />
      </button>

      {open && (
        <div
          style={{
            position: 'absolute', top: 'calc(100% + 4px)', left: 0, right: 0, zIndex: 30,
            background: 'var(--bg-card)', border: '1px solid var(--border-default)',
            borderRadius: 'var(--radius)', boxShadow: '0 12px 28px -8px rgba(15,23,42,.25)',
            overflow: 'hidden',
          }}
        >
          {searchable && (
            <div style={{ position: 'relative', padding: 8, borderBottom: '1px solid var(--border-default)' }}>
              <Search size={14} color="var(--text-muted)" style={{ position: 'absolute', left: 18, top: '50%', transform: 'translateY(-50%)', pointerEvents: 'none' }} />
              <input
                type="text"
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={searchPlaceholder}
                aria-label={`Search ${ariaLabel.toLowerCase()}`}
                aria-controls={listId}
                style={{
                  width: '100%', height: 34, padding: '0 10px 0 30px', boxSizing: 'border-box',
                  border: '1px solid var(--border-default)', borderRadius: 'var(--radius)',
                  background: 'var(--bg-subtle)', color: 'var(--text-primary)', fontSize: 13, outline: 'none',
                }}
              />
            </div>
          )}
          <div
            id={listId}
            role="listbox"
            aria-multiselectable
            aria-label={ariaLabel}
            style={{ maxHeight: 240, overflowY: 'auto', padding: '4px 0' }}
          >
            {!q && row('all', allLabel, isAll)}
            {visibleOptions.map((o) => row(o.value, o.label, !isAll && value.includes(o.value)))}
            {q && visibleOptions.length === 0 && (
              <div style={{ padding: '10px 12px', fontSize: 13, color: 'var(--text-muted)' }}>No matches</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
