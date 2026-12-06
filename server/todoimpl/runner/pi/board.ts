/**
 * The board's pi extension (runner/piturn.py, T2624): what a Claude board turn has and pi lacks.
 *
 * - `run_job`: the peer MCP server's tool (DOCS-peer.md, "Jobs"), through the same Python client: the board
 *   runs the build as its own unit, ends this turn at its next boundary and resumes the session with the result.
 * - the turn's Bash deny rules (`--disallowedTools Bash(<prefix>...)`): a matching command is blocked.
 * - no shell call deletes a cache every repo shares or sets a git identity (`guard.ts`, T2673, T2675).
 * - the board's Bash cap: no shell call runs longer than `$TODOIMPL_PI_BASH_CAP` seconds.
 * - the 32K fit (`fit.ts`, T2631): each tool result is clipped and each request cut to the window
 *   (`$TODOIMPL_PI_WINDOW` tokens, `$TODOIMPL_PI_ANSWER` of them kept for the answer).
 *
 * Inputs come by env from piturn.py: TODOIMPL_PI_PEER (JSON {command, args, env} of the peer server, absent:
 * no run_job), TODOIMPL_PI_DENY (JSON list of {p, w} command prefixes), TODOIMPL_PI_BASH_CAP (seconds).
 */

import { execFile } from "node:child_process";
import { Type } from "typebox";
import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";
import { budget, clip, fit, type Message } from "./fit.ts";
import { refusal } from "./guard.ts";

function json<T>(name: string, fallback: T): T {
	try {
		const raw = process.env[name];
		return raw ? (JSON.parse(raw) as T) : fallback;
	} catch {
		return fallback;
	}
}

const SPLIT = /&&|\|\||;|\||\n|\$\(|`/;
const RUN_JOB = [
	"import sys",
	"from todoimpl_mcp.peer_client import Peer, PeerError",
	"try:",
	"    print(Peer().run_job(sys.argv[1], sys.argv[2])['message'])",
	"except PeerError as exc:",
	"    print(exc)",
].join("\n");

type Rule = { p: string; w: boolean }; // w: a whole first word (`Bash(sleep:*)`), else a raw prefix (`Bash(tail --pid*)`)

export function denied(command: string, rules: Rule[]): string | undefined {
	for (const part of command.split(SPLIT)) {
		const words = part.trim().replace(/^(?:\w+=\S*\s+)*/, ""); // `FOO=1 sleep 5` is a sleep too
		const hit = rules.find((r) => (r.w ? words === r.p || words.startsWith(`${r.p} `) : words.startsWith(r.p)));
		if (hit !== undefined) return hit.p;
	}
	return undefined;
}

export default function (pi: ExtensionAPI) {
	const rules = json<Rule[]>("TODOIMPL_PI_DENY", []);
	const cap = Number(process.env.TODOIMPL_PI_BASH_CAP || "0");
	const peer = json<{ command: string; args: string[]; env: Record<string, string> } | null>("TODOIMPL_PI_PEER", null);

	pi.on("tool_call", async (event) => {
		if (event.toolName !== "bash") return undefined;
		const input = event.input as { command?: string; timeout?: number };
		const refused = refusal(String(input.command ?? ""));
		if (refused !== undefined) return { block: true, reason: refused };
		const hit = denied(String(input.command ?? ""), rules);
		if (hit !== undefined) {
			const why = peer ? " Builds, tests and deploys go through the run_job tool." : "";
			return { block: true, reason: `the board does not allow \`${hit.trim()}\` here.${why}` };
		}
		if (cap > 0 && (input.timeout === undefined || input.timeout > cap)) input.timeout = cap;
		return undefined;
	});

	const window = Number(process.env.TODOIMPL_PI_WINDOW || "0");
	const answer = Number(process.env.TODOIMPL_PI_ANSWER || "0");
	if (window > 0) {
		pi.on("tool_result", async (event) => {
			const content = (event.content ?? []) as { type?: string; text?: string }[];
			if (!content.some((b) => b.type === "text" && clip(String(b.text ?? "")) !== b.text)) return undefined;
			return { content: content.map((b) => (b.type === "text" ? { ...b, text: clip(String(b.text ?? "")) } : b)) };
		});
		pi.on("context", async (event, ctx) => {
			const messages = event.messages as unknown as Message[];
			const room = budget(window, answer, ctx.getSystemPrompt());
			return { messages: fit(messages, room) as unknown as typeof event.messages };
		});
	}

	if (!peer) return;
	pi.registerTool({
		name: "run_job",
		label: "run_job",
		description:
			"Run a build, test suite, deploy or APK build as a job outside this session: bash -lc in the " +
			"worktree. This turn ends and you are resumed with its exit code and last 40 lines. Never wait.",
		parameters: Type.Object({
			command: Type.String({ description: "the shell command" }),
			name: Type.Optional(Type.String({ description: "a short name for the job" })),
		}),
		async execute(_id, params) {
			const text = await new Promise<string>((resolve) => {
				execFile(
					peer.command,
					["-c", RUN_JOB, params.command, params.name ?? ""],
					{ env: { ...process.env, ...peer.env }, timeout: 30_000 },
					(error, stdout, stderr) => resolve(error ? `run_job failed: ${stderr || error.message}` : stdout.trim()),
				);
			});
			return { content: [{ type: "text", text }], details: {} };
		},
	});
}
