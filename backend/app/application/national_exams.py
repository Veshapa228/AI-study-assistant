"""Georgian national exams (ერთიანი ეროვნული გამოცდები): the tests of the last two years.

The tests and answer keys belong to the National Assessment and Examinations Center (NAEC) and
must not be republished without its permission, so GiLu only links to them on naec.ge. A student
may load a test privately into one of their own subjects (like downloading it and uploading it
themselves); it is then only visible to them.

Lists copied from naec.ge, "ტესტები" (posts 3639 for 2026 and 3407 for 2025).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import httpx

from app.application.documents import DocumentService
from app.data.models.document import Document
from app.data.models.user import User
from app.domain.exceptions import NotFoundError, ValidationError

NAEC_ORIGIN = "https://naec.ge"
_FILES = f"{NAEC_ORIGIN}/uploads/postData/"
# The official pages that list each year's tests.
SOURCE_PAGES = {
    2026: f"{NAEC_ORIGIN}/#/ge/post/3639",
    2025: f"{NAEC_ORIGIN}/#/ge/post/3407",
}
DOWNLOAD_TIMEOUT_SECONDS = 60.0

# Subjects in the order the page shows them.
SUBJECTS = (
    "georgian",
    "english",
    "german",
    "french",
    "russian",
    "math",
    "history",
    "geography",
    "biology",
    "chemistry",
    "physics",
    "literature",
    "civics",
    "art",
    "skills",
    "ossetian",
)


@dataclass(frozen=True, slots=True)
class PastExam:
    """One test paper. ``variant`` is "1"-"4", "extra" (additional session), "main", or the
    language of a general skills test ("az", "hy")."""

    year: int
    subject: str
    variant: str
    test: str
    key: str | None = None
    audio: str | None = None

    @property
    def id(self) -> str:
        return f"{self.year}-{self.subject}-{self.variant}"


def file_url(path: str) -> str:
    return _FILES + quote(path)


_T26 = "2026/აბიტურიენტები - გამოყენებული ტესტები/"
_K26 = "2026/აბიტურიენტები - შეფასების სქემები/"
_F26 = _T26 + "უცხოური ენა - გამოყენებული ტესტები/"
_X26 = _T26 + "დამატებითი სესიები/"
_T25 = "20-25/აბიტურიენტები - გამოყენებული ტესტები 2025/"
_F25 = _T25 + "უცხოური ენა/"

PAST_EXAMS: tuple[PastExam, ...] = (
    # ---- 2026 ----
    PastExam(2026, "georgian", "1", _T26 + "I ვარიანტი.pdf", _K26 + "ქართული/ვარიანტი 1.pdf"),
    PastExam(
        2026,
        "georgian",
        "2",
        _T26 + "II ვარიანტი - ქართული ენა და ლიტერატურა.pdf",
        _K26 + "ქართული/ვარიანტი 2.pdf",
    ),
    PastExam(2026, "georgian", "3", _T26 + "III ვარიანტი.pdf", _K26 + "ქართული/ვარიანტი 3.pdf"),
    PastExam(2026, "georgian", "4", _T26 + "IV ვარიანტი.pdf", _K26 + "ქართული/ვარიანტი 4.pdf"),
    PastExam(
        2026,
        "georgian",
        "extra",
        _X26 + "ქართული ენა და ლიტერატურა - დამატებითი სესია.pdf",
        _K26 + "ქართული/ვარიანტი 5.pdf",
    ),
    PastExam(
        2026,
        "english",
        "1",
        _F26 + "ინგლისური - პირველი ვარიანტი.pdf",
        _K26 + "უცხოური ენები/ინგლისური ენა (ვარიანტი I) შეფასების სქემა.pdf",
        _F26 + "ENG - V1.mp3",
    ),
    PastExam(
        2026,
        "english",
        "2",
        _F26 + "ინგლისური - მეორე ვარიანტი.pdf",
        _K26 + "უცხოური ენები/ინგლისურის ენა (ვარიანტი II) შეფასების სქემა.pdf",
        _F26 + "ENG- V2.mp3",
    ),
    PastExam(
        2026,
        "english",
        "3",
        _F26 + "ინგლისური - მესამე ვარიანტი.pdf",
        _K26 + "უცხოური ენები/ინგლისური ენა (ვარიანტი III) შეფასების სქემა.pdf",
        _F26 + "ENG - V3.mp3",
    ),
    PastExam(
        2026,
        "english",
        "4",
        _F26 + "ინგლისური - მეოთხე ვარიანტი.pdf",
        _K26 + "უცხოური ენები/ინგლისური ენა (ვარიანტი IV) შეფასების სქემა.pdf",
        _F26 + "ENG -V4.mp3",
    ),
    PastExam(
        2026,
        "english",
        "extra",
        _X26 + "ENG ABIT 2026 - დამატებითი.pdf",
        _K26 + "უცხოური ენები/ინგლისური ენა (ვარიანტი V) შეფასების სქემა.pdf",
        _X26 + "ENG ABIT 2026 - დამატებითი.mp3",
    ),
    PastExam(
        2026,
        "german",
        "main",
        _F26 + "გერმანული.pdf",
        _K26 + "უცხოური ენები/გერმანული ენა - შეფასების სქემა.pdf",
        _F26 + "GER ABIT 2026 .mp3",
    ),
    PastExam(
        2026,
        "french",
        "main",
        _F26 + "ფრანგული.pdf",
        _K26 + "უცხოური ენები/ფრანგული ენა შეფასების სქემა.pdf",
        _F26 + "FRA ABIT 2026.mp3",
    ),
    PastExam(
        2026,
        "russian",
        "main",
        _F26 + "რუსული.pdf",
        _K26 + "უცხოური ენები/რუსული ენა-შეფასების სქემა.pdf",
        _F26 + "RUS ABIT 2026.mp3",
    ),
    PastExam(
        2026,
        "math",
        "1",
        _T26 + "მათემატიკა/Version_1_2026.pdf",
        _K26 + "მათემატიკა/I ვარიანტი_შეფასების სქემა_2026.pdf",
    ),
    PastExam(
        2026,
        "math",
        "2",
        _T26 + "მათემატიკა/Version_2_2026.pdf",
        _K26 + "მათემატიკა/II ვარიანტი_შეფასების სქემა_2026.pdf",
    ),
    PastExam(
        2026,
        "history",
        "1",
        _T26 + "ისტორია/1 ვარიანტი.pdf",
        _K26 + "ისტორია/ისტორიის (ვარიანტი I) შეფასების  სქემა.pdf",
    ),
    PastExam(
        2026,
        "history",
        "2",
        _T26 + "ისტორია/2 ვარიანტი.pdf",
        _K26 + "ისტორია/ისტორიის (ვარიანტი II) შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "history",
        "3",
        _T26 + "ისტორია/3 ვარიანტი.pdf",
        _K26 + "ისტორია/ისტორიის (ვარიანტი III) შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "history",
        "extra",
        _X26 + "ისტორია - დამატებითი სესია.pdf",
        _K26 + "ისტორია/ისტორიის (ვარიანტი IV) შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "geography",
        "main",
        _T26 + "გეოგრაფია/ტესტი გეოგრაფიაში.pdf",
        _K26 + "გეოგრაფია/გეოგრაფიის შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "biology",
        "main",
        _T26 + "ბიოლოგია/ბიოლოგიის გამოცდაზე გამოყენებული ტესტი.pdf",
        _K26 + "ბიოლოგია/ბიოლოგიის ტესტის შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "chemistry",
        "main",
        _T26 + "ქიმია/Qimia_Abiturientebi.pdf",
        _K26 + "ქიმია/ქიმიის ტესტის შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "physics",
        "main",
        _T26 + "ფიზიკა/ფიზიკაა.pdf",
        _K26 + "ფიზიკა/ფიზიკის  ტესტის შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "literature",
        "main",
        _T26 + "ლიტერატურა/ტესტი ლიტერატურაში.pdf",
        _K26 + "ლიტერატურა/ლიტერატურის ტესტის შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "civics",
        "main",
        _T26 + "სამოქალაქო განათლება/CE_ABIT_2026.pdf",
        _K26 + "სამოქალაქო/სამოქალაქო განათლების შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "art",
        "main",
        _T26 + "ხელოვნება/სახვითი და გამოყენებითი ხელოვნება.pdf",
        _K26 + "ხელოვნება/სახვითი და გამოყენებითი ხელოვნების ტესტის შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "skills",
        "az",
        _T26 + "ზოგადი უნარები/2026-ზ.უნარები-აზერბაიჯ_მთლიანი (5).pdf",
        _K26 + "ზოგადი უნარები/ზოგადი უნარები (აზერბაიჯანულ ენაზე)  შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "skills",
        "hy",
        _T26 + "ზოგადი უნარები/2026-ზ.უნარები-სომხ_მთლიანი (2).pdf",
        _K26 + "ზოგადი უნარები/ზოგადი უნარები (სომხურ ენაზე) შეფასების სქემა.pdf",
    ),
    PastExam(
        2026,
        "ossetian",
        "main",
        _T26 + "ოსური ენის ტესტი - 2026.pdf",
        _K26 + "ოსური/ოსური ენის შეფასების სქემა.pdf",
    ),
    # ---- 2025 ----
    PastExam(
        2025,
        "georgian",
        "1",
        _T25 + "ვარიანტი 1.pdf",
        _T25 + "ქართული ენა და ლიტერატურა - შეფასების სქემა.pdf",
    ),
    PastExam(
        2025,
        "georgian",
        "2",
        _T25 + "ვარიანტი 2.pdf",
        _T25 + "ქართული ენა და ლიტერატურა - შეფასების სქემა.pdf",
    ),
    PastExam(
        2025,
        "georgian",
        "3",
        _T25 + "ვარიანტი 3.pdf",
        _T25 + "ქართული ენა და ლიტერატურა - შეფასების სქემა.pdf",
    ),
    PastExam(
        2025,
        "georgian",
        "4",
        _T25 + "ვარიანტი 4.pdf",
        _T25 + "ქართული ენა და ლიტერატურა - შეფასების სქემა.pdf",
    ),
    PastExam(
        2025,
        "georgian",
        "extra",
        _T25 + "ქართული ენა და ლიტერატურა - დამატებითი სესია.pdf",
        _T25 + "ქართული ენა და ლიტერატურა - შეფასების სქემა.pdf",
    ),
    PastExam(
        2025,
        "english",
        "1",
        _F25 + "ინგლისური ენა - ვარიანტი 1.pdf",
        _F25 + "ENG ABIT 2025 პასუხები.pdf",
        _F25 + "ENG ABIT 2025 V1.mp3",
    ),
    PastExam(
        2025,
        "english",
        "2",
        _F25 + "ინგლისური ენა - ვარიანტი 2.pdf",
        _F25 + "ENG ABIT 2025 პასუხები.pdf",
        _F25 + "ENG ABIT 2025 V2.mp3",
    ),
    PastExam(
        2025,
        "english",
        "3",
        _F25 + "ინგლისური ენა - ვარიანტი 3.pdf",
        _F25 + "ENG ABIT 2025 პასუხები.pdf",
        _F25 + "ENG ABIT 2025 V3.mp3",
    ),
    PastExam(
        2025,
        "english",
        "4",
        _F25 + "ინგლისური ენა - ვარიანტი 4.pdf",
        _F25 + "ENG ABIT 2025 პასუხები.pdf",
        _F25 + "ENG ABIT 2025 V4.mp3",
    ),
    PastExam(
        2025,
        "english",
        "extra",
        _F25 + "ინგლისური - დამატებითი სესია.pdf",
        _F25 + "ENG ABIT 2025 პასუხები.pdf",
        _F25 + "ENG ABIT 2025  დამატებითი სესია.mp3",
    ),
    PastExam(
        2025,
        "german",
        "main",
        _F25 + "გერმანული ენა.pdf",
        _F25 + "GER ABIT 2025  პასუხები.pdf",
        _F25 + "GER ABIT 2025.mp3",
    ),
    PastExam(
        2025,
        "french",
        "main",
        _F25 + "ფრანგული ენა.pdf",
        _F25 + "FRE Abit პასუხები.pdf",
        _F25 + "FRA ABIT 2025.mp3",
    ),
    PastExam(
        2025,
        "russian",
        "main",
        _F25 + "რუსული ენა.pdf",
        _F25 + "RUS ABIT პასუხები, 2025.pdf",
        _F25 + "RUS ABIT 2025.mp3",
    ),
    PastExam(
        2025,
        "math",
        "1",
        _T25 + "მათემატიკა/Version_1_2025.pdf",
        _T25 + "მათემატიკა/I ვარიანტი_შეფასების სქემა_2025.pdf",
    ),
    PastExam(
        2025,
        "math",
        "2",
        _T25 + "მათემატიკა/Version_2_2025.pdf",
        _T25 + "მათემატიკა/II ვარიანტი_შეფასების სქემა_2025.pdf",
    ),
    PastExam(
        2025,
        "math",
        "extra",
        _T25 + "მათემატიკა/მათემატიკა - დამატებითი სესია.pdf",
        _T25 + "მათემატიკა/დამატებითი სესია_შეფასების სქემა_2025 (1).pdf",
    ),
    PastExam(
        2025,
        "history",
        "1",
        _T25 + "ისტორია/ისტორია - I ვარიანტი.pdf",
        _T25 + "ისტორია/1-შეფასების სქემა -ისტორია.pdf",
    ),
    PastExam(
        2025,
        "history",
        "2",
        _T25 + "ისტორია/ისტორია - II ვარიანტი.pdf",
        _T25 + "ისტორია/2-შეფასების სქემა -ისტორია.pdf",
    ),
    PastExam(
        2025,
        "history",
        "3",
        _T25 + "ისტორია/ისტორია - III ვარიანტი.pdf",
        _T25 + "ისტორია/3-შეფასების სქემა -ისტორია.pdf",
    ),
    PastExam(
        2025,
        "history",
        "extra",
        _T25 + "ისტორია/ისტორია - დამატებითი სესია.pdf",
        _T25 + "ისტორია/დამატებითი ვარიანტი -ისტორია.pdf",
    ),
    PastExam(
        2025,
        "geography",
        "main",
        _T25 + "გეოგრაფია/გეოგრაფია - აბიტურიენტები.pdf",
        _T25 + "გეოგრაფია/გეოგრაფია - სწორი პასუხები.pdf",
    ),
    PastExam(
        2025,
        "biology",
        "main",
        _T25 + "ბიოლოგია/ტესტი ბიოლოგიაში.pdf",
        _T25 + "ბიოლოგია/ბიოლოგია - შეფასების სქემა.pdf",
    ),
    PastExam(
        2025,
        "chemistry",
        "main",
        _T25 + "ქიმია/ქიმია.pdf",
        _T25 + "ქიმია/ქიმია_შეფასების სქემა.pdf",
    ),
    PastExam(
        2025,
        "physics",
        "main",
        _T25 + "ფიზიკა/ფიზიკა.pdf",
        _T25 + "ფიზიკა/ფიზიკა - შეფასების სქემა.pdf",
    ),
    PastExam(
        2025,
        "literature",
        "main",
        _T25 + "ლიტერატურა/ლიტერატურა საგამოცდო ტესტი 2025.pdf",
        _T25 + "ლიტერატურა/ლიტერატურა -  შეფასების სქემა.pdf",
    ),
    PastExam(
        2025,
        "civics",
        "main",
        _T25 + "სამოქალაქო განათლება/სამოქალაქო განათლების ტესტი_2025.pdf",
        _T25 + "სამოქალაქო განათლება/შეფასების სქემა_სამოქალაქო განათლება.pdf",
    ),
    PastExam(
        2025,
        "art",
        "main",
        _T25 + "სახვითი და გამოყენებითი ხელოვნება/სახვითი და გამოყენებითი ხელოვნება.pdf",
        _T25 + "სახვითი და გამოყენებითი ხელოვნება/შეფასების-სქემა-ხელოვნება.pdf",
    ),
    PastExam(
        2025,
        "skills",
        "az",
        _T25 + "ზოგადი უნარები/ზოგადი უნარების ტესტი  2025 აზერბაიჯანულად.pdf",
        _T25 + "ზოგადი უნარები/ზოგადი უნარები აზერბაიჯანულად-2025-შეფასების სქემა (2).pdf",
    ),
    PastExam(
        2025,
        "skills",
        "hy",
        _T25 + "ზოგადი უნარები/ზოგადი უნარების ტესტი  2025 სომხურად.pdf",
        _T25 + "ზოგადი უნარები/ზოგადი უნარები სომხურად-2025-შეფასების სქემა (2).pdf",
    ),
    PastExam(
        2025,
        "ossetian",
        "main",
        _T25 + "ოსური ენის ტესტი.pdf",
        _T25 + "ოსური ენის ტესტის შეფასების სქემა.pdf",
    ),
)

_BY_ID = {exam.id: exam for exam in PAST_EXAMS}


def find_past_exam(exam_id: str) -> PastExam:
    exam = _BY_ID.get(exam_id)
    if exam is None:
        raise NotFoundError("Past exam not found.")
    return exam


def _download(url: str, *, max_bytes: int) -> bytes:
    """Fetch a file from naec.ge only (redirects elsewhere are refused), up to ``max_bytes``."""
    try:
        with (
            httpx.Client(timeout=DOWNLOAD_TIMEOUT_SECONDS, follow_redirects=False) as client,
            client.stream("GET", url) as response,
        ):
            if response.status_code != 200:
                raise ValidationError(
                    "naec.ge did not send the test. Try again later.",
                    details={"reason": "naec_unavailable"},
                )
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > max_bytes:
                    raise ValidationError(
                        "The test is too large to load.", details={"reason": "naec_too_large"}
                    )
                chunks.append(chunk)
            return b"".join(chunks)
    except httpx.HTTPError as exc:
        raise ValidationError(
            "naec.ge did not send the test. Try again later.",
            details={"reason": "naec_unavailable"},
        ) from exc


def import_past_exam(
    documents: DocumentService,
    user: User,
    *,
    exam_id: str,
    subject_id: uuid.UUID,
    title: str,
    max_bytes: int,
) -> Document:
    """Load a past test from naec.ge into the student's own subject, privately.

    ``title`` names the file (the page sends it in the student's language). The caller commits,
    and discards the stored file if the commit fails.
    """
    exam = find_past_exam(exam_id)
    documents.require_subject(user, subject_id)  # before downloading anything
    url = file_url(exam.test)
    if urlsplit(url).netloc != "naec.ge":  # pragma: no cover - the catalog only holds naec.ge
        raise ValidationError("Only tests from naec.ge can be loaded.")
    data = _download(url, max_bytes=max_bytes)
    name = " ".join(title.split())[:120] or f"National exam {exam.year}"
    return documents.upload_document(user, subject_id=subject_id, filename=f"{name}.pdf", data=data)
