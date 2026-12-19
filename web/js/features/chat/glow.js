// features/chat/glow.js — how brightly the 💬 area chat button glows: by the age of the
// newest message in the user's room (index.js keeps that time; chat.css draws the tiers
// on .fab[data-fab="chat"][data-chat-glow]).

const MINUTE_MS = 60 * 1000;
const HOUR_MS = 60 * MINUTE_MS;

// Inclusive upper bounds on the newest message's age, brightest first.
export const GLOW_TIERS = [
  { tier: 'intense', maxAgeMs: 10 * MINUTE_MS },
  { tier: 'medium', maxAgeMs: 3 * HOUR_MS },
  { tier: 'faint', maxAgeMs: 24 * HOUR_MS },
];

/** latestAt (ms) or null → 'intense' | 'medium' | 'faint' | null (older than a day, or none). */
export function glowTier(latestAt, now) {
  if (latestAt === null || latestAt === undefined || !isFinite(latestAt)) return null;
  const age = Math.max(0, now - latestAt); // a message "from the future" (clock skew) is just new
  for (let i = 0; i < GLOW_TIERS.length; i++) {
    if (age <= GLOW_TIERS[i].maxAgeMs) return GLOW_TIERS[i].tier;
  }
  return null;
}
