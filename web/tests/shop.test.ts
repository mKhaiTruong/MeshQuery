import assert from "node:assert/strict";
import { test } from "node:test";
import { adMoney, claimRow, money, moneyRange, rowOf, summaryOf, type ShopPage } from "../lib/shop";

const line = (spend: number, low: number | null, high: number) => ({ name: "A", channel: "shopee", spend, claimed: 9e6, low, high });
const page = (over: Partial<ShopPage>): ShopPage => ({ level: "campaign", spend: 0, claimed: 0, low: 0, high: 0, missing: [], lines: [], others: [], claims: [], ...over });

test("a line loses, earns or is left open by the margin", () => {
  assert.deepEqual([rowOf(line(1e6, 3e6, 3e6), 0.3).state, rowOf(line(1e6, 3e6, 3e6), 0.3).least.toFixed(0)], ["losing", "100000"]);
  assert.equal(rowOf(line(1e6, 4e6, 4e6), 0.3).state, "earning");
  assert.equal(rowOf(line(1e6, 2e6, 4e6), 0.3).state, "unsure");
  assert.equal(rowOf(line(1e6, null, 4e6), 0.3).state, "unsure"); // no lower end: never "earning"
  assert.equal(rowOf(line(0, 0, 0), 0.3).state, "idle");
});

test("orders that do not know campaigns can prove a loss, never a profit", () => {
  const claims = [{ name: "xấu", channel: "shopee", spend: 1e6, claimed: 1e6 }, { name: "tốt?", channel: "shopee", spend: 1e6, claimed: 50e6 }];
  const found = summaryOf(page({ level: "total", spend: 2e6, high: 80e6, claims }), 0.3);
  assert.deepEqual([found.rows.map((row) => row.name), found.rest.map((row) => row.state), Math.round(found.least)], [["xấu"], ["unsure"], 700000]);
  assert.equal(claimRow(claims[1], 0.9).state, "unsure");
});

test("the whole shop earning less than the ads cost counts more than the campaigns one by one", () => {
  const found = summaryOf(page({ level: "total", spend: 10e6, high: 2e6, claims: [{ name: "a", channel: "x", spend: 10e6, claimed: 90e6 }] }), 0.5);
  assert.equal(found.least, 9e6);
  assert.match(found.why, /mọi đơn/);
});

test("money reads the way people say it", () => {
  assert.deepEqual([money(45_712_345), money(1_250_000_000), moneyRange(3e6, 3e6), moneyRange(0, 2e9), moneyRange(5.02e9, 5.1e9), moneyRange(9e8, 1.2e9)], ["45,7 triệu", "1,25 tỉ", "3 triệu", "0 – 2 tỉ", "5,02 – 5,1 tỉ", "900 triệu – 1,2 tỉ"]);
});

test("the headline never calls the whole shop's sales the ads' money", () => {
  const lines = [line(1e6, 3e6, 3e6), line(1e6, 1e6, 2e6)];
  assert.deepEqual(adMoney(page({ low: 8e6, high: 8e6, lines })), [4e6, 5e6]); // 8 tr sold, 3 tr of it without ads
  assert.deepEqual(adMoney(page({ lines: [...lines, line(1e6, null, 1e6)] })), [null, 6e6]); // one lower end unknown: no lower end
  assert.equal(adMoney(page({ level: "total", low: 7e6, high: 8e6 })), null);
});
