import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import type { Client } from "@modelcontextprotocol/client";
import { connectClient, demoSnapshot, expectSuccess, getJson, importSnapshot, removeStack, startStack } from "./stack.ts";

let client: Client;

before(async () => {
  startStack();
  expectSuccess(importSnapshot(demoSnapshot, "--dataset", "demo"));
  client = await connectClient();
});

after(async () => {
  await client?.close();
  removeStack();
});

test("First working query: MCP and REST return the same newest visit", async () => {
  const rest = await getJson("/v1/visits?limit=1");
  const result = await client.callTool({ name: "list_visits", arguments: { limit: 1 } });

  assert.equal(rest.body.items[0].visit_id, "v3");
  assert.deepEqual(result.structuredContent, rest.body);
});
