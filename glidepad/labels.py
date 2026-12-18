"""Map explicit model instructions to locally observed, unique OCR labels."""

from collections import defaultdict

PROMPT = """Convert the user's exact instructions into short commands, one per line.
Allowed commands:
CLICK label (copy the visible name exactly, omit the word button)
TYPE literal text
SCROLL down
SCROLL up
KEY tab
KEY enter
ASK question
Do not include reasoning, bullets, quotes, numbering, repeated actions or explanations.
Do not add operations the user did not request. Ignore cautions as commands.
Click an input label before typing. To open a named item, click its name.
Example user: Open Bamboo and click Rename. Do not remove it.
Output:
CLICK Bamboo
CLICK Rename
Example user: In Details, set Name to "Alex", then choose Blue and confirm with OK.
Output:
CLICK Details
CLICK Name
TYPE Alex
CLICK Blue
CLICK OK
Example user: Scroll down, open Budget and click Print.
Output:
SCROLL down
CLICK Budget
CLICK Print"""


def ask(msg):
    return {"op": "ask", "text": msg}


def resolve(instructions, words, history):
    commands = [line.strip() for line in instructions.splitlines() if line.strip()]
    if not commands or len(commands) > 12:
        return ask("Please split this task into shorter instructions.")
    parsed = []
    for line in commands:
        verb, _, value = line.partition(" ")
        value = value.strip()
        if not value or verb not in ("CLICK", "TYPE", "SCROLL", "KEY", "ASK"):
            return ask("Could not interpret the plan. Please rephrase.")
        if verb == "ASK" and len(value) <= 300 and value.isprintable():
            # A clarification takes priority over any proposed inputs.
            return ask(value)
        if verb == "CLICK":
            parsed.append({"op": "click", "label": value})
        elif verb == "TYPE":
            parsed.append({"op": "type", "text": value})
        elif verb == "SCROLL" and value in ("down", "up"):
            parsed.append({"op": "scroll", "dy": -3 if value == "down" else 3})
        elif verb == "KEY" and value in ("tab", "enter"):
            parsed.append({"op": "key", "key": value})
        else:
            return ask("Please specify each control and value in order.")
    if len(history) > len(parsed):
        return ask("The plan changed. Please restart.")
    for old, step in zip(history, parsed):
        if old["op"] != step["op"] or (old["op"] != "click" and old != step):
            return ask("The plan changed. Please restart.")
    if len(history) == len(parsed):
        return ask("Planned steps exhausted. Please verify the outcome on screen.")
    action = parsed[len(history)]
    if action["op"] != "click":
        return action
    controls = defaultdict(list)
    for text, x, y in words:
        controls[text.casefold()].append((x, y))
    matches = controls[action["label"].casefold()]
    if len(matches) != 1:
        return ask("No unique label found. Use a single visible word per target.")
    x, y = matches[0]
    return {"op": "click", "x": x, "y": y}
