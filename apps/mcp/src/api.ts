/** Calls the restaurant API on this machine. The host is fixed, so the token never leaves loopback. */

const API_URL = `http://127.0.0.1:${process.env.API_PORT ?? "8000"}`;

export async function getFromApi(path: string, query: Record<string, string | number>): Promise<unknown> {
  const url = new URL(path, API_URL);
  for (const [name, value] of Object.entries(query)) {
    url.searchParams.set(name, String(value));
  }
  const response = await fetch(url, { headers: { Authorization: `Bearer ${process.env.API_TOKEN}` } });
  if (!response.ok) {
    throw new Error(`The restaurant API answered with HTTP ${response.status}`);
  }
  return response.json();
}
