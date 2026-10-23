#!/usr/bin/env python3
"""route.py — send boring tasks to cheap models and judgment to strong ones.

Two jobs:
  decide "<task title>"   classify one task and print the tier it would get
  costs [--volume 3000]   project monthly model spend, routed vs all-strong

Prices below are placeholders for YOUR contracts — edit TIERS to match.
"""
import argparse

TIERS = {
    #  name:     ($/1M input, $/1M output)
    "small":  (0.25, 1.00),    # template work, extraction, keyword-class triage
    "mid":    (0.60, 2.40),    # long-form drafting against a template
    "strong": (4.00, 16.00),   # judgment: money, disputes, anything novel
}

KINDS = {
    #  kind:       (share of volume, est tokens/task, tier)
    "transform": (0.45,  4000, "small"),   # convert / extract / summarize / rename
    "support":   (0.30,  6000, "small"),   # FAQ-class tickets
    "content":   (0.15,  9000, "mid"),     # drafts against a template
    "judgment":  (0.10, 12000, "strong"),  # refunds, disputes, novel failures
}

KEYWORDS = {
    "transform": ["convert", "extract", "summarize", "rename", "format", "translate"],
    "support":   ["ticket", "support", "reply", "faq", "order status", "download"],
    "content":   ["draft", "post", "article", "copy", "write", "newsletter"],
    "judgment":  ["refund", "dispute", "negotiat", "pricing", "complain", "cancel"],
}


def classify(title):
    t = title.lower()
    for kind, words in KEYWORDS.items():
        if any(w in t for w in words):
            return kind
    return "judgment"          # when in doubt, buy the expensive brain


def task_cost(kind, tier_name):
    tokens = KINDS[kind][1]
    pin, pout = TIERS[tier_name]
    return tokens * (0.75 * pin + 0.25 * pout) / 1e6   # assume ~3:1 in/out ratio


def decide(title):
    kind = classify(title)
    tier = KINDS[kind][2]
    print(f'  "{title[:60]}"')
    print(f"   kind: {kind:<10} tier: {tier:<7} est cost: ${task_cost(kind, tier):.4f}")


def costs(volume):
    print(f"== monthly projection, {volume} tasks ==")
    print(f"{'KIND':<11}{'SHARE':<7}{'TASKS':<7}{'TIER':<9}{'$/TASK':<9}{'$/MO':<8}{'$/MO IF ALL-STRONG'}")
    routed = strong = 0.0
    for kind, (share, _, tier) in KINDS.items():
        n = volume * share
        c_routed, c_strong = task_cost(kind, tier) * n, task_cost(kind, "strong") * n
        routed, strong = routed + c_routed, strong + c_strong
        print(f"{kind:<11}{share:<7.0%}{int(n):<7}{tier:<9}"
              f"{c_routed / n:<9.4f}{c_routed:<8.2f}{c_strong:.2f}")
    print(f"TOTAL routed: ${routed:.2f}/mo   all-strong: ${strong:.2f}/mo   "
          f"saved: {1 - routed / strong:.0%}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("decide"); s.add_argument("title")
    s = sub.add_parser("costs");  s.add_argument("--volume", type=int, default=3000)
    a = p.parse_args()
    decide(a.title) if a.cmd == "decide" else costs(a.volume)
