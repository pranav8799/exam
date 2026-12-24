import React, { useEffect, useState } from 'react';
import { StudentLayout } from './StudentLayout';
import { ProFeatureLock } from './ProFeatureLock';
import { planLevel } from '../../utils/access';

const FEATURES = {
  planner: {
    title: 'Study Planner',
    feature: 'The study planner',
    description: 'Daily plans built around your exam date, syllabus tracking and a revision plan from your test results.',
    minLevel: 1,
  },
  challenges: {
    title: 'Challenges',
    feature: 'Challenges',
    description: 'Set timed question challenges, invite friends and compete on a leaderboard.',
    minLevel: 1,
  },
  currentAffairs: {
    title: 'Current Affairs',
    feature: 'Current affairs',
    description: 'Daily current affairs, Prelims facts, Mains analysis and one-liners, linked to the PYQs they connect to.',
    minLevel: 2,
  },
} as const;

/**
 * Paid pages: the study planner and challenges need Plan 1 or Plan 2; current affairs needs Plan 2.
 * Students below that see an upgrade card instead; staff see every page.
 * The backend enforces the same rule on its APIs.
 */
export function ProGate({ feature, children }: { feature: keyof typeof FEATURES; children: React.ReactNode }) {
  const f = FEATURES[feature];
  const [allowed, setAllowed] = useState(() => planLevel() >= f.minLevel);

  useEffect(() => {
    const refresh = () => setAllowed(planLevel() >= f.minLevel);
    window.addEventListener('user_profile_updated', refresh);
    window.addEventListener('storage', refresh);
    return () => {
      window.removeEventListener('user_profile_updated', refresh);
      window.removeEventListener('storage', refresh);
    };
  }, [f.minLevel]);

  if (allowed) return <>{children}</>;
  return (
    <StudentLayout pageTitle={f.title}>
      <ProFeatureLock feature={f.feature} description={f.description} plan2Only={f.minLevel === 2} />
    </StudentLayout>
  );
}
