const assert = require('assert');
const G = require('../app/game.js');
const fs = require('fs');

// A5 8通りすべての勝ち
G.LINES.forEach(function (l) {
  const b = G.newBoard(); l.forEach(i => b[i] = '○');
  const w = G.winner(b);
  assert(w && w.mark === '○' && w.line.join() === l.join());
});
assert.strictEqual(G.winner(G.newBoard()), null);

// A2 埋まったマスは変えられない / A7 決着後は置けない
let b = G.place(G.newBoard(), 4, '○');
assert.strictEqual(b[4], '○');
assert.strictEqual(G.place(b, 4, '×'), null);
const won = ['○','○','○',null,'×','×',null,null,null];
assert.strictEqual(G.place(won, 6, '×'), null);

// A6 引き分け
const draw = ['○','×','○','○','×','×','×','○','○'];
assert.strictEqual(G.winner(draw), null);
assert(G.isFull(draw));
assert.strictEqual(G.place(draw, 0, '×'), null);

// A3 コンピューターは空のマスだけ選ぶ
for (let n = 0; n < 200; n++) {
  const m = G.computerMove(['○',null,'×',null,'○',null,null,'×',null]);
  assert([1,3,5,6,8].includes(m));
}
assert.strictEqual(G.computerMove(draw), -1);

// A1/A11 外部URLを読み込まない
['index.html','app.js','style.css','game.js'].forEach(f => {
  const t = fs.readFileSync(__dirname + '/../app/' + f, 'utf8');
  assert(!/(src|href)\s*=\s*["'](https?:)?\/\//.test(t), f);
  assert(!/url\(\s*["']?(https?:)?\/\//.test(t), f);
});
// A4 ヒント表示なし
const html = fs.readFileSync(__dirname + '/../app/index.html', 'utf8') + fs.readFileSync(__dirname + '/../app/app.js', 'utf8');
assert(!/おすすめ|ヒント|オススメ/.test(html));
console.log('ok');
