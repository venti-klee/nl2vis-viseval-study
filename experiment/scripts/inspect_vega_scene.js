#!/usr/bin/env node
"use strict";

const fs = require("fs");
const path = require("path");

async function main() {
  const jobsPath = path.resolve(process.argv[2]);
  const wanted = process.argv[3];
  const depsDir = path.resolve(process.argv[4]);
  const projectRoot = path.resolve(process.argv[5]);
  const vega = require(path.join(depsDir, "vega.min.js"));
  const vegaLite = require(path.join(depsDir, "vega-lite.min.js"));
  const item = fs
    .readFileSync(jobsPath, "utf8")
    .trim()
    .split(/\r?\n/)
    .map(JSON.parse)
    .find((candidate) => candidate.sample_id === wanted);
  if (!item || !item.spec) throw new Error("sample/spec not found");

  const spec = structuredClone(item.spec);
  spec.datasets = {};
  for (const table of item.tables) {
    const csv = fs.readFileSync(path.resolve(projectRoot, table.path), "utf8");
    spec.datasets[table.name] = vega.read(csv, { type: "csv", parse: "auto" });
  }
  spec.datasets.source = spec.datasets[item.tables[0].name];
  const compiled = vegaLite.compile(spec).spec;
  const view = new vega.View(vega.parse(compiled), { renderer: "none" });
  await view.runAsync();

  const nodes = [];
  function walk(node, depth = 0) {
    if (!node || typeof node !== "object") return;
    const datum = node.datum && typeof node.datum === "object" ? node.datum : null;
    if (node.mark || datum) {
      nodes.push({
        depth,
        marktype: node.mark && node.mark.marktype,
        role: node.mark && node.mark.role,
        datum,
        x: node.x,
        y: node.y,
        x2: node.x2,
        y2: node.y2,
        width: node.width,
        height: node.height,
        fill: node.fill,
      });
    }
    if (Array.isArray(node.items)) {
      for (const child of node.items) walk(child, depth + 1);
    }
  }
  walk(view.scenegraph().root);
  console.log(
    JSON.stringify(
      {
        sample_id: item.sample_id,
        original_spec: item.spec,
        compiled_data_names: (compiled.data || []).map((data) => data.name),
        compiled_marks: compiled.marks,
        scene_nodes: nodes.slice(0, 80),
      },
      null,
      2,
    ),
  );
  view.finalize();
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
