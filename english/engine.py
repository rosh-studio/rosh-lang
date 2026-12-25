"""Plain English to Rosh, read from rules.json. The reference engine: engine.mjs and
rosh-godot/addons/rosh/rosh_rules.gd do the same, line for line, and cases.json checks all three.

    from engine import Rules
    Rules.load("rules.json").translate("make the hut red", {"hut": {"x": 0}})
    -> {"rosh": ["set hut.color to red"], "rule": "make-thing-colour"}

An engine knows how to match slots and fill templates. What sentences mean is in the rules.
"""
import json
import math
import re

MAX_TAKE = {"thing": 3, "colour": 2, "count": 2}


def fmt(v):
    """A number as Rosh writes it: at most two places, no trailing zeros."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return str(v)
    # floor(v*100 + 0.5)/100 in every engine: Python's round() rounds halves to even, JS's doesn't.
    s = f"{math.floor(float(v) * 100 + 0.5) / 100:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def singular(word):
    for end in ("ches", "shes", "sses", "xes"):
        if word.endswith(end):
            return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 2:
        return word[:-1]
    return word


class Rules:
    def __init__(self, data, extra=()):
        self.data = data
        self.words = data["words"]
        self.skip = set(data["skip"])
        self.rosh_first = set(data["rosh_first"])
        # A game's own rules come first: `light the {thing}` in a game with lamps.
        self.rules = [self._compile(r) for r in list(extra) + data["rules"]]

    @classmethod
    def load(cls, path, *extra_paths):
        extra = []
        for p in extra_paths:
            extra += json.load(open(p))["rules"]
        return cls(json.load(open(path)), extra)

    def _compile(self, rule):
        parts = []
        for tok in self._tokens(rule["say"], keep_braces=True):
            m = re.fullmatch(r"\{(?:(\w+):)?(\w+)\}", tok)
            parts.append(("slot", m.group(1) or m.group(2), m.group(2)) if m else ("word", tok))
        return {**rule, "parts": parts}

    def _tokens(self, text, keep_braces=False):
        text = text.lower().strip().rstrip(".!?")
        pattern = r"\{[\w:]+\}|[^\s,]+" if keep_braces else r"[^\s,]+"
        return [t for t in re.findall(pattern, text) if t not in self.skip]

    def translate(self, text, objects):
        """{"rosh": [lines], "rule": id}, or {"rosh": [text]} for a line that's already Rosh,
        or {"refuse": why} when no rule fits."""
        words = text.strip().split()
        if not words:
            return {"refuse": "Nothing to do."}
        if words[0].lower() in self.rosh_first:
            return {"rosh": [text.strip()], "rule": "rosh"}  # valid Rosh is never read as English
        tokens = self._tokens(text)
        for rule in self.rules:
            slots = self._match(rule["parts"], tokens, 0, {}, objects)
            if slots is not None:
                return {"rosh": self._fill(rule, slots, objects), "rule": rule["id"]}
        return {"refuse": f'No rule for "{text.strip()}".'}

    # ---- matching -----------------------------------------------------------

    def _match(self, parts, tokens, i, slots, objects):
        if not parts:
            return slots if i == len(tokens) else None
        part, rest = parts[0], parts[1:]
        if part[0] == "word":
            if i < len(tokens) and tokens[i] == part[1]:
                return self._match(rest, tokens, i + 1, slots, objects)
            return None
        _, name, kind = part
        for take in range(1, MAX_TAKE.get(kind, 1) + 1):
            if i + take > len(tokens):
                break
            said = tokens[i:i + take]
            value = self._read(kind, said, objects)
            if value is not None:
                found = self._match(rest, tokens, i + take, {**slots, name: (value, " ".join(said))}, objects)
                if found is not None:
                    return found
        return None

    def _read(self, kind, said, objects):
        joined = " ".join(said)
        w = self.words
        if kind == "thing":
            for name in ("_".join(said), "-".join(said), "".join(said)):
                if name in objects:
                    return name
            for name, record in objects.items():
                if str((record or {}).get("label", "")).strip('"').lower() == joined:
                    return name
            return None
        if kind in ("new", "word"):
            return said[0] if len(said) == 1 and re.fullmatch(r"[a-z][a-z0-9_-]*", said[0]) else None
        if kind == "number":
            return float(joined) if len(said) == 1 and re.fullmatch(r"-?\d+(\.\d+)?", joined) else None
        if kind == "count":
            if re.fullmatch(r"\d+", joined) and 1 <= int(joined) <= 50:
                return int(joined)
            return w["count"].get(joined)
        if kind == "colour":
            if len(said) == 1 and said[0] in w["colour"]:
                return said[0]
            if len(said) == 2 and said[0] in w["shade"] and said[1] in w["colour"]:
                return said[0] + said[1]
            return None
        if kind in w and isinstance(w[kind], dict):
            return w[kind].get(joined)
        return None

    # ---- filling ------------------------------------------------------------

    def _fill(self, rule, slots, objects):
        taken = set(objects)
        lines = []
        times = int(slots[rule["each"]][0]) if rule.get("each") else 1
        for _ in range(times):
            values = {k: v[0] for k, v in slots.items()}
            for key, expr in rule.get("let", {}).items():
                values[key] = self._eval(expr, slots, objects, taken)
            for template in rule["means"]:
                lines.append(re.sub(r"\{(\w+)(?:\.(\d))?\}", lambda m: self._sub(values, m), template))
        return lines

    @staticmethod
    def _sub(values, m):
        v = values[m.group(1)]
        if m.group(2) is not None:
            v = v[int(m.group(2))]
        return fmt(v)

    def _eval(self, expr, slots, objects, taken):
        if not isinstance(expr, list):
            return expr
        op, args = expr[0], expr[1:]
        if op == "slot":
            v = slots[args[0]][0]
            return v[args[1]] if len(args) > 1 else v
        if op == "said":
            return slots[args[0]][1].replace(" ", "_")
        ev = [self._eval(a, slots, objects, taken) for a in args]
        if op == "prop":
            # ["prop", thing-slot, property, default]
            record = objects.get(slots[args[0]][0]) or {}
            v = record.get(ev[1])
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
            text = str(v if v is not None else "").strip().strip('"')
            return float(text) if re.fullmatch(r"-?\d+(\.\d+)?", text) else ev[2]
        if op == "add":
            return ev[0] + ev[1]
        if op == "mul":
            return ev[0] * ev[1]
        if op == "singular":
            return singular(ev[0])
        if op == "fresh":
            name, n = ev[0], 0
            while (name if n == 0 else f"{name}-{n}") in taken:
                n += 1
            name = name if n == 0 else f"{name}-{n}"
            taken.add(name)
            return name
        raise ValueError(f"unknown op {op}")


if __name__ == "__main__":
    import sys
    rules = Rules.load(sys.argv[1] if len(sys.argv) > 1 else "rules.json")
    print(json.dumps(rules.translate(input("> "), {})))
