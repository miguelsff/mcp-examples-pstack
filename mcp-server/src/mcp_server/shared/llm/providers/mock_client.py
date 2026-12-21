class MockClient:
    source = "mock"

    async def summarize(self, choices: tuple[str, ...]) -> str:
        return choices[0]
