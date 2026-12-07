from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from disk_map.scanner import Node
from disk_map.treemap import is_other_bucket

# Tür anahtarları → uzantılar
TYPE_EXTENSIONS: dict[str, set[str]] = {
    "video": {
        ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".mpeg", ".mpg", ".3gp",
    },
    "image": {
        ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff", ".tif", ".svg", ".heic", ".raw", ".psd", ".ico",
    },
    "audio": {
        ".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".aiff", ".opus",
    },
    "document": {
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".rtf", ".odt", ".ods", ".odp", ".csv", ".md",
    },
    "archive": {
        ".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".iso",
        ".cab", ".lz", ".lzma", ".zst", ".zstd", ".img", ".dmg", ".vhd", ".vhdx",
        ".wim", ".squashfs",
    },
    "code": {
        ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".php",
        ".html", ".css", ".scss", ".json", ".xml", ".yml", ".yaml", ".sql", ".sh", ".bat", ".ps1", ".vue",
    },
    "executable": {
        ".exe", ".msi", ".dll", ".com", ".scr", ".apk", ".appx",
    },
}

# Türkçe / alternatif takma adlar
TYPE_ALIASES: dict[str, str] = {
    "video": "video",
    "videos": "video",
    "film": "video",
    "görüntü": "image",
    "gorsel": "image",
    "görsel": "image",
    "image": "image",
    "images": "image",
    "foto": "image",
    "photo": "image",
    "resim": "image",
    "audio": "audio",
    "ses": "audio",
    "music": "audio",
    "müzik": "audio",
    "muzik": "audio",
    "document": "document",
    "documents": "document",
    "belge": "document",
    "dokuman": "document",
    "doküman": "document",
    "archive": "archive",
    "arsiv": "archive",
    "arşiv": "archive",
    "sıkıştırılmış": "archive",
    "sikistirilmis": "archive",
    "sikistirilmislar": "archive",
    "compressed": "archive",
    "compress": "archive",
    "code": "code",
    "kod": "code",
    "executable": "executable",
    "program": "executable",
}

KIND_ALIASES = {
    "folder": "dir",
    "folders": "dir",
    "klasor": "dir",
    "klasör": "dir",
    "dir": "dir",
    "directory": "dir",
    "file": "file",
    "files": "file",
    "dosya": "file",
    "dosyalar": "file",
}

TYPE_CHIPS: list[tuple[str, str]] = [
    ("Tümü", ""),
    ("Video", "video"),
    ("Görsel", "image"),
    ("Ses", "audio"),
    ("Belge", "document"),
    ("Sıkıştırılmış", "archive"),
    ("Kod", "code"),
    ("Exe", "executable"),
]


@dataclass
class FilterQuery:
    text_parts: list[str] = field(default_factory=list)
    extensions: set[str] = field(default_factory=set)
    types: set[str] = field(default_factory=set)
    kind: str | None = None  # "dir" | "file" | None

    @property
    def active(self) -> bool:
        return bool(self.text_parts or self.extensions or self.types or self.kind)

    @property
    def is_type_or_ext(self) -> bool:
        return bool(self.extensions or self.types)


def parse_filter(raw: str) -> FilterQuery:
    """
    Desteklenen örnekler:
      rapor
      .mp4
      mp4 / *.pdf
      video
      type:image
      ext:docx
      video tatil
      klasör / dosya
    """
    q = FilterQuery()
    if not raw or not raw.strip():
        return q

    for token in raw.strip().split():
        token = token.strip()
        if not token:
            continue
        lower = token.lower()

        if lower.startswith("type:"):
            key = lower[5:]
            canon = TYPE_ALIASES.get(key, key if key in TYPE_EXTENSIONS else "")
            if canon:
                q.types.add(canon)
            continue

        if lower.startswith("ext:"):
            ext = lower[4:]
            if ext:
                q.extensions.add(ext if ext.startswith(".") else f".{ext}")
            continue

        if lower in KIND_ALIASES:
            q.kind = KIND_ALIASES[lower]
            continue

        if lower in TYPE_ALIASES:
            q.types.add(TYPE_ALIASES[lower])
            continue

        # *.pdf veya .pdf veya pdf (bilinen uzantı)
        ext_candidate = lower
        if ext_candidate.startswith("*."):
            ext_candidate = ext_candidate[1:]
        if ext_candidate.startswith(".") and len(ext_candidate) > 1:
            q.extensions.add(ext_candidate)
            continue

        # Uzantı noktasız ama bilinen bir tür uzantısıysa
        dotted = f".{lower}"
        if any(dotted in exts for exts in TYPE_EXTENSIONS.values()):
            q.extensions.add(dotted)
            continue

        q.text_parts.append(lower)

    return q


def _file_ext(name: str) -> str:
    return Path(name).suffix.lower()


def file_matches(node: Node, query: FilterQuery) -> bool:
    if node.is_dir or is_other_bucket(node):
        return False

    if query.kind == "dir":
        return False

    ext = _file_ext(node.name)
    if query.extensions and ext not in query.extensions:
        return False

    if query.types:
        allowed = set()
        for t in query.types:
            allowed |= TYPE_EXTENSIONS.get(t, set())
        if ext not in allowed:
            return False

    name = node.name.lower()
    for part in query.text_parts:
        if part not in name:
            return False
    return True


def matching_size(node: Node, query: FilterQuery) -> int:
    """Klasör/dosya için filtreye uyan içerik boyutu."""
    if not query.active:
        return node.size

    if not node.is_dir:
        return node.size if file_matches(node, query) else 0

    if query.kind == "file":
        # Sadece dosyalar — klasörün kendisi listelenmez, alt içerik toplanır
        total = 0
        for child in node.children:
            total += matching_size(child, query)
        return total

    if query.kind == "dir":
        # Klasör adı metne uyuyorsa kendi size'ı; değilse alt klasörlere bak
        name = node.name.lower()
        name_ok = all(p in name for p in query.text_parts) if query.text_parts else True
        if name_ok and not query.is_type_or_ext:
            return node.size
        total = 0
        for child in node.children:
            if child.is_dir:
                total += matching_size(child, query)
        return total

    # Tür/uzantı/metin: dosyaları ve eşleşen alt ağacı say
    total = 0
    for child in node.children:
        if child.is_dir:
            total += matching_size(child, query)
        elif file_matches(child, query):
            total += child.size
    return total


def filter_children(node: Node, query: FilterQuery) -> list[Node]:
    """
    Mevcut seviye çocuklarını filtreler.
    Tür/uzantı filtresinde klasör boyutu yalnızca eşleşen içeriğe göre gösterilir.
    """
    if not query.active:
        return [c for c in node.children if c.size > 0]

    views: list[Node] = []
    for child in node.children:
        if is_other_bucket(child):
            continue

        if child.is_dir:
            if query.kind == "file":
                size = matching_size(child, query)
                if size <= 0:
                    continue
                views.append(
                    Node(
                        name=child.name,
                        path=child.path,
                        size=size,
                        is_dir=True,
                        children=child.children,
                    )
                )
                continue

            if query.kind == "dir":
                name = child.name.lower()
                name_ok = all(p in name for p in query.text_parts) if query.text_parts else True
                if query.is_type_or_ext:
                    continue
                if name_ok:
                    views.append(child)
                else:
                    size = matching_size(child, query)
                    if size > 0:
                        views.append(
                            Node(
                                name=child.name,
                                path=child.path,
                                size=size,
                                is_dir=True,
                                children=child.children,
                            )
                        )
                continue

            # Normal / tür filtresi
            name = child.name.lower()
            name_ok = all(p in name for p in query.text_parts) if query.text_parts else True

            if query.is_type_or_ext:
                size = matching_size(child, query)
                if size > 0:
                    views.append(
                        Node(
                            name=child.name,
                            path=child.path,
                            size=size,
                            is_dir=True,
                            children=child.children,
                        )
                    )
            elif name_ok:
                views.append(child)
        else:
            if file_matches(child, query):
                views.append(child)
            elif not query.is_type_or_ext and query.kind != "dir":
                name = child.name.lower()
                if all(p in name for p in query.text_parts):
                    views.append(child)

    views.sort(key=lambda n: n.size, reverse=True)
    return views


def filter_summary(query: FilterQuery) -> str:
    if not query.active:
        return ""
    bits: list[str] = []
    if query.types:
        bits.append("tür: " + ", ".join(sorted(query.types)))
    if query.extensions:
        bits.append("uzantı: " + ", ".join(sorted(query.extensions)))
    if query.kind:
        bits.append("klasör" if query.kind == "dir" else "dosya")
    if query.text_parts:
        bits.append("ad: " + " ".join(query.text_parts))
    return " · ".join(bits)
