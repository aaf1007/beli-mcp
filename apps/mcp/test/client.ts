/** A real SDK client that launches the MCP server over stdio, as an assistant would. */
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { Client, type ClientOptions } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";

const serverEntry = fileURLToPath(new URL("../src/index.ts", import.meta.url));

export async function connectClient(env: Record<string, string>, options?: ClientOptions): Promise<Client> {
  const client = new Client({ name: "acceptance-tests", version: "1.0.0" }, options);
  // Only this environment reaches the server, so a test cannot pass by inheriting a token.
  await client.connect(new StdioClientTransport({ command: process.execPath, args: [serverEntry], env }));
  return client;
}

/** Calls a tool that should succeed. */
export async function callTool(client: Client, name: string, args = {}): Promise<{ data: any; text: string }> {
  const result = await client.callTool({ name, arguments: args });
  const text = readText(result.content);
  assert.notEqual(result.isError, true, text);
  return { data: result.structuredContent, text };
}

/** Calls a tool that should fail and returns the message the assistant sees. */
export async function callToolExpectingError(client: Client, name: string, args = {}): Promise<string> {
  const result = await client.callTool({ name, arguments: args });
  assert.equal(result.isError, true, "expected a tool error");
  assert.equal(result.structuredContent, undefined, "an error must not carry data");
  return readText(result.content);
}

function readText(content: { type: string }[]): string {
  assert.equal(content.length, 1);
  const [block] = content;
  assert.ok(block && "text" in block);
  return String(block.text);
}
