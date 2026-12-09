export class HttpError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export function setting(name: string): string | undefined {
  const value = process.env[name];
  return typeof value === 'string' && value.trim() ? value.trim() : undefined;
}

export function required(name: string): string {
  const value = setting(name);
  if (!value)
    throw new HttpError(
      503,
      'This service is temporarily unavailable. Please try again later.',
    );
  return value;
}

// UPSTASH_REDIS_REST_URL / _TOKEN are optional: with them the rate limiter is shared (Upstash Redis), without them
// each server process keeps its own counters (see rateLimit in security.ts), which is right for one VPS.
const commonKeys = [
  'SUPABASE_URL',
  'SUPABASE_PUBLISHABLE_KEY',
  'SUPABASE_SERVICE_ROLE_KEY',
  'R2_ACCOUNT_ID',
  'R2_ACCESS_KEY_ID',
  'R2_SECRET_ACCESS_KEY',
  'R2_BUCKET',
  'APP_ORIGIN',
  'CRON_SECRET',
];

export function missingKeys() {
  return commonKeys.filter((k) => !setting(k));
}

// Live only when every core service is connected. Until then the page keeps its local simulation.
export function isLive() {
  return missingKeys().length === 0;
}

export function configuredProviders() {
  const base = commonKeys.every((k) => !!setting(k));
  return {
    // Stripe needs only its secret key: the server asks Stripe whether each checkout was paid.
    // STRIPE_WEBHOOK_SECRET is optional and adds refunds and disputes.
    stripe: base && !!setting('STRIPE_SECRET_KEY'),
    razorpay:
      base &&
      [
        'RAZORPAY_KEY_ID',
        'RAZORPAY_KEY_SECRET',
        'RAZORPAY_WEBHOOK_SECRET',
      ].every((k) => !!setting(k)),
  };
}

export function origin() {
  return new URL(required('APP_ORIGIN')).origin;
}
