import json
import pathlib

C = pathlib.Path(__file__).resolve().parent.parent / "contracts"


def test_contracts_are_json():
    for p in C.glob("*.json"):
        json.loads(p.read_text(encoding="utf-8"))


def test_example_matches_required_fields():
    schema = json.loads((C / "predict.schema.json").read_text(encoding="utf-8"))["$defs"]
    ex = json.loads((C / "predict.example.json").read_text(encoding="utf-8"))
    for part in ("request", "response"):
        for key in schema[part]["required"]:
            assert key in ex[part], f"{part}.{key} 누락"
    for pt in ex["response"]["points"]:
        for key in schema["response"]["properties"]["points"]["items"]["required"]:
            assert key in pt
