import React, { useState } from 'react';
import { formatStamp } from '../../../services/currentAffairsService';

/* The look of the admin "Exam Paper Pipeline" (UploadReviewView), shared by the Current Affairs
   screens so both sections read as one admin panel: page header, metric cards, filter bar,
   uppercase table header, pill badges, navy / red / white buttons, red-accented modals. */

export const BORDER = '#E2E8F0';
export const INPUT_BORDER = '#CBD5E1';

export const pageWrap: React.CSSProperties = { maxWidth: 1320, margin: '0 auto', fontFamily: 'Inter, sans-serif', paddingBottom: 60 };

export const card: React.CSSProperties = {
  background: 'var(--bg-card)',
  border: `1px solid ${BORDER}`,
  borderRadius: 'var(--radius)',
  boxShadow: '0 1px 3px rgba(15, 23, 42, 0.04)',
  overflow: 'hidden',
};

export const label: React.CSSProperties = {
  display: 'block',
  fontSize: 12.5,
  fontWeight: 600,
  color: 'var(--text-secondary)',
  marginBottom: 6,
};

export const input: React.CSSProperties = {
  width: '100%',
  padding: '9px 12px',
  borderRadius: 'var(--radius)',
  border: `1px solid ${INPUT_BORDER}`,
  fontSize: 13,
  backgroundColor: 'var(--bg-card)',
  color: 'var(--deep-navy)',
  boxSizing: 'border-box',
  outline: 'none',
};

type Tone = 'navy' | 'red' | 'white' | 'danger';
export function btn(tone: Tone, disabled = false, small = false): React.CSSProperties {
  const base: React.CSSProperties = {
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    padding: small ? '5px 12px' : '9px 16px',
    fontSize: small ? 12.5 : 13,
    fontWeight: 600,
    borderRadius: 'var(--radius)',
    cursor: disabled ? 'not-allowed' : 'pointer',
    transition: 'all 150ms ease-out',
    whiteSpace: 'nowrap',
    opacity: disabled ? 0.6 : 1,
  };
  if (tone === 'navy')
    return { ...base, backgroundColor: 'var(--deep-navy)', color: 'var(--bg-card)', border: '1px solid #172033', boxShadow: '0 1px 2px rgba(15, 23, 42, 0.08)' };
  if (tone === 'red')
    return {
      ...base,
      backgroundColor: disabled ? 'var(--text-disabled)' : 'var(--primary-red)',
      color: 'var(--bg-card)',
      border: 'none',
      boxShadow: disabled ? 'none' : '0 2px 6px rgba(var(--primary-red-rgb), 0.3)',
      opacity: 1,
    };
  if (tone === 'danger') return { ...base, backgroundColor: '#FEF2F2', color: '#B91C1C', border: '1px solid #FECDCA' };
  return { ...base, backgroundColor: 'var(--bg-card)', color: 'var(--deep-navy)', border: `1px solid ${BORDER}`, boxShadow: '0 1px 2px rgba(15, 23, 42, 0.04)' };
}

export const th: React.CSSProperties = {
  padding: '12px 16px',
  fontWeight: 600,
  color: 'var(--text-muted)',
  fontSize: 12,
  letterSpacing: '0.04em',
  textAlign: 'left',
  whiteSpace: 'nowrap',
};
export const td: React.CSSProperties = { padding: '14px 16px', verticalAlign: 'middle', fontSize: 13.5, color: 'var(--deep-navy)' };

export function PageHeader({
  title,
  subtitle,
  actions,
  isMobile,
}: {
  title: string;
  subtitle: string;
  actions?: React.ReactNode;
  isMobile: boolean;
}) {
  return (
    <div
      style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: isMobile ? 'stretch' : 'flex-start',
        flexDirection: isMobile ? 'column' : 'row',
        gap: isMobile ? 12 : 16,
        marginBottom: isMobile ? 16 : 20,
      }}
    >
      <div>
        <h1 style={{ fontSize: isMobile ? 21 : 26, fontWeight: 700, color: 'var(--deep-navy)', margin: 0, letterSpacing: '-0.02em', lineHeight: 1.25 }}>
          {title}
        </h1>
        <p style={{ fontSize: isMobile ? 12.5 : 13.5, color: 'var(--text-muted)', margin: '4px 0 0', lineHeight: 1.4 }}>{subtitle}</p>
      </div>
      {actions && <div style={{ display: 'flex', gap: 8, alignItems: 'center', width: isMobile ? '100%' : 'auto' }}>{actions}</div>}
    </div>
  );
}

export function MetricCard({
  title,
  value,
  supportingText,
  icon,
  isMobile,
  onClick,
  active,
}: {
  title: string;
  value: React.ReactNode;
  supportingText: string;
  icon: React.ReactNode;
  isMobile: boolean;
  onClick?: () => void;
  active?: boolean;
}) {
  const [hover, setHover] = useState(false);
  const lit = hover || !!active;
  return (
    <div
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      aria-pressed={onClick ? !!active : undefined}
      onClick={onClick}
      onKeyDown={(e) => onClick && (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), onClick())}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        background: 'var(--bg-card)',
        border: `1px solid ${active ? 'var(--primary-red)' : BORDER}`,
        borderRadius: 'var(--radius)',
        position: 'relative',
        overflow: 'hidden',
        padding: isMobile ? '12px 14px' : '18px 20px',
        boxShadow: hover
          ? '0 8px 20px -4px rgba(15, 23, 42, 0.08), 0 4px 6px -2px rgba(15, 23, 42, 0.03)'
          : '0 1px 3px rgba(15, 23, 42, 0.04), 0 1px 2px rgba(15, 23, 42, 0.02)',
        transform: hover ? 'translateY(-3px)' : 'translateY(0)',
        transition: 'all 200ms cubic-bezier(0.16, 1, 0.3, 1)',
        cursor: onClick ? 'pointer' : 'default',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        minHeight: isMobile ? 82 : 120,
      }}
    >
      <div
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          height: 3,
          backgroundColor: 'var(--primary-red)',
          transform: lit ? 'scaleX(1)' : 'scaleX(0)',
          transformOrigin: 'left center',
          transition: 'transform 250ms cubic-bezier(0.16, 1, 0.3, 1)',
        }}
      />
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
        <div style={{ fontSize: isMobile ? 12 : 13, fontWeight: 600, color: 'var(--deep-navy)', letterSpacing: '-0.01em', lineHeight: 1.2 }}>{title}</div>
        <div
          style={{
            width: isMobile ? 26 : 32,
            height: isMobile ? 26 : 32,
            borderRadius: 'var(--radius)',
            backgroundColor: 'var(--bg-subtle)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
          }}
        >
          {icon}
        </div>
      </div>
      <div style={{ marginTop: isMobile ? 6 : 10 }}>
        <div
          style={{
            fontSize: isMobile ? 22 : 28,
            fontWeight: 700,
            color: lit ? 'var(--primary-red)' : 'var(--deep-navy)',
            lineHeight: 1.05,
            letterSpacing: '-0.025em',
            transition: 'color 200ms ease-out',
          }}
        >
          {value}
        </div>
        <div style={{ fontSize: isMobile ? 11 : 12, fontWeight: 500, color: 'var(--text-muted)', marginTop: isMobile ? 2 : 4 }}>{supportingText}</div>
      </div>
    </div>
  );
}

export function Pill({ tone, children, dot = true }: { tone: 'green' | 'amber' | 'red' | 'blue' | 'grey'; children: React.ReactNode; dot?: boolean }) {
  const c = {
    green: { fg: '#15803D', bg: 'var(--status-success-bg)', bd: '#86EFAC', dot: '#22C55E' },
    amber: { fg: 'var(--status-warning)', bg: 'var(--status-warning-bg)', bd: '#FDE68A', dot: '#F2B623' },
    red: { fg: '#B91C1C', bg: '#FEF2F2', bd: '#FECDCA', dot: '#EF4444' },
    blue: { fg: '#1D4ED8', bg: '#EFF6FF', bd: '#BFDBFE', dot: '#3B82F6' },
    grey: { fg: 'var(--text-secondary)', bg: 'var(--bg-subtle)', bd: BORDER, dot: '#94A3B8' },
  }[tone];
  return (
    <span
      style={{
        fontSize: 12,
        fontWeight: 600,
        color: c.fg,
        backgroundColor: c.bg,
        border: `1px solid ${c.bd}`,
        padding: '3px 9px',
        borderRadius: 'var(--radius)',
        display: 'inline-flex',
        alignItems: 'center',
        gap: 5,
        whiteSpace: 'nowrap',
      }}
    >
      {dot && <span style={{ width: 6, height: 6, borderRadius: 999, backgroundColor: c.dot }} />}
      {children}
    </span>
  );
}

/** Two or more options in a tinted strip, the chosen one raised with a red outline. */
export function Segmented<T extends string>({
  value,
  onChange,
  options,
  ariaLabel,
  columns,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string; hint?: string }[];
  ariaLabel: string;
  columns?: string;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      style={{
        display: 'grid',
        gridTemplateColumns: columns || `repeat(${options.length}, 1fr)`,
        gap: 4,
        padding: 4,
        borderRadius: 'var(--radius)',
        backgroundColor: 'var(--bg-subtle)',
        border: '1px solid var(--border-color)',
      }}
    >
      {options.map((opt) => {
        const active = value === opt.value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(opt.value)}
            style={{
              padding: opt.hint ? '8px 10px' : '7px 12px',
              borderRadius: 'var(--radius)',
              border: active ? '1px solid var(--primary-red)' : '1px solid transparent',
              backgroundColor: active ? 'var(--bg-card)' : 'transparent',
              boxShadow: active ? '0 1px 3px rgba(15, 23, 42, 0.08)' : 'none',
              cursor: 'pointer',
              textAlign: 'left',
            }}
          >
            <div style={{ fontSize: 13, fontWeight: 700, color: active ? 'var(--primary-red)' : 'var(--deep-navy)' }}>{opt.label}</div>
            {opt.hint && <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>{opt.hint}</div>}
          </button>
        );
      })}
    </div>
  );
}

export function Modal({
  title,
  subtitle,
  onClose,
  isMobile,
  maxWidth = 680,
  children,
}: {
  title: string;
  subtitle?: string;
  onClose: () => void;
  isMobile: boolean;
  maxWidth?: number;
  children: React.ReactNode;
}) {
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      style={{
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(15, 23, 42, 0.7)',
        backdropFilter: 'blur(4px)',
        zIndex: 9999,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 16,
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      onKeyDown={(e) => e.key === 'Escape' && onClose()}
    >
      <div
        style={{
          width: '100%',
          maxWidth,
          maxHeight: '90vh',
          overflowY: 'auto',
          background: 'var(--bg-card)',
          border: `1px solid ${BORDER}`,
          borderRadius: 'var(--radius)',
          padding: isMobile ? '18px 14px' : 28,
          boxShadow: '0 20px 40px rgba(15, 23, 42, 0.2)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: subtitle ? 8 : 20 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{ width: 4, height: 20, backgroundColor: 'var(--primary-red)', borderRadius: 'var(--radius)' }} />
            <h2 style={{ fontSize: isMobile ? 15.5 : 17, fontWeight: 700, color: 'var(--deep-navy)', margin: 0, letterSpacing: '-0.01em' }}>{title}</h2>
          </div>
          <button
            type="button"
            aria-label="Close"
            onClick={onClose}
            style={{ background: 'transparent', border: 'none', cursor: 'pointer', padding: 4, color: 'var(--text-muted)', fontSize: 20, lineHeight: 1 }}
          >
            ✕
          </button>
        </div>
        {subtitle && <p style={{ fontSize: 12.5, color: 'var(--text-muted)', margin: '0 0 18px', lineHeight: 1.4 }}>{subtitle}</p>}
        {children}
      </div>
    </div>
  );
}

export function Toast({ text, tone }: { text: string; tone: 'success' | 'error' }) {
  return (
    <div
      role="status"
      style={{
        position: 'fixed',
        top: 24,
        right: 24,
        zIndex: 10000,
        backgroundColor: tone === 'success' ? '#15803D' : '#B91C1C',
        color: '#fff',
        padding: '12px 20px',
        borderRadius: 'var(--radius)',
        boxShadow: '0 10px 25px -5px rgba(15, 23, 42, 0.2)',
        fontSize: 13.5,
        fontWeight: 600,
        maxWidth: 440,
      }}
    >
      {text}
    </div>
  );
}

/** "16 Dec 2026, 8:12 PM", or a dash when there is no time */
export const stamp = (iso?: string | null) => formatStamp(iso) || '—';
