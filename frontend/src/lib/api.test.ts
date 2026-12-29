import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { EMPTY_LEVERS } from "@/features/decide/store";
import { ApiError, api } from "@/lib/api";

const reply = (status: number, body: unknown = {}) =>
  new Response(JSON.stringify(body), { status });
const BODY = { name: "Plan", levers: EMPTY_LEVERS };

const fetchMock = vi.fn<typeof fetch>();
const headersOf = (call: number) =>
  fetchMock.mock.calls[call]?.[1]?.headers as Record<string, string>;

beforeEach(() => {
  sessionStorage.clear();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe("edit key", () => {
  it("asks once on 401, retries with the key and remembers it", async () => {
    vi.spyOn(window, "prompt").mockReturnValue("open-sesame");
    fetchMock
      .mockResolvedValueOnce(reply(401))
      .mockImplementation(async () => reply(201, { id: 1 }));
    await expect(api.createPlaybook("s", BODY)).resolves.toEqual({ id: 1 });
    expect(headersOf(0)["X-Praxis-Key"]).toBeUndefined();
    expect(headersOf(1)["X-Praxis-Key"]).toBe("open-sesame");

    await api.createPlaybook("s", BODY);
    expect(headersOf(2)["X-Praxis-Key"]).toBe("open-sesame");
    expect(window.prompt).toHaveBeenCalledTimes(1);
  });

  it("gives up when the person cancels", async () => {
    vi.spyOn(window, "prompt").mockReturnValue(null);
    fetchMock.mockResolvedValue(reply(401));
    await expect(api.createPlaybook("s", BODY)).rejects.toMatchObject({ status: 401 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

it("reports an unreachable server as status 0", async () => {
  fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
  await expect(api.health()).rejects.toEqual(new ApiError("Failed to fetch", 0));
});
