import { McpServer } from "@modelcontextprotocol/server";
import * as z from "zod";
import { getFromApi } from "./api.ts";

const visitPage = z.looseObject({
  dataset: z.enum(["demo", "personal"]),
  imported_at: z.string(),
  items: z.array(
    z.looseObject({
      visit_id: z.string(),
      restaurant_id: z.string(),
      name: z.string(),
      city: z.string(),
      cuisines: z.array(z.string()),
      personal_score: z.number().nullable(),
      visited_on: z.string(),
    }),
  ),
  next_offset: z.number().nullable(),
});

export function createServer(): McpServer {
  const server = new McpServer({ name: "restaurant-mcp", version: "0.1.0" });

  server.registerTool(
    "list_visits",
    {
      title: "List visits",
      description: "List the owner's recorded restaurant visits, newest first.",
      inputSchema: z.strictObject({ limit: z.int().min(1).max(50).default(10) }),
      outputSchema: visitPage,
      annotations: { readOnlyHint: true, openWorldHint: false },
    },
    async (query) => {
      const page = visitPage.parse(await getFromApi("/v1/visits", query));
      return { structuredContent: page };
    },
  );

  return server;
}
