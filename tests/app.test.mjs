// #5 の受け入れ条件のテスト（反復 1：A1〜A13）。要件の「確かめ方：」のとおりに見る。
// マスは番号（(行-1)*3+(列-1)）で書く。一つのゲームは、打つ順にマスを並べた配列で表す
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { after, before, describe, test } from 'node:test'
import { launch, serve } from './browser.mjs'
import { judge, LINES, reachable, weakCandidates } from './oracle.mjs'

const app = join(import.meta.dirname, '../app')
const Rules = createRequire(import.meta.url)(join(app, 'rules.js'))

const YOU = 'o' // 反復 1 では、遊ぶ人の印は ○、相手はよわいに固定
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

// 一手ごとの盤面
function boardsOf(game, first) {
  const board = Array(9).fill(null)
  return game.map((i, n) => {
    board[i] = (n % 2 === 0) === (first === 'you') ? YOU : CPU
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

const open = (games, screen = 'phone', url = server.url) => browser.open(url, { screen, random: randomFor(games) })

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
async function play(page, game, first, { screen = 'phone', from = 0, until = game.length } = {}) {
  for (let n = from; n < until; n++) {
    const mine = (n % 2 === 0) === (first === 'you')
    if (mine) await press(page, id(game[n]), screen)
    else await page.waitFor((selector) => !document.querySelector(selector).getAttribute('aria-label').endsWith('空き'), id(game[n]))
  }
  assert.deepEqual((await state(page)).board, until ? boardsOf(game, first)[until - 1] : Array(9).fill(null))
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
