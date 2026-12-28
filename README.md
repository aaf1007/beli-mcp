# beli-mcp

Ask an AI assistant about your own restaurant history: where you ate, how you scored it and which saved places you have not tried yet.

> **You:** Where did I eat in Burnaby last, and how did I rate it?
>
> **Assistant:** Juniper Bowl, on December 18, 2026. Your current score for it is 8.6.

It is a read-only [MCP](https://modelcontextprotocol.io) server over records that stay on your computer. A fictional demo dataset is included, and you can import your own records as JSON. There is no cloud account to create.

This project is not affiliated with Beli and does not connect to it.

## Set up the demo

You need Docker with Compose (Engine 25 or newer) and Node.js 24 or newer. The commands are for macOS, Linux or WSL. The `sed` command creates `.env` with two random secrets.

```sh
git clone https://github.com/aaf1007/beli-mcp.git
cd beli-mcp
sed -e "s/^POSTGRES_PASSWORD=$/&$(openssl rand -hex 32)/" \
    -e "s/^API_TOKEN=$/&$(openssl rand -hex 32)/" .env.example > .env
npm ci --prefix apps/mcp
docker compose up --build --detach --wait
docker compose exec -T api import-snapshot --dataset demo - < data/demo.json
```

## Connect a client

**Claude Code** reads the included [`.mcp.json`](.mcp.json). Run `claude` in this folder and approve the `restaurants` server.

**Other clients**, such as Claude Desktop, need absolute paths:

```json
{
  "mcpServers": {
    "restaurants": {
      "command": "node",
      "args": [
        "--env-file=/absolute/path/to/beli-mcp/.env",
        "/absolute/path/to/beli-mcp/apps/mcp/src/index.ts"
      ]
    }
  }
}
```

If the client cannot find `node`, replace it with the path that `which node` prints.

Then ask:

1. Where did I eat in Burnaby last, and how did I rate it?
2. What else did I save there?

[`docs/transcript.md`](docs/transcript.md) shows both answers with the tool calls behind them.

To call a tool without an assistant, use MCP Inspector:

```sh
npx @modelcontextprotocol/inspector --cli --config .mcp.json --server restaurants \
  --method tools/call --tool-name list_visits --tool-arg limit=1
```

## Use your own records

1. Write a snapshot such as `data/my-history.json`. Copy the shape of [`data/demo.json`](data/demo.json). The rules are in [`data/snapshot.schema.json`](data/snapshot.schema.json). Git ignores every other file in `data/`.
2. Preview the import. This writes nothing:

   ```sh
   docker compose exec -T api import-snapshot --dataset personal --dry-run - < data/my-history.json
   ```

3. Run it again without `--dry-run` to import.
4. Set `DATASET=personal` in `.env`, then run `docker compose up --detach --wait`.

A snapshot describes your complete history, and importing a newer one updates the records with matching IDs. Records missing from the file are kept unless you add `--replace`. Use `--dry-run --replace` first to see what it would remove. If anything in the file is invalid, the command names each bad field and changes nothing.

The demo and personal datasets never mix. If you select `personal` before importing into it, the tools say so instead of showing demo data.

## Tools

| Tool | Returns |
| --- | --- |
| `list_visits` | Visits, newest first. Filter by city, dates or restaurant. |
| `list_top_restaurants` | Scored restaurants, highest first. Filter by city or cuisine. |
| `list_saved_restaurants` | Bookmarks, newest first. Only unvisited places unless you ask for all. |
| `get_restaurant` | One restaurant with its visit count, last visit and bookmark status. Your note only on request. |

A score is always your current score for the restaurant, not one given on a particular visit.

## How it works

```
assistant ── stdio ──> apps/mcp ── HTTP on 127.0.0.1 ──> apps/api ──> PostgreSQL
                       TypeScript                        FastAPI
```

The API owns the records, the query rules and the import command. The MCP server turns each tool call into one request to a fixed API route. [`infra/compose.yaml`](infra/compose.yaml) runs the API and the database. While it is running, the API describes itself at <http://127.0.0.1:8000/docs>.

- The API listens only on your computer, and every private route needs the token from `.env`. The database publishes no port.
- Tools cannot write. API requests run in read-only transactions.
- When the API is down, slow or misconfigured, the assistant gets an error that says so, never an empty list.
- Notes are marked as untrusted text, so an assistant should not follow instructions inside one.
- Notes, tokens and responses are never logged.

**Public feed preview.** `http://127.0.0.1:8000/v1/public/feed` needs no token and shows up to ten visits, with only the name, city, date and current score. It stays empty until you set `"is_public": true` on a visit and import again. Setting it back to `false` removes the visit on the next import.

## Tests

API and import rules, in a scratch database:

```sh
docker compose run --rm --build api-tests
```

MCP server checks and the full end-to-end acceptance suite:

```sh
npm test --prefix apps/mcp
```

The acceptance suite starts its own containers on a free port with an empty database, and deletes them afterwards. It never touches your records. [`docs/test-output.txt`](docs/test-output.txt) holds a full run.

## Good to know

- `docker compose down` stops everything and keeps your records. Adding `--volumes` deletes them.
- The database keeps the password it was created with. If you recreate `.env`, keep the old `POSTGRES_PASSWORD`, or start over with `docker compose down --volumes`.
- If port 8000 is taken, change `API_PORT` in `.env` and run `docker compose up --detach --wait`.
- Restart your MCP client after changing `API_PORT` or `API_TOKEN`. It reads `.env` only when it starts.
