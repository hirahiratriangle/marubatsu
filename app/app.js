(function () {
  var HUMAN = '○', CPU = '×', level = 'easy';
  var board, over, timer, humanFirst = false; // start() で毎回交代（最初は遊ぶ人から）
  var markEl = document.getElementById('mark');
  var levelEl = document.getElementById('level');
  var boardEl = document.getElementById('board');
  var statusEl = document.getElementById('status');
  var resetEl = document.getElementById('reset');
  var cells = [];

  for (var i = 0; i < 9; i++) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'cell';
    b.dataset.index = i;
    b.setAttribute('aria-label', (Math.floor(i / 3) + 1) + '行' + ((i % 3) + 1) + '列');
    b.addEventListener('click', onClick);
    boardEl.appendChild(b);
    cells.push(b);
  }
  resetEl.addEventListener('click', start);

  function start() {
    clearTimeout(timer);
    timer = null;
    HUMAN = markEl.value;
    CPU = Game.other(HUMAN);
    level = levelEl.value;
    humanFirst = !humanFirst;
    board = Game.newBoard();
    over = false;
    resetEl.hidden = true;
    resetEl.textContent = 'もう一度遊ぶ';
    if (humanFirst) render('あなたの番です（あなたは' + HUMAN + '）');
    else computerTurn();
  }

  function computerTurn() {
    render('コンピューターの番です（' + CPU + '）');
    timer = setTimeout(function () {
      timer = null;
      board = Game.place(board, Game.computerMove(board, null, { level: level, mark: CPU }), CPU);
      if (!finish()) render('あなたの番です（あなたは' + HUMAN + '）');
    }, 400);
  }

  function render(message) {
    var w = Game.winner(board);
    cells.forEach(function (c, i) {
      c.textContent = board[i] || '';
      c.classList.toggle('win', !!w && w.line.indexOf(i) >= 0);
      c.disabled = over || board[i] !== null;
    });
    statusEl.textContent = message;
  }

  // 勝ち負け・引き分けが決まっていれば true
  function finish() {
    var w = Game.winner(board);
    if (w) {
      over = true;
      render(w.mark === HUMAN ? 'あなたの勝ちです' : 'コンピューターの勝ちです');
    } else if (Game.isFull(board)) {
      over = true;
      render('引き分けです');
    }
    resetEl.hidden = !over;
    return over;
  }

  function onClick(e) {
    if (over || timer) return;
    var next = Game.place(board, Number(e.currentTarget.dataset.index), HUMAN);
    if (!next) return;
    board = next;
    if (finish()) return;
    computerTurn();
  }

  // 最初は始めない。印と強さを選んで「はじめる」を押すと始まる
  board = Game.newBoard();
  over = true;
  render('印と強さを選んで「はじめる」を押してください');
  resetEl.textContent = 'はじめる';
  resetEl.hidden = false;
})();
