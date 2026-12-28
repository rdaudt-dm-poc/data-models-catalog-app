"""Text that came from a model or a pull request, made safe to put in a comment."""


def safe(text: str) -> str:
    """Model text can echo the pull request: no markup, mentions or links."""
    text = " ".join(text.split()).replace("<", "").replace(">", "")
    text = text.replace("@", "@​").replace("://", ":​//").replace("www.", "www​.")
    text = text.replace("](", "] (")
    if len(text) <= 3000:
        return text
    return text[:3000].rsplit(" ", 1)[0] + " …"
