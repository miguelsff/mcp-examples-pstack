class MockClient:
    async def propose(self, stage: str, choices: tuple[str, ...]) -> dict:
        return {"action": choices[0]}
