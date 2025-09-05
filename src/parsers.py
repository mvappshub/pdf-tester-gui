import re

def parse_duration_to_seconds(raw: str | None) -> int:
    raw = (raw or "").strip()
    if not raw:
        return 0

    # H:MM:SS
    m = re.match(r"^(?P<h>\d+):(?P<m>\d{1,2}):(?P<s>\d{2})$", raw)
    if m:
        return int(m["h"]) * 3600 + int(m["m"]) * 60 + int(m["s"])

    # MM:SS or M:SS or MM.SS
    m = re.match(r"^(?P<m>\d{1,2})[:\.](?P<s>\d{2})$", raw)
    if m:
        return int(m["m"]) * 60 + int(m["s"])

    # SS (pure seconds)
    if raw.isdigit():
        return int(raw)

    # Fallback: take the last mm:ss-like pattern present
    m = re.search(r"(\d{1,2})[:\.](\d{2})", raw)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))

    return 0

def normalize_side(label: str | None) -> str:
    x = (label or "").strip().upper()
    mapping = {"1": "A", "2": "B", "I": "A", "II": "B"}
    return mapping.get(x, x)
