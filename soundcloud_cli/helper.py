#HELPER FUNCTION
def truncate(text, length=20) -> str:
    return text if len(text) <= length else text[:length-1] + "…"

# titles like "[FREE] beat" get eaten as markup otherwise
# (textual's escape() skips anything it doesn't think is a tag)
def clean(text, length=20) -> str:
    return truncate(text, length).replace("[", r"\[")

def fmt_time(seconds) -> str:
    seconds = int(seconds or 0)
    return f"{seconds // 60}:{seconds % 60:02d}"

def get_artwork_url(url: str | None) -> str | None:
    if url is None:
        return None
    return url.replace("-large", "-t500x500")
