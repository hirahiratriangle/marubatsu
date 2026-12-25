// 道具そのもののテスト。app/ は使わない。
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, before, test } from 'node:test'
import { launch, serve } from './browser.mjs'
import { judge, LINES, reachable } from './oracle.mjs'

test('答え合わせ：列は 8 本、盤面は 8,533、局面は 9,040（要件の D1・A3・D11）', () => {
  const { boards, positions } = reachable()
  assert.deepEqual([LINES.length, boards.length, positions.length], [8, 8533, 9040])
})

test('答え合わせ：続く・勝ち・2 本そろう・引き分けを見分ける（D4）', () => {
  const read = (text) => judge([...text].map((mark) => (mark === '-' ? null : mark)))
  assert.deepEqual(read('ooxxxo-ox'), { result: 'playing', lines: [] })
  assert.deepEqual(read('oxxo--o--'), { result: 'o', lines: [[0, 3, 6]] })
  assert.deepEqual(read('ooooxxoxx'), { result: 'o', lines: [[0, 1, 2], [0, 3, 6]] })
  assert.deepEqual(read('oxooxxxoo'), { result: 'draw', lines: [] })
})

const PAGE = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<link rel="icon" href="data:,"><style>body { margin: 0 } button { display: block; width: 100px; height: 100px; border: 0; padding: 0; background: #0a141e }</style>
<button id="b"></button><p id="log"></p><script src="page.js"></script>`
const SCRIPT = `
const log = document.querySelector('#log')
document.querySelector('#b').addEventListener('click', (e) => { log.textContent += e.pointerType + Math.random() + ';' })
setTimeout(() => { log.textContent += 'late;' }, 9 * 60 * 1000)`

let dir, server, browser
before(async () => {
  dir = mkdtempSync(join(tmpdir(), 'marubatsu-page-'))
  writeFileSync(join(dir, 'index.html'), PAGE)
  writeFileSync(join(dir, 'page.js'), SCRIPT)
  server = await serve(dir)
  browser = await launch()
})
after(async () => {
  await browser?.close()
  await server?.close()
  if (dir) rmSync(dir, { recursive: true })
})

test('D10：枠つきの携帯の画面で、指のタップが届き、乱数を差し替えられる', async () => {
  const page = await browser.open(server.url, { random: [0.25, 0.5] })
  assert.deepEqual(await page.evaluate(() => [innerWidth, innerHeight, devicePixelRatio, origin]), [360, 640, 1, 'null'])
  await page.tap('#b')
  await page.tap('#b')
  await page.waitFor(() => document.querySelector('#log').textContent.endsWith('0.5;'))
  assert.equal(await page.text('#log'), 'touch0.25;touch0.5;')
  assert.equal(await page.randomCalls(), 2)
  assert.deepEqual((await page.shot('#b')).at(50, 50), [10, 20, 30])
  assert.deepEqual(page.requests.filter((url) => !url.startsWith('data:')), [server.url, `${server.url}page.js`])
  assert.deepEqual([page.errors, await page.violations()], [[], []])
})

test('D12：マウスの画面で、マウスとキーが届く', async () => {
  const page = await browser.open(server.url, { screen: 'mouse', random: [0.25, 0.5] })
  await page.mouseMove('#b')
  await page.mouseDown('#b')
  await page.mouseUp('#b')
  await page.keyDown('Enter')
  await page.keyUp('Enter')
  await page.waitFor(() => document.querySelector('#log').textContent.endsWith('0.5;'))
  assert.match(await page.text('#log'), /^mouse0\.25;/)
})

test('仮想の時間で 10 分進めると、9 分後に動くものが動く', async () => {
  const page = await browser.open(server.url)
  assert.equal(await page.text('#log'), '')
  await page.advance(10 * 60 * 1000)
  assert.equal(await page.text('#log'), 'late;')
  assert.equal((await page.shot()).width, 360)
})

test('画面の例外と、外への送信が止められたことに気づく（A1・A12 で使う）', async () => {
  const page = await browser.open(server.url)
  await page.evaluate(() => { fetch('https://example.invalid/').catch(() => {}); setTimeout(() => { throw new Error('わざと') }) })
  await page.waitFor(() => __test.violations.length > 0)
  assert.match((await page.violations())[0], /^connect-src https:\/\/example\.invalid/)
  assert.ok(page.errors.some((text) => text.includes('わざと')))
})
