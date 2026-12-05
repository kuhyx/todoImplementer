/**
 * Keep every free-model request under a 32K-token window (kuhy, 2026-11-29, T2631).
 *
 * OmniRoute caps the `free-best` combo's input at its smallest member, and some free models take 32K tokens.
 * pi compacts only between prompts, so one long turn grows past that (measured: 12 of 42 pi turns peaked over
 * 32K, the largest at 70K). Two cuts, both in code and with no model call:
 *
 * - `clip`: one tool result keeps its head and tail, `TOOL_CHARS` in all; the model reruns with grep, head or
 *   sed -n for a part it still needs.
 * - `fit`: before each request, while the messages exceed the budget, the oldest tool results are emptied, then
 *   the oldest long assistant texts and tool-call arguments are cut. The first message (the task) and the last
 *   `KEEP_TAIL` messages are left alone; a tail still too big has its results clipped harder. Still over, the
 *   oldest whole messages after the task go (T2670).
 *
 * No imports: `tests/runner/test_t2631_free_fits_32k.py` loads this file with node.
 */

export const CHARS_PER_TOKEN = 3; // under every tokenizer's average for code and English, so estimates run high
export const TOOL_CHARS = 12_000;
export const KEEP_TAIL = 4;
export const DROPPED = "[output dropped to keep the request inside the free model's 32K window; rerun it if needed]";
const CUT = "[cut to fit the free model's 32K window]";
export const gone = (n: number): string =>
	`[${n} earlier messages of this session were dropped to keep the request inside the free model's 32K window; ` +
	"check the worktree (git status, git diff) for what was done]";

type Block = { type?: string; text?: string; arguments?: Record<string, unknown>; [k: string]: unknown };
export type Message = { role?: string; content?: string | Block[]; [k: string]: unknown };

export function clip(text: string, limit = TOOL_CHARS): string {
	if (text.length <= limit) return text;
	const half = Math.floor(limit / 2);
	const cut = text.length - 2 * half;
	return `${text.slice(0, half)}\n[... ${cut} characters cut to fit the free model's 32K window: rerun with grep, head or sed -n for that part ...]\n${text.slice(-half)}`;
}

export function size(messages: Message[]): number {
	return messages.reduce((sum, m) => sum + JSON.stringify(m).length, 0);
}

function texts(m: Message): Block[] {
	return Array.isArray(m.content) ? m.content.filter((b) => b && b.type === "text") : [];
}

function emptyResult(m: Message): boolean {
	if (m.role !== "toolResult") return false;
	const before = JSON.stringify(m.content).length;
	m.content = [{ type: "text", text: DROPPED }];
	return JSON.stringify(m.content).length < before;
}

function cutAssistant(m: Message, limit: number): boolean {
	if (m.role !== "assistant" || !Array.isArray(m.content)) return false;
	let changed = false;
	for (const b of m.content) {
		if (b.type === "text" && typeof b.text === "string" && b.text.length > limit) {
			b.text = `${b.text.slice(0, limit)} ${CUT}`;
			changed = true;
		} else if (b.type === "thinking") {
			b.thinking = "";
			changed = true;
		} else if (b.type === "toolCall" && b.arguments) {
			for (const [k, v] of Object.entries(b.arguments)) {
				if (typeof v === "string" && v.length > limit) {
					b.arguments[k] = `${v.slice(0, limit)} ${CUT}`;
					changed = true;
				}
			}
		}
	}
	return changed;
}

/** Return the messages cut down to `budget` characters (a copy; the session keeps the full ones). */
export function fit(messages: Message[], budget: number): Message[] {
	const out: Message[] = JSON.parse(JSON.stringify(messages));
	let total = size(out);
	if (total <= budget) return out;
	const end = Math.max(1, out.length - KEEP_TAIL);
	const passes: ((m: Message) => boolean)[] = [emptyResult, (m) => cutAssistant(m, 400)];
	for (const pass of passes) {
		for (let i = 1; i < end && total > budget; i++) {
			const before = JSON.stringify(out[i]).length;
			if (pass(out[i])) total += JSON.stringify(out[i]).length - before;
		}
	}
	total = clipTail(out, end, total, budget, TOOL_CHARS / 4);
	if (total > budget) {
		dropOldest(out, end, total - budget);
		total = clipTail(out, Math.max(1, out.length - KEEP_TAIL), size(out), budget, 500);
	}
	return out;
}

/** Clip the tail's tool results harder, halving down to `floor` characters, while over the budget. */
function clipTail(out: Message[], end: number, total: number, budget: number, floor: number): number {
	for (let limit = TOOL_CHARS / 2; total > budget && limit >= floor; limit = Math.floor(limit / 2)) {
		for (let i = end; i < out.length; i++) {
			if (out[i].role !== "toolResult") continue;
			for (const b of texts(out[i])) b.text = clip(String(b.text ?? ""), limit);
		}
		total = size(out);
	}
	return total;
}

/**
 * Drop the oldest whole messages after the task (T2670): a resumed session of 300+ messages stays far over the
 * window with every old result emptied (a0aa663f-2: 209K characters left of a 67K budget), and pi's compaction,
 * itself a request over the window, never ran. A tool result never loses its call: the cut ends before a
 * message that is not a tool result. One note says what went.
 */
function dropOldest(out: Message[], end: number, over: number): void {
	let k = 1;
	let freed = 0;
	const room = over + gone(out.length).length + 100; // the note takes its own room
	while (k < end && freed < room) freed += JSON.stringify(out[k++]).length;
	while (k < end && out[k].role === "toolResult") k++;
	while (k > 1 && k < out.length && out[k].role === "toolResult") k--;
	if (k <= 1) return;
	const note = { role: "user", content: [{ type: "text", text: gone(k - 1) }], timestamp: out[k - 1].timestamp ?? 0 };
	out.splice(1, k - 1, note);
}

/** Return the character budget of the messages: the window less the answer, the tools and the system prompt. */
export function budget(windowTokens: number, answerTokens: number, systemPrompt: string): number {
	const tools = 1_500; // pi's four tools and run_job, as JSON schemas
	return Math.max(8_000, (windowTokens - answerTokens - tools) * CHARS_PER_TOKEN - systemPrompt.length);
}
