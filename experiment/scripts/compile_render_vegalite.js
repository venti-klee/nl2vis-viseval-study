#!/usr/bin/env node
"use strict";

const fs = require("fs");
const path = require("path");

function arg(name) {
  const index = process.argv.indexOf(name);
  if (index < 0 || index + 1 >= process.argv.length) {
    throw new Error(`Missing argument: ${name}`);
  }
  return process.argv[index + 1];
}

async function main() {
  const bundlePath = path.resolve(arg("--bundle"));
  const outputPath = path.resolve(arg("--output"));
  const svgDir = path.resolve(arg("--svg-dir"));
  const depsDir = path.resolve(arg("--deps"));
  const vega = require(path.join(depsDir, "vega.min.js"));
  const vegaLite = require(path.join(depsDir, "vega-lite.min.js"));
  const bundle = JSON.parse(fs.readFileSync(bundlePath, "utf8"));
  fs.mkdirSync(path.dirname(outputPath), { recursive: true });
  fs.mkdirSync(svgDir, { recursive: true });

  const results = [];
  for (const item of bundle) {
    const result = {
      sample_id: item.sample_id,
      compile_pass: null,
      render_pass: null,
      nonempty_render: null,
      graphics_symbols: null,
      error: null,
    };
    if (item.spec === null) {
      results.push(result);
      continue;
    }
    try {
      const compiled = vegaLite.compile(item.spec).spec;
      result.compile_pass = true;
      const runtime = vega.parse(compiled);
      const view = new vega.View(runtime, { renderer: "none" });
      const svg = await view.toSVG();
      fs.writeFileSync(path.join(svgDir, `${item.sample_id}.svg`), svg, "utf8");
      result.render_pass = true;
      result.graphics_symbols = (svg.match(/role="graphics-symbol"/g) || []).length;
      result.nonempty_render = result.graphics_symbols > 0;
      if (!result.nonempty_render) {
        result.error = "Rendered SVG contains no graphical data marks";
      }
      view.finalize();
    } catch (error) {
      if (result.compile_pass === null) result.compile_pass = false;
      else result.render_pass = false;
      result.error = `${error.name || "Error"}: ${error.message || String(error)}`;
    }
    results.push(result);
  }
  fs.writeFileSync(
    outputPath,
    results.map((item) => JSON.stringify(item)).join("\n") + "\n",
    "utf8",
  );
  const compiled = results.filter((item) => item.compile_pass === true).length;
  const rendered = results.filter((item) => item.render_pass === true).length;
  const skipped = results.filter((item) => item.compile_pass === null).length;
  process.stdout.write(`compile=${compiled}, render=${rendered}, skipped=${skipped}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exitCode = 1;
});
