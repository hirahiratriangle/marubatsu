// #5 の受け入れ条件のテスト（A15・A16 の計算は rules.test.mjs）。要件の「確かめ方：」のとおりに見る。
// マスは番号（(行-1)*3+(列-1)）で書く。一つのゲームは、打つ順にマスを並べた配列で表す
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { cpSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { after, before, describe, test } from 'node:test'
import { launch, serve } from './browser.mjs'
import { candidates, judge, LINES, reachable, weakCandidates } from './oracle.mjs'

const app = join(import.meta.dirname, '../app')
const Rules = createRequire(import.meta.url)(join(app, 'rules.js'))

const YOU = 'o' // 指定がなければ、遊ぶ人の印は ○、相手はよわい
const CPU = 'x'
const CELLS = [0, 1, 2, 3, 4, 5, 6, 7, 8]
const id = (i) => `#cell-${Math.floor(i / 3) + 1}-${(i % 3) + 1}`

// ---- ゲームの筋書き ----

const DRAW = [0, 1, 2, 4, 3, 5, 7, 6, 8] // どちらが先手でも引き分け
const DOUBLE = [1, 4, 2, 5, 3, 7, 6, 8, 0] // 先手が 9 手目で 2 本そろえる

// first が先手で、winner が line をそろえて勝つ筋書き。途中では終局しない
function winning(first, winner, line) {
  const others = CELLS.filter((i) => !line.includes(i))
  const count = first === winner ? 2 : 3
  for (const a of others) for (const b of others) for (const c of count === 3 ? others : [null]) {
    const rest = [a, b, c].slice(0, count)
    if (new Set(rest).size !== count) continue
    const cells = []
    for (let n = 0; n < 3; n++) cells.push(...(first === winner ? [line[n], rest[n]] : [rest[n], line[n]]))
    const game = cells.filter((i) => i != null)
    if (boardsOf(game, first).slice(0, -1).every((board) => judge(board).result === 'playing')) return game
  }
  throw new Error('筋書きを作れない')
}

const other = (mark) => (mark === 'o' ? 'x' : 'o')

// 一手ごとの盤面
function boardsOf(game, first, you = YOU) {
  const board = Array(9).fill(null)
  return game.map((i, n) => {
    board[i] = (n % 2 === 0) === (first === 'you') ? you : other(you)
    return [...board]
  })
}

// 先手はゲームごとに交代する（最初は遊ぶ人）。筋書きどおりにコンピューターが打つ乱数の並び
const firstOf = (n) => (n % 2 === 0 ? 'you' : 'computer')
const randomFor = (games) => games.flatMap((game, n) => {
  const cpuTurn = firstOf(n) === 'you' ? 1 : 0
  return game.flatMap((cell, k) => {
    if (k % 2 !== cpuTurn) return []
    const free = CELLS.filter((i) => !game.slice(0, k).includes(i))
    return [(free.indexOf(cell) + 0.5) / free.length]
  })
})

// ---- 画面 ----

let server, browser
before(async () => {
  server = await serve(app)
  browser = await launch()
})
after(async () => {
  await browser?.close()
  await server?.close()
})

// よわいを選んで開く（要件「受け入れ条件」の前書き）
async function open(games, screen = 'phone', url = server.url) {
  const page = await browser.open(url, { screen, random: randomFor(games) })
  await press(page, '#strength-weak', screen)
  return page
}

async function press(page, selector, screen = 'phone') {
  if (screen === 'phone') return page.tap(selector)
  await page.mouseMove(selector)
  await page.mouseDown(selector)
  await page.mouseUp(selector)
}

// 画面の文（2 行）と、盤面（読み上げの名前から。空きは null）
const state = (page) => page.evaluate(() => ({
  text: document.querySelector('#status').innerText.split('\n').filter(Boolean),
  board: [...document.querySelectorAll('#board button')].map((cell) => ({ '○': 'o', '×': 'x', 空き: null })[cell.getAttribute('aria-label').split(' ')[1]]),
}))
const waitText = (page, start) => page.waitFor((s) => document.querySelector('#status').innerText.startsWith(s), start)

// 筋書きを until 手目まで進める（書かなければ終局まで）。ボタンは押してあること
async function play(page, game, first, { screen = 'phone', from = 0, until = game.length, you = YOU } = {}) {
  for (let n = from; n < until; n++) {
    const mine = (n % 2 === 0) === (first === 'you')
    if (mine) await press(page, id(game[n]), screen)
    else await page.waitFor((selector) => !document.querySelector(selector).getAttribute('aria-label').endsWith('空き'), id(game[n]))
  }
  assert.deepEqual((await state(page)).board, until ? boardsOf(game, first, you)[until - 1] : Array(9).fill(null))
}
async function playAll(page, games) {
  for (const [n, game] of games.entries()) {
    await press(page, '#play')
    await play(page, game, firstOf(n))
  }
}

const ROW = [0, 1, 2]
const win = (n, line = ROW) => winning(firstOf(n), 'you', line)
const lose = (n, line = ROW) => winning(firstOf(n), 'computer', line)

// 画像の一部。whole は page.shot() の画像
function same(a, b, skip = []) {
  if (a.width !== b.width || a.height !== b.height) return false
  for (let y = 0; y < a.height; y++) for (let x = 0; x < a.width; x++) {
    if (skip.some((r) => x >= r.x && x < r.x + r.width && y >= r.y && y < r.y + r.height)) continue
    if (a.at(x, y).some((value, i) => value !== b.at(x, y)[i])) return false
  }
  return true
}
function crop(image, { x, y, width, height }) {
  const pixels = []
  for (let dy = 0; dy < height; dy++) for (let dx = 0; dx < width; dx++) pixels.push(image.at(x + dx, y + dy).join())
  return pixels.join(' ')
}
const gray = ([r, g, b]) => 0.299 * r + 0.587 * g + 0.114 * b

describe('反復 1', { concurrency: 3 }, () => {
  test('A1 2 ゲーム続けて終局まで遊べ、使えないボタンは何も起こさない', async () => {
    const games = [win(0), lose(1)]
    const page = await open(games)
    const buttons = () => page.evaluate(() => [...document.querySelectorAll('button:not(#board button)')].map((b) => b.innerText))
    const ignored = async () => { // いまの場面で、ボタンを押しても何も起きない
      const at = await state(page)
      await page.tap('#play')
      assert.deepEqual(await state(page), at)
    }
    assert.deepEqual(await buttons(), ['はじめる'])
    await page.tap('#play')
    assert.deepEqual((await state(page)).board, Array(9).fill(null))
    await ignored() // あなたの番
    await play(page, games[0], 'you', { until: 1 })
    await ignored() // コンピューターの番
    await play(page, games[0], 'you', { from: 1 })
    assert.equal((await state(page)).text[0], 'あなたの勝ち')
    assert.deepEqual(await buttons(), ['もう一度遊ぶ'])
    await page.tap('#play')
    assert.deepEqual((await state(page)).board, Array(9).fill(null))
    await play(page, games[1], 'computer')
    assert.equal((await state(page)).text[0], 'あなたの負け')
    assert.deepEqual(page.errors, [])
  })

  test('A2 空きマスだけに置け、ほかのマスと場面では何も起きない', async () => {
    const games = [win(0)]
    const page = await open(games)
    const ignored = async (cells) => {
      const at = await state(page)
      for (const i of cells) {
        await page.tap(id(i))
        assert.deepEqual(await state(page), at)
      }
    }
    await ignored(CELLS)
    await page.tap('#play')
    await page.tap(id(games[0][0]))
    const { text, board } = await state(page)
    assert.deepEqual(board, CELLS.map((i) => (i === games[0][0] ? YOU : null)))
    assert.match(text[0], /^コンピューターの番/)
    await waitText(page, 'あなたの番')
    await ignored(games[0].slice(0, 2))
    await play(page, games[0], 'you', { from: 2 })
    await ignored(CELLS)
  })

  test('A3 判定が 8,533 の盤面のすべてで D4 と一致する', () => {
    const { boards } = reachable()
    assert.equal(boards.length, 8533)
    const sorted = ({ result, lines }) => ({ result, lines: lines.map((line) => [...line].sort().join('')).sort() })
    for (const board of boards) assert.deepEqual(sorted(Rules.judge([...board])), sorted(judge(board)))
  })

  test('A3 勝ちで終わったあと、3 秒待っても印が増えない', async () => {
    const games = [win(0)]
    const page = await open(games)
    await playAll(page, games)
    const at = await state(page)
    await sleep(3000)
    assert.deepEqual(await state(page), at)
  })

  test('A4 次の先手、番と印、結果が読める', async () => {
    const games = [win(0), lose(1), DRAW]
    const page = await open(games)
    const text = async () => (await state(page)).text.join(' ')
    assert.equal(await text(), '次の先手：あなた')
    await page.tap('#play')
    assert.equal(await text(), 'あなたの番（○）')
    await play(page, games[0], 'you', { until: 1 })
    assert.equal(await text(), 'コンピューターの番（×）')
    await play(page, games[0], 'you', { from: 1 })
    assert.equal(await text(), 'あなたの勝ち 次の先手：コンピューター')
    await page.tap('#play')
    assert.equal(await text(), 'コンピューターの番（×）')
    await play(page, games[1], 'computer', { until: 1 })
    assert.equal(await text(), 'あなたの番（○）')
    await play(page, games[1], 'computer', { from: 1 })
    assert.equal(await text(), 'あなたの負け 次の先手：あなた')
    await page.tap('#play')
    await play(page, games[2], 'you')
    assert.equal(await text(), '引き分け 次の先手：コンピューター')
  })

  test('A5 そろった列のマスだけに、白黒でも分かる目印が付く', async () => {
    // 8 本の列（遊ぶ人とコンピューターが 2 ゲームずつ交互に勝つ）、2 本そろう終局、引き分け
    const games = [...LINES.map((line, n) => (n % 4 < 2 ? win(n, line) : lose(n, line))), DOUBLE, DRAW]
    const page = await open(games)
    for (const [n, game] of games.entries()) {
      await page.tap('#play')
      await play(page, game, firstOf(n))
      const { result, lines } = judge(boardsOf(game, firstOf(n)).at(-1))
      assert.equal((await state(page)).text[0], { o: 'あなたの勝ち', x: 'あなたの負け', draw: '引き分け' }[result])
      const image = await page.shot()
      const marked = []
      for (const i of CELLS) { // 目印は、縁から 5px の太い枠。四つの辺のどれも暗い
        const { x, y } = await page.box(id(i))
        const edge = [[5, 44], [82, 44], [44, 5], [44, 82]].map(([dx, dy]) => gray(image.at(x + dx, y + dy)))
        if (edge.every((v) => v < 80)) marked.push(i)
        else assert.ok(edge.every((v) => v > 200), `${id(i)} の目印がはっきりしない`)
      }
      assert.deepEqual(marked, [...new Set(lines.flat())].sort())
    }
  })

  for (const [name, games] of Object.entries({
    勝ち: [0, 1, 2, 3].map((n) => win(n)),
    負け: [0, 1, 2, 3].map((n) => lose(n)),
    引き分け: [DRAW, DRAW, DRAW, DRAW],
  })) {
    test(`A6 全部${name}の 4 ゲームで、先手が交代する`, async () => {
      const page = await open(games)
      for (const [n, game] of games.entries()) {
        await page.tap('#play')
        assert.ok((await state(page)).text[0].startsWith(['あなたの番', 'コンピューターの番'][n % 2]))
        await play(page, game, firstOf(n))
        assert.ok((await state(page)).text[0].endsWith(name))
      }
    })
  }

  test('A7 全局面 × 2,520 の乱数で、よわいの候補に同じ回数ずつ打つ', () => {
    const { positions } = reachable()
    assert.equal(positions.length, 9040)
    for (const { board, next } of positions) {
      const counts = Array(9).fill(0)
      for (let k = 0; k < 2520; k++) counts[Rules.move(board, next, 'weak', (k + 0.5) / 2520)]++
      const candidates = weakCandidates(board)
      assert.deepEqual(counts, CELLS.map((i) => (candidates.includes(i) ? 2520 / candidates.length : 0)))
    }
  })

  test('A7 画面のコンピューターが、同じ局面と乱数で同じマスに打つ', async () => {
    const random = [0.3, 0.95, 0]
    const page = await browser.open(server.url, { random })
    await page.tap('#strength-weak')
    await page.tap('#play')
    let board = Array(9).fill(null)
    for (const value of random) {
      const mine = CELLS.find((i) => board[i] === null && judge(board.with(i, YOU)).result === 'playing')
      const expected = board.with(mine, YOU)
      expected[Rules.move(expected, CPU, 'weak', value)] = CPU
      await page.tap(id(mine))
      await page.waitFor(() => !document.querySelector('#status').innerText.startsWith('コンピューターの番'))
      board = (await state(page)).board
      assert.deepEqual(board, expected)
      if (judge(board).result !== 'playing') break
    }
    assert.ok(await page.randomCalls() >= 2)
  })

  test('A8 コンピューターは、番になって 0.3〜1 秒で一手だけ打つ', async () => {
    const games = [DRAW, DRAW]
    const page = await open(games)
    await page.evaluate(() => {
      window.__log = [] // [時刻, 変わったもの]
      document.querySelector('#play').addEventListener('click', () => __log.push([performance.now(), 'start']), true)
      new MutationObserver((records) => {
        for (const { target } of records) __log.push([performance.now(), target.getAttribute('aria-label').split(' ')[1]])
      }).observe(document.querySelector('#board'), { subtree: true, attributeFilter: ['aria-label'] })
    })
    await playAll(page, games)
    await sleep(1000)
    const log = (await page.evaluate(() => __log)).filter(([, what]) => what !== '空き')
    // 1 ゲーム目は ○×○×○×○×○、2 ゲーム目はコンピューターが先手
    assert.deepEqual(log.map(([, what]) => what), ['start', ...'○×○×○×○×○', 'start', ...'×○×○×○×○×'])
    const waits = log.flatMap(([time, what], n) => (what === '×' ? [time - log[n - 1][0]] : []))
    assert.equal(waits.length, 9)
    for (const wait of waits) assert.ok(wait >= 300 && wait <= 1000, `${wait} ミリ秒`)
  })

  test('A9 (1) コンピューターの番に何度押しても、押さなかった場合と同じ', async () => {
    const games = [lose(0), win(1)]
    const run = async (noisy) => {
      const page = await open(games)
      const seen = []
      const record = async () => seen.push([await state(page), await page.shot()])
      for (const [n, game] of games.entries()) {
        await page.tap('#play')
        if (noisy) await page.tap('#play')
        for (let k = 0; k < game.length; k++) {
          if ((k % 2 === 0) === (firstOf(n) === 'you')) {
            await page.tap(id(game[k]))
            continue
          }
          if (noisy) { // 最後に押すのは、コンピューターが打ったあとも空いているマス（あれば）
            const filled = game.slice(0, k + 1)
            const order = CELLS.toSorted((a, b) => filled.includes(b) - filled.includes(a))
            await page.taps(['#play', ...order.map(id)])
            assert.match((await state(page)).text[0], /^コンピューターの番/)
          }
          await page.waitFor(() => !document.querySelector('#status').innerText.startsWith('コンピューターの番'))
          await sleep(1000)
          await record()
        }
        await record()
      }
      return seen
    }
    const [quiet, noisy] = await Promise.all([run(false), run(true)])
    assert.equal(noisy.length, quiet.length)
    for (const [n, [at, image]] of quiet.entries()) {
      assert.deepEqual(noisy[n][0], at)
      assert.ok(same(noisy[n][1], image), `${n} 番目の画像が違う`)
    }
  })

  for (const [name, screen] of [['指', 'phone'], ['マウス', 'mouse']]) {
    test(`A9 (2) コンピューターの番に${name}で押し始め、番が変わって離しても、何も起きない`, async () => {
      const games = [lose(0), win(1)]
      const page = await open(games, screen)
      const down = async (selector) => {
        if (screen === 'phone') return page.touchStart(selector)
        await page.mouseMove(selector)
        await page.mouseDown(selector)
      }
      const up = (selector) => (screen === 'phone' ? page.touchEnd() : page.mouseUp(selector))
      const across = async (selector, next) => { // 押し始めはコンピューターの番、離すのは next になったあと
        await down(selector)
        assert.match((await state(page)).text[0], /^コンピューターの番/)
        await waitText(page, next)
        const at = await state(page)
        await up(selector)
        await sleep(1000)
        assert.deepEqual(await state(page), at)
      }
      await press(page, '#play', screen)
      await play(page, games[0], 'you', { screen, until: 1 })
      await across(id(games[0][2]), 'あなたの番')
      await play(page, games[0], 'you', { screen, from: 2, until: games[0].length - 1 }) // 同じマスを 1 回押すと置かれる
      await across('#play', 'あなたの負け')
      await press(page, '#play', screen)
      assert.deepEqual(await state(page), { text: ['コンピューターの番（×）'], board: Array(9).fill(null) })
    })
  }

  // B5：押し始めの分からない操作は、届いた時の番で決める。click にならなかった押し始めを、あとまで残さない
  for (const [name, screen] of [['指', 'phone'], ['マウス', 'mouse']]) {
    test(`A9（B5）${name}で押し始めて click にならなかったあと、押し始めのない click は自分の番なら効く`, async () => {
      const page = await open([DRAW], screen)
      await press(page, '#play', screen)
      await play(page, DRAW, 'you', { screen, until: 1 })
      const target = id(DRAW[2])
      if (screen === 'phone') await page.touchStart(target)
      else {
        await page.mouseMove(target)
        await page.mouseDown(target)
      }
      assert.match((await state(page)).text[0], /^コンピューターの番/)
      // 指は大きくずらして離し、マウスはボタンの外で離す。どちらも click にならない
      if (screen === 'phone') await page.touchDragAway('#status')
      else {
        await page.mouseMove('#status')
        await page.mouseUp('#status')
      }
      const synthetic = () => page.evaluate((s) => document.querySelector(s).dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 })), target)
      await waitText(page, 'あなたの番')
      assert.equal((await state(page)).board[DRAW[2]], null)
      await synthetic() // 自分の番：置かれる
      const after = await state(page)
      assert.equal(after.board[DRAW[2]], YOU)
      await page.evaluate((s) => document.querySelector(s).dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 })), id(DRAW[4]))
      assert.deepEqual(await state(page), after) // コンピューターの番：何も起きない
      await page.close()
    })
  }

  // B5：指とマウスの押し始めが重なっても、click は離したもの自身の押し始めで決める
  test('A9（B5）マウスを押したまま、指で同じマスを押してずらし、番が変わったあとにマウスを離しても置かれない', async () => {
    const page = await open([DRAW])
    await page.tap('#play')
    await play(page, DRAW, 'you', { until: 1 })
    const target = id(DRAW[2])
    await page.mouseDown(target)
    assert.match((await state(page)).text[0], /^コンピューターの番/)
    await waitText(page, 'あなたの番')
    const at = await state(page)
    await page.touchStart(target)
    await page.touchDragAway('#status')
    await page.mouseUp(target)
    await sleep(1000)
    assert.deepEqual(await state(page), at)
    await page.close()
  })

  // B5：ほかのボタンを押したままの左ボタンは pointerdown・pointerup が出ないが、同じように決める
  const L = 'left', R = 'right'
  for (const [name, first, then] of [
    ['右、左の順に押して、左から離す', [['mouseDown', R, 2], ['mouseDown', L, 3]], [['mouseUp', L, 2], ['mouseUp', R, 0]]],
    ['左、右の順に押して、左から離す', [['mouseDown', L, 1], ['mouseDown', R, 3]], [['mouseUp', L, 2], ['mouseUp', R, 0]]],
    ['左を押し、番が変わってから右を押して、左から離す', [['mouseDown', L, 1]], [['mouseDown', R, 3], ['mouseUp', L, 2], ['mouseUp', R, 0]]],
  ]) {
    test(`A9（B5）マウスの左右を重ねる（${name}）：コンピューターの番に左を押し始めたら置かれない`, async () => {
      const page = await open([DRAW], 'mouse')
      await press(page, '#play', 'mouse')
      await play(page, DRAW, 'you', { screen: 'mouse', until: 1 })
      const target = id(DRAW[2])
      const run = async (steps) => {
        for (const [method, button, buttons] of steps) await page[method](target, button, buttons)
      }
      await page.mouseMove(target)
      await run(first)
      assert.match((await state(page)).text[0], /^コンピューターの番/)
      await waitText(page, 'あなたの番')
      const at = await state(page)
      await run(then)
      await sleep(1000)
      assert.deepEqual(await state(page), at)
      await run([...first, ...then]) // 同じ順でも、自分の番に押し始めれば置かれる
      assert.equal((await state(page)).board[DRAW[2]], YOU)
      await page.close()
    })
  }

  for (const [name, until] of [['最初', 0], ['9 手目', 8]]) {
    test(`A10 ${name}のあなたの番は、10 分待っても変わらない`, async () => {
      const page = await open([DRAW])
      await page.tap('#play')
      await play(page, DRAW, 'you', { until })
      await sleep(1000)
      const [at, image] = [await state(page), await page.shot()]
      assert.equal(at.text[0], 'あなたの番（○）')
      await page.advance(10 * 60 * 1000)
      assert.deepEqual(await state(page), at)
      assert.ok(same(await page.shot(), image))
    })
  }

  // A11 (1)：1行1列・1行2列・1行3列・2行1列の並びが「○××○」「×○○×」「○○××」。(2) で比べる × は、最後の手にしない
  const LAYOUTS = [[0, 1, 3, 2], [1, 3, 2, 0], [0, 3, 1, 2]]
  const FILLED = [0, 1, 2, 3]
  const TARGET = 6 // 3行1列
  const reach = async (game, screen) => {
    const page = await open([game], screen)
    await press(page, '#play', screen)
    await play(page, game, 'you', { screen })
    return page
  }
  const allSame = (images, skip) => images.every((image) => same(image, images[0], skip))
  const boxes = (page) => Promise.all(FILLED.map((i) => page.box(id(i))))

  test('A11 (1)(2) 指で打った三つの局面で、空きマスの見た目・属性・読み上げが同じ', async () => {
    const pages = await Promise.all(LAYOUTS.map((game) => reach(game, 'phone')))
    const skip = await boxes(pages[0])
    const read = async (page) => {
      const document_ = await page.evaluate((filled) => {
        const root = document.documentElement.cloneNode(true)
        for (const selector of filled) root.querySelector(selector).replaceWith('埋まったマス')
        const styles = [...document.querySelectorAll('#board button')].filter((cell) => !filled.includes(`#${cell.id}`)).map((cell) => {
          const style = getComputedStyle(cell)
          return [...style].map((name) => `${name}:${style.getPropertyValue(name)}`)
        })
        return { html: root.outerHTML, styles }
      }, FILLED.map(id))
      assert.equal(document_.styles.length, 5)
      const names = FILLED.map((i) => `${Math.floor(i / 3) + 1}行${(i % 3) + 1}列`)
      const tree = (await page.accessibility()).filter((node) => !node.ignored)
        .map((node) => [node.role?.value, node.name?.value, node.description?.value])
        .filter(([, name]) => !names.some((start) => name?.startsWith(start)))
      assert.equal(tree.filter(([role]) => role === 'button').length, 6) // 空きマス 5 と、下のボタン
      return { ...document_, tree }
    }
    const compare = async () => {
      assert.ok(allSame(await Promise.all(pages.map((page) => page.shot())), skip))
      const [first, ...rest] = await Promise.all(pages.map(read))
      for (const other of rest) assert.deepEqual(other, first)
    }
    await compare()
    assert.ok(allSame([await pages[0].shot(id(0)), await pages[2].shot(id(0))]))
    assert.ok(allSame([await pages[1].shot(id(3)), await pages[2].shot(id(3))]))
    for (const page of pages) await page.advance(10 * 60 * 1000)
    await compare()
  })

  for (const [name, aim] of [
    ['ポインタを置いた', (page) => page.mouseMove(id(TARGET))],
    ['Tab でフォーカスした', async (page) => {
      for (let n = 0; n < 12; n++) {
        await page.keyDown('Tab')
        await page.keyUp('Tab')
        if (await page.evaluate((selector) => document.activeElement === document.querySelector(selector), id(TARGET))) return
      }
      throw new Error('3行1列にフォーカスできない')
    }],
  ]) {
    test(`A11 (1)(5) 3行1列に${name}とき、三つの局面で見た目が同じで、印の下書きが出ない`, async () => {
      const pages = await Promise.all(LAYOUTS.map((game) => reach(game, 'mouse')))
      const skip = await boxes(pages[0])
      for (const page of pages) await aim(page)
      const compare = async () => {
        assert.ok(allSame(await Promise.all(pages.map((page) => page.shot())), skip))
        for (const page of pages) {
          const cell = await page.shot(id(TARGET))
          for (let y = 10; y < cell.height - 10; y++) for (let x = 10; x < cell.width - 10; x++) assert.deepEqual(cell.at(x, y), cell.at(10, 10))
        }
      }
      await compare()
      for (const page of pages) await page.advance(10 * 60 * 1000)
      await compare()
    })
  }

  test('A11 (3)(4) 空の盤面で特定のマスが目立たず、フォーカスを勝手に移さない', async () => {
    const games = [win(0), win(1)]
    const page = await open(games)
    await page.tap('#play')
    const image = await page.shot()
    const cells = []
    for (const i of CELLS) cells.push(crop(image, await page.box(id(i))))
    assert.ok(cells.every((cell) => cell === cells[0]))
    const focus = () => page.evaluate(() => document.activeElement.id || document.activeElement.tagName)
    const notCell = async () => assert.doesNotMatch(await focus(), /^cell/)
    await notCell()
    await play(page, games[0], 'you', { until: 1 })
    const at = await focus()
    await play(page, games[0], 'you', { from: 1, until: 2 })
    assert.equal(await focus(), at)
    await play(page, games[0], 'you', { from: 2 })
    await page.tap('#play')
    await notCell()
    const pressed = await focus()
    await play(page, games[1], 'computer', { until: 1 })
    assert.equal(await focus(), pressed)
  })

  test('A12 外に何も読み込まず送らず、保存を使わず、入力欄がない', async () => {
    const games = [win(0), lose(1)]
    const page = await open(games)
    const requests = () => page.requests.filter((url) => !url.startsWith('data:') && !url.endsWith('/favicon.ico'))
    const loaded = requests().length
    await playAll(page, games)
    assert.ok(requests().every((url) => url.startsWith(server.url)), requests().join(' '))
    assert.equal(requests().length, loaded)
    assert.deepEqual(await page.violations(), [])
    assert.equal(await page.evaluate(() => document.querySelectorAll('input:not([type=radio]), textarea, [contenteditable]').length), 0)

    const plain = await serve(app, { sandbox: false }) // sandbox があると保存の仕組みを読めないので、外して見る
    try {
      const stored = await open([games[0]], 'phone', plain.url)
      await playAll(stored, [games[0]])
      assert.deepEqual(await stored.evaluate(async () => [localStorage.length, sessionStorage.length, document.cookie, (await indexedDB.databases()).length]), [0, 0, '', 0])
      await stored.close()
    } finally {
      await plain.close()
    }
  })

  test('A13 どの場面でも、送らずに文・盤面・使うボタンが見えて押せ、盤面が動かない', async () => {
    const games = [win(0), lose(1), DRAW]
    const page = await open(games)
    let cells = null
    const check = async (button) => {
      const at = await page.evaluate(() => {
        const rect = (node) => { const { x, y, width, height } = node.getBoundingClientRect(); return { x, y, width, height } }
        const hit = (node) => { const { x, y, width, height } = rect(node); return document.elementFromPoint(x + width / 2, y + height / 2) === node }
        const board = [...document.querySelectorAll('#board button')]
        const play = document.querySelector('#play')
        const lines = [...document.querySelectorAll('#status p')].filter((p) => p.innerText)
        const { scrollWidth, scrollHeight } = document.documentElement
        const text = lines.map((p) => { const range = document.createRange(); range.selectNodeContents(p); return rect(range) })
        return { scrollWidth, scrollHeight, cells: board.map(rect), text, play: rect(play), label: play.innerText, hits: [...board, play].every(hit) }
      })
      assert.ok(at.scrollWidth <= 360 && at.scrollHeight <= 640, `${at.scrollWidth} × ${at.scrollHeight}`)
      assert.ok(at.text.length > 0)
      if (button) assert.equal(at.label, button)
      for (const r of [...at.cells, ...at.text, ...(button ? [at.play] : [])]) {
        assert.ok(r.x >= 0 && r.y >= 0 && r.x + r.width <= 360 && r.y + r.height <= 640, JSON.stringify(r))
      }
      assert.ok(at.cells.every((r) => r.width >= 80 && r.height >= 80))
      assert.ok(at.hits)
      cells ??= at.cells
      assert.deepEqual(at.cells, cells)
    }
    await check('はじめる')
    for (const [n, game] of games.entries()) {
      await page.tap('#play')
      await check() // 先手の番
      await play(page, game, firstOf(n), { until: 1 })
      await check() // 後手の番
      await play(page, game, firstOf(n), { from: 1 })
      await check('もう一度遊ぶ')
    }
  })
})

// ---- 反復 2：印と強さを選ぶゲーム ----

const pick = (board, me, strength, value) => {
  const cells = candidates(board, me, strength)
  return cells[Math.floor(value * cells.length)]
}

// n 番目のゲームを、選んだ印 mark と強さで、goal（'you'・'computer'・'draw'）で終わらせる筋書きと乱数
function plan(n, { mark = 'o', strength = 'weak', goal }) {
  const wanted = { you: mark, computer: other(mark), draw: 'draw' }[goal]
  const visit = (board, who, game, random) => {
    const { result } = judge(board)
    if (result !== 'playing') return result === wanted ? { game, random } : null
    const mine = who === 'you'
    const cells = candidates(board, mine ? mark : other(mark), mine ? 'weak' : strength)
    for (const [k, i] of cells.entries()) {
      const found = visit(board.with(i, mine ? mark : other(mark)), mine ? 'computer' : 'you', [...game, i], mine ? random : [...random, (k + 0.5) / cells.length])
      if (found) return found
    }
    return null
  }
  const found = visit(Array(9).fill(null), firstOf(n), [], [])
  if (!found) throw new Error(`筋書きを作れない：${n} ${mark} ${strength} ${goal}`)
  return { mark, strength, goal, first: firstOf(n), ...found }
}
const RESULT = { you: 'あなたの勝ち', computer: 'あなたの負け', draw: '引き分け' }
const openPlans = (plans) => browser.open(server.url, { random: plans.flatMap(({ random }) => random) })
const select = async (page, { mark, strength }) => {
  await page.tap(`#mark-${mark}`)
  await page.tap(`#strength-${strength}`)
}
const selected = (page) => page.evaluate(() => [...document.querySelectorAll('input:checked')].map((input) => input.value))
const playPlan = (page, { game, first, mark }, more) => play(page, game, first, { ...more, you: mark })
const scores = (page) => page.evaluate(() => ['win', 'lose', 'draw'].map((key) => Number(document.querySelector(`#score-${key}`).innerText.match(/^(?:勝ち|負け|引き分け) (\d+)$/)[1])))
const startsWith = async (page, n) => assert.ok((await state(page)).text[0].startsWith(['あなたの番', 'コンピューターの番'][n % 2]))
const keyPress = async (page, name, more) => { await page.keyDown(name, more); await page.keyUp(name, more) }
const active = (page) => page.evaluate(() => document.activeElement.id)
// Tab か Shift+Tab だけで selector へ移る
async function focusTo(page, selector) {
  for (let n = 0; n < 40; n++) {
    if (`#${await active(page)}` === selector) return
    const back = await page.evaluate((s) => Boolean(document.activeElement.compareDocumentPosition(document.querySelector(s)) & Node.DOCUMENT_POSITION_PRECEDING), selector)
    await keyPress(page, 'Tab', back ? { modifiers: 8 } : {})
  }
  throw new Error(`${selector} へ移れない`)
}
const darkest = (image) => {
  let least = 255
  for (let y = 0; y < image.height; y++) for (let x = 0; x < image.width; x++) least = Math.min(least, gray(image.at(x, y)))
  return least
}

describe('反復 2', { concurrency: 3 }, () => {
  for (const [name, marks] of [['× のまま', ['x', 'x', 'x', 'x']], ['○・×・×・○', ['o', 'x', 'x', 'o']]]) {
    test(`A14 印を${name}で 4 ゲーム続けても、選んだ印で打て、先手は交代する`, async () => {
      const plans = marks.map((mark, n) => plan(n, { mark, goal: 'you' }))
      const page = await openPlans(plans)
      assert.deepEqual(await selected(page), ['o', 'normal'])
      for (const [n, one] of plans.entries()) {
        await select(page, one)
        await page.tap('#play')
        await startsWith(page, n)
        await playPlan(page, one) // 印も含めて盤面を比べる
        assert.equal((await state(page)).text[0], RESULT.you)
      }
    })
  }

  test('A17 最初はふつう。対局中は、指でもキーでも変えられず、変えられないことが画像で分かる', async () => {
    const page = await openPlans([plan(0, { strength: 'normal', goal: 'draw' })])
    assert.deepEqual(await selected(page), ['o', 'normal'])
    const shades = async () => [darkest(await page.shot('#mark-x')), darkest(await page.shot('#strength-strong')), darkest(await page.shot('#strength-normal'))]
    assert.ok((await shades()).every((v) => v < 40))
    await page.tap('#play')
    // 番ごとに：指で押し、押してフォーカスが移った選択肢でスペース、二つの組のそれぞれへ Tab で移って矢印キーとスペース。
    // 値が変わらず、画像で押せないことが分かる。値は一つ操作するたびに見る（右と左のように、続けると元へ戻る操作があるため）
    const tryAll = async (turn) => {
      const unchanged = async (what) => assert.deepEqual(await selected(page), ['o', 'normal'], `${turn} ${what}`)
      for (const option of ['#mark-x', '#strength-weak', '#strength-strong']) {
        await page.tap(option)
        await sleep(250) // すぐに押すと、間違った作りでも click が出ない
        await unchanged(`${option} を指で`)
        await keyPress(page, ' ')
        await unchanged(`${option} でスペース`)
      }
      for (const option of ['#mark-o', '#strength-normal']) {
        await focusTo(page, option)
        for (const name of ['ArrowRight', 'ArrowLeft', ' ']) {
          await keyPress(page, name)
          await unchanged(`${option} から「${name}」`)
        }
      }
      assert.ok((await shades()).every((v) => v > 70))
      assert.ok((await state(page)).text[0].startsWith(turn))
    }
    await tryAll('あなたの番')
    await page.evaluate(() => { window.setTimeout = () => 0 }) // コンピューターに打たせず、番のまま操作して画像を撮る
    await page.tap(id(4))
    await tryAll('コンピューターの番')
  })

  for (const [name, target, down, up] of [
    ['指', '#strength-strong', (page) => page.touchStart('#strength-strong'), (page) => page.touchEnd()],
    ['矢印キー', '#strength-weak', async (page) => {
      await focusTo(page, '#strength-weak')
      await page.keyDown('ArrowRight')
      await page.keyDown('ArrowRight', { autoRepeat: true })
    }, async (page) => {
      await page.keyDown('ArrowRight', { autoRepeat: true })
      await page.keyUp('ArrowRight')
    }],
    ['スペース', '#strength-strong', async (page) => {
      await page.tap('#strength-strong') // フォーカスだけが移る
      await sleep(250) // すぐに押すと、間違った作りでも click が出ない（#23 の test の実験）
      assert.equal(await active(page), 'strength-strong')
      await page.keyDown(' ')
    }, async (page) => {
      await page.keyDown(' ', { autoRepeat: true })
      await page.keyUp(' ')
    }],
  ]) {
    test(`A17 終局する番に${name}で押し始め、結果が出てから離しても、選択は変わらない`, async () => {
      const one = plan(0, { goal: 'computer' })
      const page = await openPlans([one])
      await page.tap('#strength-weak')
      await page.tap('#play')
      await playPlan(page, one, { until: one.game.length - 1 })
      await down(page)
      assert.match((await state(page)).text[0], /^コンピューターの番/)
      assert.deepEqual(await selected(page), ['o', 'weak']) // 矢印キーは、三回とも効くと一周して元へ戻るので、途中でも見る
      await waitText(page, RESULT.computer)
      await up(page)
      await sleep(300)
      assert.deepEqual(await selected(page), ['o', 'weak'])
      if (name === '指') await page.tap(target)
      else await keyPress(page, name === 'スペース' ? ' ' : 'ArrowRight')
      assert.deepEqual(await selected(page), ['o', name === '矢印キー' ? 'normal' : 'strong'])
    })
  }

  // 中央だけでなく、選択肢の四角の隅（角を丸めた外側）から押し始める場合と、隅で離す場合も見る。
  // どちらも指かマウスの一回の押し方で、終局の前に押し始め、結果が出てから離す
  for (const screen of ['phone', 'mouse']) {
    test(`A17 終局する番に選択肢の四隅を押し始めるか、隅で離しても、選択は変わらない（${screen}）`, async () => {
      const one = plan(0, { goal: 'computer' })
      const page = await browser.open(server.url, { screen, random: Array(9).fill(one.random).flat() })
      const { x, y, width, height } = await page.box('#strength-strong')
      const middle = { x: x + width / 2, y: y + height / 2 }
      const corners = [1, width - 1].flatMap((dx) => [1, height - 1].map((dy) => ({ x: x + dx, y: y + dy })))
      // [押し始め, 離し]。指は、大きくずらすと click にならないので、同じ点だけ
      const cases = corners.flatMap((corner) => screen === 'phone' ? [[corner, corner]] : [[corner, corner], [corner, middle], [middle, corner]])
      for (const [from, to] of cases) {
        await page.reload()
        await press(page, '#strength-weak', screen)
        await press(page, '#play', screen)
        await play(page, one.game, one.first, { screen, until: one.game.length - 1 })
        await page.pressAt(from)
        assert.match((await state(page)).text[0], /^コンピューターの番/)
        await waitText(page, RESULT.computer)
        await page.releaseAt(to)
        await sleep(100)
        assert.deepEqual(await selected(page), ['o', 'weak'], JSON.stringify([from, to]))
      }
    })
  }

  test('A17 勝ちと負けのあとに印と強さを変えても、盤面と結果は変わらない', async () => {
    const plans = [plan(0, { goal: 'you' }), plan(1, { mark: 'x', strength: 'strong', goal: 'computer' })]
    const page = await openPlans(plans)
    for (const one of plans) {
      await select(page, one)
      await page.tap('#play')
      await playPlan(page, one)
      const at = await state(page)
      assert.equal(at.text[0], RESULT[one.goal])
      for (const mark of ['o', 'x']) for (const strength of ['weak', 'normal', 'strong']) {
        await select(page, { mark, strength })
        assert.deepEqual(await selected(page), [mark, strength])
        assert.deepEqual(await state(page), at)
      }
    }
  })

  // コンピューターが先手のゲームで、選んだ強さが、ほかの二つの強さと（ふつう・つよいは、印の取り違えとも）違うマスに打つ所まで進める
  function telling(mark, strength) {
    const cpu = other(mark)
    const rivals = ['weak', 'normal', 'strong'].filter((s) => s !== strength).map((s) => (board, value) => pick(board, cpu, s, value))
    if (strength !== 'weak') rivals.push((board, value) => pick(board, mark, strength, value))
    const visit = (board, game, random, left) => {
      if (!left.length) return { game, random }
      if (judge(board).result !== 'playing') return null
      if (game.length % 2 === 1) {
        for (const i of candidates(board, mark, 'weak')) {
          const found = visit(board.with(i, mark), [...game, i], random, left)
          if (found) return found
        }
        return null
      }
      for (const value of [0.05, 0.3, 0.55, 0.8, 0.99]) {
        const i = pick(board, cpu, strength, value)
        const found = visit(board.with(i, cpu), [...game, i], [...random, value], left.filter((rival) => rival(board, value) === i))
        if (found) return found
      }
      return null
    }
    const found = visit(Array(9).fill(null), [], [], rivals)
    assert.ok(found, '見分けられる局面がない')
    return { mark, strength, first: 'computer', ...found }
  }
  for (const mark of ['o', 'x']) for (const strength of ['weak', 'normal', 'strong']) {
    test(`A17 終局後に ${mark} と ${strength} を選ぶと、次のゲームはその強さで打つ`, async () => {
      const plans = [plan(0, { strength: strength === 'weak' ? 'normal' : 'weak', goal: 'computer' }), telling(mark, strength)]
      const page = await openPlans(plans)
      for (const one of plans) {
        await select(page, one)
        await page.tap('#play')
        await playPlan(page, one)
      }
    })
  }

  test('A17 強さを変えながら 4 ゲーム続けても、先手は交代する', async () => {
    const plans = ['normal', 'weak', 'weak', 'strong'].map((strength, n) => plan(n, { strength, goal: 'draw' }))
    const page = await openPlans(plans)
    for (const [n, one] of plans.entries()) {
      if (n) await page.tap(`#strength-${one.strength}`)
      await page.tap('#play')
      await startsWith(page, n)
      await playPlan(page, one)
    }
  })

  test('A18 成績は終局のたびに一つだけ増え、ほかの操作では変わらず、読み込み直すと 0 に戻る', async () => {
    const plans = [
      { goal: 'you' }, { mark: 'x', strength: 'normal', goal: 'you' }, { mark: 'x', goal: 'computer' },
      { strength: 'strong', goal: 'draw' }, { mark: 'x', strength: 'strong', goal: 'computer' },
    ].map((one, n) => plan(n, one))
    const page = await openPlans(plans)
    const expected = [0, 0, 0]
    assert.deepEqual(await scores(page), expected)
    for (const one of plans) {
      await select(page, one)
      await page.tap('#play')
      await playPlan(page, one, { until: one.game.length - 1 })
      assert.deepEqual(await scores(page), expected)
      await playPlan(page, one, { from: one.game.length - 1 })
      expected[['you', 'computer', 'draw'].indexOf(one.goal)]++
      assert.equal((await state(page)).text[0], RESULT[one.goal])
      assert.deepEqual(await scores(page), expected)
      for (const i of CELLS) await page.tap(id(i))
      await select(page, { mark: other(one.mark), strength: 'normal' })
      assert.deepEqual(await scores(page), expected)
    }
    await page.tap('#play')
    assert.deepEqual(await scores(page), expected)
    assert.match(await page.text('#note'), /読み込み直すと 0 に戻/)
    await page.reload()
    assert.deepEqual(await scores(page), [0, 0, 0])
    assert.deepEqual(await selected(page), ['o', 'normal'])
  })

  for (const strength of ['weak', 'normal', 'strong']) {
    test(`A19 10 勝と 10 敗で、そのあとの 2 ゲーム（${strength}）が同じになる`, async () => {
      const tail = [10, 11].map((n) => plan(n, { mark: 'x', strength, goal: 'draw' }))
      const run = async (goal) => {
        const past = Array.from({ length: 10 }, (_, n) => plan(n, { goal }))
        const page = await openPlans([...past, ...tail])
        const seen = []
        for (const one of [...past, ...tail]) {
          await select(page, one)
          await page.tap('#play')
          if (past.includes(one)) { await playPlan(page, one); continue }
          for (let n = 0; n <= one.game.length; n++) {
            await playPlan(page, one, { from: Math.max(0, n - 1), until: n })
            seen.push(await page.evaluate(() => {
              const root = document.documentElement.cloneNode(true)
              root.querySelector('#score').remove()
              return [root.outerHTML, ...[...document.querySelectorAll('input')].map((input) => input.checked)]
            }))
          }
        }
        return { seen, scores: await scores(page) }
      }
      const [won, lost] = await Promise.all([run('you'), run('computer')])
      assert.deepEqual([won.scores, lost.scores], [[10, 0, 2], [0, 10, 2]])
      assert.deepEqual(won.seen, lost.seen)
    })
  }

  test('A20 コンピューターが最後に打ったマスだけに、白黒でも分かる目印が付く', async () => {
    const plans = [plan(0, { goal: 'computer' }), plan(1, { mark: 'x', goal: 'draw' }), plan(2, { goal: 'computer' })]
    const page = await openPlans(plans)
    const marked = async () => {
      const image = await page.shot()
      const found = []
      for (const i of CELLS) { // 左上の隅の三角。中は暗く、そろった列の枠（縁から 8px まで）とのあいだは明るい
        const { x, y } = await page.box(id(i))
        const [inside, gap] = [gray(image.at(x + 13, y + 13)), gray(image.at(x + 9, y + 20))]
        assert.ok(gap > 180, `${id(i)} ${gap}`)
        if (inside < 120) found.push(i)
        else assert.ok(inside > 180, `${id(i)} ${inside}`)
      }
      return { found, image }
    }
    for (const one of plans) {
      await select(page, one)
      await page.tap('#play')
      assert.deepEqual((await marked()).found, [])
      for (let n = 1; n <= one.game.length; n++) {
        await playPlan(page, one, { from: n - 1, until: n })
        const last = one.game.slice(0, n).findLast((_, k) => (k % 2 === 0) === (one.first === 'computer'))
        assert.deepEqual((await marked()).found, last === undefined ? [] : [last])
      }
      if (one.goal !== 'computer') continue
      const { x, y } = await page.box(id(one.game.at(-1))) // 勝った手のマスには、そろった列の枠もある
      assert.ok(gray((await marked()).image.at(x + 5, y + 44)) < 80)
    }
  })

  test('A21 キーだけで 2 ゲーム遊べ、位置が見え、名前と番の変化が読み上げに伝わる', async () => {
    const plans = [plan(0, { goal: 'you' }), plan(1, { mark: 'x', goal: 'draw' })]
    const page = await openPlans(plans)
    await focusTo(page, '#strength-normal')
    await keyPress(page, 'ArrowLeft')
    assert.deepEqual(await selected(page), ['o', 'weak'])
    for (const [n, { game, first, mark }] of plans.entries()) {
      if (mark === 'x') {
        await focusTo(page, '#mark-o')
        await keyPress(page, 'ArrowRight')
        assert.deepEqual(await selected(page), ['x', 'weak'])
      }
      await focusTo(page, '#play')
      await keyPress(page, n ? ' ' : 'Enter')
      for (const [k, i] of game.entries()) {
        if ((k % 2 === 0) === (first === 'you')) {
          await focusTo(page, id(i))
          await keyPress(page, k % 4 < 2 ? 'Enter' : ' ')
          assert.equal(`#${await active(page)}`, id(i))
        } else await page.waitFor((s) => !document.querySelector(s).getAttribute('aria-label').endsWith('空き'), id(i))
      }
      assert.deepEqual((await state(page)).board, boardsOf(game, first, mark).at(-1))
    }
    for (const selector of [id(4), '#play', '#mark-x', '#strength-weak']) { // キーの位置の枠が、四角の外側 3px に出る
      const { x, y, height } = await page.box(selector)
      const at = async () => gray((await page.shot()).at(Math.round(x) - 4, Math.round(y + height / 2)))
      await focusTo(page, selector)
      const on = await at()
      await keyPress(page, 'Tab')
      assert.ok(on < 150 && await at() > 230, selector)
    }
    const nodes = (await page.accessibility()).filter((node) => !node.ignored)
    const names = (role) => nodes.filter((node) => node.role?.value === role).map((node) => node.name.value)
    const { board } = await state(page)
    assert.deepEqual(names('button').filter((name) => name !== 'もう一度遊ぶ').sort(), CELLS.map((i) => `${Math.floor(i / 3) + 1}行${(i % 3) + 1}列 ${{ o: '○', x: '×' }[board[i]] ?? '空き'}`))
    assert.deepEqual(names('radiogroup'), ['あなたの印', '強さ'])
    assert.deepEqual(names('radio'), ['○', '×', 'よわい', 'ふつう', 'つよい'])
    assert.equal(names('status').length, 1)
    assert.match(await page.evaluate(() => document.querySelector('[role=status]').innerText), /^引き分け/)
  })

  for (const [name, key] of [['Enter', 'Enter'], ['スペース', ' ']]) {
    test(`A21 コンピューターの番に${name}を押し始め、番が変わって離しても置かれない`, async () => {
      const page = await open([DRAW])
      await page.tap('#play')
      await play(page, DRAW, 'you', { until: 1 })
      await focusTo(page, id(DRAW[2]))
      await page.keyDown(key)
      assert.match((await state(page)).text[0], /^コンピューターの番/)
      await waitText(page, 'あなたの番')
      const at = await state(page)
      for (let n = 0; n < 5; n++) {
        await page.keyDown(key, { autoRepeat: true })
        await sleep(100)
      }
      await page.keyUp(key)
      await sleep(300)
      assert.deepEqual(await state(page), at)
      await keyPress(page, key)
      assert.equal((await state(page)).board[DRAW[2]], YOU)
    })
  }

  test('A22 どの場面でも、送らずに成績・一言・選択・盤面・ボタンが全部見え、選択肢は 44px 以上で押せる', async () => {
    const plans = Array.from({ length: 12 }, (_, n) => plan(n, { goal: n < 10 ? 'you' : 'draw' }))
    const page = await openPlans(plans)
    const check = async (usable) => {
      const at = await page.evaluate(() => {
        const rect = (node) => { const { x, y, width, height } = node.getBoundingClientRect(); return { x, y, right: x + width, bottom: y + height, height } }
        const { scrollWidth, scrollHeight } = document.documentElement
        const text = [...document.querySelectorAll('#status p, #score span, #note, .choice span')].filter((node) => node.innerText).map((node) => {
          const range = document.createRange(); range.selectNodeContents(node); return rect(range)
        })
        return { scrollWidth, scrollHeight, text, options: [...document.querySelectorAll('input')].map(rect), rest: [...document.querySelectorAll('button')].map(rect) }
      })
      assert.ok(at.scrollWidth <= 360 && at.scrollHeight <= 640, `${at.scrollWidth} × ${at.scrollHeight}`)
      assert.equal(at.options.length, 5)
      for (const r of [...at.text, ...at.options, ...at.rest]) assert.ok(r.x >= 0 && r.y >= 0 && r.right <= 360 && r.bottom <= 640, JSON.stringify(r))
      assert.ok(at.options.every((r) => r.height >= 44))
      if (!usable) return
      for (const mark of ['x', 'o']) for (const strength of ['strong', 'normal', 'weak']) {
        await select(page, { mark, strength })
        assert.deepEqual(await selected(page), [mark, strength])
      }
    }
    await check(true)
    for (const one of plans) {
      await page.tap('#play')
      if (one.goal === 'you') { await playPlan(page, one); continue }
      await check(false)
      await playPlan(page, one, { until: 1 })
      await check(false)
      await playPlan(page, one, { from: 1 })
      assert.equal((await scores(page))[0], 10)
      await check(true)
    }
  })

  const MESSAGE = 'ゲームを読み込めませんでした。ページを開き直してください。'
  const unloaded = (page) => page.evaluate((message) => {
    const visible = (node) => node.getClientRects().length > 0 && getComputedStyle(node).visibility === 'visible'
    const node = [...document.querySelectorAll('body *')].find((one) => one.children.length === 0 && one.textContent === message)
    const { x, y, right, bottom } = node.getBoundingClientRect()
    const { scrollWidth, scrollHeight } = document.documentElement
    return {
      shown: visible(node), inside: x >= 0 && y >= 0 && right <= 360 && bottom <= 640 && scrollWidth <= 360 && scrollHeight <= 640,
      buttons: [...document.querySelectorAll('button, input')].filter(visible).length,
    }
  }, MESSAGE)

  for (const name of ['rules.js', 'main.js', 'JavaScript を止める']) {
    test(`A23 ゲームが動かないとき（${name}）は、読み込めなかった文だけが見える`, async () => {
      const dir = mkdtempSync(join(tmpdir(), 'marubatsu-app-'))
      cpSync(app, dir, { recursive: true })
      rmSync(join(dir, name), { force: true })
      const broken = await serve(dir)
      try {
        const page = await browser.open(broken.url, { javascript: name.endsWith('.js') })
        assert.deepEqual(await unloaded(page), { shown: true, inside: true, buttons: 0 })
        await page.close()
      } finally {
        await broken.close()
        rmSync(dir, { recursive: true })
      }
    })
  }

  test('A23 ふつうに動いたときは、どの場面でも読み込めなかった文が見えない', async () => {
    const one = plan(0, { goal: 'you' })
    const page = await openPlans([one])
    const hidden = async () => assert.equal((await unloaded(page)).shown, false)
    await hidden()
    await page.tap('#strength-weak')
    await page.tap('#play')
    await hidden()
    await playPlan(page, one, { until: 1 })
    await hidden()
    await playPlan(page, one, { from: 1 })
    await hidden()
  })
})
