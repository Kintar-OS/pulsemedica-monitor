import re


def match_keywords(text: str, groups: dict[str, list[str]]) -> list[str]:
    """Retourne les mots-clés trouvés, ou [] s'il manque un mot d'au moins un groupe.

    Majuscules, pluriel en "s" et tirets sont ignorés : "first in human" trouve
    aussi "First-in-Human", et "human trial" trouve "human trials".
    """
    found = []
    for words in groups.values():
        hits = [word for word in words if _pattern(word).search(text)]
        if not hits:
            return []
        found.extend(hits)
    return found


def _pattern(word: str) -> re.Pattern:
    return re.compile(r"\b" + r"[\s-]+".join(map(re.escape, word.split())) + r"s?\b", re.IGNORECASE)
