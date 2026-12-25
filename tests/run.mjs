// テストを流す（test.sh から呼ぶ）。落ちたもののほかに、次も失敗にする。
// - 一つも流れなかった、skip・todo がある（node --test は、どちらも成功で終わる）
// - バックログで「済」の条件に、通ったテストがない。条件のテストの名前は「A1 …」のように番号で始める
//   （テストの欄が「確かめ：」で始まる条件は、手で確かめるものなので除く）
//
//   node tests/run.mjs [テストのファイル…]   書かなければ tests/ の *.test.mjs すべて
import { readdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { run } from 'node:test'
import { spec } from 'node:test/reporters'

const root = join(import.meta.dirname, '..')

function doneConditions() {
  const dir = join(root, 'docs/backlog')
  return readdirSync(dir).filter((name) => /^\d+\.md$/.test(name)).flatMap((name) =>
    readFileSync(join(dir, name), 'utf8').split('\n')
      .map((line) => line.split('|').map((cell) => cell.trim()))
      .filter(([, id, , , state, , test]) => /^A\d+$/.test(id) && state === '済' && !test.startsWith('確かめ：'))
      .map(([, id]) => id))
}

const given = process.argv.slice(2)
const files = given.length
  ? given.map((name) => resolve(name))
  : readdirSync(import.meta.dirname).filter((name) => name.endsWith('.test.mjs')).map((name) => join(import.meta.dirname, name))

const passed = new Set()
const problems = []
const stream = run({ files })
stream.on('test:pass', ({ name, skip, todo }) => {
  if (skip !== undefined || todo !== undefined) problems.push(`流していない（skip か todo）：${name}`)
  else if (!files.includes(resolve(name))) passed.add(name)
})
stream.on('test:fail', ({ name }) => problems.push(`落ちた：${name}`))
stream.on('end', () => {
  if (passed.size === 0) problems.push('通ったテストが一つもない')
  for (const id of doneConditions()) {
    if (![...passed].some((name) => name.startsWith(`${id} `))) problems.push(`バックログで「済」の ${id} に、通ったテストがない`)
  }
  for (const problem of problems) console.error(`NG ${problem}`)
  if (problems.length) process.exitCode = 1
  else console.log(`OK 通ったテスト ${passed.size} 件`)
})
stream.compose(spec).pipe(process.stdout)
