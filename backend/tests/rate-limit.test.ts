import assert from 'node:assert/strict';
import test from 'node:test';
import { missingKeys } from '../lib/server/config';
import { rateLimit } from '../lib/server/security';

test('without Upstash the limiter still counts, per key, in this process', async () => {
  delete process.env.UPSTASH_REDIS_REST_URL;
  delete process.env.UPSTASH_REDIS_REST_TOKEN;
  await rateLimit('t:a', 2, 60);
  await rateLimit('t:a', 2, 60);
  await assert.rejects(() => rateLimit('t:a', 2, 60), { status: 429 });
  await rateLimit('t:b', 2, 60); // another key has its own count
});

test('Upstash is no longer needed for the ads backend to count as connected', () => {
  assert.ok(!missingKeys().some((k) => k.startsWith('UPSTASH')));
});
