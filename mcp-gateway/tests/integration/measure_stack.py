from math import ceil
from time import perf_counter


def report(name, samples, budget):
    assert len(samples) == 30
    p95 = sorted(samples)[ceil(0.95 * len(samples)) - 1]
    print(f"{name}: n=30, p95={p95:.3f} ms, range={min(samples):.3f}..{max(samples):.3f} ms")
    print("  samples_ms:", " ".join(f"{ms:.3f}" for ms in samples))
    if p95 > budget:
        raise AssertionError(f"{name} p95 exceeded {budget} ms")


async def measure(api, headers, direct, gateway, original):
    bank, detection, delta = [], [], []
    movements = original + [
        original[0] | {"transaction_id": f"MOV-{3000+i}", "merchant_id": f"MER-{100+i}"}
        for i in range(98)
    ]
    for i in range(35):
        start = perf_counter()
        response = await api.get("/bank/transactions", headers=headers)
        elapsed = (perf_counter() - start) * 1000
        assert response.raise_for_status().json()["transactions"] == original
        if i >= 5:
            bank.append(elapsed)

    for i in range(35):
        start = perf_counter()
        result = await direct.call_tool("detect_duplicates", {"transactions": movements})
        elapsed = (perf_counter() - start) * 1000
        assert len(result.structured_content["candidates"]) == 1
        if i >= 5:
            detection.append(elapsed)

    async def time_list(peer):
        start = perf_counter()
        tools = await peer.list_tools()
        elapsed = (perf_counter() - start) * 1000
        assert len(tools) == 6
        return elapsed

    for i in range(35):
        if i % 2:
            upstream, total = await time_list(direct), await time_list(gateway)
        else:
            total, upstream = await time_list(gateway), await time_list(direct)
        if i >= 5:
            delta.append(total - upstream)

    report("PR-02 GET movements", bank, 100)
    report("PR-03 detect_duplicates 100 movements", detection, 150)
    report("PR-04 tools/list gateway minus direct", delta, 120)
