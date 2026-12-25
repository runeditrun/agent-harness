// What the owner lets run: 'stopped' (Stop), 'paused' (nothing new starts, and what is at work finishes) or 'running'. Anything
// else the Business says is no answer, and never a yes.
export function ownerState(handover) {
 const { stopped, starts_paused: pause } = handover ?? {}, paused = pause !== null && typeof pause === 'object';
 if (stopped === true) return 'stopped';
 if (paused && (stopped === null || stopped === false)) return 'paused';
 if (stopped === false) return 'running';
 throw Error('Business returned an invalid handover.');
}
