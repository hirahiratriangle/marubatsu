#!/usr/bin/env node
// 録画のデータから、制作の様子を MP4 にする（movie.yml が、部隊の活動が完全に終わったときに呼ぶ）。
//
//   node .github/scripts/movie.mjs --data <film-data.mjs が書いた .js> --out <MP4 の場所> [--size 1280x720]
//
// フィルムの画面（.github/scripts/film/。可視化ツールの録画の再生と同じ画面）を Chrome で開き、
// こま（出来事の時刻）を 1 枚ずつ描いて PNG に撮り、それぞれを画面の再生の「ふつう」と同じ間（0.4 秒）ずつ見せる
// MP4 に ffmpeg でまとめる（画面の動きが分かればよく、文章を読み切れる速さにはしない）。再生の時間を待たずに作れる。
// 外への通信はしない（フィルムの画面とデータは、作業用の一時の場所に置いて開く）。
// Chrome（CHROME）・puppeteer-core（AGENTORG_SHOT_DIR）・ffmpeg は movie.yml が用意する。
// このファイルは起こす仕組みの一部で、人間だけが変える（憲法第4条6）。
import { execFileSync } from 'node:child_process'
import { copyFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const args = process.argv.slice(2)
const arg = (name, def = null) => {
  const i = args.indexOf(name)
  return i >= 0 ? args[i + 1] : def
}
const data = arg('--data')
const out = arg('--out')
const [width, height] = arg('--size', '1280x720').split('x').map(Number)
const dir = process.env.AGENTORG_SHOT_DIR
const chrome = process.env.CHROME
if (!data || !out || !dir || !chrome) {
  console.error('--data・--out と、撮影の用意（AGENTORG_SHOT_DIR・CHROME）が要る')
  process.exit(2)
}

// フィルムの画面を一時の場所に組み立てる
const work = mkdtempSync(join(process.env.RUNNER_TEMP || tmpdir(), 'film-'))
const film = join(dirname(fileURLToPath(import.meta.url)), 'film')
copyFileSync(join(film, 'film.js'), join(work, 'film.js')) // 見た目（CSS）も film.js の中にある
copyFileSync(resolve(data), join(work, 'data.js'))
writeFileSync(
  join(work, 'index.html'),
  `<!DOCTYPE html><html lang="ja"><head><meta charset="UTF-8"></head>` +
    `<body><div id="root" data-repo="${process.env.GITHUB_REPOSITORY || ''}"></div>` +
    `<script src="data.js"></script><script src="film.js"></script></body></html>`,
)
const frames = join(work, 'frames')
mkdirSync(frames)

const puppeteer = createRequire(resolve(dir, 'package.json'))('puppeteer-core')
const browser = await puppeteer.launch({ executablePath: chrome, args: ['--no-sandbox', '--allow-file-access-from-files'] })
const list = []
try {
  const tab = await browser.newPage()
  await tab.setViewport({ width, height, deviceScaleFactor: 1 })
  await tab.setRequestInterception(true)
  tab.on('request', (r) => (r.url().startsWith('file://') || r.url().startsWith('data:') ? r.continue() : r.abort()))
  tab.on('pageerror', (e) => console.error(`画面のエラー：${e.message}`))
  await tab.goto(pathToFileURL(join(work, 'index.html')).href)
  const count = await tab.evaluate(() => window.__AGENTORG_FILM__.moments.length)
  for (let i = 0; i < count; i++) {
    if (i > 0) await tab.evaluate((n) => window.__filmGo(n), i)
    await tab.waitForFunction((n) => window.__filmReady && window.__filmReady.at === n, { timeout: 30000 }, i)
    const { stay } = await tab.evaluate(() => window.__filmReady)
    const png = join(frames, `${String(i).padStart(5, '0')}.png`)
    await tab.screenshot({ path: png })
    list.push({ png, stay })
    if ((i + 1) % 50 === 0) console.log(`撮った：${i + 1}/${count}`)
  }
} finally {
  await browser.close()
}

// こまごとに見せる時間を書き、ffmpeg でつなぐ。最後のこまの時間が縮まないよう、
// 最後に同じこまをごく短く足してから、もう一度書く（concat は最後の行の時間を使わないため）
const last = list[list.length - 1].png
const lines = list.flatMap(({ png, stay }) => [`file '${png}'`, `duration ${(stay / 1000).toFixed(3)}`])
lines.push(`file '${last}'`, 'duration 0.04', `file '${last}'`)
writeFileSync(join(work, 'list.txt'), lines.join('\n') + '\n')
execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', join(work, 'list.txt'),
  '-vf', 'fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p', '-c:v', 'libx264', '-movflags', '+faststart', resolve(out)], { stdio: 'inherit' })
rmSync(work, { recursive: true, force: true })
const seconds = list.reduce((s, f) => s + f.stay, 0) / 1000
console.log(`動画にした：${out}（こま ${list.length}、${Math.floor(seconds / 60)}分${Math.round(seconds % 60)}秒）`)
