// まるばつゲームの規則（画面を持たない）。
(function (root) {
  var LINES = [[0,1,2],[3,4,5],[6,7,8],[0,3,6],[1,4,7],[2,5,8],[0,4,8],[2,4,6]];

  function newBoard() { return [null,null,null,null,null,null,null,null,null]; }

  // 勝っていれば { mark, line }、なければ null
  function winner(board) {
    for (var i = 0; i < LINES.length; i++) {
      var l = LINES[i], m = board[l[0]];
      if (m && m === board[l[1]] && m === board[l[2]]) return { mark: m, line: l.slice() };
    }
    return null;
  }

  function isFull(board) {
    return board.every(function (c) { return c !== null; });
  }

  // 空のマスにだけ置ける。決着後は置けない。置けたら新しい盤面、置けなければ null
  function place(board, index, mark) {
    if (index < 0 || index > 8 || board[index] !== null || winner(board) || isFull(board)) return null;
    var next = board.slice();
    next[index] = mark;
    return next;
  }

  function emptyCells(board) {
    var r = [];
    board.forEach(function (c, i) { if (c === null) r.push(i); });
    return r;
  }

  // コンピューター自身の手を選ぶ。rand は 0以上1未満を返す関数
  function computerMove(board, rand) {
    var e = emptyCells(board);
    if (e.length === 0) return -1;
    return e[Math.floor((rand || Math.random)() * e.length)];
  }

  var api = { LINES: LINES, newBoard: newBoard, winner: winner, isFull: isFull,
              place: place, emptyCells: emptyCells, computerMove: computerMove };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Game = api;
})(this);
