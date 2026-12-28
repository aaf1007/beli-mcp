/** Calls the restaurant API on this machine. The host is fixed, so the token never leaves loopback. */
import * as z from "zod";

const API_URL = `http://127.0.0.1:${Number(process.env.API_PORT || 8000)}`;
const TIMEOUT_SECONDS = 5;

const errorBody = z.object({
  detail: z.union([z.string(), z.array(z.object({ loc: z.array(z.union([z.string(), z.number()])), msg: z.string() }))]),
});

export type Query = Record<string, string | number | boolean | undefined>;

/** A failure the assistant can report. It says outright that no data came back. */
export class ApiError extends Error {
  constructor(problem: string) {
    super(`${problem} No records were read, so this is not an empty result.`);
    this.name = "ApiError";
  }
}

export async function getFromApi<Schema extends z.ZodType>(
  path: string,
  query: Query,
  schema: Schema,
): Promise<z.infer<Schema>> {
  const { status, body } = await request(path, query);
  if (status !== 200) {
    throw new ApiError(describeRefusal(status, body));
  }
  const payload = schema.safeParse(body);
  if (!payload.success) {
    throw new ApiError(UNEXPECTED_RESPONSE);
  }
  return payload.data;
}

const UNEXPECTED_RESPONSE = `The service at ${API_URL} sent an unexpected response. Check that the restaurant API uses this port.`;

async function request(path: string, query: Query): Promise<{ status: number; body: unknown }> {
  const url = new URL(path, API_URL);
  for (const [name, value] of Object.entries(query)) {
    if (value !== undefined) {
      url.searchParams.set(name, String(value));
    }
  }
  try {
    const response = await fetch(url, {
      headers: { Authorization: `Bearer ${process.env.API_TOKEN ?? ""}` },
      redirect: "error",
      // The signal also covers reading the body.
      signal: AbortSignal.timeout(TIMEOUT_SECONDS * 1000),
    });
    return { status: response.status, body: await response.json() };
  } catch (error) {
    throw new ApiError(describeInterruption(error));
  }
}

function describeInterruption(error: unknown): string {
  if (error instanceof SyntaxError) {
    return UNEXPECTED_RESPONSE;
  }
  if (error instanceof DOMException && error.name === "TimeoutError") {
    return `The restaurant API did not answer within ${TIMEOUT_SECONDS} seconds. Try again.`;
  }
  return `The restaurant API is not reachable at ${API_URL}. Start it, then try again.`;
}

function describeRefusal(status: number, body: unknown): string {
  if (status === 401) {
    return "The restaurant API rejected the access token. Set API_TOKEN for this MCP server to the API's token.";
  }
  const refusal = errorBody.safeParse(body);
  if (status >= 500 || !refusal.success) {
    return `The restaurant API failed with HTTP ${status}. Try again in a moment.`;
  }
  const { detail } = refusal.data;
  if (typeof detail === "string") {
    return `${detail}.`;
  }
  return `Invalid input. ${detail.map(({ loc, msg }) => `${loc.at(-1)}: ${msg}`).join("; ")}.`;
}
