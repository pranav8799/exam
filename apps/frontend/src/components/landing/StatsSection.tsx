import React, { useState, useEffect, useRef } from 'react';
import { FileText, BookOpen, Gift, Layers } from 'lucide-react';

export function useCountUp(target: number, duration = 2200) {
  const [n, setN] = useState(0);
  const ref = useRef<HTMLDivElement>(null);
  const fired = useRef(false);

  useEffect(() => {
    const ob = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && !fired.current) {
          fired.current = true;
          const t0 = performance.now();
          const tick = (now: number) => {
            const prog = Math.min((now - t0) / duration, 1);
            const ease = 1 - Math.pow(1 - prog, 3);
            setN(Math.round(ease * target));
            if (prog < 1) requestAnimationFrame(tick);
          };
          requestAnimationFrame(tick);
        }
      },
      { threshold: 0.6 }
    );
    if (ref.current) ob.observe(ref.current);
    return () => ob.disconnect();
  }, [target, duration]);

  return { n, ref };
}

interface StatProps {
  value: number;
  label: string;
  icon: React.ElementType;
  color: string;
  bg: string;
}

function StatCard({ value, label, icon: Icon, color, bg }: StatProps) {
  const { n, ref } = useCountUp(value);
  return (
    <div
      ref={ref}
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        textAlign: 'center',
        padding: '32px 24px',
        borderRadius: 'var(--radius)',
        background: 'rgba(255,255,255,0.05)',
        border: '1px solid rgba(255,255,255,0.08)',
        backdropFilter: 'blur(8px)',
        transition: 'transform 0.25s ease, border-color 0.25s ease',
        cursor: 'default',
      }}
      onMouseEnter={(e) => {
        (e.currentTarget as HTMLDivElement).style.transform = 'translateY(-4px)';
        (e.currentTarget as HTMLDivElement).style.borderColor = color + '55';
      }}
      onMouseLeave={(e) => {
        (e.currentTarget as HTMLDivElement).style.transform = 'translateY(0)';
        (e.currentTarget as HTMLDivElement).style.borderColor = 'rgba(255,255,255,0.08)';
      }}
    >
      {/* Icon chip */}
      <div
        style={{
          width: 48,
          height: 48,
          borderRadius: 'var(--radius)',
          background: bg,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          marginBottom: 20,
          border: `1px solid ${color}33`,
        }}
      >
        <Icon size={20} color={color} strokeWidth={2} />
      </div>

      {/* Number */}
      <div
        style={{
          fontSize: 'clamp(2rem, 4vw, 3rem)',
          fontWeight: 900,
          color: 'var(--bg-subtle)',
          letterSpacing: '-1px',
          lineHeight: 1.05,
        }}
      >
        {n.toLocaleString('en-IN')}
      </div>

      {/* Accent bar */}
      <div
        style={{
          width: 36,
          height: 3,
          background: color,
          borderRadius: 'var(--radius)',
          margin: '12px auto 10px',
          opacity: 0.8,
        }}
      />

      {/* Label */}
      <div style={{ fontSize: 13.5, color: 'var(--text-disabled)', fontWeight: 500, lineHeight: 1.4 }}>
        {label}
      </div>
    </div>
  );
}

export interface StatsSectionProps {
  /** Live counts from the question bank */
  questions: number;
  papers: number;
  subjects: number;
  /** e.g. "1979–2025"; null when the years are not known */
  years: string | null;
  freeQuestions: number;
}

/** Only numbers we can back up: counts from the question bank and the free plan's allowance. */
export function StatsSection({ questions, papers, subjects, years, freeQuestions }: StatsSectionProps) {
  const stats: StatProps[] = [
    { value: questions,     label: 'Previous year questions',  icon: BookOpen, color: 'var(--primary-red)', bg: 'rgba(var(--primary-red-rgb), 0.15)' },
    { value: papers,        label: years ? `Exam papers, ${years}` : 'Exam papers', icon: FileText, color: '#3A8B53', bg: 'rgba(58, 139, 83, 0.15)' },
    { value: subjects,      label: 'Subjects covered',         icon: Layers,   color: '#199EAE', bg: 'rgba(25, 158, 174, 0.15)' },
    { value: freeQuestions, label: 'Free questions to start',  icon: Gift,     color: '#F2B623', bg: 'rgba(242, 182, 35, 0.15)' },
  ];

  return (
    <section
      className="landing-section-padding"
      style={{
        background: 'var(--deep-navy)',
        position: 'relative',
        overflow: 'hidden',
      }}
    >
      {/* Subtle top glow */}
      <div
        style={{
          position: 'absolute',
          top: 0,
          left: '50%',
          transform: 'translateX(-50%)',
          width: 800,
          height: 200,
          background: 'radial-gradient(ellipse at top, rgba(var(--primary-red-rgb), 0.15) 0%, transparent 70%)',
          pointerEvents: 'none',
        }}
      />

      <div className="landing-container" style={{ position: 'relative' }}>
        <div style={{ textAlign: 'center', marginBottom: 56 }}>
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              fontSize: 11,
              fontWeight: 800,
              letterSpacing: '1.2px',
              textTransform: 'uppercase' as const,
              color: 'var(--primary-red)',
              marginBottom: 12,
              fontFamily: 'var(--font-mono)',
            }}
          >
            By The Numbers
          </div>
          <h2
            className="section-heading"
            style={{ fontWeight: 800, color: 'var(--bg-subtle)' }}
          >
            Trusted by Serious Aspirants
          </h2>
          <p className="section-subheading" style={{ color: 'var(--text-disabled)', maxWidth: 480, margin: '12px auto 0' }}>
            Real counts from our question bank, updated as we add new papers.
          </p>
        </div>

        <div className="grid grid-cols-2 lg:grid-cols-4 gap-5 lg:gap-6">
          {stats.map((s) => (
            <StatCard key={s.label} {...s} />
          ))}
        </div>
      </div>
    </section>
  );
}
