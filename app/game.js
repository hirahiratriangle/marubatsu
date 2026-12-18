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

  function other(mark) { return mark === '○' ? '×' : '○'; }

  // mark を置いて勝てるマス（なければ -1）
  function winningCell(board, mark) {
    var e = emptyCells(board);
    for (var i = 0; i < e.length; i++) {
      var t = board.slice(); t[e[i]] = mark;
      if (winner(t)) return e[i];
    }
    return -1;
  }

  // mark から見た評価。勝ち 1・負け -1・引き分け 0（nextMark の番）
  function score(board, mark, nextMark) {
    var w = winner(board);
    if (w) return w.mark === mark ? 1 : -1;
    if (isFull(board)) return 0;
    var e = emptyCells(board), best = nextMark === mark ? -2 : 2;
    for (var i = 0; i < e.length; i++) {
      var t = board.slice(); t[e[i]] = nextMark;
      var v = score(t, mark, other(nextMark));
      best = nextMark === mark ? Math.max(best, v) : Math.min(best, v);
    }
    return best;
  }

  // コンピューター自身の手を選ぶ。rand は 0以上1未満を返す関数。
  // opts = { level: 'easy'|'normal'|'hard', mark: コンピューターの印 }。省略時はランダム
  function computerMove(board, rand, opts) {
    var e = emptyCells(board);
    if (e.length === 0) return -1;
    var r = rand || Math.random;
    var level = (opts && opts.level) || 'easy', mark = opts && opts.mark;
    function pick(list) { return list[Math.floor(r() * list.length)]; }
    if (mark && level !== 'easy') {
      var c = winningCell(board, mark);
      if (c >= 0) return c;
      c = winningCell(board, other(mark));
      if (c >= 0 && level === 'normal') return c;
      if (level === 'hard') {
        var best = -2, bests = [];
        e.forEach(function (i) {
          var t = board.slice(); t[i] = mark;
          var v = score(t, mark, other(mark));
          if (v > best) { best = v; bests = [i]; } else if (v === best) bests.push(i);
        });
        return pick(bests);
      }
    }
    return pick(e);
  }

  var api = { LINES: LINES, newBoard: newBoard, winner: winner, isFull: isFull,
              place: place, emptyCells: emptyCells, computerMove: computerMove, other: other };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Game = api;
})(this);
