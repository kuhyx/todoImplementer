/// Method notes of the usage numbers. Python: `tokens_api/captions.py`.
library;

/// How the numbers of `tools_loops` are made.
const String kToolsLoops =
    'Loops: the same transcript repeating an identical tool call (same '
    "name and input, so the same sig) more than twice; cost = the copies' "
    'context creation + carry. A deliberate re-run (a test after each fix) '
    'counts too.';

/// How the numbers of `anomalies_tokens` are made.
const String kAnomaliesTokens =
    'Spikes: days spending more than 2x the median of the 7 days before '
    r'(days without spend count as $0; a $0 median flags nothing). '
    'Expensive: sessions (main transcript + subagents, inside the filters) '
    r'over the `over` query parameter (default $20). Categories: calls by '
    'family -- polling (sleep / until / while / watch / Monitor), '
    'lint-test (pytest, vitest, eslint, ruff, pre-commit, ... lint / test '
    '/ check), vcs (git *) -- with their context cost (creation + carry). '
    'Loops: the same transcript repeating an identical tool call (same '
    "name and input, so the same sig) more than twice; cost = the copies' "
    'context creation + carry. A deliberate re-run (a test after each fix) '
    'counts too.';

/// How the numbers of `carry` are made.
const String kCarry =
    "Carry cost = creation (the chunk's tokens x the cache-write price of "
    'the call that first sends it) + its tokens x every later API call of '
    'the same session until a compaction x the cache-read price. It is the '
    "share of later calls' cache-read bill the chunk caused, so it is part "
    'of the spend, not added to it. Token counts are estimates (4 '
    'chars/token; images ~2.6k each).';

/// How the numbers of `context_growth` are made.
const String kContextGrowth =
    "Context = the call's whole prompt (input + cache write + cache read "
    'tokens), re-sent on every call. Percentiles are nearest-rank over '
    'every call in range. Growth curves: the 10 keys (sessions or '
    'subagents) with the most spend, context by call index, three per '
    'chart (curves longer than 120 calls are sampled every n-th call, n '
    'shared within a chart, plus the last call). Crossings: keys with a '
    r"call over 250k; '$ over 300k' is the whole cost of those calls. "
    "Handoffs: Write calls to a path containing 'handoff', prompts "
    'mentioning one (usually picking it up) and hook marks naming one; '
    'handoffs written outside a tool call are missed.';

/// How the numbers of `efficiency_notes` are made.
const String kEfficiencyNotes =
    'USD per completed todo note: lifetime spend of sessions linked to '
    'notes done or abandoned that week / notes done that week. Links come '
    'from note_claim.sh, todo-images prompts, a fuzzy first-prompt match '
    'and handoff chains (token_audit). The date range picks weeks by done '
    'date; cwd, model and scope do not apply.';

/// How the numbers of `efficiency_captions` are made.
const Map<String, String> kEfficiencyCaptions = {
  'done':
      "USD per DONE session: a week's spend on status-tagged sessions / "
      'those ending on DONE:. Weakness: DONE is self-reported, and one '
      'session can finish several tasks or half of one; untagged sessions '
      'are left out.',
  'commits':
      "USD per surviving commit: a week's spend / its Claude commits still "
      'standing 14 days later (not reverted, >=50% of added lines still '
      'blamed to them). Weakness: commit size varies wildly and younger '
      'commits are pending.',
  'estimate':
      'USD per estimated size unit: spend of sessions the task-size '
      'estimator sized / its pre-work est_calls. Noisy (estimator '
      'precision ~0.7).',
  'notes':
      'USD per completed todo note: lifetime spend of sessions linked to '
      'notes done or abandoned that week / notes done that week. Links '
      'come from note_claim.sh, todo-images prompts, a fuzzy first-prompt '
      'match and handoff chains (token_audit). The date range picks weeks '
      'by done date; cwd, model and scope do not apply.',
};

/// How the numbers of `errors` are made.
const String kErrors =
    'API errors as the transcript logged them (rate_limit covers both the '
    "per-minute rate limit and the plan's session/usage limit; the detail "
    'says which). Interrupts = turns the user stopped. Tool error rate = '
    'failing calls / all calls of that tool or kind in the filter; a '
    'non-zero exit code counts as an error even when it was expected (grep '
    'with no match, a red test run).';

/// How the numbers of `estimator` are made.
const String kEstimator =
    "Estimate = the task-size hook's est_calls from the first prompt; "
    "actual = the session's API calls under the filters (subagents' calls "
    'count toward their parent session). A miss is actual > 2x the '
    'estimate (over) or < 0.5x (under); within 2x is the hit rate; a 0 '
    'estimate has no ratio and counts as over. The estimator was tuned on '
    'main-thread calls only, so scope=main is the like-for-like reading; a '
    'date range that cuts a session counts only its calls inside the '
    'range, and estimates whose session has no calls in range are left '
    'out. Gate misses: sessions that reached the context gate anyway, by '
    'why the estimator did not stop them (predicted-fits is its real '
    'error).';

/// How the numbers of `hooks` are made.
const String kHooks =
    'Per hook (hookName + script). fires = hook_run events; runtime = '
    'their summed duration as the harness reported it (hooks without a '
    'duration count as 0, so the mean can read low). Injected = '
    'hook_context + hook_run tokens with their creation + carry cost '
    r'(estimated 4 chars/token). retry $ = the API calls a block or Stop '
    'bounce forced. Context and errors logged without a script name form '
    'their own row.';

/// How the numbers of `hooks_budget` are made.
const String kHooksBudget =
    'Last run of the hook budget gate (hook_budget.py, re-run when '
    'settings.json changes or weekly): each configured hook timed once on '
    "a synthetic input against its event's budget. A snapshot, not "
    'history: the date, cwd, model and scope filters do not apply. '
    'Commands are cut at ~40 characters by the gate itself.';

/// How the numbers of `latency` are made.
const String kLatency =
    'Model latency = time from the previous transcript record to the '
    "reply's first record (about time to first token plus harness "
    'overhead; calls with no previous record are left out). Tool time = '
    'tool result time - tool call time, so it includes waiting on a '
    "permission prompt. Think time = the gap from a reply's last API call "
    'to the next user prompt of the same main session; it includes idle '
    'breaks. Percentiles are nearest-rank.';

/// How the numbers of `output` are made.
const String kOutput =
    'Output tokens are exact (billed usage); the thinking / text / '
    'tool-call split is an estimate: text and tool-call blocks by length '
    '(4 chars per token), the billed rest is thinking (its text is not in '
    r"the transcript). Output $ = output tokens x the model's list output "
    'price; share = that / all spend in range. Longest replies: the 1000 '
    'calls with most output.';

/// How the numbers of `prefix` are made.
const String kPrefix =
    'Standing prefix = context loaded on every API call. Per-surface '
    'tokens replay the stored size history (git + prune runs) of the '
    "always-loaded files, bytes/4; the audit estimate is token_audit's "
    r'standing_tokens_est (all surfaces, from disk). $/day = tokens x API '
    'calls/day (calls in the range under every filter / range days) x the '
    'cache-read price; it assumes every call, subagents included, carries '
    'the whole prefix. Skill/agent descriptions and repo CLAUDE.md files '
    'are not in the per-surface view: their history is whole-file bytes, '
    'or only loads in one repo. Sizes and snapshots are global: '
    'cwd/model/scope do not narrow them.';

/// How the numbers of `prompt_cost` are made.
const String kPromptCost =
    "USD per user prompt = the main thread's spend until the next prompt "
    '(usd_own) plus the subagents it spawned (usd_sub); scope main shows '
    'usd_own, sub shows usd_sub (only prompts that spawned subagents), all '
    'shows both. A prompt is in when its session has any API call matching '
    'cwd/model/scope -- its cost is not split by model, so a model filter '
    'picks prompts, not dollars. Compaction and hook bounces count toward '
    'the prompt they happened under.';

/// How the numbers of `prompt_habits` are made.
const String kPromptHabits =
    "Length = characters of the session's opening prompt (its first typed "
    'prompt that is not a /slash command; whitespace collapsed). The store '
    "keeps only the first 120 characters of a prompt, so '120 (truncated)' "
    'means 120 or longer. Session cost = its calls inside the filters. '
    "Prefixes count typed prompts starting with the tag ('override' in any "
    r'case); session $ = the cost of the sessions that used it. Started '
    'from ~ = sessions whose working directory was the home directory.';

/// How the numbers of `session_stats` are made.
const String kSessionStats =
    'A session = one main transcript plus its subagents (as far as the '
    'scope filter keeps them). Call position: the n-th API call of its own '
    'transcript (a subagent counts from 1), numbered before the filters, '
    'so a model filter does not renumber. Prompts = typed user turns. '
    'Concurrent = most sessions with a call in the same 10-minute window '
    'that day.';

/// How the numbers of `spend_more` are made.
const String kSpendMore =
    'Spend = the API-call cost inside the filters. Cumulative: running '
    'total within each month (the last three months in range). Heatmap: '
    'local weekday x hour of each call. 5-hour blocks: the ccusage rule -- '
    r"a block starts at its first call's hour and lasts 5 hours; $/hour is "
    "over the time between its first and last call. The plan's real window "
    'is account-wide, so a cwd/model/scope filter shows only that slice of '
    'each block. Rate limits: API errors named rate_limit (or another '
    '*limit*).';

/// How the numbers of `subagents` are made.
const String kSubagents =
    "Leverage = tokens returned to the parent (the Agent call's result, "
    'estimated at 4 chars/token) / tokens the subagent spent (input + '
    'cache read + cache write + output over its calls). 0.01 means 100 '
    'tokens read per token handed back: that is the point of a search '
    "agent (the reading stays out of the parent's context); a high value "
    "means a big answer that lands in the parent's context anyway. USD and "
    "calls are the agent's calls inside the filters; wall / active time is "
    "the whole agent's. The return lookup, worktree spawns and "
    "routing-hook counts are the parent's calls, so they ignore the model "
    "and scope filters (the parent's model differs); worktree rows list "
    'only spawns whose agent is inside the filters.';

/// How the numbers of `token_classes` are made.
const String kTokenClasses =
    "Tokens per class from each call's usage; dollars = tokens x "
    "token_audit's list price for the call's model (5m write = 1.25x "
    "input, 1h = 2x; writes with no 1h/5m split are 'unsplit' and priced "
    'as 5m). Hit ratio = cache read / (cache read + cache write + input). '
    'Waste = a cache write whose key made no further call within 1 h (the '
    "longest TTL), so its prefix was never re-read; writes in the range's "
    'last hour are pending, not waste; a floor, since 5m writes re-used '
    'after 5-60 min are not counted. Cold start = a call with no cache '
    'read but a cache write (its whole cost). Compaction cost is an '
    'estimate: the summary call is not in the transcript, so it is '
    'preTokens x cache-read price + postTokens x output price.';

/// How the numbers of `tools` are made.
const String kTools =
    'Error rate = calls whose result was an error / calls. Result p50 / '
    'p95 = the median and 95th-percentile result size in tokens (estimated '
    'at 4 chars/token). rejected = the user said no, denied = a permission '
    'rule, hook = a hook blocked it. Time-cap kills: calls marked '
    "time_cap, and the time-cap hook's log (events: killed_* / denied / "
    'unmatched); the log has no cwd, model or scope, so it shows only when '
    'those filters are off. Loops: the same transcript repeating an '
    'identical tool call (same name and input, so the same sig) more than '
    "twice; cost = the copies' context creation + carry. A deliberate "
    're-run (a test after each fix) counts too.';

/// How the numbers of `export` are made.
const String kExport =
    'Raw rows under the filters, newest first: API calls (turns), tool '
    'calls (calls, with creation/carry cost) and context marks (hooks, '
    'attachments, compactions, API errors). Use Show all, then CSV / Copy '
    'as JSON, or the API with t.<table>.limit=0.';
