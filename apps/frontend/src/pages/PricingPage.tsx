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

/** The signed-in student's plan, from the stored profile (refreshed from /auth/me when the app loads). */
function currentPlan(): { isPro: boolean; endsAt: string | null } {
  try {
    const u = JSON.parse(localStorage.getItem('user') || '{}');
    return { isPro: u.subscription_tier === 'PREMIUM', endsAt: u.subscription_ends_at || null };
  } catch {
    return { isPro: false, endsAt: null };
  }
}

export function PricingPage() {
  const [billingCycle, setBillingCycle] = useState<'annual' | 'monthly'>('annual');
  const [searchParams, setSearchParams] = useSearchParams();
  // Bumped after a payment so the plan is re-read from the refreshed profile
  const [profileVersion, setProfileVersion] = useState(0);
  const { isPro, endsAt } = React.useMemo(() => currentPlan(), [profileVersion]);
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

  // Only features the app actually has today
  const features = [
    'Unlimited PYQ practice across every uploaded paper',
    'Full post-test analysis: subject, topic, time and answer-change insights',
    'AI-written performance summary after every test',
    'Bookmarks with full solutions and explanations',
    'Study planner with daily and weekly targets',
    'Projected rank and percentile from your test scores',
    'Unlimited friend challenges',
  ];

  return (
    <StudentLayout pageTitle="Pro Subscription">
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
          Unlock Your Full Potential with ExamPlanner Pro
        </h1>
        <p style={{ fontSize: 16, color: 'var(--text-muted)', margin: '0 auto', maxWidth: 600, lineHeight: 1.6 }}>
          Unlimited PYQ practice, full post-test analysis and an AI-written summary after every test.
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
            <span>Annual Plan</span>
            <span style={{ fontSize: 11, padding: '2px 8px', borderRadius: 'var(--radius)', backgroundColor: 'rgba(255,255,255,0.25)', color: '#FFF', fontWeight: 800 }}>
              SAVE 50%
            </span>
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
          {orderState.status === 'PAID' && <><CheckCircle2 size={16} /> <b>Payment received. Welcome to Pro!</b> All Pro features are unlocked.</>}
          {orderState.status === 'CREATED' && (
            <>
              <AlertCircle size={16} /> Your payment isn't confirmed yet. If you completed it, check again in a minute.
              <button type="button" onClick={() => checkOrder(orderState.orderId)} style={{ marginLeft: 'auto', padding: '6px 12px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)', background: 'var(--bg-card)', color: 'var(--text-primary)', fontWeight: 600, cursor: 'pointer' }}>Check again</button>
            </>
          )}
          {orderState.status === 'FAILED' && <><AlertCircle size={16} /> The payment didn't go through and you weren't charged for Pro. You can try again below.</>}
          {orderState.status === 'error' && <><AlertCircle size={16} /> {orderState.message}</>}
          {orderState.status !== 'checking' && (
            <button type="button" onClick={dismissOrder} aria-label="Dismiss" style={{ marginLeft: orderState.status === 'CREATED' ? 0 : 'auto', background: 'none', border: 'none', color: 'inherit', fontSize: 18, cursor: 'pointer', lineHeight: 1 }}>×</button>
          )}
        </div>
      )}

      {/* Pricing Cards Grid */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 28, maxWidth: 960, margin: '0 auto 40px auto' }}>

        {/* Free Plan Card */}
        <div style={{
          backgroundColor: 'var(--bg-card)', padding: 32, borderRadius: 'var(--radius)',
          border: '1px solid var(--border-default)', boxShadow: 'var(--shadow-color-base)',
          display: 'flex', flexDirection: 'column', justifyContent: 'space-between'
        }}>
          <div>
            <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 12 }}>
              Free Starter
            </div>
            <div style={{ fontSize: 36, fontWeight: 800, color: 'var(--text-primary)', marginBottom: 6 }}>
              ₹0 <span style={{ fontSize: 15, fontWeight: 500, color: 'var(--text-muted)' }}>/ forever</span>
            </div>
            <p style={{ fontSize: 14, color: 'var(--text-muted)', margin: '0 0 24px 0' }}>
              Basic access for beginners starting their prelims journey.
            </p>

            <div style={{ borderTop: '1px solid var(--border-default)', paddingTop: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: 'var(--text-secondary)' }}>
                <Check size={18} color="var(--success-primary)" />
                <span>20 questions a day across tests and practice</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: 'var(--text-secondary)' }}>
                <Check size={18} color="var(--success-primary)" />
                <span>Start any paper, full-length included</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: 'var(--text-secondary)' }}>
                <Check size={18} color="var(--success-primary)" />
                <span>Score, correct answers and explanations after every test</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: 'var(--text-muted)', opacity: 0.6 }}>
                <Lock size={16} />
                <span>Post-test analysis and AI summary</span>
              </div>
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
            {isPro ? 'Free plan' : 'Current Plan'}
          </button>
        </div>

        {/* Dynamic Paid Plans */}
        {loadingPlans ? (
          <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-muted)' }}>Loading plans...</div>
        ) : (
          plans.filter(plan => {
            if (billingCycle === 'monthly' && plan.billing_interval.toUpperCase() !== 'MONTHLY') return false;
            if (billingCycle === 'annual' && !['ANNUAL', 'YEARLY'].includes(plan.billing_interval.toUpperCase())) return false;
            return true;
          }).map((plan, index) => (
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
                  <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--accent-primary)' }}>MOST POPULAR</span>
                </div>
              )}

              <div>
                <div style={{ fontSize: 13, fontWeight: 700, color: index === 0 ? 'var(--accent-primary)' : 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 12 }}>
                  {plan.name}
                </div>
                <div style={{ fontSize: 40, fontWeight: 800, color: 'var(--text-primary)', marginBottom: 4 }}>
                  {plan.currency === 'INR' ? '₹' : plan.currency}{plan.price_cents / 100}
                  <span style={{ fontSize: 16, fontWeight: 500, color: 'var(--text-muted)' }}>/ {plan.billing_interval.toLowerCase()}</span>
                </div>
                <div style={{ fontSize: 13, color: 'var(--success-primary)', fontWeight: 600, marginBottom: 20 }}>
                  Billed {plan.billing_interval.toLowerCase()}
                </div>

                <div style={{ borderTop: '1px solid var(--border-default)', paddingTop: 20, display: 'flex', flexDirection: 'column', gap: 14 }}>
                  {features.map((feat, idx) => (
                    <div key={idx} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, fontSize: 14, color: 'var(--text-primary)' }}>
                      <CheckCircle2 size={18} color="var(--accent-primary)" style={{ flexShrink: 0, marginTop: 2 }} />
                      <span>{feat}</span>
                    </div>
                  ))}
                </div>
              </div>

              {isPro ? (
                <div
                  data-testid="pro-active"
                  style={{
                    marginTop: 32, padding: '14px 16px', borderRadius: 'var(--radius)', textAlign: 'center',
                    backgroundColor: '#ECFDF5', border: '1px solid #A7F3D0', color: '#047857', fontSize: 14, fontWeight: 700,
                  }}
                >
                  <CheckCircle2 size={16} style={{ verticalAlign: '-3px', marginRight: 6 }} />
                  You're on Pro{endsLabel ? ` until ${endsLabel}` : ''}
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
                    <span>{busyPlan === plan.plan_code ? 'Opening secure checkout…' : `Subscribe – ${plan.currency === 'INR' ? '₹' : plan.currency}${plan.price_cents / 100}`}</span>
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
          ))
        )}

      </div>

    </StudentLayout>
  );
}
