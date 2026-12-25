// 部隊の様子を 1 こま録画する（すべての活動が終わったときに movie.yml が呼ぶ）。
// 可視化ツール（プラグイン agentorg の dashboard/src/）から npm run build:recorder で作ったもの。直接直さない。
import { createHash } from "node:crypto";
import { existsSync, statSync, readdirSync, readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { gzipSync } from "node:zlib";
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
const SNAPSHOTS = "snapshots";
function digestBody(raw) {
  const { fetchedAt, since, ...rest } = raw;
  return JSON.stringify(rest);
}
function jstDay(iso) {
  return new Date(Date.parse(iso) + 9 * 36e5).toISOString().slice(0, 10);
}
function snapshotPath(iso, digest) {
  const stamp = iso.replace(/\.\d+Z$/, "Z").replace(/:/g, "-");
  return `${SNAPSHOTS}/${jstDay(iso)}/${stamp}-${digest.slice(0, 12)}.json.gz`;
}
function parseSnapshotName(name) {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2})-(\d{2})-(\d{2})Z-([0-9a-f]{12})\.json\.gz$/.exec(name);
  if (!m) return { at: null };
  return { at: `${m[1]}T${m[2]}:${m[3]}:${m[4]}Z`, digest: m[5] };
}
const DAYS = 14;
function lastDigest(records) {
  let days = [];
  try {
    days = readdirSync(join(records, SNAPSHOTS)).sort();
  } catch {
    return null;
  }
  for (const day of days.reverse()) {
    const names = readdirSync(join(records, SNAPSHOTS, day)).map((n) => parseSnapshotName(n)).filter((p) => p.at).sort((a, b) => a.at.localeCompare(b.at));
    if (names.length) return names[names.length - 1].digest;
  }
  return null;
}
function save(records, raw) {
  const digest = createHash("sha256").update(digestBody(raw)).digest("hex");
  if (lastDigest(records) === digest.slice(0, 12)) return { status: "same" };
  const path = snapshotPath(raw.fetchedAt, digest);
  mkdirSync(dirname(join(records, path)), { recursive: true });
  writeFileSync(join(records, path), gzipSync(JSON.stringify(raw)));
  return { status: "recorded", path };
}
async function main(argv = process.argv.slice(2), env = process.env) {
  const i = argv.indexOf("--records");
  const records = i >= 0 ? argv[i + 1] : null;
  const repo = env.GITHUB_REPOSITORY;
  if (!records || !repo) throw new Error("--records と GITHUB_REPOSITORY が要る");
  const raw = await fetchRaw(makeGet(repo, env.GH_TOKEN, records), DAYS);
  const result = save(records, raw);
  console.log(result.status === "recorded" ? `録画した：${result.path}` : "前と同じ姿なので録画しない");
  return result;
}
if (import.meta.url === `file://${process.argv[1]}`) {
  main().catch((e) => {
    console.log(`::warning::録画できなかった：${e.message}`);
  });
}
export {
  DAYS,
  lastDigest,
  main,
  makeGet,
  save
};
