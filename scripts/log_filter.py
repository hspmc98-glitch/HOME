import argparse
import re
from collections import deque

def main():
    p = argparse.ArgumentParser()
    p.add_argument("path")
    p.add_argument("--limit", type=int, default=30)
    a = p.parse_args()
    matches = deque(maxlen=max(1, min(a.limit, 200)))
    count = 0
    with open(a.path, encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f, 1):
            if re.search(r"error|exception|traceback", line, re.I):
                count += 1
                matches.append((n, line.rstrip()[:500]))
    print(f"Matches: {count}; review locally and redact sensitive content before sharing.")
    for n, line in matches:
        print(f"{n}: {line}")

if __name__ == "__main__":
    main()
