// 動画のもとになる録画のデータを作る（movie.yml が、部隊の活動が完全に終わったときに呼ぶ）。
// 可視化ツール（プラグイン agentorg の dashboard/src/）から npm run build:recorder で作ったもの。直接直さない。
import { existsSync, statSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
const RAW_VERSION = 1;
async function list(get, path, pages = 5) {
  const out = [];
  const sep = path.includes("?") ? "&" : "?";
  for (let p = 1; p <= pages; p++) {
    const rows = await get(`${path}${sep}per_page=100&page=${p}`);
    out.push(...rows);
    if (rows.length < 100) break;
  }
  return out;
}
async function agentFilesOf(get) {
  const files = await get("/contents/.claude/agents", { optional: true }) || [];
  const names = files.filter((f) => f.name.endsWith(".md")).map((f) => f.name.slice(0, -3)).sort();
  const texts = await Promise.all(names.map((n) => get(`/contents/.claude/agents/${n}.md`, { raw: true, optional: true })));
  return names.map((name, i) => ({ name, text: texts[i] || "" }));
}
async function recordTexts(get, dir, n) {
  const files = await get(`/contents/${dir}?ref=records`, { optional: true });
  if (!Array.isArray(files)) return [];
  const picked = files.filter((f) => f.name.endsWith(".jsonl")).sort((a, b) => b.name.localeCompare(a.name)).slice(0, n);
  return (await Promise.all(picked.map((f) => get(`/contents/${f.path}?ref=records`, { raw: true, optional: true })))).filter(Boolean);
}
async function fetchRaw(get, days, now = /* @__PURE__ */ new Date()) {
  const fetchedAt = now.toISOString();
  const since = new Date(Date.parse(fetchedAt) - days * 864e5).toISOString();
  const [constitution, kit, agentFiles, enabled, runs, wakes, guard, usage, issues, comments, reviewComments, developPRs] = await Promise.all([
    get("/contents/CONSTITUTION.md", { raw: true, optional: true }),
    // 一式を入れたときの値（agentorg の install.py が残す）
    get("/contents/.claude/agentorg.json", { raw: true, optional: true }),
    agentFilesOf(get),
    get("/actions/variables/AGENTS_ENABLED", { optional: true }),
    get("/actions/workflows/agents.yml/runs?per_page=60", { optional: true }),
    recordTexts(get, "wakes", Math.max(2, days + 1)),
    recordTexts(get, "guard", 10),
    // 制作ごとに見るので、期間によらずに読む（1 ファイルが 1 日分）
    recordTexts(get, "usage", 60),
    list(get, `/issues?state=all&sort=updated&direction=desc&since=${since}`),
    list(get, `/issues/comments?sort=created&direction=desc&since=${since}`),
    list(get, `/pulls/comments?sort=created&direction=desc&since=${since}`, 2),
    list(get, "/pulls?state=open&base=develop", 1)
  ]);
  const prs = {};
  await Promise.all(
    developPRs.map(async (pr) => {
      const [cs, rs, commits, files] = await Promise.all([
        list(get, `/issues/${pr.number}/comments`, 3),
        list(get, `/pulls/${pr.number}/reviews`, 2),
        list(get, `/pulls/${pr.number}/commits`, 3),
        // だれが見るか（3体か全員か）に使う
        list(get, `/pulls/${pr.number}/files`, 1)
      ]);
      prs[pr.number] = { comments: cs, reviews: rs, commits, files };
    })
  );
  return {
    version: RAW_VERSION,
    fetchedAt,
    since,
    constitution,
    kit,
    agentFiles,
    enabled,
    runs,
    wakes,
    guard,
    usage,
    issues,
    comments,
    reviewComments,
    developPRs,
    prs
  };
}
function localRecords(records, path, raw) {
  const rel = decodeURIComponent(path.replace(/^\/contents\//, "").replace(/\?ref=records$/, ""));
  const full = join(records, rel);
  if (!existsSync(full)) return null;
  if (statSync(full).isDirectory()) {
    return readdirSync(full).map((name) => ({ name, path: `${rel}/${name}`, type: statSync(join(full, name)).isDirectory() ? "dir" : "file" }));
  }
  return raw ? readFileSync(full, "utf8") : JSON.parse(readFileSync(full, "utf8"));
}
function makeGet(repo, token, records = null) {
  return async (path, { raw = false, optional = false } = {}) => {
    if (records && /^\/contents\/.*\?ref=records$/.test(path)) {
      const found = localRecords(records, path, raw);
      if (found === null && !optional) throw new Error(`${path}：ない`);
      return found;
    }
    const r = await fetch(`https://api.github.com/repos/${repo}${path}`, {
      headers: {
        Accept: raw ? "application/vnd.github.raw" : "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "agentorg-recorder",
        ...token ? { Authorization: `Bearer ${token}` } : {}
      }
    });
    if (!r.ok) {
      if (optional) return null;
      throw new Error(`${path}：${r.status}`);
    }
    return raw ? r.text() : r.json();
  };
}
const ms = (s) => s ? Date.parse(s) : NaN;
function momentsOf(raw) {
  const ts = /* @__PURE__ */ new Set();
  const add = (s) => {
    const x = ms(s);
    if (!Number.isNaN(x)) ts.add(x);
  };
  for (const i of raw.issues) {
    add(i.created_at);
    add(i.closed_at);
    add(i.pull_request?.merged_at);
  }
  for (const c of [...raw.comments, ...raw.reviewComments]) add(c.created_at);
  for (const d of Object.values(raw.prs || {})) for (const r of d.reviews || []) add(r.submitted_at);
  const since = ms(raw.since);
  return [...ts].filter((x) => Number.isNaN(since) || x >= since).sort((a, b) => a - b);
}
const DAY = 864e5;
function filmMoments(raw, since) {
  const from = Date.parse(since);
  return momentsOf(raw).filter((t) => t >= from);
}
async function main(argv = process.argv.slice(2), env = process.env) {
  const arg = (name) => {
    const i = argv.indexOf(name);
    return i >= 0 ? argv[i + 1] : null;
  };
  const number = Number(arg("--issue"));
  const out = arg("--out");
  const repo = env.GITHUB_REPOSITORY;
  if (!number || !out || !repo) throw new Error("--issue と --out と GITHUB_REPOSITORY が要る");
  const get = makeGet(repo, env.GH_TOKEN);
  const issue = await get(`/issues/${number}`);
  const days = Math.ceil((Date.now() - Date.parse(issue.created_at)) / DAY) + 1;
  const raw = await fetchRaw(get, days);
  const moments = filmMoments(raw, issue.created_at);
  if (!moments.length) throw new Error("こまがない");
  const film = { raw, moments, issue: { number, title: issue.title } };
  writeFileSync(out, `window.__AGENTORG_FILM__ = ${JSON.stringify(film)};
`);
  console.log(`こま：${moments.length}（${new Date(moments[0]).toISOString()} から ${new Date(moments[moments.length - 1]).toISOString()} まで）`);
  return film;
}
if (import.meta.url === `file://${process.argv[1]}`) {
  main().catch((e) => {
    console.error(`動画のもとを作れなかった：${e.message}`);
    process.exit(1);
  });
}
export {
  filmMoments,
  main
};
