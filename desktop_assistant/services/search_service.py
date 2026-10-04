def fuzzy_score(text, term):
    text = str(text).casefold()
    term = str(term).casefold()
    if not term:
        return 0
    if term in text:
        return 200 - text.index(term) - max(0, len(text) - len(term)) * 0.05

    position = -1
    gap = 0
    for character in term:
        next_position = text.find(character, position + 1)
        if next_position < 0:
            return None
        if position >= 0:
            gap += next_position - position - 1
        position = next_position
    return 100 - gap - max(0, len(text) - len(term)) * 0.02


def search_config_apps(config, query):
    terms = [term.casefold() for term in str(query).split() if term.strip()]
    if not terms:
        return []

    results = []
    for box_index, box in enumerate(config.get("boxes", [])):
        box_name = str(box.get("name", "未命名"))
        for app_index, app in enumerate(box.get("apps", [])):
            fields = (
                str(app.get("name", "")),
                box_name,
                str(app.get("path", "")),
                str(app.get("kind", "")),
            )
            scores = []
            for term in terms:
                field_scores = [
                    score
                    for field in fields
                    if (score := fuzzy_score(field, term)) is not None
                ]
                if not field_scores:
                    break
                scores.append(max(field_scores))
            else:
                results.append(
                    {
                        "box_index": box_index,
                        "app_index": app_index,
                        "box_name": box_name,
                        "app": app,
                        "score": sum(scores),
                    }
                )

    return sorted(
        results,
        key=lambda result: (
            -result["score"],
            str(result["app"].get("name", "")).casefold(),
        ),
    )
