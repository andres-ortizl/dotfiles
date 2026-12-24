export const meta = {
  name: 'slices-wave',
  description: 'Run one wave of slices: coder then reviewer per slice, up to 3 rounds, with evidence per acceptance criterion',
  whenToUse: 'From the slices skill, to run a wave of two or more independent slices of an approved plan',
  phases: [
    { title: 'Code', detail: 'coder agent per slice, proves each acceptance criterion' },
    { title: 'Review', detail: 'reviewer agent per slice, acceptance criteria first' },
  ],
}

// args: { epic, repo_path, loop_dir, wave, schemas: { coder, reviewer }, slices: [{ id, goal, out_of_scope, acceptance: [{id, command, expected}], touches, isolation, rehearsal, base }] }
const MAX_ROUNDS = 3

const DECIDE_OR_STOP = `Decide reversible choices inside the slice's goal yourself: take the simplest option that meets the goal and report it in decisions. Fill stop, and leave the change unfinished, only before you add a dependency, change a public API or contract outside the slice, delete data, touch security, permissions or production infrastructure, launch a run expected to take more than 20 minutes, or when an acceptance criterion cannot be met as written.`

function reviewSchema(round) {
  const schema = args.schemas.reviewer
  return round === 1 ? { ...schema, properties: { ...schema.properties, probes: { ...schema.properties.probes, minItems: 1 } } } : schema
}

function sliceBlock(s) {
  const acs = s.acceptance.map(a => `  ${a.id}: \`${a.command}\` -> ${a.expected}`).join('\n')
  return [
    `Slice ${s.id} of epic "${args.epic}"`,
    `Goal: ${s.goal}`,
    `Out of scope: ${s.out_of_scope}`,
    `Touches: ${s.touches}`,
    `Acceptance:\n${acs}`,
  ].join('\n')
}

function scratchRule(s, role, round) {
  return `Run \`slices scratch ${args.loop_dir} ${s.id} --role ${role} --round ${round}\` first and write every script and scratch file in the folder it prints. Start each script with a chdir to an absolute path.`
}

function workspaceRule(s, previous) {
  const start = `Before you read or change code, run \`git switch -c slices/${args.epic}-${s.id} ${s.base}\`: the slice starts from that commit. If it fails, say why in stop.`
  if (previous && (previous.worktree_path || s.isolation !== 'worktree')) {
    return `Work in ${previous.worktree_path || args.repo_path}, on branch ${previous.branch}. Commit your fixes there and report the branch, the new head SHA and the worktree path.`
  }
  if (s.isolation === 'worktree') {
    return `You run in your own git worktree. Before anything else, append the output of git rev-parse --show-toplevel as one line to the file slices-children inside the directory that git -C ${args.repo_path} rev-parse --absolute-git-dir prints: the thread's settle tears down the worktrees listed there. If that write is refused, say so in your signals and go on. ${start} Commit your work on that branch and report the branch, the head SHA and the worktree path (git rev-parse --show-toplevel).`
  }
  return `Work in ${args.repo_path}. No other slice runs in this wave. ${start} Commit your work on that branch and report the branch, the head SHA and the files changed.`
}

function coderPrompt(s, findings, previous, round) {
  const fix = findings
    ? `\n\nThe reviewer asked for fixes. Address each one, then re-prove every acceptance criterion:\n${JSON.stringify(findings, null, 2)}`
    : ''
  return `${sliceBlock(s)}\n\n${workspaceRule(s, previous)} ${scratchRule(s, 'coder', round)}\n\nImplement this slice. Write each new test first and run it before the code: put its test file, command and failing output in red_run, with the file spelled as in new_test_files. A test that pins behaviour the slice keeps goes in characterization instead. List the new test files in new_test_files (git diff --name-only --diff-filter=A <base>..<head> -- '*test*'). Leave both lists empty only for a change with no new test, and say why in not_checked. Prove each acceptance criterion by running its command; put the real output in your report. Add one more acceptance item with id BASE: the command \`git merge-base --is-ancestor ${s.base} <your head SHA>; echo $?\`, its output, and pass true only when it prints 0.\n\n${DECIDE_OR_STOP}${fix}`
}

function reviewerPrompt(s, coded, earlierFindings, round) {
  const where = `Review branch ${coded.branch} at ${coded.head}, from ${args.repo_path}: the coder's commits to these files: ${coded.files_changed.join(', ')}.`
  // The coder's worktree holds the branch; reviewing from it avoids depending on the shared checkout's state.
  const from = coded.worktree_path ? ` Run git from ${coded.worktree_path}.` : ''
  const earlier = earlierFindings
    ? `\n\nThe findings of the earlier round:\n${JSON.stringify(earlierFindings, null, 2)}`
    : ''
  return `${sliceBlock(s)}\n\n${where}${from} ${scratchRule(s, 'reviewer', round)}\n\nThe coder's report:\n${JSON.stringify(coded, null, 2)}${earlier}\n\nCheck the repository's rules before correctness: in rules_read, list each rule file you read, with every rule in it that applies to this diff and its result (pass, or the number of your finding). Re-run each acceptance criterion command yourself before you pass it. Run each test in red_run against the parent of the slice's first commit (the new test files only, in a throwaway detached worktree) and confirm it fails; a new test that passes there is a P1 finding.`
}

async function runSlice(s) {
  const signals = []
  const decisions = []
  let findings = null
  let coded = null
  let review = null
  for (let round = 1; round <= MAX_ROUNDS; round++) {
    coded = await agent(coderPrompt(s, findings, coded, round), {
      label: `code ${s.id} r${round}`,
      phase: 'Code',
      agentType: 'coder',
      schema: args.schemas.coder,
      ...(s.isolation === 'worktree' && round === 1 ? { isolation: 'worktree' } : {}),
    })
    if (!coded) return { id: s.id, status: 'blocked', reason: 'coder died', rounds: round, decisions, signals }
    signals.push(...coded.signals.map(x => `[coder] ${x}`))
    decisions.push(...coded.decisions.map(d => ({ ...d, round })))
    if (coded.stop) {
      log(`${s.id}: stopped at gate "${coded.stop.gate}"`)
      return { id: s.id, status: 'stopped', gate: coded.stop.gate, reason: coded.stop.reason, rounds: round, coded, decisions, signals }
    }
    const based = coded.acceptance.some(a => a.id === 'BASE' && a.pass && a.output.trim() === '0' && a.command.includes(`--is-ancestor ${s.base} `))
    if (!based) return { id: s.id, status: 'blocked', reason: `no proof that base ${s.base} is an ancestor of head: the acceptance item BASE is missing or did not print 0`, rounds: round, coded, decisions, signals }
    // Checked here too: the tool that collects the report may not enforce the schema's pattern.
    const complete = (items, keys) => items.filter(t => keys.every(k => t[k] && t[k].trim()))
    const proven = new Set([...complete(coded.red_run, ['test', 'command', 'output']), ...complete(coded.characterization, ['test', 'mutant', 'output'])].map(t => t.file))
    const unproven = coded.new_test_files.filter(f => !proven.has(f))
    if (unproven.length) return { id: s.id, status: 'blocked', reason: `new test files with no complete item in red_run or characterization: ${unproven.join(', ')}`, rounds: round, coded, decisions, signals }
    if (!coded.head) return { id: s.id, status: 'blocked', reason: 'coder reported no commit to review', rounds: round, coded, decisions, signals }

    review = await agent(reviewerPrompt(s, coded, findings, round), {
      label: `review ${s.id} r${round}`,
      phase: 'Review',
      agentType: 'reviewer',
      schema: reviewSchema(round),
    })
    if (!review) return { id: s.id, status: 'blocked', reason: 'reviewer died', rounds: round, coded, decisions, signals }
    signals.push(...review.signals.map(x => `[reviewer] ${x}`))

    const acsPass = review.acceptance.length > 0 && review.acceptance.every(a => a.pass)
    if (review.verdict === 'ship' && acsPass) {
      log(`${s.id}: ship after ${round} round(s)`)
      const follow_ups = review.findings.filter(f => f.severity === 'P2')
      return { id: s.id, status: 'done', rounds: round, coded, review, follow_ups, decisions, signals }
    }
    findings = review.findings
    log(`${s.id}: round ${round} -> ${review.verdict_line}`)
  }
  return { id: s.id, status: 'blocked', reason: `no ship after ${MAX_ROUNDS} rounds`, rounds: MAX_ROUNDS, coded, review, decisions, signals }
}

// The script has no filesystem access: the caller passes skills/slices/schemas/{coder,reviewer}.json as args.schemas.
if (!args.schemas || !args.schemas.coder || !args.schemas.reviewer) throw new Error('args.schemas is missing: pass the contents of skills/slices/schemas/coder.json and reviewer.json as { coder, reviewer }.')
const unrehearsed = args.slices.filter(s => !s.rehearsal).map(s => s.id)
if (unrehearsed.length) throw new Error(`No rehearsal record for ${unrehearsed.join(', ')}: run \`slices rehearse <loop dir> <slice> --run\` and pass the record id as the slice's \`rehearsal\`.`)
const baseless = args.slices.filter(s => !s.base).map(s => s.id)
if (baseless.length) throw new Error(`No \`base\` for ${baseless.join(', ')}: pass the commit each slice starts from, the trunk head or the head of the slices it depends on.`)
if (!args.loop_dir) throw new Error('args.loop_dir is missing: pass the loop folder so each agent can run `slices scratch`.')

// Slices sharing one checkout cannot each commit, so a review would have no frozen SHA.
const shared = args.slices.length > 1 ? args.slices.filter(s => s.isolation !== 'worktree').map(s => s.id) : []
if (shared.length) {
  throw new Error(`A wave of ${args.slices.length} slices needs isolation: 'worktree' on every slice; missing on ${shared.join(', ')}. From a session already isolated in a worktree, run the slices one per wave instead (see the worktrees pack).`)
}

log(`epic ${args.epic}, wave ${args.wave}: ${args.slices.map(s => s.id).join(', ')}`)
const results = await pipeline(args.slices, runSlice)
return { epic: args.epic, wave: args.wave, slices: results.map((r, i) => r || { id: args.slices[i].id, status: 'blocked', reason: 'stage threw' }) }
