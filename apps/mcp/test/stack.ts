/** A throwaway copy of the stack with its own containers, volume, port and secrets, so tests never touch real data. */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { once } from "node:events";
import { readFileSync } from "node:fs";
import { createServer, type AddressInfo } from "node:net";
import { fileURLToPath } from "node:url";

export interface CommandResult {
  status: number | null;
  stdout: string;
  stderr: string;
}

const composeFile = pathFromHere("../../../infra/compose.yaml");
const databasePassword = randomSecret();

/** What an MCP client puts in the server's environment to reach this stack. */
export const connection = { API_PORT: String(await findFreePort()), API_TOKEN: randomSecret() };

export const demoSnapshot: string = readFileSync(pathFromHere("../../../data/demo.json"), "utf8");

const authorization: Record<string, string> = { Authorization: `Bearer ${connection.API_TOKEN}` };

export function compose(args: string[], { input = "", dataset = "demo" } = {}): CommandResult {
  return spawnSync("docker", ["compose", "-p", "beli-mcp-test", "-f", composeFile, ...args], {
    encoding: "utf8",
    input,
    env: {
      ...process.env,
      ...connection,
      POSTGRES_PASSWORD: databasePassword,
      DATASET: dataset,
    },
  });
}

export function startStack(): void {
  removeStack();
  expectSuccess(compose(["build", "api"]));
  startApi("demo");
}

export function startApi(dataset: "demo" | "personal"): void {
  expectSuccess(compose(["up", "--detach", "--wait", "api"], { dataset }));
}

export function removeStack(): void {
  expectSuccess(compose(["down", "--volumes", "--remove-orphans", "--timeout", "0"]));
}

export function importSnapshot(snapshot: string, dataset = "demo"): CommandResult {
  return compose(["exec", "-T", "api", "import-snapshot", "--dataset", dataset, "-"], { input: snapshot });
}

export function expectSuccess(result: CommandResult): CommandResult {
  assert.equal(result.status, 0, result.stderr);
  return result;
}

export async function getJson(path: string, headers = authorization): Promise<{ status: number; body: any }> {
  const response = await fetch(`http://127.0.0.1:${connection.API_PORT}${path}`, { headers });
  return { status: response.status, body: await response.json() };
}

function pathFromHere(relativePath: string): string {
  return fileURLToPath(new URL(relativePath, import.meta.url));
}

function randomSecret(): string {
  return randomBytes(32).toString("hex");
}

async function findFreePort(): Promise<number> {
  const probe = createServer().listen(0, "127.0.0.1");
  await once(probe, "listening");
  const { port } = probe.address() as AddressInfo;
  probe.close();
  return port;
}
