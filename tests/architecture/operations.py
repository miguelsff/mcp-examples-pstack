from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .calculation import add
from .shared.tool import tool


class Operands(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    left: int
    right: int


class Answer(BaseModel):
    value: int


def record_execution(name: str) -> None:
    with Path("events.log").open("a", encoding="utf-8") as events:
        print(name, file=events)


async def addition(args: Operands, call) -> Answer:
    record_execution(call.tool)
    return Answer(value=add(args.left, args.right))


async def multiplication(args: Operands, call) -> Answer:
    record_execution(call.tool)
    return Answer(value=args.left * args.right)


sum_tool = tool(
    "add", "Sum two integers.", "math:add", Operands, Answer, addition,
    title="Addition", readOnlyHint=True, openWorldHint=False,
)
product_tool = tool(
    "multiply", "Multiply two integers.", "math:multiply", Operands, Answer, multiplication,
    title="Multiplication", readOnlyHint=True, openWorldHint=False,
)
