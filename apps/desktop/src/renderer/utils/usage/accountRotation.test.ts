import { expect, test } from "bun:test";
import type { UsageAccount } from "renderer/hooks/host-service/useHostUsageQuota";
import { blockLimitedAccount, nextUsageAccount, runAccountRotation } from "./accountRotation";

const now = Date.now();
function account(name: string, agent: "claude" | "codex" = "codex", usedPercent = 0): UsageAccount {
	return { agent, credentialKind: "subscription", accountKey: name, sourceLabel: name, email: `${name}@example.com`, plan: "Plus", status: "ok", statusDetail: null, windows: [{ id: "primary", label: "5 hours", usedPercent, resetsAt: new Date(now + 100_000) }], creditsBalance: null, extraUsage: null, selection: `/accounts/${name}`, isDefault: false, fetchedAt: new Date(now) };
}

test("rotation stays within the provider, rejects depleted and signed-out logins, and chooses the largest reserve", () => {
	const current = account("current");
	const best = account("best", "codex", 12);
	const candidates = [current, account("claude", "claude"), account("empty", "codex", 100), { ...account("signedout"), status: "signed_out" as const }, account("busy", "codex", 80), best];
	expect(nextUsageAccount({ accounts: candidates, current, agent: "codex", host: "one", now })).toBe(best);
});

test("a duplicate login, API billing, unknown quota, and stale quota are never automatic fallbacks", () => {
	const current = account("same");
	const candidates = [{ ...account("alias"), email: current.email }, { ...account("api"), credentialKind: "api_key" as const }, { ...account("unknown"), windows: [] }, { ...account("old"), fetchedAt: new Date(now - 30 * 60_000) }];
	expect(nextUsageAccount({ accounts: candidates, current, agent: "codex", host: "two", now })).toBeUndefined();
});

test("an exhausted Claude model window excludes that model but leaves another model usable", () => {
	const current = account("old", "claude");
	const next = account("next", "claude");
	next.windows.push({ id: "seven_day_opus", label: "Opus", usedPercent: 100, resetsAt: null });
	const input = { accounts: [current, next], current, agent: "claude" as const, host: "three", now };
	expect(nextUsageAccount({ ...input, model: "claude-opus" })).toBeUndefined();
	expect(nextUsageAccount({ ...input, model: "claude-sonnet" })).toBe(next);
	expect(nextUsageAccount(input)).toBeUndefined();
});

test("a rejected login cannot loop back before the provider reset even if the quota cache still says available", () => {
	const current = account("a");
	const next = account("b");
	blockLimitedAccount("four", next, now + 1000, now);
	const input = { accounts: [current, next], current, agent: "codex" as const, host: "four" };
	expect(nextUsageAccount({ ...input, now })).toBeUndefined();
	expect(nextUsageAccount({ ...input, now: now + 1001 })).toBe(next);
});

test("simultaneous automatic switches cannot overlap for the same provider and host", async () => {
	let finish!: () => void;
	const first = runAccountRotation("five", "codex", () => new Promise<void>((resolve) => { finish = resolve; }));
	expect(await runAccountRotation("five", "codex", async () => { throw new Error("overlap"); })).toBe(false);
	expect(await runAccountRotation("five", "claude", async () => true)).toBe(true);
	finish();
	expect(await first).toBe(true);
	expect(await runAccountRotation("five", "codex", async () => false)).toBe(false);
});
