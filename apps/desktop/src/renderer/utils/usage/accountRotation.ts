import type { UsageAccount } from "renderer/hooks/host-service/useHostUsageQuota";

type Agent = "claude" | "codex";
const blocked = new Map<string, number>();
const switching = new Set<string>();

function key(host: string, account: UsageAccount): string {
	return `${host}:${account.agent}:${account.quotaIdentity ?? account.email?.toLowerCase() ?? account.accountKey}`;
}

export function blockLimitedAccount(host: string, account: UsageAccount, resetsAtMs?: number, now = Date.now()): void {
	for (const [id, until] of blocked) if (until <= now) blocked.delete(id);
	if (blocked.size >= 128) blocked.delete(blocked.keys().next().value!);
	blocked.set(key(host, account), resetsAtMs && resetsAtMs > now ? resetsAtMs : now + 15 * 60_000);
}

export function nextUsageAccount({ accounts, current, agent, host, model, now = Date.now() }: {
	accounts: UsageAccount[];
	current: UsageAccount;
	agent: Agent;
	host: string;
	model?: string;
	now?: number;
}): UsageAccount | undefined {
	const currentKey = key(host, current);
	const score = (account: UsageAccount) => {
		const windows = account.windows.filter((window) => {
			const scope = `${window.id} ${window.label}`.toLowerCase();
			if (/overage|extra/.test(scope)) return false;
			if (/opus/.test(scope)) return !model || /opus/i.test(model);
			if (/sonnet/.test(scope)) return !model || /sonnet/i.test(model);
			return true;
		});
		if (windows.length === 0 || windows.some((w) => !Number.isFinite(w.usedPercent))) return Infinity;
		return Math.max(...windows.map((w) => w.usedPercent));
	};
	return accounts.filter((account) =>
		account.agent === agent && account.credentialKind === "subscription" &&
		account.status === "ok" && key(host, account) !== currentKey &&
		Number.isFinite(new Date(account.fetchedAt).getTime()) && now - new Date(account.fetchedAt).getTime() <= 15 * 60_000 &&
		!(current.email && account.email?.toLowerCase() === current.email.toLowerCase()) &&
		!(current.quotaIdentity && account.quotaIdentity === current.quotaIdentity) &&
		(blocked.get(key(host, account)) ?? 0) <= now && score(account) < 100,
	).sort((a, b) => score(a) - score(b))[0];
}

export async function runAccountRotation(host: string, agent: Agent, run: () => Promise<unknown>): Promise<boolean> {
	const id = `${host}:${agent}`;
	if (switching.has(id)) return false;
	switching.add(id);
	try {
		if (typeof navigator !== "undefined" && navigator.locks) {
			return await navigator.locks.request(`peixoto-account:${id}`, { ifAvailable: true }, async (lock) => lock ? (await run()) !== false : false);
		}
		return (await run()) !== false;
	}
	finally { switching.delete(id); }
}
