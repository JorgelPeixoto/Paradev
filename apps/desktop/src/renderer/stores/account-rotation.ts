import { create } from "zustand";
import { persist } from "zustand/middleware";
import { syncPersistedStoreAcrossWindows } from "./syncPersistedStoreAcrossWindows/syncPersistedStoreAcrossWindows";

type Agent = "claude" | "codex";

export const useAccountRotationStore = create<{
	enabled: Record<Agent, boolean>;
	setEnabled: (agent: Agent, enabled: boolean) => void;
}>()(
	persist(
		(set) => ({
			enabled: { claude: true, codex: true },
			setEnabled: (agent, enabled) =>
				set((state) => ({ enabled: { ...state.enabled, [agent]: enabled } })),
		}),
		{ name: "peixoto-account-rotation" },
	),
);

if (typeof window !== "undefined") syncPersistedStoreAcrossWindows(useAccountRotationStore);
