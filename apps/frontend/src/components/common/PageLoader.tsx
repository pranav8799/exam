import React, { useEffect, useState } from 'react';
import './PageLoader.css';

/**
 * PageLoader — branded, animated loader for whole-page and whole-section loads
 * (route chunks, sign-in verification, account checks).
 *
 * Usage:
 *   <PageLoader />                                     — full screen, generic messages
 *   <PageLoader messages={['Verifying your session']} /> — custom status lines (cycled, holds on the last)
 *   <PageLoader variant="section" label="Loading section" /> — fills a content area, no wordmark
 *
 * For small inline waits (buttons, table rows) keep using <Spinner />.
 *
 * Loaders often hand off to one another (boot screen → route chunk → auth check → account check).
 * To keep that one continuous animation instead of a series of blinks, the ring's rotation phase
 * is derived from the page clock, and the fade-in is skipped when another loader was just on screen.
 */

const ORBIT_MS = 1200;
const MESSAGE_MS = 1700;
const DEFAULT_MESSAGES = ['Loading', 'Getting things ready', 'Almost there'];

// When the last loader left the screen; a loader mounting right after it skips the fade-in.
let lastHiddenAt = 0;

interface PageLoaderProps {
  /** Status lines shown one after another; the last one stays. */
  messages?: string[];
  /** Single status line (shorthand for messages={[label]}). */
  label?: string;
  /** 'screen' fills the viewport; 'section' fills a content area under the app header. */
  variant?: 'screen' | 'section';
}

export function PageLoader({ messages, label, variant = 'screen' }: PageLoaderProps) {
  const lines = messages && messages.length ? messages : label ? [label] : DEFAULT_MESSAGES;
  const [index, setIndex] = useState(0);
  const [instant] = useState(
    () =>
      typeof document !== 'undefined' &&
      (!!document.getElementById('boot-loader') || performance.now() - lastHiddenAt < 600),
  );
  const [phase] = useState(() => `-${Math.round(performance.now() % ORBIT_MS)}ms`);

  useEffect(() => {
    setIndex(0);
    if (lines.length < 2) return;
    const id = window.setInterval(() => {
      setIndex((i) => {
        if (i >= lines.length - 1) {
          window.clearInterval(id);
          return i;
        }
        return i + 1;
      });
    }, MESSAGE_MS);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lines.join('|')]);

  useEffect(() => () => {
    lastHiddenAt = performance.now();
  }, []);

  const current = lines[Math.min(index, lines.length - 1)];
  const isScreen = variant === 'screen';

  return (
    <div
      className={`pl-root ${isScreen ? 'pl-root--screen' : 'pl-root--section'}${instant ? ' pl-instant' : ''}`}
      role="status"
      aria-live="polite"
      aria-busy="true"
      style={{ ['--pl-phase' as string]: phase } as React.CSSProperties}
    >
      <div className="pl-emblem" aria-hidden="true">
        <span className="pl-halo" />
        <span className="pl-orbit pl-orbit--outer" />
        <span className="pl-orbit pl-orbit--inner" />
        <span className="pl-tile">
          <img className="pl-logo" src="/logo.jpeg" alt="" draggable={false} />
        </span>
      </div>

      {isScreen && (
        <div className="pl-wordmark" aria-hidden="true">
          <span>Exam</span>
          <span className="pl-wordmark-accent">Planner</span>
        </div>
      )}

      <div className="pl-message" key={current}>
        {current}
        <span className="pl-dots" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
      </div>

      <div className="pl-track" aria-hidden="true">
        <span className="pl-bar" />
      </div>
    </div>
  );
}
