import assert from "node:assert/strict";
import { access, readFile, readdir } from "node:fs/promises";
import test from "node:test";

async function render() {
  const workerUrl = new URL("../dist/server/index.js", import.meta.url);
  workerUrl.searchParams.set("test", `${process.pid}-${Date.now()}`);
  const { default: worker } = await import(workerUrl.href);

  return worker.fetch(
    new Request("http://localhost/", {
      headers: { accept: "text/html" },
    }),
    {
      ASSETS: {
        fetch: async () => new Response("Not found", { status: 404 }),
      },
    },
    {
      waitUntil() {},
      passThroughOnException() {},
    },
  );
}

test("server-renders the NL2VIS evidence workbench and executable oracle", async () => {
  const response = await render();
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type") ?? "", /^text\/html\b/i);

  const html = await response.text();
  assert.match(html, /<title>NL2VIS Evidence Lab<\/title>/i);
  assert.match(html, /可视化生成缺陷观察工作台/);
  assert.match(html, /数据集参考答案/);
  assert.match(html, /标准化参考图/);
  assert.match(html, /参考结果表/);
  assert.match(html, /参考 SQL 已执行|期望序列已载入/);
  assert.match(html, /人工审核（可独立修改）/);
  assert.doesNotMatch(html, /codex-preview/);
});

test("ships reproducible reference artifacts and no starter preview", async () => {
  const [oracles, bundle, ablation, page] = await Promise.all([
    readFile(new URL("../app/data/reference-oracles.json", import.meta.url), "utf8"),
    readFile(new URL("../app/data/reference-render-bundle.json", import.meta.url), "utf8"),
    readFile(new URL("../app/data/ablation.json", import.meta.url), "utf8"),
    readFile(new URL("../app/page.tsx", import.meta.url), "utf8"),
  ]);
  const records = JSON.parse(oracles);
  const renderItems = JSON.parse(bundle);
  const ablationData = JSON.parse(ablation);

  assert.equal(records.length, 20);
  assert.equal(renderItems.length, 27);
  assert.equal(
    records.reduce((total, item) => total + item.candidateVisuals.length, 0),
    17,
  );
  assert.equal(records.filter((item) => item.status === "verified-series").length, 6);
  assert.equal(records.filter((item) => item.status === "executed").length, 4);
  assert.equal(records.filter((item) => item.status === "execution-failed").length, 0);
  assert.ok(
    ablationData.pairs.every((pair) => records.some((record) => record.id === pair.id)),
    "every three-way ablation case must have a reference oracle",
  );
  assert.match(page, /referenceOraclesData/);
  assert.match(page, /正确参考答案/);
  assert.match(page, /同一份参考答案同时用于评估下方三种输入条件/);
  assert.match(page, /多个合法候选/);
  assert.match(page, /本地只读 · 无网络 · 最多500行/);
  await access(new URL("../public/reference-charts/viseval-64.svg", import.meta.url));
  await access(new URL("../public/reference-charts/robust-316-original.svg", import.meta.url));
  assert.deepEqual(
    await readdir(new URL("../app/_sites-preview", import.meta.url)),
    [],
  );
});
