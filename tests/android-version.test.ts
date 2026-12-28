import test from "node:test";
import assert from "node:assert/strict";
import { requiredUpgrade } from "../src/lib/android-version";

test("only Beta 1 through 3 require an Android update", () => {
  const mobile = "Mozilla/5.0 (Linux; Android 12; wv)";
  for (const n of [1, 2, 3])
    assert.equal(
      requiredUpgrade(mobile + " DayBitesAndroid/1.0.0-beta" + n),
      n,
    );
  for (const ua of [
    null,
    mobile,
    "iPhone",
    "DayBitesAndroid/1.0.0-beta4",
    "DayBitesAndroid/1.0.0-beta12",
    "DayBitesAndroid/1.1.0-beta1",
  ])
    assert.equal(requiredUpgrade(ua), null);
});
