import {execFileSync} from "node:child_process";
import {mkdir, readFile, writeFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import {runStage} from "./collect.mjs";
import {readPages, prepareBlindPacket, readProspectivePages} from "./read_pages.mjs";
import {hash, parseJson, POLICY_VERSION, validateCases, writeJson} from "./prospective.mjs";

const params = new URL(import.meta.url).searchParams;
const stage = params.get("stage") ?? "live";
const work = new URL("../../runs/blind-portals/", import.meta.url);
const selector = fileURLToPath(new URL("./select_pages.py", import.meta.url));

function followupPlanner(snapshot) {
  return record => {
    const output = execFileSync("python", ["-B", "-X", "utf8", fileURLToPath(snapshot), "--plan-followup"], {
      input: JSON.stringify(record),
      encoding: "utf8",
      stdio: ["pipe", "pipe", "pipe"],
      timeout: 5000
    });
    const {use_broad_google} = JSON.parse(output);
    if (typeof use_broad_google !== "boolean") throw new Error("Invalid production planner response");
    return use_broad_google;
  };
}

async function captureProspective(directory, name, followup, suite) {
  const file = name => new URL(name, directory);
  const inputPrefix = suite === "confirm" ? "prospective-confirm" : "prospective";
  const source = "../../scripts/search_run.py";
  const sources = ["./run.mjs", "./collect.mjs", "./prospective.mjs", "./read_pages.mjs", "./select_pages.py",
    "../blind/article_url.mjs", "../../scripts/korean_portals.mjs"];
  const [cases, protocol, ranker, collectorFiles] = await Promise.all([
    readFile(new URL(`./${inputPrefix}-cases.json`, import.meta.url)),
    readFile(new URL(`./${inputPrefix}-protocol.md`, import.meta.url)),
    readFile(new URL(source, import.meta.url)),
    Promise.all(sources.map(async path => [path, hash(await readFile(new URL(path, import.meta.url)))]))
  ]);
  const topics = parseJson(cases);
  validateCases(topics);
  await mkdir(work, {recursive: true});
  await mkdir(directory);
  await writeFile(file("cases.snapshot.json"), cases);
  const rankerFile = file("search_run.snapshot.py");
  await writeFile(rankerFile, ranker);
  const planner = followup === "production" ? followupPlanner(rankerFile) : undefined;
  if (planner) planner({query: "offline-preflight", results: [], topic_terms: [], subject_terms: []});
  const task = await taskSpace("Prospective blind portal search capture");
  const links = new Map(), capture = file("prospective.json"), referrals = file("referrals.private.json");
  try {
    await runStage(task, "prospective", links, capture, {topics, planner});
  } finally {
    await task.finish({keep:[]});
  }
  await writeJson(referrals, [...links]);
  // This manifest is the completion marker and is written only after all search attempts finish.
  await writeJson(file("prospective-manifest.json"), {
    schema: 1, stage: "prospective", run: name, suite,
    collectorVersion: "prospective-rendered-v1", collectorFiles: Object.fromEntries(collectorFiles),
    searchPolicyVersion: POLICY_VERSION, followup,
    casesSha256: hash(cases), protocolSha256: hash(protocol),
    ranker: {source: "scripts/search_run.py", sha256: hash(ranker)},
    captureSha256: hash(await readFile(capture)), referralsSha256: hash(await readFile(referrals))
  });
  console.log(name, "capture complete");
}

async function openProspective(directory, name) {
  const file = name => new URL(name, directory);
  const [manifest, selected, capture, opens, selections, referrals] = await Promise.all([
    "prospective-manifest.json", "selection-checkpoint.json", "prospective.json",
    "prospective-opens.json", "prospective-selections.json", "referrals.private.json"
  ].map(name => readFile(file(name))));
  const meta = parseJson(manifest), checkpoint = parseJson(selected);
  if (meta.schema !== 1 || meta.stage !== "prospective" || meta.run !== name ||
      hash(capture) !== meta.captureSha256 || checkpoint.captureSha256 !== meta.captureSha256 ||
      hash(opens) !== checkpoint.opens || hash(selections) !== checkpoint.selections ||
      hash(referrals) !== meta.referralsSha256) {
    throw new Error("Prospective capture or selections changed");
  }
  const links = new Map(parseJson(referrals));
  // Once an opening attempt starts, a rerun could double-spend its opens.
  await writeFile(file("open.lock"), "", {flag: "wx"});
  if (!parseJson(opens).length) {
    await readProspectivePages(null, directory, links);
    return;
  }
  const task = await taskSpace("Prospective blind portal selected reads");
  try {
    await readProspectivePages(task, directory, links);
  } finally {
    await task.finish({keep:[]});
  }
}

const suite = params.get("suite") ?? "default";
if (params.has("suite") && (stage !== "prospective" || params.get("mode") !== "capture-only")) {
  throw new Error("Set suite only for prospective mode=capture-only.");
}
if (params.getAll("suite").length > 1 || !["default", "confirm"].includes(suite)) {
  throw new Error("Expected a single suite=default or suite=confirm.");
}

if (stage === "prospective") {
  const mode = params.get("mode");
  const run = params.get("run") ?? "replay";
  const followup = params.get("followup") ?? "legacy";
  if (!/^[a-z0-9][a-z0-9-]{0,47}$/.test(run) || !["legacy", "production"].includes(followup) ||
      !["capture-only", "resume-select", "resume-open"].includes(mode) ||
      (mode !== "capture-only" && params.has("followup"))) {
    throw new Error("Expected prospective mode=capture-only, resume-select, or resume-open. Set followup only at capture.");
  }
  const name = "prospective-" + run;
  const directory = new URL(name + "/", work);
  if (mode === "capture-only") await captureProspective(directory, name, followup, suite);
  else if (mode === "resume-select") {
    execFileSync("python", ["-B", "-X", "utf8", selector, "prospective", "prospective", "--capture",
      fileURLToPath(new URL("prospective.json", directory))], {stdio: "inherit"});
    console.log(name, "offline selection complete");
  } else await openProspective(directory, name);
} else {
  if (!["initial", "corrected", "reserve", "additional", "live"].includes(stage)) {
    throw new Error("Unknown benchmark stage");
  }
  await mkdir(work, {recursive:true});
  const name = stage + "-replay";
  const captured = new URL(name + ".json", work);
  const task = await taskSpace("Blind portal comparison replay");
  try {
    const readLinks = new Map();
    await runStage(task, stage, readLinks, captured);
    execFileSync("python", ["-X", "utf8", selector,
      stage, name, "--capture", fileURLToPath(captured), "--output-dir", fileURLToPath(work)]);
    await readPages(task, name, [], stage === "live" ? readLinks : new Map());
    await prepareBlindPacket(name, stage === "live");
  } finally {
    await task.finish({keep:[]});
  }
}
