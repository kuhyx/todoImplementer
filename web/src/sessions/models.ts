/** The new-session picker's models: any family id's short label and the board's model choices (server modelfeed). */
import type { ModelChoice } from "@/sessions/schemas";

import { MODELS } from "@/sessions/schemas";

const FAMILY_ID = /^claude-(fable|haiku|opus|sonnet)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$/u;

/** A model id as its short label ("claude-opus-5-6" is "Opus 5.6", as the server's modelpick.label); any other id stays as it is. */
export function modelLabel(id: string): string {
  const found = FAMILY_ID.exec(id);
  if (found === null) return id;
  const [, family = "", major = "", minor] = found;
  const version = minor === undefined ? major : `${major}.${minor}`;
  return `${family.charAt(0).toUpperCase()}${family.slice(1)} ${version}`;
}

/** The board's model choices (any card's `model` picker, the same list on every card), else the built-in MODELS. */
export function boardModels(tasks: readonly { actions: readonly { choices?: readonly ModelChoice[] | undefined; id: string }[] }[]): readonly ModelChoice[] {
  for (const task of tasks) {
    const found = task.actions.find((action) => action.id === "model")?.choices;
    if (found !== undefined && found.length > 0) return found;
  }
  return MODELS;
}
