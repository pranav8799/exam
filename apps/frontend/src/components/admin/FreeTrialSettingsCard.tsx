import React, { useEffect, useState } from 'react';
import { Gift } from 'lucide-react';
import { fetchFreeTrialSettings, updateFreeTrialSettings } from '../../services/siteSettingsService';

/**
 * Admin → Users: how many days after sign-up a new student gets every Pro feature for free
 * (study planner, challenges, mistake notebook, full analysis, unlimited practice). 0 turns the trial off.
 */
export function FreeTrialSettingsCard() {
  const [days, setDays] = useState<number | ''>('');
  const [saved, setSaved] = useState<number | null>(null);
  const [bounds, setBounds] = useState({ min: 0, max: 90 });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ text: string; isError: boolean } | null>(null);

  useEffect(() => {
    fetchFreeTrialSettings()
      .then((d) => {
        setDays(d.free_trial_days);
        setSaved(d.free_trial_days);
        setBounds({ min: d.min_days, max: d.max_days });
      })
      .catch((e) => setMessage({ text: e.message, isError: true }))
      .finally(() => setLoading(false));
  }, []);

  const valid = typeof days === 'number' && Number.isInteger(days) && days >= bounds.min && days <= bounds.max;
  const changed = valid && days !== saved;

  const save = async () => {
    if (!valid) return;
    setSaving(true);
    setMessage(null);
    try {
      const d = await updateFreeTrialSettings(days as number);
      setSaved(d.free_trial_days);
      setMessage({
        text: d.free_trial_days === 0
          ? 'Saved. New students start on the free plan with no trial.'
          : `Saved. Students get every Pro feature for ${d.free_trial_days} ${d.free_trial_days === 1 ? 'day' : 'days'} after signing up.`,
        isError: false,
      });
    } catch (e: any) {
      setMessage({ text: e.message, isError: true });
    } finally {
      setSaving(false);
    }
  };

  return (
    <section
      aria-labelledby="free-trial-heading"
      style={{
        background: 'var(--bg-card)', border: '1px solid #e2e8f0', borderRadius: 8, padding: '18px 20px', marginBottom: 24,
        display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap', boxShadow: '0 2px 10px rgba(0,0,0,0.03)',
      }}
    >
      <div style={{ width: 44, height: 44, borderRadius: 8, background: '#FFF8E6', color: '#B7791F', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
        <Gift size={22} />
      </div>
      <div style={{ flex: '1 1 280px', minWidth: 0 }}>
        <h3 id="free-trial-heading" style={{ margin: 0, fontSize: 15, fontWeight: 800, color: 'var(--deep-navy)' }}>Free trial for new students</h3>
        <p style={{ margin: '4px 0 0', fontSize: 13, color: 'var(--text-muted)', lineHeight: 1.5 }}>
          Days after sign-up when a student can use the whole site, including the study planner and challenges. After that, those need a Pro plan. Set 0 for no trial.
        </p>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <label htmlFor="free-trial-days" style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-secondary)' }}>Days</label>
        <input
          id="free-trial-days"
          type="number"
          inputMode="numeric"
          min={bounds.min}
          max={bounds.max}
          value={days}
          disabled={loading}
          onChange={(e) => setDays(e.target.value === '' ? '' : Number(e.target.value))}
          onKeyDown={(e) => { if (e.key === 'Enter') save(); }}
          style={{ width: 80, height: 40, padding: '0 10px', borderRadius: 8, border: `1px solid ${valid || days === '' ? '#e2e8f0' : '#dc2626'}`, fontSize: 14, fontWeight: 700 }}
        />
        <button
          type="button"
          onClick={save}
          disabled={!changed || saving}
          style={{
            height: 40, padding: '0 16px', borderRadius: 8, border: 'none', fontWeight: 700, fontSize: 13,
            background: changed ? 'var(--primary-red)' : '#e2e8f0', color: changed ? '#fff' : 'var(--text-muted)',
            cursor: changed && !saving ? 'pointer' : 'not-allowed',
          }}
        >
          {saving ? 'Saving…' : 'Save'}
        </button>
      </div>
      {(message || (!valid && days !== '')) && (
        <p role={message?.isError || !valid ? 'alert' : 'status'} style={{ flexBasis: '100%', margin: 0, fontSize: 12.5, color: message && !message.isError && valid ? '#3A8B53' : '#dc2626' }}>
          {!valid && days !== '' ? `Enter a whole number from ${bounds.min} to ${bounds.max}.` : message?.text}
        </p>
      )}
    </section>
  );
}
