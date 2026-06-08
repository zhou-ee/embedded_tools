from PyQt6.QtWidgets import QFileIconProvider


class ProjectFileIconProvider(QFileIconProvider):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self._cache = {}

    def clear_cache(self):
        self._cache.clear()

    def icon(self, info):
        try:
            if info.isDir():
                return self._icon("folder", "#d19a66")
            name = info.fileName()
            suffix = info.suffix().lower()
        except Exception:
            return super().icon(info)

        lower_name = name.lower()
        if lower_name == "cmakelists.txt":
            return self._icon("cmake", "#61afef")
        if suffix in {"c", "cc", "cpp", "cxx"}:
            return self._icon("source", "#7fd88f")
        if suffix in {"h", "hh", "hpp", "hxx"}:
            return self._icon("header", "#56b6c2")
        if suffix in {"s", "asm"}:
            return self._icon("asm", "#c678dd")
        if suffix in {"cmake"}:
            return self._icon("cmake", "#61afef")
        if suffix in {"ld", "lds"}:
            return self._icon("linker", "#e5c07b")
        if suffix in {"svd"}:
            return self._icon("peripheral", "#c678dd")
        if suffix in {"ioc"}:
            return self._icon("chip", "#98c379")
        if suffix in {"json"}:
            return self._icon("json", "#e5c07b")
        if suffix in {"elf", "hex", "bin", "map"}:
            return self._icon("binary", "#abb2bf")
        if suffix in {"md", "txt", "log"}:
            return self._icon("text", "#abb2bf")
        return self._icon("file", "#9da5b4") or super().icon(info)

    def _icon(self, kind, color):
        dark = bool(getattr(self.owner, "is_dark_mode", True))
        key = (kind, color, dark)
        if key in self._cache:
            return self._cache[key]
        icon = self.owner._make_library_icon(kind, color=color)
        if icon.isNull():
            icon = super().icon(QFileIconProvider.IconType.File)
        self._cache[key] = icon
        return icon
