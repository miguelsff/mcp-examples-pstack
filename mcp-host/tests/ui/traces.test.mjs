import assert from "node:assert/strict";
import test from "node:test";
import { request } from "../../src/mcp_host/features/duplicate_charge/ui/assets/api.js";

test("un rechazo de operación no requiere trazas para conservar la sesión", async (t) => {
  const headers = new Headers({ "X-Request-Id": "c".repeat(32) });
  t.mock.method(globalThis, "fetch", async () => Response.json({ code: "forbidden" }, {
    status: 403, headers,
  }));
  for (const diagnostic of [null, "not-json"]) {
    if (diagnostic) headers.set("X-Trace-Steps", diagnostic);
    await assert.rejects(request("chat/consent", {
      method: "POST", onTrace: () => assert.fail("unexpected trace"),
    }), error => error.toolDenied);
  }
});

test("conserva la petición rechazada para el panel sin suprimir el error del chat", async (t) => {
  const id = "a".repeat(32);
  const steps = [["Host", "messages", 27, "denied"], ["Gateway", "authorize get_transactions", 5, "denied"]];
  t.mock.method(globalThis, "fetch", async () => Response.json({ code: "forbidden" }, {
    status: 403,
    headers: { "X-Request-Id": id, "X-Trace-Steps": JSON.stringify(steps) },
  }));
  const traces = [];
  await assert.rejects(request("chat/messages", {
    method: "POST", onTrace: trace => traces.push(trace),
  }), e => e.code === "forbidden" && e.status === 403 && e.toolDenied);
  assert.deepEqual(traces, [{ id, steps }]);
});
