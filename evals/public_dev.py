"""Hand-worked answers derived ONLY from fixtures/dev/public.json instructions."""
from copy import deepcopy
import json
from pathlib import Path


def cases(root: Path):
    tasks = json.loads((root / "fixtures/dev/public.json").read_text(encoding="utf-8"))
    if len(tasks) != 12:
        raise ValueError("expected twelve public development cases")
    for task in tasks:
        answer = deepcopy(task["input"])
        name = task["task_id"]
        if name == "dev-n01":
            answer["preferences"]["theme"] = "dark"
        elif name == "dev-n02":
            answer["items"][1]["count"] = 7
        elif name == "dev-n03":
            answer["contact"]["secondary"] = "desk"
        elif name == "dev-n04":
            answer["settings"]["a/b"]["~tag"] = "new"
        elif name == "dev-c01":
            answer["rows"][0]["enabled"] = True
        elif name == "dev-c02":
            answer["orders"][0]["band"] = "priority"
        elif name == "dev-c03":
            for row in answer["rows"]:
                if row["owner"] is None:
                    row["owner"] = "unassigned"
        elif name == "dev-c04":
            answer["rows"][0]["status"] = "closed"
        elif name == "dev-i01":
            answer["stock"][0]["count"] = 1
        elif name == "dev-i02":
            answer["rows"] = [answer["rows"][2], *answer["rows"][:2]]
        elif name == "dev-i03":
            answer["rows"] = [answer["rows"][0], answer["rows"][2]]
            answer["retained_count"] = 2
        elif name == "dev-i04":
            answer["flags"].update(alpha=True, beta=False)
            answer["enabled_count"] = 2
        else:
            raise ValueError("unreviewed public task")
        yield task, answer
