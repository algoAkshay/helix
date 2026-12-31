import { afterEach, describe, expect, it, vi } from "vitest";
import { Helix } from "../src/index.js";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Helix TypeScript SDK (mocked fetch)", () => {
  it("uses default 127.0.0.1:8787 endpoint and sends POST remember payload", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ results: [{ op: "ADD", id: "fact_123" }] }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const sdk = new Helix();
    const out = await sdk.remember("We use Postgres", { scope: "project:billing" });
    expect(out).toEqual([{ op: "ADD", id: "fact_123" }]);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8787/api/remember");
    expect(init.method).toBe("POST");
    expect(init.headers).toEqual({ "Content-Type": "application/json" });
    expect(JSON.parse(String(init.body))).toEqual({
      content: "We use Postgres",
      scope: "project:billing",
    });
  });

  it("defaults remember() scope to global and supports custom endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ results: [] }));
    vi.stubGlobal("fetch", fetchMock);

    const sdk = new Helix("http://127.0.0.1:9999");
    await sdk.remember("Default scope fact");

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:9999/api/remember");
    expect(JSON.parse(String(init.body))).toEqual({
      content: "Default scope fact",
      scope: "global",
    });
  });

  it("builds recall() query params cleanly without empty/undefined values and sends no auth header", async () => {
    const hit = {
      id: "m1",
      type: "fact",
      content: "RFC-7807",
      scope: "project:api",
      confidence: 0.9,
      importance: 0.8,
      score: 0.95,
      similarity: 0.91,
      salience: 0.85,
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ results: [hit] }))
      .mockResolvedValueOnce(jsonResponse({ results: [] }));
    vi.stubGlobal("fetch", fetchMock);

    const sdk = new Helix();
    expect(await sdk.recall("errors format", { scope: "project:api", k: 5 })).toEqual([hit]);
    expect(await sdk.recall("bare", { scope: "" })).toEqual([]);

    expect(fetchMock.mock.calls[0]).toEqual([
      "http://127.0.0.1:8787/api/search?q=errors+format&scope=project%3Aapi&k=5",
    ]);
    expect(fetchMock.mock.calls[1]).toEqual([
      "http://127.0.0.1:8787/api/search?q=bare",
    ]);
  });

  it("covers context(), list(), get_(), edit(), forget(), relate(), and stats()", async () => {
    const sampleMem = {
      id: "m1",
      type: "decision",
      content: "Use Postgres",
      scope: "global",
      confidence: 0.95,
      importance: 0.7,
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ context: "packed block" }))
      .mockResolvedValueOnce(jsonResponse({ memories: [sampleMem] }))
      .mockResolvedValueOnce(jsonResponse({ ...sampleMem, provenance: [{ source: "cli" }] }))
      .mockResolvedValueOnce(jsonResponse({ ...sampleMem, importance: 0.9 }))
      .mockResolvedValueOnce(jsonResponse({ forgot: ["m1"] }))
      .mockResolvedValueOnce(jsonResponse({ edge: "edge_1" }))
      .mockResolvedValueOnce(jsonResponse({ edge: "edge_2" }))
      .mockResolvedValueOnce(jsonResponse({ active: 42, fts: true }));
    vi.stubGlobal("fetch", fetchMock);

    const sdk = new Helix();
    expect(await sdk.context({ scope: "project:billing", query: "db" })).toBe("packed block");
    expect(await sdk.list({ scope: "global", limit: 25 })).toEqual([sampleMem]);
    expect(await sdk.get_("m1")).toEqual({ ...sampleMem, provenance: [{ source: "cli" }] });
    expect(await sdk.edit("m1", { importance: 0.9 })).toEqual({ ...sampleMem, importance: 0.9 });
    expect(await sdk.forget("m1")).toEqual(["m1"]);
    expect(await sdk.relate("m1", "m2")).toBe("edge_1");
    expect(await sdk.relate("m1", "m3", "supersedes")).toBe("edge_2");
    expect(await sdk.stats()).toEqual({ active: 42, fts: true });

    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://127.0.0.1:8787/api/context?scope=project%3Abilling&q=db",
    );
    expect(fetchMock.mock.calls[1][0]).toBe(
      "http://127.0.0.1:8787/api/memories?scope=global&limit=25",
    );
    expect(fetchMock.mock.calls[2][0]).toBe("http://127.0.0.1:8787/api/memory?id=m1");

    const editInit = fetchMock.mock.calls[3][1] as RequestInit;
    expect(fetchMock.mock.calls[3][0]).toBe("http://127.0.0.1:8787/api/edit");
    expect(JSON.parse(String(editInit.body))).toEqual({ id: "m1", importance: 0.9 });

    const forgetInit = fetchMock.mock.calls[4][1] as RequestInit;
    expect(fetchMock.mock.calls[4][0]).toBe("http://127.0.0.1:8787/api/forget");
    expect(JSON.parse(String(forgetInit.body))).toEqual({ id: "m1" });

    const relateDefaultInit = fetchMock.mock.calls[5][1] as RequestInit;
    expect(JSON.parse(String(relateDefaultInit.body))).toEqual({
      from: "m1",
      to: "m2",
      relation: "related_to",
    });

    const relateCustomInit = fetchMock.mock.calls[6][1] as RequestInit;
    expect(JSON.parse(String(relateCustomInit.body))).toEqual({
      from: "m1",
      to: "m3",
      relation: "supersedes",
    });

    expect(fetchMock.mock.calls[7][0]).toBe("http://127.0.0.1:8787/api/stats");
  });

  it("forwards a context budget and surfaces invalid budgets", async () => {
    const mock = vi.fn().mockResolvedValueOnce(jsonResponse({ context: "" }))
      .mockResolvedValueOnce(jsonResponse({ error: "invalid budget" }, 400));
    vi.stubGlobal("fetch", mock);
    const sdk = new Helix();
    expect(await sdk.context({ budgetTokens: 1 })).toBe("");
    expect(mock).toHaveBeenCalledWith("http://127.0.0.1:8787/api/context?budget_tokens=1");
    await expect(sdk.context({ budgetTokens: -1 })).rejects.toThrow("400");
  });

  it("throws descriptive errors on 4xx and 5xx HTTP responses and propagates network errors", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ error: "not found" }, 404))
      .mockResolvedValueOnce(jsonResponse({ error: "internal" }, 500))
      .mockRejectedValueOnce(new TypeError("fetch failed"));
    vi.stubGlobal("fetch", fetchMock);

    const sdk = new Helix();
    await expect(sdk.get_("missing")).rejects.toThrow("helix: GET /api/memory?id=missing -> 404");
    await expect(sdk.remember("boom")).rejects.toThrow("helix: POST /api/remember -> 500");
    await expect(sdk.stats()).rejects.toThrow("fetch failed");
  });
});
