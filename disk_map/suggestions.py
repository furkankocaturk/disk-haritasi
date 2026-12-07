from __future__ import annotations

from dataclasses import dataclass

from disk_map.scanner import Node

# Bilinen “temizlenebilir / şişman” klasör adları
CLEAN_NAMES = {
    "node_modules": "Node.js bağımlılıkları — genellikle silinip yeniden kurulabilir",
    ".git": "Git geçmişi — dikkat: silmek repo geçmişini yok eder",
    "__pycache__": "Python önbelleği — güvenle silinebilir",
    ".venv": "Python sanal ortam — yeniden oluşturulabilir",
    "venv": "Python sanal ortam — yeniden oluşturulabilir",
    "env": "Muhtemel sanal ortam",
    "dist": "Derleme çıktısı",
    "build": "Derleme çıktısı",
    ".next": "Next.js önbelleği",
    ".nuxt": "Nuxt önbelleği",
    "target": "Rust/Java derleme çıktısı",
    "bin": "Derleme çıktısı olabilir",
    "obj": "Visual Studio ara çıktı",
    ".cache": "Genel önbellek",
    "cache": "Önbellek klasörü",
    "tmp": "Geçici dosyalar",
    "temp": "Geçici dosyalar",
    ".gradle": "Gradle önbelleği",
    ".npm": "npm önbelleği",
    ".yarn": "Yarn önbelleği",
    "bower_components": "Eski JS bağımlılıkları",
    "vendor": "Vendor paketleri",
    "packages": "Paket önbelleği olabilir",
    "Debug": "Debug derleme çıktısı",
    "Release": "Release derleme çıktısı",
    "$RECYCLE.BIN": "Geri dönüşüm kutusu",
    "Windows.old": "Eski Windows kurulumu — Disk Temizleme ile kaldırılabilir",
}


@dataclass
class Suggestion:
    node: Node
    reason: str


_CLEAN_LOOKUP = {key.lower(): (key, reason) for key, reason in CLEAN_NAMES.items()}


def find_suggestions(root: Node, limit: int = 40) -> list[Suggestion]:
    found: list[Suggestion] = []

    def visit(n: Node) -> None:
        if n.is_dir:
            hit = _CLEAN_LOOKUP.get(n.name.lower())
            if hit and n.size > 0:
                found.append(Suggestion(node=n, reason=hit[1]))
            for child in n.children:
                if not getattr(child, "skipped", False):
                    visit(child)
                elif child.size > 0:
                    hit = _CLEAN_LOOKUP.get(child.name.lower())
                    if hit:
                        found.append(Suggestion(node=child, reason=hit[1]))

    visit(root)
    found.sort(key=lambda s: s.node.size, reverse=True)
    return found[:limit]
