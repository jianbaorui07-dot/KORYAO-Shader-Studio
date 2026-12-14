"""Print invented design reference records; no source files or network access."""
import json

ROWS = [
    {"id": "demo-001", "title": "Synthetic blue grid", "category": "layout", "tags": ["blue", "grid"], "description": "Invented exercise"},
    {"id": "demo-002", "title": "Synthetic orange circle", "category": "shape", "tags": ["orange", "circle"]},
    {"id": "demo-003", "title": "合成蓝色构图", "category": "layout", "tags": ["blue", "合成"]},
]

if __name__ == "__main__":
    for row in ROWS:
        print(json.dumps(row, ensure_ascii=False))
