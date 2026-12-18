#!/usr/bin/env node
// 画面を画像にする（エージェントが、作った Web 画面を目で確かめるための道具）。
//
//   node .github/scripts/screenshot.mjs <ページ> [手順…]
//
// ページは、このリポジトリの中の HTML（例：app/index.html）。外のサイトは開かない（外部へは出ない）。
// 手順は、書いた順に行う：
//   --size 幅x高さ     画面の大きさ（はじめに書く。既定 800x600）
//   --click セレクタ   その要素を押す
//   --type セレクタ=文字  その入力欄に文字を入れる
//   --key キー名       キーを押す（例：Enter、ArrowLeft）
//   --wait ミリ秒      待つ
//   --shot ファイル名  その時点の画面を PNG にする（何度でも書ける）
//   --text             その時点の画面の文字（document.body.innerText）を出す
// 例：node .github/scripts/screenshot.mjs app/index.html --size 480x480 --shot "$RUNNER_TEMP/1.png" --click "#cell-0" --shot "$RUNNER_TEMP/2.png" --text
//
// 画像は Read で開いて見る。画像は作業ブランチに入れない（$RUNNER_TEMP など、リポジトリの外に置く）。
// 画面の中で起きたエラー（console.error・例外）も出す。
// Chrome（CHROME）と puppeteer-core（AGENTORG_SHOT_DIR）は、起こす仕組み（agents.yml）が用意する。
// このファイルは起こす仕組みの一部で、人間だけが変える（憲法第4条6）。
import { createRequire } from 'node:module'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const args = process.argv.slice(2)
const page = args.shift()
if (!page || page.startsWith('--')) {
  console.error('使い方: node .github/scripts/screenshot.mjs <ページ> [--size 幅x高さ] [--click セレクタ] [--shot ファイル名] …')
  process.exit(2)
}
const file = resolve(page)
if (!file.startsWith(process.cwd()) || !existsSync(file)) {
  console.error(`開けるのは、このリポジトリの中にあるファイルだけです：${page}`)
  process.exit(2)
}
const dir = process.env.AGENTORG_SHOT_DIR
const chrome = process.env.CHROME
if (!dir || !chrome) {
  console.error('撮影の用意（AGENTORG_SHOT_DIR・CHROME）がありません。起こす仕組みの中で動かしてください。')
  process.exit(2)
}
const puppeteer = createRequire(resolve(dir, 'package.json'))('puppeteer-core')

let width = 800
let height = 600
if (args[0] === '--size') {
  ;[width, height] = args[1].split('x').map(Number)
  args.splice(0, 2)
}
const browser = await puppeteer.launch({ executablePath: chrome, args: ['--no-sandbox'] })
try {
  const tab = await browser.newPage()
  tab.on('console', (m) => m.type() === 'error' && console.log(`[画面のエラー] ${m.text()}`))
  tab.on('pageerror', (e) => console.log(`[画面の例外] ${e.message}`))
  // 外への通信は止める（このリポジトリのファイルだけを読む）
  await tab.setRequestInterception(true)
  tab.on('request', (r) => (r.url().startsWith('file://') || r.url().startsWith('data:') ? r.continue() : r.abort()))
  await tab.setViewport({ width, height })
  await tab.goto(pathToFileURL(file).href, { waitUntil: 'load' })
  for (let i = 0; i < args.length; i++) {
    const a = args[i]
    const v = args[i + 1]
    if (a === '--click') await tab.click(v), i++
    else if (a === '--type') {
      const k = v.indexOf('=')
      await tab.type(v.slice(0, k), v.slice(k + 1))
      i++
    } else if (a === '--key') await tab.keyboard.press(v), i++
    else if (a === '--wait') await new Promise((r) => setTimeout(r, Number(v))), i++
    else if (a === '--shot') {
      await tab.screenshot({ path: v })
      console.log(`[画像] ${v}`)
      i++
    } else if (a === '--text') console.log(`[文字]\n${await tab.evaluate(() => document.body.innerText)}`)
    else throw new Error(`知らない手順です：${a}`)
  }
} finally {
  await browser.close()
}
