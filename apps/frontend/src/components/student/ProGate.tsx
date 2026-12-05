import React, { useEffect, useState } from 'react';
import { StudentLayout } from './StudentLayout';
import { ProFeatureLock } from './ProFeatureLock';
import { hasFullAccess } from '../../utils/access';

const FEATURES = {
  planner: {
    title: 'Study Planner',
    feature: 'The study planner',
    description: 'Daily plans built around your exam date, syllabus tracking and a revision plan from your test results.',
  },
  challenges: {
    title: 'Challenges',
    feature: 'Challenges',
    description: 'Set timed question challenges, invite friends and compete on a leaderboard.',
  },
} as const;

/**
 * Pro-only pages (study planner, challenges): students on the free plan whose free trial has ended
 * see an upgrade card instead. Premium students, students in their trial and staff see the page.
 * The backend enforces the same rule on its APIs.
 */
export function ProGate({ feature, children }: { feature: keyof typeof FEATURES; children: React.ReactNode }) {
  const [allowed, setAllowed] = useState(() => hasFullAccess());

  useEffect(() => {
    const refresh = () => setAllowed(hasFullAccess());
    window.addEventListener('user_profile_updated', refresh);
    window.addEventListener('storage', refresh);
    return () => {
      window.removeEventListener('user_profile_updated', refresh);
      window.removeEventListener('storage', refresh);
    };
  }, []);

  if (allowed) return <>{children}</>;
  const f = FEATURES[feature];
  return (
    <StudentLayout pageTitle={f.title}>
      <ProFeatureLock feature={f.feature} description={f.description} />
    </StudentLayout>
  );
}
