import {execFileSync} from "node:child_process";
import {mkdir} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import {runStage} from "./collect.mjs";
import {readPages, prepareBlindPacket} from "./read_pages.mjs";

const stage = new URL(import.meta.url).searchParams.get("stage") ?? "live";
if (!["initial", "corrected", "reserve", "additional", "live"].includes(stage)) {
  throw new Error("Unknown benchmark stage");
}
const work = new URL("../../runs/blind-portals/", import.meta.url);
await mkdir(work, {recursive:true});
const name = stage + "-replay";
const captured = new URL(name + ".json", work);
const task = await taskSpace("Blind portal comparison replay");
try {
  const readLinks = new Map();
  await runStage(task, stage, readLinks, captured);
  execFileSync("python", ["-X", "utf8", fileURLToPath(new URL("./select_pages.py", import.meta.url)),
    stage, name, "--capture", fileURLToPath(captured), "--output-dir", fileURLToPath(work)]);
  await readPages(task, name, [], stage === "live" ? readLinks : new Map());
  await prepareBlindPacket(name, stage === "live");
} finally {
  await task.finish({keep:[]});
}
