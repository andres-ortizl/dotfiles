export const meta = {
  name: 'slices-wave',
  description: 'Run one wave of slices: coder then reviewer per slice, up to 3 rounds, with evidence per acceptance criterion',
  whenToUse: 'From the slices skill, to run a wave of two or more independent slices of an approved plan',
  phases: [
    { title: 'Code', detail: 'coder agent per slice, proves each acceptance criterion' },
    { title: 'Review', detail: 'reviewer agent per slice, acceptance criteria first' },
  ],
}

// args: { epic, repo_path, loop_dir, wave, slices: [{ id, goal, out_of_scope, acceptance: [{id, command, expected}], touches, isolation }] }
const MAX_ROUNDS = 3

const CODER_SCHEMA = {
  type: 'object',
  properties: {
    acceptance: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          id: { type: 'string' },
          command: { type: 'string' },
          output: { type: 'string' },
          pass: { type: 'boolean' },
        },
        required: ['id', 'command', 'output', 'pass'],
      },
    },
    files_changed: { type: 'array', items: { type: 'string' } },
    red_run: {
      type: 'array',
      items: {
        type: 'object',
        properties: { test: { type: 'string' }, command: { type: 'string' }, output: { type: 'string' } },
        required: ['test', 'command', 'output'],
      },
    },
    characterization: {
      type: 'array',
      description: 'New tests that pin behaviour the slice keeps: the mutant applied to HEAD and the failing output with it.',
      items: {
        type: 'object',
        properties: { test: { type: 'string' }, mutant: { type: 'string' }, output: { type: 'string' } },
        required: ['test', 'mutant', 'output'],
      },
    },
    new_test_files: { type: 'array', items: { type: 'string' }, description: "Output of git diff --name-only --diff-filter=A <base>..<head> -- '*test*'." },
    branch: { type: 'string' },
    head: { type: 'string' },
    worktree_path: { type: 'string' },
    decisions: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          chosen: { type: 'string' },
          over: { type: 'string' },
          why: { type: 'string' },
          revert: { type: 'string' },
        },
        required: ['chosen', 'over', 'why', 'revert'],
      },
    },
    stop: {
      type: 'object',
      properties: { gate: { type: 'string' }, reason: { type: 'string' } },
      required: ['gate', 'reason'],
    },
    not_checked: { type: 'string' },
    signals: { type: 'array', items: { type: 'string' } },
  },
  required: ['acceptance', 'files_changed', 'red_run', 'characterization', 'new_test_files', 'decisions', 'not_checked', 'signals'],
}

const DECIDE_OR_STOP = `Decide reversible choices inside the slice's goal yourself: take the simplest option that meets the goal and report it in decisions. Fill stop, and leave the change unfinished, only before you add a dependency, change a public API or contract outside the slice, delete data, touch security, permissions or production infrastructure, launch a run expected to take more than 20 minutes, or when an acceptance criterion cannot be met as written.`

function reviewSchema(round) {
  const schema = REVIEW_BASE
  return round === 1 ? { ...schema, properties: { ...schema.properties, probes: { ...schema.properties.probes, minItems: 1 } } } : schema
}

const REVIEW_BASE = {
  type: 'object',
  properties: {
    acceptance: {
      type: 'array',
      items: {
        type: 'object',
        properties: { id: { type: 'string' }, pass: { type: 'boolean' }, evidence: { type: 'string' } },
        required: ['id', 'pass', 'evidence'],
      },
    },
    findings: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          n: { type: 'number' },
          severity: { type: 'string', enum: ['P0', 'P1', 'P2'] },
          title: { type: 'string' },
          location: { type: 'string' },
          problem: { type: 'string' },
          fix: { type: 'string' },
        },
        required: ['n', 'severity', 'title', 'location', 'problem', 'fix'],
      },
    },
    rules_read: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          file: { type: 'string' },
          rules: {
            type: 'array',
            items: {
              type: 'object',
              properties: { rule: { type: 'string' }, result: { type: 'string' } },
              required: ['rule', 'result'],
            },
          },
        },
        required: ['file', 'rules'],
      },
    },
    probes: {
      type: 'array',
      description: 'One per reader, guard, stored object and UI state the diff adds or changes; empty only when it changes none.',
      items: {
        type: 'object',
        properties: {
          target: { type: 'string' },
          location: { type: 'string' },
          inputs: { type: 'string', description: 'The inputs you ran: missing, garbage, truncated, another owner\'s, empty or failed state, a value from a newer writer.' },
          result: { type: 'string', description: 'What it did with them, with the command and its output.' },
        },
        required: ['target', 'location', 'inputs', 'result'],
      },
    },
    verdict: { type: 'string', enum: ['ship', 'fix'] },
    verdict_line: { type: 'string' },
    not_checked: { type: 'string' },
    signals: { type: 'array', items: { type: 'string' } },
  },
  required: ['acceptance', 'rules_read', 'findings', 'probes', 'verdict', 'verdict_line', 'not_checked', 'signals'],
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
  if (s.isolation === 'worktree' && previous && previous.worktree_path) {
    return `Work in ${previous.worktree_path}, on branch ${previous.branch}. Commit your fixes there and report the branch, the new head SHA and the worktree path.`
  }
  if (s.isolation === 'worktree') {
    return `You run in your own git worktree. Before anything else, append the output of git rev-parse --show-toplevel as one line to the file slices-children inside the directory that git -C ${args.repo_path} rev-parse --absolute-git-dir prints: the thread's settle tears down the worktrees listed there. If that write is refused, say so in your signals and go on. Commit your work on a branch named slices/${args.epic}-${s.id} and report the branch, the head SHA and the worktree path (git rev-parse --show-toplevel).`
  }
  return `Work in ${args.repo_path}, on its current branch. No other slice runs in this wave. Commit your work there and report the branch, the head SHA and the files changed.`
}

function coderPrompt(s, findings, previous, round) {
  const fix = findings
    ? `\n\nThe reviewer asked for fixes. Address each one, then re-prove every acceptance criterion:\n${JSON.stringify(findings, null, 2)}`
    : ''
  return `${sliceBlock(s)}\n\n${workspaceRule(s, previous)} ${scratchRule(s, 'coder', round)}\n\nImplement this slice. Write each new test first and run it before the code: put its command and failing output in red_run. A test that pins behaviour the slice keeps goes in characterization instead. List the new test files in new_test_files (git diff --name-only --diff-filter=A <base>..<head> -- '*test*'). Leave both lists empty only for a change with no new test, and say why in not_checked. Prove each acceptance criterion by running its command; put the real output in your report.\n\n${DECIDE_OR_STOP}${fix}`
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
      schema: CODER_SCHEMA,
      ...(s.isolation === 'worktree' && round === 1 ? { isolation: 'worktree' } : {}),
    })
    if (!coded) return { id: s.id, status: 'blocked', reason: 'coder died', rounds: round, decisions, signals }
    signals.push(...coded.signals.map(x => `[coder] ${x}`))
    decisions.push(...coded.decisions.map(d => ({ ...d, round })))
    if (coded.stop) {
      log(`${s.id}: stopped at gate "${coded.stop.gate}"`)
      return { id: s.id, status: 'stopped', gate: coded.stop.gate, reason: coded.stop.reason, rounds: round, coded, decisions, signals }
    }
    const proven = [...coded.red_run, ...coded.characterization].map(t => t.test)
    const unproven = coded.new_test_files.filter(f => !proven.some(t => t.includes(f)))
    if (unproven.length) return { id: s.id, status: 'blocked', reason: `new test files in neither red_run nor characterization: ${unproven.join(', ')}`, rounds: round, coded, decisions, signals }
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

if (!args.loop_dir) throw new Error('args.loop_dir is missing: pass the loop folder so each agent can run `slices scratch`.')

// Slices sharing one checkout cannot each commit, so a review would have no frozen SHA.
const shared = args.slices.length > 1 ? args.slices.filter(s => s.isolation !== 'worktree').map(s => s.id) : []
if (shared.length) {
  throw new Error(`A wave of ${args.slices.length} slices needs isolation: 'worktree' on every slice; missing on ${shared.join(', ')}. From a session already isolated in a worktree, run the slices one per wave instead (see the worktrees pack).`)
}

log(`epic ${args.epic}, wave ${args.wave}: ${args.slices.map(s => s.id).join(', ')}`)
const results = await pipeline(args.slices, runSlice)
return { epic: args.epic, wave: args.wave, slices: results.map((r, i) => r || { id: args.slices[i].id, status: 'blocked', reason: 'stage threw' }) }
