// #5 のコンピューターの手（A15・A16）。計算が長いので、画面のテストの時刻に響かないように、ファイル（プロセス）を分ける
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { test } from 'node:test'
import { candidates, judge, reachable } from './oracle.mjs'

const Rules = createRequire(import.meta.url)('../app/rules.js')
const { positions } = reachable()

// 全局面 × 2,520 の乱数で打つマスの回数を数え、答え合わせの候補と比べる
function checkAll(strength) {
  assert.equal(positions.length, 9040)
  const moves = new Map()
  for (const { board, next } of positions) {
    const counts = Array(9).fill(0)
    for (let k = 0; k < 2520; k++) counts[Rules.move(board, next, strength, (k + 0.5) / 2520)]++
    const expected = candidates(board, next, strength)
    assert.deepEqual(counts, counts.map((_, i) => (expected.includes(i) ? 2520 / expected.length : 0)), `${board} ${next}`)
    moves.set(board.join() + next, counts.flatMap((count, i) => (count ? [i] : [])))
  }
  return moves
}

test('A15 全局面 × 2,520 の乱数で、ふつうの候補に同じ回数ずつ打つ', () => { checkAll('normal') })

test('A16 全局面 × 2,520 の乱数で、つよいの候補に同じ回数ずつ打ち、遊ぶ人は勝てない', () => {
  const moves = checkAll('strong')
  for (const you of ['o', 'x']) {
    const cpu = you === 'o' ? 'x' : 'o'
    const ends = { [you]: 0, [cpu]: 0, draw: 0 }
    const visit = (board, turn) => {
      const { result } = judge(board)
      if (result !== 'playing') { ends[result]++; return }
      const cells = turn === cpu ? moves.get(board.join() + cpu) : candidates(board, you, 'weak')
      for (const i of cells) visit(board.with(i, turn), turn === cpu ? you : cpu)
    }
    for (const first of [you, cpu]) visit(Array(9).fill(null), first)
    assert.equal(ends[you], 0)
    assert.ok(ends[cpu] > 0 && ends.draw > 0) // たどれていることの確かめ
  }
})
