import {readFile} from "node:fs/promises";
import {capture} from "../blind/capture_lib.mjs";

async function load(name) {
  return JSON.parse(await readFile(new URL(name, import.meta.url), "utf8"));
}

const task = await taskSpace("Adaptive search recall follow-up");
try {
  const primary = await load("./inputs.json");
  await capture(primary, new URL("./capture.replay.json", import.meta.url), task);
  for (const [name, spec] of Object.entries(await load("./additional-inputs.json"))) {
    await capture(spec, new URL(`./${name}.capture.replay.json`, import.meta.url), task);
  }
} finally {
  await task.finish({keep:[]});
}
