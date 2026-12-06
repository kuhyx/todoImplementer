/**
 * A pi turn never deletes a cache every repo on the machine shares (T2673): `hooks/cache_guard.py` for Claude
 * turns holds the same pattern and reason (a test keeps them equal).
 */

export const SHARED_CACHE = new RegExp(
	String.raw`(?:^|[\s;&|(])rm\s[^;&|]*(?:~|\$HOME|\$\{HOME\}|/home/[^/\s]+)/` +
		String.raw`(?:\.pub-cache|\.cache/flutter|\.cache/pip|\.gradle|\.m2|\.npm|\.cargo|\.fvm|fvm|\.local/share/pnpm)` +
		String.raw`(?=[/\s'"]|$)|\bpub\s+cache\s+clean\b`,
);

export const REASON =
	"Refused: this deletes a cache that every repo on kuhy's machine shares (pub, Flutter, Gradle, Maven, " +
	"npm, cargo, pip, pnpm, fvm), and other builds read it right now. Delete only paths inside your worktree " +
	"(build/, .dart_tool/, node_modules/). If the shared cache itself is broken, say so in your answer and " +
	"name the path; for a clean fetch of your own, point the tool at a cache in the worktree " +
	"(e.g. PUB_CACHE=$PWD/.pub-cache, GRADLE_USER_HOME=$PWD/.gradle-home).";

export function sharedCache(command: string): boolean {
	return SHARED_CACHE.test(command);
}
