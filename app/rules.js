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

  // random は 0 以上 1 未満。候補を番号の小さい順に並べ、同じ確からしさで一つ選ぶ
  function move(board, cpuMark, strength, random) {
    if (strength !== 'weak') throw new Error(`知らない強さ: ${strength}`)
    const candidates = []
    for (let i = 0; i < 9; i++) if (board[i] === null) candidates.push(i)
    return candidates[Math.floor(random * candidates.length)]
  }

  return { judge, move }
})()
if (typeof module !== 'undefined') module.exports = Rules
