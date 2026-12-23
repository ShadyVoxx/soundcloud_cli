#HELPER FUNCTION
def truncate(text, length=20) -> str:
    return text if len(text) <= length else text[:length-1] + "…"

# titles like "[FREE] beat" get eaten as markup otherwise
# (textual's escape() skips anything it doesn't think is a tag)
def clean(text, length=20) -> str:
    return truncate(text, length).replace("[", r"\[")

def fmt_time(seconds) -> str:
    seconds = int(seconds or 0)
    hours, rest = divmod(seconds, 3600)
    if hours:
        return f"{hours}:{rest // 60:02d}:{rest % 60:02d}"
    return f"{seconds // 60}:{seconds % 60:02d}"

def fmt_count(n) -> str:
    # 1234567 -> 1.2M, like the website does
    n = n or 0
    for limit, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if n >= limit:
            value = f"{n / limit:.1f}".rstrip("0").rstrip(".")
            return value + suffix
    return str(n)

def get_artwork_url(url: str | None) -> str | None:
    if url is None:
        return None
    return url.replace("-large", "-t500x500")
