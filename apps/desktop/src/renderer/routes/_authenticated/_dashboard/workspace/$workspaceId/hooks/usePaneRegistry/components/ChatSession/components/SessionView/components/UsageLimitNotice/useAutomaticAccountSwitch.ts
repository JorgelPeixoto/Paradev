import { useEffect, useRef, useState } from "react";
import type { UsageLimit } from "@superset/chat/protocol";
import type { UsageAccount } from "renderer/hooks/host-service/useHostUsageQuota";
import { useSetDefaultUsageAccount } from "renderer/routes/_authenticated/settings/usage/hooks/useSetDefaultUsageAccount";
import { useAccountRotationStore } from "renderer/stores/account-rotation";
import { blockLimitedAccount, nextUsageAccount, runAccountRotation } from "renderer/utils/usage/accountRotation";
import type { SwitchAccount, SwitchableAgent } from "./UsageLimitNotice";

export function useAutomaticAccountSwitch({ agent, hostUrl, current, accounts, limit, onSwitch }: {
	agent?: SwitchableAgent;
	hostUrl?: string | null;
	current?: UsageAccount;
	accounts: UsageAccount[];
	limit: UsageLimit;
	onSwitch?: SwitchAccount;
}) {
	const enabled = useAccountRotationStore((state) => agent ? state.enabled[agent] : false);
	const setDefault = useSetDefaultUsageAccount(hostUrl ?? null);
	const handled = useRef<string | null>(null);
	const mounted = useRef(true);
	const [state, setState] = useState<"idle" | "switching" | "unavailable" | "failed">("idle");
	useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
	useEffect(() => {
		if (!enabled) { handled.current = null; return; }
		if (!agent || !hostUrl || !current || !onSwitch) return;
		const event = `${hostUrl}:${agent}:${current.accountKey}:${limit.hitAtMs}`;
		if (handled.current === event) return;
		blockLimitedAccount(hostUrl, current, limit.resetsAtMs);
		const next = nextUsageAccount({ accounts, current, agent, host: hostUrl, model: limit.model });
		if (!next) { setState("unavailable"); return; }
		handled.current = event;
		setState("switching");
		void runAccountRotation(hostUrl, agent, () => onSwitch(
			() => setDefault.mutateAsync({ agent, selection: next.selection }),
			{ resume: true },
		)).then((ok) => {
			if (mounted.current) setState(ok ? "idle" : "failed");
		}).catch(() => {
			if (mounted.current) setState("failed");
		});
	}, [enabled, agent, hostUrl, current, accounts, limit, onSwitch, setDefault.mutateAsync]);
	return enabled ? state : "idle";
}
