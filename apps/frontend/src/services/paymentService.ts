import { guardedFetch } from '../utils/apiGuard';

/* Cashfree payments: start a checkout for a plan and confirm it when the student comes back. */

const BASE = '/api/v1/payments/cashfree';
const SDK_URL = 'https://sdk.cashfree.com/js/v3/cashfree.js';

export interface PaymentsConfig {
  enabled: boolean;
  environment: 'sandbox' | 'production';
}

export interface PaymentOrder {
  order_id: string;
  status: 'CREATED' | 'PAID' | 'FAILED';
  amount: string;
  currency: string;
  subscription_id: number | null;
  payment_session_id?: string;
  environment?: 'sandbox' | 'production';
}

/** A message for the student, from the API's error detail. */
export class PaymentRequestError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function headers(): Record<string, string> {
  const token = localStorage.getItem('access_token');
  return { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) };
}

async function parse<T>(res: Response): Promise<T> {
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new PaymentRequestError(body?.detail || 'Something went wrong. Please try again.', res.status);
  return body as T;
}

export async function fetchPaymentsConfig(): Promise<PaymentsConfig> {
  return parse(await guardedFetch(`${BASE}/config`, { headers: headers() }));
}

export async function createPaymentOrder(planCode: string, phone?: string): Promise<PaymentOrder> {
  return parse(
    await guardedFetch(`${BASE}/orders`, {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify({ plan_code: planCode, ...(phone ? { phone } : {}) }),
    }),
  );
}

/** Asks the backend to check the order with Cashfree; it activates Pro once Cashfree says paid. */
export async function confirmPaymentOrder(orderId: string): Promise<PaymentOrder> {
  return parse(await guardedFetch(`${BASE}/orders/${encodeURIComponent(orderId)}`, { headers: headers() }));
}

let sdkPromise: Promise<any> | null = null;

/** Loads Cashfree's official checkout script once. */
function loadCashfreeSdk(): Promise<any> {
  if ((window as any).Cashfree) return Promise.resolve((window as any).Cashfree);
  if (!sdkPromise) {
    sdkPromise = new Promise((resolve, reject) => {
      const s = document.createElement('script');
      s.src = SDK_URL;
      s.async = true;
      s.onload = () => ((window as any).Cashfree ? resolve((window as any).Cashfree) : reject(new Error('Cashfree checkout did not load.')));
      s.onerror = () => {
        sdkPromise = null;
        reject(new Error('Could not load Cashfree checkout. Check your connection and try again.'));
      };
      document.head.appendChild(s);
    });
  }
  return sdkPromise;
}

/** Opens Cashfree's checkout in this tab; Cashfree sends the student back to /billing?order_id=... */
export async function openCashfreeCheckout(paymentSessionId: string, environment: 'sandbox' | 'production'): Promise<void> {
  const Cashfree = await loadCashfreeSdk();
  const cashfree = Cashfree({ mode: environment === 'production' ? 'production' : 'sandbox' });
  await cashfree.checkout({ paymentSessionId, redirectTarget: '_self' });
}
