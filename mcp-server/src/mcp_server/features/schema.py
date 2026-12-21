from pydantic import BaseModel


def schema(model: type[BaseModel]) -> dict:
    document = model.model_json_schema()
    definitions = document.pop("$defs", {})
    aliases = {"TransactionPair": "pair", "Transaction": "transaction"}

    def clean(node: dict):
        if "$ref" in node:
            key = node["$ref"].split("/")[-1]
            if key in aliases:
                node["$ref"] = "#/$defs/" + aliases[key]
            else:
                node.pop("$ref")
                node.update(definitions[key])
        node.pop("title", None)
        for child in node.values():
            if isinstance(child, dict):
                clean(child)

    clean(document)
    if shared := {aliases[k]: v for k, v in definitions.items() if k in aliases}:
        clean(shared)
        document["$defs"] = shared
    document["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    return document
