const MAX_RECONNECT_DELAY_MS = 15_000;

export function nextReconnectDelay(currentDelay: number, random = Math.random): number {
  const jitter = 0.8 + random() * 0.4;
  return Math.round(Math.min(currentDelay * jitter, MAX_RECONNECT_DELAY_MS));
}

export function shouldReconnectKitchenSocket(closeCode: number): boolean {
  return ![1000, 4401, 4403, 4404].includes(closeCode);
}
