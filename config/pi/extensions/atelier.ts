/**
 * Tells `atelier-hook` each command of the session. It keeps the ones of a session with an assignment.
 */

import { spawn } from "node:child_process";
import { homedir } from "node:os";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export default function (pi: ExtensionAPI) {
	pi.on("tool_result", async (event, ctx) => {
		if (event.toolName !== "bash") return;
		const payload = JSON.stringify({
			session: ctx.sessionManager.getSessionId(),
			cwd: ctx.cwd,
			toolName: event.toolName,
			input: event.input,
			text: event.content.map((part) => ("text" in part ? part.text : "")).join("\n"),
			structuredContent: event.structuredContent,
		});
		await new Promise<void>((done) => {
			const hook = spawn(`${homedir()}/.local/bin/atelier-hook`, ["pi"], { stdio: ["pipe", "ignore", "ignore"] });
			hook.on("error", () => done());
			hook.on("close", () => done());
			hook.stdin.on("error", () => {});
			hook.stdin.end(payload);
		});
	});
}
