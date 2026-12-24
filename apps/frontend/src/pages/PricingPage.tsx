import React, { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { StudentLayout } from '../components/student/StudentLayout';
import {
  Zap,
  Check,
  Star,
  CheckCircle2,
  Lock,
  Loader2,
  AlertCircle,
  CreditCard,
} from 'lucide-react';
import {
  fetchPaymentsConfig,
  createPaymentOrder,
  confirmPaymentOrder,
  openCashfreeCheckout,
  PaymentRequestError,
  type PaymentsConfig,
} from '../services/paymentService';
import { fetchCurrentUser } from '../services/authService';
import { planLevel, storedUser } from '../utils/access';

/** The signed-in student's plan, from the stored profile (refreshed from /auth/me when the app loads). */
function currentPlan(): { level: number; endsAt: string | null } {
  const u: any = storedUser();
  return { level: planLevel(u), endsAt: u?.subscription_ends_at || null };
}

/** Plan 1 or Plan 2, from the plan's metadata (set by the super admin). */
function levelOf(plan: any): number {
  const level = Number(plan?.metadata_json?.level);
  return level === 1 || level === 2 ? level : 2;
}

const isYearly = (plan: any) => ['ANNUAL', 'YEARLY'].includes(String(plan.billing_interval).toUpperCase());

/** What each plan includes: only features the app actually has. */
const PLAN_FEATURES: Record<number, string[]> = {
  1: [
    'Unlimited PYQ Simulation: every uploaded paper',
    'Unlimited Analyse & Practice PYQs',
    'Full analytics and an AI-written summary after every test',
    'Study Planner with daily and weekly targets',
    'Challenges with friends',
  ],
  2: [
    'Everything in Plan 1',
    'Daily Current Affairs: news, Prelims facts, Mains analysis and one-liners',
    'Current affairs linked to the PYQs they connect to',
  ],
};

export function PricingPage() {
  const [billingCycle, setBillingCycle] = useState<'annual' | 'monthly'>('annual');
  const [searchParams, setSearchParams] = useSearchParams();
  // Bumped after a payment so the plan is re-read from the refreshed profile
  const [profileVersion, setProfileVersion] = useState(0);
  const { level: myLevel, endsAt } = React.useMemo(() => currentPlan(), [profileVersion]);
  const endsLabel = endsAt ? new Date(endsAt).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : null;
  const [plans, setPlans] = useState<any[]>([]);
  const [loadingPlans, setLoadingPlans] = useState(true);
  useEffect(() => {
    import('../services/premiumService').then(m => {
      m.fetchPublicPlans()
        .then(data => {
          setPlans(data);
          // Open on the plan chosen on the pricing page (?plan=CODE), else the tab that has a paid plan
          const wanted = data.find((pl: any) => pl.plan_code === searchParams.get('plan'));
          const hasAnnual = data.some((pl: any) => ['ANNUAL', 'YEARLY'].includes(String(pl.billing_interval).toUpperCase()));
          if (wanted) setBillingCycle(String(wanted.billing_interval).toUpperCase() === 'MONTHLY' ? 'monthly' : 'annual');
          else if (!hasAnnual && data.length) setBillingCycle('monthly');
        })
        .catch(err => console.error(err))
        .finally(() => setLoadingPlans(false));
    });
  }, []);

  // ── Online payment (Cashfree) ──
  const [payConfig, setPayConfig] = useState<PaymentsConfig | null>(null);
  const [busyPlan, setBusyPlan] = useState<string | null>(null);
  const [phoneFor, setPhoneFor] = useState<string | null>(null); // plan waiting for a mobile number
  const [phone, setPhone] = useState('');
  const [payError, setPayError] = useState<{ plan: string; message: string } | null>(null);
  const [orderState, setOrderState] = useState<{ status: 'checking' | 'PAID' | 'CREATED' | 'FAILED' | 'error'; message?: string; orderId: string } | null>(null);

  useEffect(() => {
    fetchPaymentsConfig().then(setPayConfig).catch(() => setPayConfig({ enabled: false, environment: 'sandbox' }));
  }, []);

  const checkOrder = async (orderId: string) => {
    setOrderState({ status: 'checking', orderId });
    try {
      const order = await confirmPaymentOrder(orderId);
      setOrderState({ status: order.status, orderId });
      if (order.status === 'PAID') {
        await fetchCurrentUser().catch(() => null);
        setProfileVersion((v) => v + 1);
      }
    } catch (err) {
      setOrderState({ status: 'error', orderId, message: err instanceof Error ? err.message : 'Could not check the payment.' });
    }
  };

  // Back from Cashfree: /billing?order_id=...
  useEffect(() => {
    const orderId = searchParams.get('order_id');
    if (orderId) checkOrder(orderId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const subscribe = async (planCode: string, withPhone?: string) => {
    setPayError(null);
    setBusyPlan(planCode);
    try {
      const order = await createPaymentOrder(planCode, withPhone);
      if (!order.payment_session_id) throw new Error('The payment gateway did not start a checkout.');
      await openCashfreeCheckout(order.payment_session_id, order.environment || payConfig?.environment || 'sandbox');
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not start the payment.';
      if (err instanceof PaymentRequestError && err.status === 400 && /mobile/i.test(message)) {
        setPhoneFor(planCode); // ask for the number, then try again
        if (withPhone) setPayError({ plan: planCode, message });
      } else {
        setPayError({ plan: planCode, message });
      }
      setBusyPlan(null);
    }
  };

  const dismissOrder = () => {
    setOrderState(null);
    const next = new URLSearchParams(searchParams);
    next.delete('order_id');
    setSearchParams(next, { replace: true });
  };

  // Yearly saving against paying monthly for a year, best across the plans
  const yearlySaving = React.useMemo(() => {
    let best = 0;
    for (const y of plans.filter(isYearly)) {
      const m = plans.find((p) => String(p.billing_interval).toUpperCase() === 'MONTHLY' && levelOf(p) === levelOf(y));
      if (m && m.price_cents > 0) best = Math.max(best, Math.round((1 - y.price_cents / (m.price_cents * 12)) * 100));
    }
    return best;
  }, [plans]);

  return (
    <StudentLayout pageTitle="Plans">
      {/* Header Banner */}
      <section style={{
        marginBottom: 36, padding: '40px 32px', borderRadius: 'var(--radius)',
        backgroundColor: 'var(--bg-card)', border: '1px solid var(--border-default)',
        boxShadow: 'var(--shadow-color-base)',
        backgroundImage: 'linear-gradient(135deg, rgba(91,92,235,0.08) 0%, rgba(var(--primary-red-rgb), 0.06) 50%, rgba(219,39,119,0.06) 100%)',
        textAlign: 'center', position: 'relative', overflow: 'hidden'
      }}>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '6px 16px', backgroundColor: 'var(--accent-bg)', borderRadius: 'var(--radius)', marginBottom: 16, border: '1px solid var(--accent-border)' }}>
          <Zap size={16} color="var(--accent-primary)" />
          <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--accent-primary)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
            Elevate Your Exam Preparation
          </span>
        </div>
        <h1 style={{ fontSize: 36, fontWeight: 800, color: 'var(--text-primary)', margin: '0 0 12px 0', letterSpacing: '-0.02em' }}>
          Choose your ExamPlanner plan
        </h1>
        <p style={{ fontSize: 16, color: 'var(--text-muted)', margin: '0 auto', maxWidth: 600, lineHeight: 1.6 }}>
          Plan 1 gives you unlimited PYQ practice, analytics, the study planner and challenges. Plan 2 adds daily current affairs.
        </p>

        {/* Billing Toggle */}
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8, marginTop: 28, padding: 6, backgroundColor: 'var(--bg-subtle)', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)' }}>
          <button
            onClick={() => setBillingCycle('monthly')}
            style={{
              padding: '8px 20px', borderRadius: 'var(--radius)', border: 'none',
              backgroundColor: billingCycle === 'monthly' ? 'var(--bg-card)' : 'transparent',
              color: billingCycle === 'monthly' ? 'var(--text-primary)' : 'var(--text-muted)',
              fontSize: 14, fontWeight: 600, cursor: 'pointer', transition: 'all 0.2s',
              boxShadow: billingCycle === 'monthly' ? '0 2px 8px rgba(0,0,0,0.08)' : 'none'
            }}
          >
            Monthly Billing
          </button>
          <button
            onClick={() => setBillingCycle('annual')}
            style={{
              padding: '8px 20px', borderRadius: 'var(--radius)', border: 'none',
              backgroundColor: billingCycle === 'annual' ? 'var(--accent-primary)' : 'transparent',
              color: billingCycle === 'annual' ? 'var(--bg-card)' : 'var(--text-muted)',
              fontSize: 14, fontWeight: 700, cursor: 'pointer', transition: 'all 0.2s',
              display: 'flex', alignItems: 'center', gap: 8,
              boxShadow: billingCycle === 'annual' ? '0 4px 12px var(--shadow-color-accent)' : 'none'
            }}
          >
            <span>Yearly</span>
            {yearlySaving > 0 && (
              <span style={{ fontSize: 11, padding: '2px 8px', borderRadius: 'var(--radius)', backgroundColor: billingCycle === 'annual' ? 'rgba(255,255,255,0.25)' : 'var(--accent-bg)', color: billingCycle === 'annual' ? '#FFF' : 'var(--accent-primary)', fontWeight: 800 }}>
                SAVE UP TO {yearlySaving}%
              </span>
            )}
          </button>
        </div>
      </section>

      {orderState && (
        <div
          role={orderState.status === 'error' || orderState.status === 'FAILED' ? 'alert' : 'status'}
          style={{
            maxWidth: 960, margin: '0 auto 24px', padding: '14px 18px', borderRadius: 'var(--radius)', fontSize: 14, lineHeight: 1.5,
            display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
            ...(orderState.status === 'PAID'
              ? { backgroundColor: '#ECFDF5', border: '1px solid #A7F3D0', color: '#047857' }
              : orderState.status === 'FAILED' || orderState.status === 'error'
                ? { backgroundColor: '#FEF2F2', border: '1px solid #FECACA', color: '#B91C1C' }
                : { backgroundColor: 'var(--bg-subtle)', border: '1px solid var(--border-default)', color: 'var(--text-secondary)' }),
          }}
        >
          {orderState.status === 'checking' && <><Loader2 size={16} className="animate-spin" /> Confirming your payment with Cashfree…</>}
          {orderState.status === 'PAID' && <><CheckCircle2 size={16} /> <b>Payment received.</b> Your plan's features are unlocked.</>}
          {orderState.status === 'CREATED' && (
            <>
              <AlertCircle size={16} /> Your payment isn't confirmed yet. If you completed it, check again in a minute.
              <button type="button" onClick={() => checkOrder(orderState.orderId)} style={{ marginLeft: 'auto', padding: '6px 12px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)', background: 'var(--bg-card)', color: 'var(--text-primary)', fontWeight: 600, cursor: 'pointer' }}>Check again</button>
            </>
          )}
          {orderState.status === 'FAILED' && <><AlertCircle size={16} /> The payment didn't go through and you weren't charged. You can try again below.</>}
          {orderState.status === 'error' && <><AlertCircle size={16} /> {orderState.message}</>}
          {orderState.status !== 'checking' && (
            <button type="button" onClick={dismissOrder} aria-label="Dismiss" style={{ marginLeft: orderState.status === 'CREATED' ? 0 : 'auto', background: 'none', border: 'none', color: 'inherit', fontSize: 18, cursor: 'pointer', lineHeight: 1 }}>×</button>
          )}
        </div>
      )}

      {/* Pricing Cards Grid */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 290px), 1fr))', gap: 24, maxWidth: 1080, margin: '0 auto 40px auto' }}>

        {/* Free Plan Card */}
        <div style={{
          backgroundColor: 'var(--bg-card)', padding: 32, borderRadius: 'var(--radius)',
          border: '1px solid var(--border-default)', boxShadow: 'var(--shadow-color-base)',
          display: 'flex', flexDirection: 'column', justifyContent: 'space-between'
        }}>
          <div>
            <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 12 }}>
              Free
            </div>
            <div style={{ fontSize: 36, fontWeight: 800, color: 'var(--text-primary)', marginBottom: 6 }}>
              ₹0
            </div>
            <p style={{ fontSize: 14, color: 'var(--text-muted)', margin: '0 0 24px 0' }}>
              Try ExamPlanner with free questions. They're one-time and don't reset.
            </p>

            <div style={{ borderTop: '1px solid var(--border-default)', paddingTop: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
              {[
                '100 PYQ Simulation questions',
                '25 Analyse & Practice questions',
                'Analytics while your free questions last',
                'Score, answers and explanations after every test',
                'Mistake Notebook and bookmarks',
              ].map((t) => (
                <div key={t} style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: 'var(--text-secondary)' }}>
                  <Check size={18} color="var(--success-primary)" style={{ flexShrink: 0 }} />
                  <span>{t}</span>
                </div>
              ))}
              {['Study Planner and Challenges', 'Current Affairs'].map((t) => (
                <div key={t} style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: 'var(--text-muted)', opacity: 0.6 }}>
                  <Lock size={16} style={{ flexShrink: 0 }} />
                  <span>{t}</span>
                </div>
              ))}
            </div>
          </div>

          <button
            disabled
            style={{
              marginTop: 32, padding: '14px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)',
              backgroundColor: 'var(--bg-subtle)', color: 'var(--text-muted)', fontSize: 14, fontWeight: 600,
              cursor: 'not-allowed'
            }}
          >
            {myLevel > 0 ? 'Free' : 'Current plan'}
          </button>
        </div>

        {/* Dynamic Paid Plans */}
        {loadingPlans ? (
          <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-muted)' }}>Loading plans...</div>
        ) : (
          plans.filter(plan => {
            if (billingCycle === 'monthly' && plan.billing_interval.toUpperCase() !== 'MONTHLY') return false;
            if (billingCycle === 'annual' && !isYearly(plan)) return false;
            return plan.price_cents > 0;
          }).sort((a, b) => levelOf(a) - levelOf(b)).map((plan, index) => {
            const level = levelOf(plan);
            const included = myLevel >= level;
            const isMine = myLevel === level;
            const monthly = plans.find((p) => String(p.billing_interval).toUpperCase() === 'MONTHLY' && levelOf(p) === level);
            const perMonth = isYearly(plan) ? Math.round(plan.price_cents / 100 / 12) : null;
            const saving = isYearly(plan) && monthly?.price_cents ? monthly.price_cents * 12 - plan.price_cents : 0;
            return (
            <div key={plan.id} style={{
              backgroundColor: 'var(--bg-card)', padding: 32, borderRadius: 'var(--radius)',
              border: index === 0 ? '2px solid var(--accent-primary)' : '1px solid var(--border-default)', 
              boxShadow: index === 0 ? '0 16px 36px var(--shadow-color-accent)' : 'var(--shadow-color-base)',
              display: 'flex', flexDirection: 'column', justifyContent: 'space-between',
              position: 'relative', overflow: 'hidden'
            }}>
              {/* Best Value Ribbon for first dynamic plan */}
              {index === 0 && (
                <div style={{
                  position: 'absolute', top: 18, right: 18, padding: '4px 12px',
                  backgroundColor: 'var(--accent-bg)', border: '1px solid var(--accent-border)',
                  borderRadius: 'var(--radius)', display: 'flex', alignItems: 'center', gap: 6
                }}>
                  <Star size={13} fill="var(--accent-primary)" color="var(--accent-primary)" />
                  <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--accent-primary)' }}>{level === 2 ? 'EVERYTHING' : 'MOST POPULAR'}</span>
                </div>
              )}

              <div>
                <div style={{ fontSize: 13, fontWeight: 700, color: index === 0 ? 'var(--accent-primary)' : 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 12 }}>
                  {plan.name}
                </div>
                <div style={{ fontSize: 40, fontWeight: 800, color: 'var(--text-primary)', marginBottom: 4 }}>
                  {plan.currency === 'INR' ? '₹' : plan.currency}{(plan.price_cents / 100).toLocaleString('en-IN')}
                  <span style={{ fontSize: 16, fontWeight: 500, color: 'var(--text-muted)' }}>/ {isYearly(plan) ? 'year' : 'month'}</span>
                </div>
                <div style={{ fontSize: 13, color: 'var(--success-primary)', fontWeight: 600, marginBottom: 20 }}>
                  {perMonth != null
                    ? `About ₹${perMonth}/month${saving > 0 ? `, save ₹${(saving / 100).toLocaleString('en-IN')} a year` : ''}`
                    : 'Billed monthly'}
                </div>

                <div style={{ borderTop: '1px solid var(--border-default)', paddingTop: 20, display: 'flex', flexDirection: 'column', gap: 14 }}>
                  {(PLAN_FEATURES[level] || PLAN_FEATURES[2]).map((feat, idx) => (
                    <div key={idx} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, fontSize: 14, color: 'var(--text-primary)' }}>
                      <CheckCircle2 size={18} color="var(--accent-primary)" style={{ flexShrink: 0, marginTop: 2 }} />
                      <span>{feat}</span>
                    </div>
                  ))}
                </div>
              </div>

              {included ? (
                <div
                  data-testid="pro-active"
                  style={{
                    marginTop: 32, padding: '14px 16px', borderRadius: 'var(--radius)', textAlign: 'center',
                    backgroundColor: '#ECFDF5', border: '1px solid #A7F3D0', color: '#047857', fontSize: 14, fontWeight: 700,
                  }}
                >
                  <CheckCircle2 size={16} style={{ verticalAlign: '-3px', marginRight: 6 }} />
                  {isMine ? `You're on ${plan.name}${endsLabel ? ` until ${endsLabel}` : ''}` : 'Included in your plan'}
                </div>
              ) : (
              payConfig?.enabled ? (
                <div style={{ marginTop: 32 }}>
                  {phoneFor === plan.plan_code && (
                    <form
                      onSubmit={(e) => { e.preventDefault(); subscribe(plan.plan_code, phone); }}
                      style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 10 }}
                    >
                      <label htmlFor={`phone-${plan.plan_code}`} style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-secondary)' }}>
                        Mobile number for the payment receipt
                      </label>
                      <input
                        id={`phone-${plan.plan_code}`}
                        type="tel"
                        inputMode="numeric"
                        autoComplete="tel-national"
                        placeholder="10-digit mobile number"
                        value={phone}
                        onChange={(e) => setPhone(e.target.value)}
                        style={{ height: 44, padding: '0 12px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)', background: 'var(--bg-card)', color: 'var(--text-primary)', fontSize: 15 }}
                      />
                    </form>
                  )}
                  <button
                    type="button"
                    onClick={() => subscribe(plan.plan_code, phoneFor === plan.plan_code ? phone : undefined)}
                    disabled={busyPlan !== null || (phoneFor === plan.plan_code && phone.replace(/\D/g, '').length < 10)}
                    style={{
                      width: '100%', padding: '16px', borderRadius: 'var(--radius)', border: 'none',
                      backgroundColor: 'var(--accent-primary)', color: '#fff', fontSize: 15, fontWeight: 700,
                      cursor: busyPlan ? 'wait' : 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
                      opacity: busyPlan && busyPlan !== plan.plan_code ? 0.6 : 1,
                    }}
                  >
                    {busyPlan === plan.plan_code ? <Loader2 size={16} className="animate-spin" /> : <CreditCard size={16} />}
                    <span>{busyPlan === plan.plan_code ? 'Opening secure checkout…' : `${myLevel === 1 && level === 2 ? 'Upgrade' : 'Subscribe'} – ${plan.currency === 'INR' ? '₹' : plan.currency}${(plan.price_cents / 100).toLocaleString('en-IN')}`}</span>
                  </button>
                  {payError?.plan === plan.plan_code && (
                    <p role="alert" style={{ margin: '10px 0 0', fontSize: 13, color: '#B91C1C', textAlign: 'center' }}>{payError?.message}</p>
                  )}
                  <p style={{ margin: '10px 0 0', fontSize: 12.5, color: 'var(--text-muted)', textAlign: 'center', lineHeight: 1.5 }}>
                    Secure payment by Cashfree: UPI, cards, net banking and wallets.
                    {payConfig.environment === 'sandbox' && <><br /><b>Test mode:</b> no real money is charged.</>}
                  </p>
                </div>
              ) : (
              <>
              {/* Online payment is off until Cashfree keys are configured on the server */}
              <button
                type="button"
                disabled
                aria-describedby="pro-availability"
                style={{
                  marginTop: 32, padding: '16px', borderRadius: 'var(--radius)',
                  backgroundColor: 'var(--bg-subtle)', color: 'var(--text-muted)',
                  border: '1px solid var(--border-default)', fontSize: 15, fontWeight: 700,
                  cursor: 'not-allowed', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
                }}
              >
                <Lock size={16} />
                <span>Online payment coming soon</span>
              </button>
              <p id="pro-availability" style={{ margin: '10px 0 0', fontSize: 13, color: 'var(--text-muted)', textAlign: 'center', lineHeight: 1.5 }}>
                Want {plan.name} now? Write to{' '}
                <a href="mailto:support@examplanner.in" style={{ color: 'var(--accent-primary)', fontWeight: 600 }}>support@examplanner.in</a>
                {' '}and we'll activate it for you.
              </p>
              </>
              )
              )}
            </div>
            );
          })
        )}

      </div>

    </StudentLayout>
  );
}
