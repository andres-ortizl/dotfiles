export const meta = {
  name: 'atelier-wave',
  description: 'Run independent slices of a loop at once: a coder and then a reviewer per slice, up to 3 rounds',
  whenToUse: 'From the atelier skill, to run two or more independent slices of an approved plan',
  phases: [
    { title: 'Code', detail: 'one coder per slice, in its own worktree' },
    { title: 'Review', detail: 'one reviewer per slice' },
  ],
}

// args: { loop: '/absolute/path', slices: [{ id: 'S1', base: '<commit>' }] }
// The facts are in the events of the loop. This script only decides who works next.
const MAX_ROUNDS = 3

const answer = (...results) => ({
  type: 'object',
  properties: {
    result: { enum: results, description: 'What `atelier submit` printed; `refused` when `atelier` did not let you go on.' },
    detail: { type: 'string', description: 'The line that `atelier` printed.' },
  },
  required: ['result', 'detail'],
})

function start(slice, role, round, options) {
  const base = role === 'coder' && round === 1 ? ` --base ${slice.base}` : ''
  const command = `atelier assignment ${args.loop} ${slice.id} --role ${role}${base}`
  const prompt = `Run \`${command}\` and do what it prints. If \`atelier\` refuses the assignment, change nothing and answer with \`refused\` and its message.`
  return agent(prompt, { agentType: role, label: `${role} ${slice.id} r${round}`, ...options })
}

async function runSlice(slice) {
  const end = (status, detail, round) => {
    log(`${slice.id}: ${status} in round ${round}`)
    return { id: slice.id, status, detail, round }
  }
  for (let round = 1; round <= MAX_ROUNDS; round++) {
    const coded = await start(slice, 'coder', round, {
      phase: 'Code',
      schema: answer('submitted', 'stopped', 'refused'),
      ...(round === 1 ? { isolation: 'worktree' } : {}),
    })
    if (!coded) return end('coder died', '', round)
    if (coded.result !== 'submitted') return end(coded.result, coded.detail, round)

    const review = await start(slice, 'reviewer', round, { phase: 'Review', schema: answer('ship', 'fix', 'refused') })
    if (!review) return end('reviewer died', '', round)
    if (review.result !== 'fix') return end(review.result, review.detail, round)
  }
  return end('no pass', 'the user decides', MAX_ROUNDS)
}

if (!args.loop || !args.loop.startsWith('/')) throw new Error('args.loop: pass the absolute path of the loop.')
const baseless = args.slices.filter(slice => !slice.base).map(slice => slice.id)
if (baseless.length) throw new Error(`No \`base\` for ${baseless.join(', ')}: pass the commit that each slice starts from.`)

const results = await pipeline(args.slices, runSlice)
return {
  slices: results.map((result, i) => result || { id: args.slices[i].id, status: 'failed' }),
  next: `Run \`atelier status ${args.loop}\`: the events say what happened, not this summary.`,
}
