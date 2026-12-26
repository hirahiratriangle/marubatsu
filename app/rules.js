'use strict'
// 判定とコンピューターの手。画面・時刻・乱数には触れない（画面と自動テストが同じものを使う）。
// 盤面は長さ 9 の配列。番号は (行-1)*3+(列-1)、中身は null・'o'・'x'。
const Rules = (() => {
  const LINES = [
    [0, 1, 2], [3, 4, 5], [6, 7, 8], // 横
    [0, 3, 6], [1, 4, 7], [2, 5, 8], // 縦
    [0, 4, 8], [2, 4, 6], // 斜め
  ]

  // result は 'playing'・'o'・'x'・'draw'。lines は、そろった列（0〜2 本）
  function judge(board) {
    const lines = LINES.filter(([a, b, c]) => board[a] !== null && board[a] === board[b] && board[a] === board[c])
    if (lines.length > 0) return { result: board[lines[0][0]], lines }
    return { result: board.includes(null) ? 'playing' : 'draw', lines }
  }

  const other = (mark) => (mark === 'o' ? 'x' : 'o')

  function put(board, i, mark) {
    const next = board.slice()
    next[i] = mark
    return next
  }

  // 空きマス（番号の小さい順）
  function empties(board) {
    const cells = []
    for (let i = 0; i < 9; i++) if (board[i] === null) cells.push(i)
    return cells
  }

  // そこに mark を置くと、mark の列がそろう空きマス
  const completing = (board, mark) => empties(board).filter((i) => LINES.some((line) =>
    line.includes(i) && line.every((j) => j === i || board[j] === mark)))

  // cell に mark を打ち、そのあと両方が最善を尽くしたときの、mark の結果（勝ち 1・引き分け 0・負け -1）
  const values = new Map() // 盤面と次に打つ印 → 次に打つ側の結果
  function valueOf(board, cell, mark) {
    const next = put(board, cell, mark)
    const { result } = judge(next)
    if (result !== 'playing') return result === mark ? 1 : 0
    const rival = other(mark)
    const key = next.map((m) => m || '-').join('') + rival
    if (!values.has(key)) values.set(key, Math.max(...empties(next).map((i) => valueOf(next, i, rival))))
    return -values.get(key)
  }

  function best(board, mark) {
    const scored = empties(board).map((i) => [i, valueOf(board, i, mark)])
    const top = Math.max(...scored.map(([, value]) => value))
    return scored.filter(([, value]) => value === top).map(([i]) => i)
  }

  // 強さごとの候補。strength は 'weak'（よわい）・'normal'（ふつう）・'strong'（つよい）
  function candidatesOf(board, cpuMark, strength) {
    if (strength === 'weak') return empties(board)
    if (strength !== 'normal' && strength !== 'strong') throw new Error(`知らない強さ: ${strength}`)
    const wins = completing(board, cpuMark)
    if (wins.length > 0) return wins
    const blocks = completing(board, other(cpuMark))
    if (blocks.length > 0) return blocks
    return strength === 'normal' ? empties(board) : best(board, cpuMark)
  }

  // random は 0 以上 1 未満。候補を番号の小さい順に並べ、同じ確からしさで一つ選ぶ
  function move(board, cpuMark, strength, random) {
    const candidates = candidatesOf(board, cpuMark, strength)
    return candidates[Math.floor(random * candidates.length)]
  }

  return { judge, move }
})()
if (typeof module !== 'undefined') module.exports = Rules
