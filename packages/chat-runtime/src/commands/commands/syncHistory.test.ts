import { expect, test } from "bun:test";
import { randomUUID } from "node:crypto";
import { emptySnapshot, reduceMany } from "@superset/chat/core";
import { FakeHarness } from "../../harness/fake";
import { createTestRuntime } from "../../testing/testRuntime";
import { journalEnvelopes, waitFor } from "../../testing/testUtils";

test("external history is idempotent, visible after closure, and never prompts the agent", async () => {
	let prompts = 0;
	class Recording extends FakeHarness {
		override prompt(content: Parameters<FakeHarness["prompt"]>[0]) {
			prompts++;
			return super.prompt(content);
		}
	}
	const runtime = createTestRuntime({
		harnesses: new Map([
			[
				"fake",
				() =>
					new Recording({
						start: [{ kind: "session", session: { status: "idle" } }],
						turns: [],
					}),
			],
		]),
	});
	try {
		const made = runtime.commands.createSession({
			commandId: randomUUID(),
			scopeId: "one",
			cwd: "/tmp",
			harness: "fake",
		});
		await waitFor(
			() => runtime.live.get(made.sessionId)?.state.status === "idle",
		);
		const input = {
			commandId: randomUUID(),
			scopeId: "one",
			sessionId: made.sessionId,
			messages: [
				{
					id: "sync:source-1",
					role: "user" as const,
					text: "Decisão antiga",
					at: 1,
				},
			],
		};
		expect(runtime.commands.syncHistory(input)).toEqual({ added: 1 });
		expect(
			runtime.commands.syncHistory({ ...input, commandId: randomUUID() }),
		).toEqual({ added: 0 });
		expect(() =>
			runtime.commands.syncHistory({
				...input,
				commandId: randomUUID(),
				messages: [
					{ id: "sync:source-1", role: "user", at: 1, text: "reescrita" },
				],
			}),
		).toThrow("identity changed");
		expect(() =>
			runtime.commands.syncHistory({
				...input,
				scopeId: "other",
				commandId: randomUUID(),
			}),
		).toThrow("workspace");
		await runtime.commands.closeSession({ sessionId: made.sessionId });
		expect(
			runtime.commands.syncHistory({
				...input,
				commandId: randomUUID(),
				messages: [
					{
						id: "sync:source-2",
						role: "assistant",
						text: "Resposta externa",
						at: 2,
					},
				],
			}),
		).toEqual({ added: 1 });
		const snapshot = reduceMany(
			emptySnapshot(),
			journalEnvelopes(runtime, made.sessionId),
		);
		expect(snapshot.items.has("sync:source-1")).toBe(true);
		expect(snapshot.items.has("sync:source-2")).toBe(true);
		expect(prompts).toBe(0);
	} finally {
		await runtime.dispose();
	}
});
