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

function unitSpec(spec) {
  if (spec && spec.mark) return spec;
  for (const key of ["layer", "hconcat", "vconcat", "concat"]) {
    if (Array.isArray(spec && spec[key])) {
      for (const child of spec[key]) {
        const found = unitSpec(child);
        if (found) {
          return {
            ...found,
            encoding: { ...(spec.encoding || {}), ...(found.encoding || {}) },
          };
        }
      }
    }
  }
  if (spec && spec.spec) {
    const found = unitSpec(spec.spec);
    if (found) {
      return {
        ...found,
        encoding: { ...(spec.encoding || {}), ...(found.encoding || {}) },
      };
    }
  }
  return null;
}

function markType(mark) {
  return typeof mark === "string" ? mark : mark && mark.type;
}

function fieldDef(definition) {
  return definition && typeof definition === "object" ? definition : {};
}

function resolveField(definition, datum, compiledField, channel) {
  const def = fieldDef(definition);
  const keys = Object.keys(datum || {});
  if (def.field && Object.prototype.hasOwnProperty.call(datum, def.field)) {
    return def.field;
  }
  if (def.aggregate === "count") {
    for (const candidate of ["__count", "count", compiledField]) {
      if (candidate && Object.prototype.hasOwnProperty.call(datum, candidate)) {
        return candidate;
      }
    }
  }
  if (compiledField && Object.prototype.hasOwnProperty.call(datum, compiledField)) {
    return compiledField;
  }
  if (def.field) {
    const normalized = String(def.field).toLowerCase().replace(/[^a-z0-9]/g, "");
    const candidates = keys.filter((key) => {
      const value = key.toLowerCase().replace(/[^a-z0-9]/g, "");
      return value.includes(normalized) || normalized.includes(value);
    });
    const preferred = candidates.find(
      (key) => !key.endsWith("_end") && !key.endsWith("_start"),
    );
    if (preferred) return preferred;
  }
  if (channel === "x" || channel === "y") {
    const nonInternal = keys.filter(
      (key) =>
        !key.endsWith("_start") &&
        !key.endsWith("_end") &&
        !key.startsWith("_"),
    );
    if (nonInternal.length === 1) return nonInternal[0];
  }
  return null;
}

function compiledChannelFields(compiled) {
  const fields = {};
  function walk(marks) {
    for (const mark of marks || []) {
      const update = (mark.encode && mark.encode.update) || {};
      for (const channel of ["x", "y", "fill", "stroke"]) {
        if (!fields[channel] && update[channel] && update[channel].field) {
          fields[channel] = update[channel].field;
        }
      }
      walk(mark.marks);
    }
  }
  walk(compiled.marks);
  return fields;
}

function predictedChart(mark, encoding) {
  const type = markType(mark);
  const grouped = Boolean(encoding.color || encoding.fill || encoding.detail);
  if (type === "arc") return "Pie";
  if (type === "bar" || type === "rect") {
    const valueDef = fieldDef(encoding.y || encoding.x);
    const stacked = grouped && valueDef.stack !== null;
    return stacked ? "Stacked Bar" : "Bar";
  }
  if (type === "line" || type === "trail" || type === "area") {
    return grouped ? "Grouping Line" : "Line";
  }
  if (["point", "circle", "square", "tick"].includes(type)) {
    return grouped ? "Grouping Scatter" : "Scatter";
  }
  return type || null;
}

async function main() {
  const jobsPath = path.resolve(arg("--jobs"));
  const outputPath = path.resolve(arg("--output"));
  const projectRoot = path.resolve(arg("--project-root"));
  const depsDir = path.resolve(arg("--deps"));
  const vega = require(path.join(depsDir, "vega.min.js"));
  const vegaLite = require(path.join(depsDir, "vega-lite.min.js"));
  const output = fs.createWriteStream(outputPath, { encoding: "utf8" });
  const lines = readline.createInterface({
    input: fs.createReadStream(jobsPath, { encoding: "utf8" }),
    crlfDelay: Infinity,
  });

  let count = 0;
  for await (const line of lines) {
    if (!line.trim()) continue;
    const item = JSON.parse(line);
    const result = {
      sample_id: item.sample_id,
      extraction_pass: null,
      predicted_chart_type: null,
      mark: null,
      encoding: {},
      data: [],
      mark_data_count: 0,
      truncated: false,
      error: null,
    };
    count += 1;
    if (!item.spec) {
      output.write(JSON.stringify(result) + "\n");
      continue;
    }

    let view = null;
    try {
      const spec = structuredClone(item.spec);
      spec.datasets = {};
      for (const table of item.tables) {
        const csv = fs.readFileSync(path.resolve(projectRoot, table.path), "utf8");
        spec.datasets[table.name] = vega.read(csv, { type: "csv", parse: "auto" });
      }
      spec.datasets.source = spec.datasets[item.tables[0].name];
      const compiled = vegaLite.compile(spec).spec;
      view = new vega.View(vega.parse(compiled), { renderer: "none" });
      await view.runAsync();

      const unit = unitSpec(item.spec);
      if (!unit) throw new Error("No unit Vega-Lite mark found");
      const encoding = unit.encoding || {};
      const type = markType(unit.mark);
      const fields = compiledChannelFields(compiled);
      const isArc = type === "arc";
      const xDef = isArc ? encoding.color || encoding.fill : encoding.x;
      const yDef = isArc ? encoding.theta : encoding.y;
      const classifyDef = isArc
        ? null
        : encoding.color || encoding.fill || encoding.detail;
      const channelEncoding = {};
      if (xDef) channelEncoding.x = { type: fieldDef(xDef).type || "nominal" };
      if (yDef) channelEncoding.y = { type: fieldDef(yDef).type || "quantitative" };
      if (classifyDef) {
        channelEncoding.color = {
          type: fieldDef(classifyDef).type || "nominal",
        };
      }

      const tuples = [];
      function walk(node, offsetX = 0, offsetY = 0) {
        if (!node || typeof node !== "object") return;
        const screenX =
          offsetX + (typeof node.x === "number" && Number.isFinite(node.x) ? node.x : 0);
        const screenY =
          offsetY + (typeof node.y === "number" && Number.isFinite(node.y) ? node.y : 0);
        const role = node.mark && node.mark.role;
        const marktype = node.mark && node.mark.marktype;
        if (
          role === "mark" &&
          ["rect", "symbol", "line", "area", "arc", "rule"].includes(marktype) &&
          node.datum &&
          typeof node.datum === "object"
        ) {
          result.mark_data_count += 1;
          if (tuples.length < 20000) {
            const datum = node.datum;
            const xField = resolveField(
              xDef,
              datum,
              isArc ? fields.fill : fields.x,
              "x",
            );
            const yField = resolveField(
              yDef,
              datum,
              isArc ? null : fields.y,
              "y",
            );
            const classifyField = classifyDef
              ? resolveField(
                  classifyDef,
                  datum,
                  fields.fill || fields.stroke,
                  "classify",
                )
              : null;
            const tuple = {};
            if (isArc) {
              tuple.field_fill = xField ? datum[xField] : null;
              tuple.field_theta = yField ? datum[yField] : null;
            } else {
              tuple.field_x = xField ? datum[xField] : null;
              tuple.field_y = yField ? datum[yField] : null;
              if (classifyDef) {
                tuple.field_classify = classifyField
                  ? datum[classifyField]
                  : null;
              }
            }
            tuple._screen_x = screenX;
            tuple._screen_y = screenY;
            tuples.push(tuple);
          } else {
            result.truncated = true;
          }
        }
        for (const child of node.items || []) walk(child, screenX, screenY);
      }
      walk(view.scenegraph().root);
      result.extraction_pass = true;
      result.predicted_chart_type = predictedChart(unit.mark, encoding);
      result.mark = isArc
        ? "arc"
        : type === "bar"
          ? "bar"
          : ["line", "trail", "area"].includes(type)
            ? "line"
            : "point";
      result.encoding = channelEncoding;
      result.data = tuples;
    } catch (error) {
      result.extraction_pass = false;
      result.error = `${error.name || "Error"}: ${error.message || String(error)}`;
    } finally {
      if (view) view.finalize();
    }
    output.write(JSON.stringify(result) + "\n");
    if (count % 200 === 0) process.stdout.write(`processed=${count}\n`);
  }
  await new Promise((resolve, reject) => {
    output.end(resolve);
    output.on("error", reject);
  });
  process.stdout.write(`complete=${count}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exitCode = 1;
});
