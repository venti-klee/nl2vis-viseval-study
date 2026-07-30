#!/usr/bin/env node
"use strict";

const fs = require("fs");
const path = require("path");
const readline = require("readline");

function arg(name) {
  const index = process.argv.indexOf(name);
  if (index < 0 || index + 1 >= process.argv.length) {
    throw new Error(`Missing argument: ${name}`);
  }
  return process.argv[index + 1];
}

function optionalArg(name) {
  const index = process.argv.indexOf(name);
  return index < 0 || index + 1 >= process.argv.length
    ? null
    : process.argv[index + 1];
}

async function main() {
  const jobsPath = path.resolve(arg("--jobs"));
  const outputPath = path.resolve(arg("--output"));
  const projectRoot = path.resolve(arg("--project-root"));
  const depsDir = path.resolve(arg("--deps"));
  const svgDirArg = optionalArg("--svg-dir");
  const svgDir = svgDirArg ? path.resolve(svgDirArg) : null;
  const vega = require(path.join(depsDir, "vega.min.js"));
  const vegaLite = require(path.join(depsDir, "vega-lite.min.js"));

  fs.mkdirSync(path.dirname(outputPath), { recursive: true });
  if (svgDir) fs.mkdirSync(svgDir, { recursive: true });
  const output = fs.createWriteStream(outputPath, { encoding: "utf8" });
  const lines = readline.createInterface({
    input: fs.createReadStream(jobsPath, { encoding: "utf8" }),
    crlfDelay: Infinity,
  });

  let count = 0;
  let compiledCount = 0;
  let renderedCount = 0;
  let skippedCount = 0;
  for await (const line of lines) {
    if (!line.trim()) continue;
    const item = JSON.parse(line);
    const result = {
      sample_id: item.sample_id,
      compile_pass: null,
      render_pass: null,
      nonempty_render: null,
      graphics_symbols: null,
      warnings: [],
      error: null,
    };
    count += 1;
    if (item.spec === null) {
      skippedCount += 1;
      output.write(JSON.stringify(result) + "\n");
      continue;
    }

    let view = null;
    const logs = [];
    try {
      const logger = vega.logger(
        vega.Warn,
        "warn",
        (_method, prefix, values) => {
          logs.push(
            `${prefix}: ${values
              .map((value) =>
                typeof value === "string" ? value : JSON.stringify(value),
              )
              .join(" ")}`,
          );
        },
      );
      const boundSpec = structuredClone(item.spec);
      const datasets = {};
      for (const table of item.tables) {
        const csvPath = path.resolve(projectRoot, table.path);
        const csvText = fs.readFileSync(csvPath, "utf8");
        datasets[table.name] = vega.read(csvText, { type: "csv", parse: "auto" });
      }
      if (item.tables.length > 0) {
        datasets.source = datasets[item.tables[0].name];
      }
      boundSpec.datasets = datasets;

      const compiled = vegaLite.compile(boundSpec, { logger }).spec;
      result.compile_pass = true;
      compiledCount += 1;
      const runtime = vega.parse(compiled);
      view = new vega.View(runtime, { renderer: "none" });
      view.logger(logger);
      const svg = await view.toSVG();
      if (svgDir) {
        fs.writeFileSync(path.join(svgDir, `${item.sample_id}.svg`), svg, "utf8");
      }
      result.render_pass = true;
      renderedCount += 1;
      result.graphics_symbols = (svg.match(/role="graphics-symbol"/g) || []).length;
      result.nonempty_render = result.graphics_symbols > 0;
      if (!result.nonempty_render) {
        result.error = "Rendered SVG contains no graphical data marks";
      }
    } catch (error) {
      if (result.compile_pass === null) result.compile_pass = false;
      else result.render_pass = false;
      result.error = `${error.name || "Error"}: ${error.message || String(error)}`;
    } finally {
      result.warnings = logs;
      if (view) view.finalize();
    }
    output.write(JSON.stringify(result) + "\n");
    if (count % 100 === 0) {
      process.stdout.write(
        `processed=${count}, compile=${compiledCount}, render=${renderedCount}, skipped=${skippedCount}\n`,
      );
    }
  }
  await new Promise((resolve, reject) => {
    output.end(resolve);
    output.on("error", reject);
  });
  process.stdout.write(
    `complete=${count}, compile=${compiledCount}, render=${renderedCount}, skipped=${skippedCount}\n`,
  );
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exitCode = 1;
});
