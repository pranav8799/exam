import React from 'react';
import { Link } from 'react-router-dom';
import { Crown, Lock } from 'lucide-react';

/**
 * Shown in place of a Pro-only page (study planner, challenges) for students on the free plan
 * whose free trial has ended.
 */
export function ProFeatureLock({ feature, description }: { feature: string; description: string }) {
  return (
    <div
      data-testid="pro-feature-lock"
      style={{
        maxWidth: 640, margin: '40px auto', padding: '36px 28px', borderRadius: 'var(--radius)', textAlign: 'center',
        backgroundColor: 'var(--bg-card)', border: '1px solid #F2B623', boxShadow: 'var(--shadow-color-base)',
      }}
    >
      <div style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 56, height: 56, borderRadius: 999, background: '#FFF8E6', marginBottom: 14 }}>
        <Crown size={28} color="#F2B623" />
      </div>
      <h2 style={{ fontSize: 22, fontWeight: 800, color: 'var(--text-primary, var(--text-main))', margin: '0 0 8px', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
        <Lock size={18} /> {feature} is part of Pro
      </h2>
      <p style={{ fontSize: 14.5, color: 'var(--text-secondary)', margin: '0 auto 22px', maxWidth: 460, lineHeight: 1.55 }}>
        {description} Your free trial has ended; upgrade to Pro to keep using it.
      </p>
      <Link
        to="/billing"
        style={{
          display: 'inline-flex', alignItems: 'center', gap: 8, padding: '12px 24px', minHeight: 44,
          backgroundColor: 'var(--accent-primary)', color: '#fff', borderRadius: 'var(--radius)', fontSize: 14, fontWeight: 700, textDecoration: 'none',
        }}
      >
        <Crown size={16} /> Upgrade to Pro
      </Link>
    </div>
  );
}
