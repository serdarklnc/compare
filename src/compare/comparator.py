from __future__ import annotations

from dataclasses import dataclass
import difflib
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request


class CompareError(Exception):
    """Karşılaştırma sırasında oluşan kullanıcı dostu hata."""


@dataclass(frozen=True)
class SideBySideRow:
    left_no: int | None
    left_text: str
    right_no: int | None
    right_text: str
    tag: str  # "equal" | "insert" | "delete" | "replace"


@dataclass(frozen=True)
class DiffResult:
    is_identical: bool
    source_a_label: str
    source_b_label: str
    lines_a: list[str]
    lines_b: list[str]
    unified_diff: list[str]
    side_by_side: list[SideBySideRow]
    added_count: int
    removed_count: int
    hunk_count: int
    resolved_url: str | None = None


def normalize_github_url(url: str) -> str:
    """GitHub blob/raw URL'lerini doğrudan raw.githubusercontent.com biçimine çevirir."""
    cleaned = url.strip()
    if not cleaned:
        raise CompareError("GitHub URL boş bırakılamaz.")

    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise CompareError("Geçerli bir http/https GitHub URL'si girin.")

    host = parsed.netloc.lower()
    if host in ("github.com", "www.github.com"):
        parts = [p for p in parsed.path.split("/") if p]
        # /<owner>/<repo>/blob/<branch>/<path...> veya /<owner>/<repo>/raw/<branch>/<path...>
        if len(parts) >= 5 and parts[2] in ("blob", "raw"):
            owner, repo = parts[0], parts[1]
            rest = "/".join(parts[3:])
            return f"https://raw.githubusercontent.com/{owner}/{repo}/{rest}"

    return cleaned


def read_local_file(local_path: str | Path) -> list[str]:
    """Lokal metin dosyasını UTF-8 olarak okuyup satırlara böler."""
    path_str = str(local_path).strip()
    if not path_str:
        raise CompareError("Lokal dosya yolu seçilmedi.")

    local_file = Path(path_str)
    if not local_file.exists():
        raise CompareError(f"Lokal dosya bulunamadı: {local_file}")
    if not local_file.is_file():
        raise CompareError(f"Seçilen yol bir dosya değil: {local_file}")

    try:
        return local_file.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise CompareError(
            f"Lokal dosya UTF-8 olarak okunamadı ({local_file.name}): {exc}"
        ) from exc
    except OSError as exc:
        raise CompareError(f"Lokal dosya okunamadı ({local_file}): {exc}") from exc


def fetch_github_file(github_url: str, timeout: int = 15) -> tuple[str, list[str]]:
    """GitHub üzerindeki dosyanın ham içeriğini indirip satırlara böler."""
    resolved_url = normalize_github_url(github_url)
    request = urllib.request.Request(
        resolved_url,
        headers={"User-Agent": "compare-py/0.1"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            remote_content = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise CompareError(
            f"GitHub dosyası indirilemedi (HTTP {exc.code}): {resolved_url}"
        ) from exc
    except urllib.error.URLError as exc:
        raise CompareError(f"GitHub bağlantısı kurulamadı: {exc.reason}") from exc
    except TimeoutError as exc:
        raise CompareError(f"GitHub isteği zaman aşımına uğradı ({timeout} sn).") from exc
    except UnicodeDecodeError as exc:
        raise CompareError(f"GitHub dosyası UTF-8 olarak çözümlenemedi: {exc}") from exc
    except Exception as exc:
        raise CompareError(f"GitHub dosyası indirilemedi: {exc}") from exc

    return resolved_url, remote_content.splitlines()


def _build_side_by_side(
    lines_a: list[str],
    lines_b: list[str],
    compare_a: list[str],
    compare_b: list[str],
) -> list[SideBySideRow]:
    matcher = difflib.SequenceMatcher(None, compare_a, compare_b)
    rows: list[SideBySideRow] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                rows.append(
                    SideBySideRow(
                        left_no=i1 + offset + 1,
                        left_text=lines_a[i1 + offset],
                        right_no=j1 + offset + 1,
                        right_text=lines_b[j1 + offset],
                        tag="equal",
                    )
                )
        elif tag == "delete":
            for i in range(i1, i2):
                rows.append(
                    SideBySideRow(
                        left_no=i + 1,
                        left_text=lines_a[i],
                        right_no=None,
                        right_text="",
                        tag="delete",
                    )
                )
        elif tag == "insert":
            for j in range(j1, j2):
                rows.append(
                    SideBySideRow(
                        left_no=None,
                        left_text="",
                        right_no=j + 1,
                        right_text=lines_b[j],
                        tag="insert",
                    )
                )
        elif tag == "replace":
            span = max(i2 - i1, j2 - j1)
            for offset in range(span):
                left_idx = i1 + offset if (i1 + offset) < i2 else None
                right_idx = j1 + offset if (j1 + offset) < j2 else None
                rows.append(
                    SideBySideRow(
                        left_no=(left_idx + 1) if left_idx is not None else None,
                        left_text=lines_a[left_idx] if left_idx is not None else "",
                        right_no=(right_idx + 1) if right_idx is not None else None,
                        right_text=lines_b[right_idx] if right_idx is not None else "",
                        tag="replace",
                    )
                )

    return rows


def compare_lines(
    lines_a: list[str],
    lines_b: list[str],
    label_a: str,
    label_b: str,
    *,
    ignore_whitespace: bool = False,
    resolved_url: str | None = None,
) -> DiffResult:
    """İki satır listesini karşılaştırır ve unified + yan yana diff üretir."""
    compare_a = [line.strip() for line in lines_a] if ignore_whitespace else lines_a
    compare_b = [line.strip() for line in lines_b] if ignore_whitespace else lines_b

    is_identical = compare_a == compare_b
    side_by_side = _build_side_by_side(lines_a, lines_b, compare_a, compare_b)

    if is_identical:
        return DiffResult(
            is_identical=True,
            source_a_label=label_a,
            source_b_label=label_b,
            lines_a=lines_a,
            lines_b=lines_b,
            unified_diff=[],
            side_by_side=side_by_side,
            added_count=0,
            removed_count=0,
            hunk_count=0,
            resolved_url=resolved_url,
        )

    unified = list(
        difflib.unified_diff(
            compare_a,
            compare_b,
            fromfile=label_a,
            tofile=label_b,
            lineterm="",
        )
    )

    added_count = sum(
        1 for line in unified if line.startswith("+") and not line.startswith("+++")
    )
    removed_count = sum(
        1 for line in unified if line.startswith("-") and not line.startswith("---")
    )
    hunk_count = sum(1 for line in unified if line.startswith("@@"))

    return DiffResult(
        is_identical=False,
        source_a_label=label_a,
        source_b_label=label_b,
        lines_a=lines_a,
        lines_b=lines_b,
        unified_diff=unified,
        side_by_side=side_by_side,
        added_count=added_count,
        removed_count=removed_count,
        hunk_count=hunk_count,
        resolved_url=resolved_url,
    )


def compare_local_with_github(
    local_path: str | Path,
    github_url: str,
    *,
    timeout: int = 15,
    ignore_whitespace: bool = False,
) -> DiffResult:
    """Lokal bir Python dosyasını GitHub üzerindeki dosyayla karşılaştırır."""
    local_lines = read_local_file(local_path)
    resolved_url, remote_lines = fetch_github_file(github_url, timeout=timeout)
    local_name = Path(local_path).name

    return compare_lines(
        remote_lines,
        local_lines,
        label_a="GitHub (Remote)",
        label_b=f"Lokal ({local_name})",
        ignore_whitespace=ignore_whitespace,
        resolved_url=resolved_url,
    )


def compare_local_files(
    path_a: str | Path,
    path_b: str | Path,
    *,
    ignore_whitespace: bool = False,
) -> DiffResult:
    """İki lokal Python dosyasını karşılaştırır."""
    lines_a = read_local_file(path_a)
    lines_b = read_local_file(path_b)
    name_a = Path(path_a).name
    name_b = Path(path_b).name

    return compare_lines(
        lines_a,
        lines_b,
        label_a=f"Dosya 1 ({name_a})",
        label_b=f"Dosya 2 ({name_b})",
        ignore_whitespace=ignore_whitespace,
    )


def generate_html_diff(result: DiffResult) -> str:
    """Tarayıcıda açılabilecek yan yana HTML diff raporu oluşturur."""
    html_diff = difflib.HtmlDiff(wrapcolumn=100)
    return html_diff.make_file(
        result.lines_a,
        result.lines_b,
        fromdesc=result.source_a_label,
        todesc=result.source_b_label,
        context=False,
    )
