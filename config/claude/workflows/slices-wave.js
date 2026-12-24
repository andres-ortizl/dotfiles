export const meta = {
  name: 'slices-wave',
  description: 'Run one wave of slices: coder then reviewer per slice, up to 3 rounds, with evidence per acceptance criterion',
  whenToUse: 'From the slices skill, to run a wave of two or more independent slices of an approved plan',
  phases: [
    { title: 'Code', detail: 'coder agent per slice, proves each acceptance criterion' },
    { title: 'Review', detail: 'reviewer agent per slice, acceptance criteria first' },
  ],
}

// args: { epic, repo_path, loop_dir, wave, slices: [{ id, isolation, rehearsal, base, old_plan? }] }
const MAX_ROUNDS = 3

// An agent hands its report to `slices submit`, which checks it; the workflow keeps only this receipt.
const RECEIPTS = {
  coder: {
    type: 'object',
    properties: {
      report: { type: 'string', description: 'The file `slices submit` stored, as it printed it.' },
      head: { type: 'string', description: 'The commit to review; empty when you stopped.' },
      branch: { type: 'string' },
      worktree_path: { type: 'string' },
      stop: { type: 'object', properties: { gate: { type: 'string' }, reason: { type: 'string' } }, required: ['gate', 'reason'] },
    },
    required: ['report', 'head', 'branch', 'worktree_path'],
  },
  reviewer: {
    type: 'object',
    properties: {
      report: { type: 'string', description: 'The file `slices submit` stored, as it printed it.' },
      verdict: { enum: ['ship', 'fix'] },
    },
    required: ['report', 'verdict'],
  },
}

function prompt(s, role, round, worktree, extra) {
  const command = `slices brief ${args.loop_dir} ${s.id} --role ${role} --round ${round} --worktree ${worktree || '<worktree>'} --base ${s.base}${extra}${s.old_plan ? ' --old-plan' : ''}`
  const steps = [
    ...(worktree ? [] : ['Run `git rev-parse --show-toplevel`: its output is <worktree>.']),
    `Run \`${command}\`.`,
    'Follow the brief it prints.',
    'Answer with the receipt of the report you handed in.',
  ]
  return [`Slice ${s.id} of epic "${args.epic}"`, `${role}, round ${round}.`, '', ...steps.map((step, i) => `${i + 1}. ${step}`)].join('\n')
}

async function runSlice(s) {
  const reports = {}
  let coded = null
  const blocked = (reason, round) => ({ id: s.id, status: 'blocked', reason, rounds: round, head: coded && coded.head, reports })
  // `submit` names the file by the slice's full id, so a bare S<n> also takes its slug.
  const slug = s.id.includes('-') ? '' : '(-[a-z0-9]+)*'
  const handedIn = (receipt, role, round) => new RegExp(`/reports/${s.id}${slug}-${role}-r${round}\\.json$`).test(receipt.report)

  for (let round = 1; round <= MAX_ROUNDS; round++) {
    const isolated = s.isolation === 'worktree'
    const worktree = coded ? coded.worktree_path : isolated ? null : args.repo_path
    const register = isolated && !coded ? ` --register ${args.repo_path}` : ''
    const next = await agent(prompt(s, 'coder', round, worktree, register), {
      label: `code ${s.id} r${round}`,
      phase: 'Code',
      agentType: 'coder',
      schema: RECEIPTS.coder,
      ...(isolated && round === 1 ? { isolation: 'worktree' } : {}),
    })
    if (!next) return blocked('coder died', round)
    coded = next
    if (!handedIn(coded, 'coder', round)) return blocked(`coder did not hand in its report of round ${round}`, round)
    reports.coder = coded.report
    if (coded.stop) {
      log(`${s.id}: stopped at gate "${coded.stop.gate}"`)
      return { id: s.id, status: 'stopped', gate: coded.stop.gate, reason: coded.stop.reason, rounds: round, reports }
    }
    if (!coded.head) return blocked('coder reported no commit to review', round)

    const review = await agent(prompt(s, 'reviewer', round, coded.worktree_path || args.repo_path, ` --head ${coded.head}`), {
      label: `review ${s.id} r${round}`,
      phase: 'Review',
      agentType: 'reviewer',
      schema: RECEIPTS.reviewer,
    })
    if (!review) return blocked('reviewer died', round)
    if (!handedIn(review, 'reviewer', round)) return blocked(`reviewer did not hand in its report of round ${round}`, round)
    reports.reviewer = review.report
    // `submit` refuses a report that says `ship` with a failed criterion; `slices ingest --wave` checks the receipt against that report.
    if (review.verdict === 'ship') {
      log(`${s.id}: ship after ${round} round(s)`)
      return { id: s.id, status: 'done', rounds: round, head: coded.head, verdict: review.verdict, reports }
    }
    log(`${s.id}: round ${round} -> fix`)
  }
  return blocked(`no ship after ${MAX_ROUNDS} rounds`, MAX_ROUNDS)
}

const unrehearsed = args.slices.filter(s => !s.rehearsal).map(s => s.id)
if (unrehearsed.length) throw new Error(`No rehearsal record for ${unrehearsed.join(', ')}: run \`slices rehearse <loop dir> <slice> --run\` and pass the record id as the slice's \`rehearsal\`.`)
const baseless = args.slices.filter(s => !s.base).map(s => s.id)
if (baseless.length) throw new Error(`No \`base\` for ${baseless.join(', ')}: pass the commit each slice starts from, the trunk head or the head of the slices it depends on.`)
if (!args.loop_dir) throw new Error('args.loop_dir is missing: pass the loop folder so each agent can run `slices brief`.')

// Slices sharing one checkout cannot each commit, so a review would have no frozen SHA.
const shared = args.slices.length > 1 ? args.slices.filter(s => s.isolation !== 'worktree').map(s => s.id) : []
if (shared.length) {
  throw new Error(`A wave of ${args.slices.length} slices needs isolation: 'worktree' on every slice; missing on ${shared.join(', ')}. From a session already isolated in a worktree, run the slices one per wave instead (see the worktrees pack).`)
}

log(`epic ${args.epic}, wave ${args.wave}: ${args.slices.map(s => s.id).join(', ')}`)
const results = await pipeline(args.slices, runSlice)
return { epic: args.epic, wave: args.wave, slices: results.map((r, i) => r || { id: args.slices[i].id, status: 'blocked', reason: 'stage threw' }) }
