// A company already running on this pack line: its last session chose a next one a day away.
export const running = (next, at = Date.now()) => ({ ...next, nextWakeAt: new Date(at + 86_400_000).toISOString() });
