/** The PRD's acceptance table, run end to end: SDK client, stdio, MCP server, FastAPI and PostgreSQL. */
import assert from "node:assert/strict";
import { after, before, describe, test } from "node:test";
import type { Client, ClientOptions } from "@modelcontextprotocol/client";
import { callTool, callToolExpectingError, connectClient } from "./client.ts";
import {
  compose,
  connection,
  demoSnapshot,
  expectSuccess,
  getJson,
  importSnapshot,
  removeStack,
  startApi,
  startStack,
} from "./stack.ts";

const TOOL_NAMES = ["get_restaurant", "list_saved_restaurants", "list_top_restaurants", "list_visits"];

let client: Client;

before(async () => {
  startStack();
  expectSuccess(importSnapshot(demoSnapshot));
  client = await connectClient(connection);
});

after(async () => {
  await client?.close();
  removeStack();
});

describe("Discover tools", () => {
  const protocols: Record<string, ClientOptions> = {
    "the initialize handshake": {},
    "the 2026-07-28 protocol": { versionNegotiation: { mode: { pin: "2026-07-28" } } },
  };
  for (const [name, options] of Object.entries(protocols)) {
    test(`exactly four read-only tools over ${name}`, async () => {
      const discovering = await connectClient(connection, options);
      const { tools } = await discovering.listTools();
      await discovering.close();

      assert.deepEqual(tools.map((tool) => tool.name).sort(), TOOL_NAMES);
      assert.ok(tools.every((tool) => tool.annotations?.readOnlyHint && tool.description));
    });
  }
});

test("Recent Burnaby visit", async () => {
  const newest = await callTool(client, "list_visits", { city: "Burnaby", limit: 1 });
  const next = await callTool(client, "list_visits", { city: "Burnaby", limit: 1, offset: newest.data.next_offset });

  assert.deepEqual(newest.data.items, [
    {
      visit_id: "v3",
      restaurant_id: "r1",
      name: "Juniper Bowl",
      city: "Burnaby",
      cuisines: ["Japanese", "Ramen"],
      personal_score: 8.6,
      visited_on: "2026-12-18",
    },
  ]);
  assert.equal(newest.data.next_offset, 1);
  assert.deepEqual(next.data.items.map((visit: any) => visit.visited_on), ["2026-12-04"]);
  assert.equal(next.data.next_offset, null);
});

test("Highest personal scores", async () => {
  const { data } = await callTool(client, "list_top_restaurants");
  assert.deepEqual(listIds(data), ["r3", "r1"]);
});

test("Saved in Burnaby", async () => {
  const unvisited = await callTool(client, "list_saved_restaurants", { city: "Burnaby" });
  const all = await callTool(client, "list_saved_restaurants", { city: "Burnaby", unvisited_only: false });

  assert.deepEqual(listIds(unvisited.data), ["r2"]);
  assert.deepEqual(listIds(all.data), ["r2", "r1"]);
});

test("Private detail", async () => {
  const plain = await callTool(client, "get_restaurant", { restaurant_id: "r1" });
  const withNote = await callTool(client, "get_restaurant", { restaurant_id: "r1", include_notes: true });

  assert.equal(plain.data.restaurant.visit_count, 2);
  assert.equal("note" in plain.data.restaurant, false);
  assert.doesNotMatch(plain.text, /miso/);
  assert.equal(withNote.data.restaurant.note, "Try the miso broth again.");
  assert.match(withNote.text, /miso/);
});

test("Public preview", async () => {
  const readFeed = () => getJson("/v1/public/feed", {});
  const setPublic = (isPublic: boolean) => {
    const snapshot = JSON.parse(demoSnapshot);
    snapshot.visits.find((visit: any) => visit.id === "v3").is_public = isPublic;
    expectSuccess(importSnapshot(JSON.stringify(snapshot)));
  };

  const initial = await readFeed();
  setPublic(true);
  const published = await readFeed();
  setPublic(false);
  const revoked = await readFeed();

  assert.deepEqual(initial, { status: 200, body: { items: [] } });
  assert.deepEqual(published.body, {
    items: [{ name: "Juniper Bowl", city: "Burnaby", visited_on: "2026-12-18", personal_score: 8.6 }],
  });
  assert.deepEqual(revoked, initial);
});

test("Import integrity", async () => {
  const readRecords = async () => [
    (await getJson("/v1/visits")).body.items,
    (await getJson("/v1/restaurants/top")).body.items,
    (await getJson("/v1/bookmarks?unvisited_only=false")).body.items,
  ];

  const original = await readRecords();
  expectSuccess(importSnapshot(demoSnapshot));
  const repeated = await readRecords();
  const broken = importSnapshot(demoSnapshot.replace('"restaurant_id": "r3"', '"restaurant_id": "r404"'));
  const afterBroken = await readRecords();

  assert.deepEqual(original.map((items) => items.length), [3, 2, 2]);
  assert.deepEqual(repeated, original);
  assert.equal(broken.status, 1);
  assert.match(broken.stderr, /visits\[1\]\.restaurant_id/);
  assert.deepEqual(afterBroken, original);
});

describe("End-to-end parity", () => {
  const calls: [tool: string, args: Record<string, unknown>, path: string][] = [
    ["list_visits", { city: "burnaby", from_date: "2026-12-05" }, "/v1/visits?city=burnaby&from_date=2026-12-05"],
    ["list_visits", { restaurant_id: "r1", limit: 1 }, "/v1/visits?restaurant_id=r1&limit=1"],
    ["list_top_restaurants", { cuisine: "ramen" }, "/v1/restaurants/top?cuisine=ramen"],
    ["list_saved_restaurants", { unvisited_only: false }, "/v1/bookmarks?unvisited_only=false"],
    ["get_restaurant", { restaurant_id: "r1", include_notes: true }, "/v1/restaurants/r1?include_notes=true"],
  ];
  for (const [tool, args, path] of calls) {
    test(`${tool} ${JSON.stringify(args)} matches REST`, async () => {
      const { data } = await callTool(client, tool, args);
      assert.deepEqual(data, (await getJson(path)).body);
    });
  }

  test("a changed score reaches both without a rebuild", async () => {
    expectSuccess(importSnapshot(demoSnapshot.replace("8.6", "9.9")));
    const { data } = await callTool(client, "list_top_restaurants");
    const rest = await getJson("/v1/restaurants/top");
    expectSuccess(importSnapshot(demoSnapshot));

    assert.deepEqual(listIds(data), ["r1", "r3"]);
    assert.equal(data.items[0].personal_score, 9.9);
    assert.deepEqual(data, rest.body);
  });
});

describe("Failure isolation", () => {
  test("an invalid limit names the field", async () => {
    assert.match(await callToolExpectingError(client, "list_visits", { limit: 51 }), /limit/);
    assert.equal((await getJson("/v1/visits?limit=51")).status, 422);
  });

  test("a missing token is rejected without revealing records", async () => {
    const anonymous = await connectClient({ API_PORT: connection.API_PORT });
    const message = await callToolExpectingError(anonymous, "get_restaurant", { restaurant_id: "r1" });
    await anonymous.close();
    const rest = await getJson("/v1/restaurants/r1", {});

    assert.match(message, /API_TOKEN/);
    assert.doesNotMatch(message + JSON.stringify(rest.body), /Juniper/);
    assert.equal(rest.status, 401);
  });

  test("an unknown ID is not found", async () => {
    assert.match(await callToolExpectingError(client, "get_restaurant", { restaurant_id: "r9" }), /No restaurant.*r9/);
  });

  test("a city with no matches is a successful empty list", async () => {
    const { data, text } = await callTool(client, "list_visits", { city: "Atlantis" });
    assert.deepEqual([data.items, data.next_offset], [[], null]);
    assert.match(text, /No matching/);
  });

  test("a stopped API is a recoverable error", async () => {
    expectSuccess(compose(["stop", "--timeout", "0", "api"]));
    const message = await callToolExpectingError(client, "list_visits");
    const { tools } = await client.listTools();
    startApi("demo");

    assert.match(message, /not reachable.*not an empty result/s);
    assert.equal(tools.length, 4);
    assert.equal((await callTool(client, "list_visits")).data.items.length, 3);
  });
});

test("Logs hold no notes, tokens or response bodies", () => {
  const { stdout } = expectSuccess(compose(["logs", "--no-color"]));
  assert.match(stdout, /GET \/v1\/restaurants\/r1/);
  for (const secret of ["miso", connection.API_TOKEN, "Juniper"]) {
    assert.equal(stdout.includes(secret), false);
  }
});

test("Personal records replace the demo by configuration alone", async () => {
  startApi("personal");
  const beforeImport = await callToolExpectingError(client, "list_visits");
  const feed = await getJson("/v1/public/feed", {});
  expectSuccess(importSnapshot(demoSnapshot.replace("Juniper Bowl", "My Noodle Place"), "personal"));
  const personal = await callTool(client, "list_visits", { city: "Burnaby", limit: 1 });
  startApi("demo");
  const demo = await callTool(client, "list_visits", { city: "Burnaby", limit: 1 });

  assert.match(beforeImport, /Nothing has been imported into the personal dataset yet/);
  assert.deepEqual(feed.body, { items: [] });
  assert.deepEqual([personal.data.dataset, personal.data.items[0].name], ["personal", "My Noodle Place"]);
  assert.doesNotMatch(personal.text, /demo/i);
  assert.deepEqual([demo.data.dataset, demo.data.items[0].name], ["demo", "Juniper Bowl"]);
  assert.match(demo.text, /^DEMO DATA/);
});

function listIds(page: { items: { restaurant_id: string }[] }): string[] {
  return page.items.map((item) => item.restaurant_id);
}
