"""Human time formatting for generated text (mirrors frontend/src/lib/time.ts)."""


def clock(t: int) -> str:
    h24 = (t // 60) % 24
    m = t % 60
    h12 = 12 if h24 % 12 == 0 else h24 % 12
    text = f"{h12}:{m:02d} {'AM' if h24 < 12 else 'PM'}"
    return f"tomorrow {text}" if t >= 1440 else text


def duration(minutes: int) -> str:
    minutes = abs(int(minutes))
    h, m = divmod(minutes, 60)
    if h == 0:
        return f"{m}m"
    return f"{h}h" if m == 0 else f"{h}h {m}m"


def parse_clock(text: str) -> int:
    hh, mm = text.split(":")
    return int(hh) * 60 + int(mm)
