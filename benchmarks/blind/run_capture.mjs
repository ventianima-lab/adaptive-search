import fs from "node:fs/promises";
import { capture } from "./capture_lib.mjs";

const task = await taskSpace("Adaptive search benchmark");
try {
  const input = JSON.parse(await fs.readFile(new URL("./inputs.json", import.meta.url), "utf8"));
  await capture(input, new URL("./capture.replay.json", import.meta.url), task);
} finally {
  await task.finish({ keep: [] });
}
