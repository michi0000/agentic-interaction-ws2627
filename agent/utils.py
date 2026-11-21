def normalize_location(value: str) -> str:
    if not value:
        return value

    value = value.strip().lower()

    value = value.replace("ä", "ae")
    value = value.replace("ö", "oe")
    value = value.replace("ü", "ue")
    value = value.replace("ß", "ss")

    return value