"""Try handoff thresholds for the baseline on the development split only."""
from app.config import get_settings

from .baseline import Baseline
from .metrics import grade, summarize
from .run_eval import load_split

if __name__ == "__main__":
    s = get_settings()
    tickets, base = load_split(s, "dev"), Baseline(s.data_dir)
    for threshold in range(0, 16):
        base.threshold = threshold
        rows = [{"ticket": t, "outcome": (o := base.run(t).to_dict()), "grade": grade(t, o)} for t in tickets]
        r = summarize(rows)
        print(f"threshold {threshold:2}: right outcome {r['right_outcome']}, wrong {r['wrong_answer']}, "
              f"missed handoff {r['missed_handoff']}, unneeded handoff {r['unneeded_handoff']}")
