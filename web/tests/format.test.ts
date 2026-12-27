import assert from "node:assert/strict";
import { test } from "node:test";
import { withoutIds } from "../lib/format";

test("the id goes away for the Manager, but not from a campaign that reads like a sum", () => {
  const rows = [["tt_1", "TikTok Awareness"], ["c0", "Tổng"], ["a", "Sale"], ["b", "Sale"]].map(([campaign_id, campaign_name]) => ({ campaign_id, campaign_name }));
  const text = "- TikTok Awareness (tt_1): 5\n- Tổng (c0): 6\n- Sale (a): 7";
  const got = withoutIds({ summary_text: text, rows } as unknown as Parameters<typeof withoutIds>[0]).summary_text;
  assert.equal(got, "- TikTok Awareness: 5\n- Tổng (c0): 6\n- Sale (a): 7");
});
