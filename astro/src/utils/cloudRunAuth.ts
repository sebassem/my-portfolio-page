/**
 * Google Cloud Run Service-to-Service OIDC Authentication
 *
 * When running on Cloud Run (detected via K_SERVICE), fetches and caches a
 * short-lived Google OIDC ID token from the metadata server so portfolio-web
 * can securely invoke the private IAM-protected portfolio-api service.
 *
 * When running on Azure Container Apps or locally (K_SERVICE unset), returns
 * null cleanly so existing Azure deployments remain 100% unaffected.
 */

interface CachedToken {
  token: string;
  expiresAt: number;
}

// Cache tokens for 50 minutes (Google metadata ID tokens expire after 60 minutes)
const TOKEN_CACHE_TTL_MS = 50 * 60 * 1000;
const tokenCache = new Map<string, CachedToken>();

function getAudienceFromUrl(apiUrl: string): string {
  try {
    return new URL(apiUrl).origin;
  } catch {
    return apiUrl.replace(/\/+$/, '');
  }
}

export async function getCloudRunIdToken(apiUrl: string): Promise<string | null> {
  // Only fetch GCP metadata tokens when running inside Cloud Run
  if (!process.env.K_SERVICE) {
    return null;
  }

  const audience = getAudienceFromUrl(apiUrl);
  if (!audience.startsWith('https://')) {
    return null;
  }

  const cached = tokenCache.get(audience);
  if (cached && Date.now() < cached.expiresAt) {
    return cached.token;
  }

  const metadataUrl =
    `http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity` +
    `?audience=${encodeURIComponent(audience)}`;

  const response = await fetch(metadataUrl, {
    headers: { 'Metadata-Flavor': 'Google' },
  });

  if (!response.ok) {
    throw new Error(`Failed to fetch Cloud Run ID token: HTTP ${response.status}`);
  }

  const token = (await response.text()).trim();
  tokenCache.set(audience, {
    token,
    expiresAt: Date.now() + TOKEN_CACHE_TTL_MS,
  });

  return token;
}
