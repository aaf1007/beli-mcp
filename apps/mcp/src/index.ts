import { serveStdio } from "@modelcontextprotocol/server/stdio";
import { createServer } from "./server.ts";

// Standard output carries the protocol, so every log line goes to standard error.
serveStdio(createServer, { onerror: (error) => console.error(`restaurant-mcp: ${error.message}`) });
