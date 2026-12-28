/** A throwaway copy of the stack with its own containers, volume, port and secrets, so tests never touch real data. */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { once } from "node:events";
import { readFileSync } from "node:fs";
import { createServer, type AddressInfo } from "node:net";
import { fileURLToPath } from "node:url";
import { Client } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";

export interface CommandResult {
  status: number | null;
  stdout: string;
  stderr: string;
}

const composeFile = pathFromHere("../../../infra/compose.yaml");
const serverEntry = pathFromHere("../src/index.ts");
const apiPort = await findFreePort();
const apiToken = randomSecret();
const databasePassword = randomSecret();

export const demoSnapshot: string = readFileSync(pathFromHere("../../../data/demo.json"), "utf8");

export function compose(args: string[], input = ""): CommandResult {
  return spawnSync("docker", ["compose", "-p", "beli-mcp-test", "-f", composeFile, ...args], {
    encoding: "utf8",
    input,
    env: {
      ...process.env,
      API_PORT: String(apiPort),
      API_TOKEN: apiToken,
      POSTGRES_PASSWORD: databasePassword,
      DATASET: "demo",
    },
  });
}

export function startStack(): void {
  removeStack();
  expectSuccess(compose(["up", "--build", "--detach", "--wait"]));
}

export function removeStack(): void {
  expectSuccess(compose(["down", "--volumes", "--remove-orphans"]));
}

export function importSnapshot(snapshot: string, ...flags: string[]): CommandResult {
  return compose(["exec", "-T", "api", "import-snapshot", ...flags, "-"], snapshot);
}

export function expectSuccess(result: CommandResult): CommandResult {
  assert.equal(result.status, 0, result.stderr);
  return result;
}

export async function getJson(path: string, token: string = apiToken): Promise<{ status: number; body: any }> {
  const response = await fetch(`http://127.0.0.1:${apiPort}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return { status: response.status, body: await response.json() };
}

export async function connectClient(env: Record<string, string> = {}): Promise<Client> {
  const client = new Client({ name: "acceptance-tests", version: "1.0.0" });
  await client.connect(
    new StdioClientTransport({
      command: process.execPath,
      args: [serverEntry],
      env: { API_PORT: String(apiPort), API_TOKEN: apiToken, ...env },
    }),
  );
  return client;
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
