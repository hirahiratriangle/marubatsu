// 答え合わせ。要件 docs/requirements/5-tic-tac-toe.md の D1・D4・D7・D11 の文だけから書く。
// app/ の関数は使わない（使うと、実装の間違いがそのまま答えになる）。
// 盤面は長さ 9 の配列。番号は (行-1)*3+(列-1)、中身は null・'o'・'x'（設計の §2 と同じ）。

const other = (mark) => (mark === 'o' ? 'x' : 'o')

// D1：8 本の列。始めのマスと進む向きから作る
export const LINES = []
for (let row = 0; row < 3; row++) {
  for (let col = 0; col < 3; col++) {
    for (const [down, right] of [[0, 1], [1, 0], [1, 1], [1, -1]]) {
      const cells = [0, 1, 2].map((n) => [row + down * n, col + right * n])
      if (cells.every(([r, c]) => r < 3 && c >= 0 && c < 3)) LINES.push(cells.map(([r, c]) => r * 3 + c))
    }
  }
}

// D4：result は 'playing'・'o'・'x'・'draw'。lines は、そろった列のすべて
export function judge(board) {
  const lines = LINES.filter((line) => ['o', 'x'].some((mark) => line.every((i) => board[i] === mark)))
  if (lines.length) return { result: board[lines[0][0]], lines }
  return { result: board.some((mark) => mark === null) ? 'playing' : 'draw', lines }
}

// D7 のよわい：空きマスのすべて（番号の小さい順）
export const weakCandidates = (board) => [0, 1, 2, 3, 4, 5, 6, 7, 8].filter((i) => board[i] === null)

// 対局で起こりうる盤面のすべて（A3）と、終局していない盤面と次に打つ印の組のすべて（D11）
export function reachable() {
  const boards = new Map()
  const positions = new Map()
  const visit = (board, next) => {
    const key = board.map((mark) => mark ?? '-').join('')
    if (positions.has(key + next)) return
    boards.set(key, board)
    if (judge(board).result !== 'playing') return
    positions.set(key + next, { board, next })
    for (const i of weakCandidates(board)) visit(board.with(i, next), other(next))
  }
  for (const first of ['o', 'x']) visit(Array(9).fill(null), first)
  return { boards: [...boards.values()], positions: [...positions.values()] }
}

// D6：mark がそのマスに打ったあと、両方が自分の結果をいちばん良くするように打ち続けたときの結果（mark の勝ち 2・引き分け 1・負け 0）
const outcomes = new Map()
function outcome(board, turn, mark) { // turn が次に打つ
  const { result } = judge(board)
  if (result !== 'playing') return result === 'draw' ? 1 : result === mark ? 2 : 0
  const key = board.map((m) => m ?? '-').join('') + turn + mark
  if (!outcomes.has(key)) {
    const all = weakCandidates(board).map((i) => outcome(board.with(i, turn), other(turn), mark))
    outcomes.set(key, turn === mark ? Math.max(...all) : Math.min(...all))
  }
  return outcomes.get(key)
}

// D7：me（コンピューターの印）の候補（番号の小さい順）。strength は 'weak'・'normal'・'strong'
export function candidates(board, me, strength) {
  const free = weakCandidates(board)
  if (strength === 'weak') return free
  for (const mark of [me, other(me)]) { // D5：そろうマス
    const lined = free.filter((i) => judge(board.with(i, mark)).result === mark)
    if (lined.length) return lined
  }
  if (strength === 'normal') return free
  const values = free.map((i) => outcome(board.with(i, me), other(me), me))
  return free.filter((_, n) => values[n] === Math.max(...values))
}
