import type { ChatTransport } from "@superset/chat/client";
import type { UserContent } from "@superset/chat/protocol";

type Transport = Pick<ChatTransport, "getQueue"> & {
	respondToUsageLimit(
		input: Parameters<ChatTransport["respondToUsageLimit"]>[0],
	): Promise<unknown>;
	closeSession(
		input: Parameters<ChatTransport["closeSession"]>[0],
	): Promise<unknown>;
};

export async function closeChatForAccountSwitch({
	transport,
	sessionId,
	setAccount,
	resume = false,
}: {
	transport: Transport;
	sessionId: string;
	setAccount: () => Promise<unknown>;
	resume?: boolean;
}): Promise<UserContent[][]> {
	await transport.respondToUsageLimit({
		sessionId,
		commandId: crypto.randomUUID(),
		action: "cancel_resume_at_reset",
	});
	const { prompts } = await transport.getQueue({ sessionId });
	await setAccount();
	await transport.closeSession({ sessionId });
	// Older hosts send no fullContent, only the visible parts.
	const queued = prompts.map((prompt) => prompt.fullContent ?? prompt.content);
	return resume ? [[{ type: "text", text: "Continue a tarefa interrompida pelo limite da conta, a partir do estado atual. Confira os resultados já obtidos antes de repetir qualquer operação." }], ...queued] : queued;
}
