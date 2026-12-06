import { timingSafeEqual } from 'node:crypto';

const DEFAULT_ALLOWED_ORIGINS = [
  'https://seifbassem.com',
  'https://www.seifbassem.com',
];

function constantTimeEquals(a: string, b: string): boolean {
  const bufA = Buffer.from(a, 'utf8');
  const bufB = Buffer.from(b, 'utf8');
  if (bufA.length !== bufB.length) {
    return false;
  }
  return timingSafeEqual(bufA, bufB);
}

/**
 * Verify that the request arrived through Cloudflare by checking X-Origin-Secret.
 * Only enforced when ORIGIN_SECRET is configured (zero-downtime safe).
 */
export function verifyOriginSecret(request: Request): boolean {
  const expectedSecret = process.env.ORIGIN_SECRET;
  if (!expectedSecret) {
    return true;
  }

  const providedSecret = request.headers.get('x-origin-secret');
  if (!providedSecret) {
    return false;
  }

  return constantTimeEquals(providedSecret.trim(), expectedSecret.trim());
}

/**
 * Verify browser Origin header against allowed site origins when running on Cloud Run.
 * Prevents third-party websites from piggybacking on /api/ask.
 */
export function verifyAllowedOrigin(request: Request): boolean {
  // Skip strict Origin check during local development
  if (!process.env.K_SERVICE) {
    return true;
  }

  const origin = request.headers.get('origin');
  if (!origin) {
    // Browser POST fetch requests always send Origin; reject missing Origin on /api/ask in prod
    return false;
  }

  const configured = process.env.ALLOWED_ORIGINS
    ? process.env.ALLOWED_ORIGINS.split(',').map((o) => o.trim()).filter(Boolean)
    : DEFAULT_ALLOWED_ORIGINS;

  return configured.includes(origin);
}
