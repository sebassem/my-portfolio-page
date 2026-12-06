import type { APIRoute } from 'astro';
import { getCloudRunIdToken } from '../../utils/cloudRunAuth';
import { verifyOriginSecret } from '../../utils/requestSecurity';

export const GET: APIRoute = async ({ request }) => {
  if (!verifyOriginSecret(request)) {
    return new Response(JSON.stringify({ status: 'error', message: 'Forbidden' }), {
      status: 403,
      headers: { 'Content-Type': 'application/json' }
    });
  }

  const AI_API_URL = process.env.AI_API_URL;
  
  if (!AI_API_URL) {
    return new Response(JSON.stringify({ status: 'error', message: 'AI API URL not configured' }), {
      status: 500,
      headers: { 'Content-Type': 'application/json' }
    });
  }

  try {
    const headers: Record<string, string> = {};
    const idToken = await getCloudRunIdToken(AI_API_URL);
    if (idToken) {
      headers['Authorization'] = `Bearer ${idToken}`;
    }

    // Call the backend root endpoint to warm it up
    const response = await fetch(`${AI_API_URL}/`, { headers });
    const data = await response.json();
    
    return new Response(JSON.stringify(data), {
      status: response.status,
      headers: { 'Content-Type': 'application/json' }
    });
  } catch (error) {
    return new Response(JSON.stringify({ status: 'error', message: 'Warmup failed' }), {
      status: 500,
      headers: { 'Content-Type': 'application/json' }
    });
  }
};
