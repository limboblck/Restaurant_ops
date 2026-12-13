import assert from "node:assert/strict";
import test from "node:test";
import { nextReconnectDelay, shouldReconnectKitchenSocket } from "../src/websocketReconnect.ts";

test("reconnect delay applies bounded jitter and caps exponential backoff", () => {
  assert.equal(nextReconnectDelay(1000, () => 0), 800);
  assert.equal(nextReconnectDelay(1000, () => 1), 1200);
  assert.equal(nextReconnectDelay(15_000, () => 1), 15_000);
});

test("permanent and normal close codes do not reconnect", () => {
  for (const code of [1000, 4401, 4403, 4404]) {
    assert.equal(shouldReconnectKitchenSocket(code), false);
  }
  assert.equal(shouldReconnectKitchenSocket(1006), true);
  assert.equal(shouldReconnectKitchenSocket(1012), true);
});
