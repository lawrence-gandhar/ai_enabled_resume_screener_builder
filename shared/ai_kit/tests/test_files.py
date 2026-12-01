from ai_kit.errors import Rejected
from ai_kit.files import FileStore, check_pdf, clean_filename, upload_limit_mb
import pytest


def test_a_file_is_kept_under_its_id_until_deleted(tmp_path):
    store = FileStore(tmp_path / "new")
    store.save("abc", b"data")
    assert store.read("abc") == b"data" and (tmp_path / "new" / "abc.pdf").exists()
    store.delete("abc")
    store.delete("abc")
    assert not (tmp_path / "new" / "abc.pdf").exists()


@pytest.mark.parametrize(("name", "expected"), [
    ("../../etc/cv.pdf", "cv.pdf"), ("C:\\docs\\cv.pdf", "cv.pdf"), ("a\nb.pdf", "ab.pdf"), ("", "document.pdf")])
def test_names_are_made_safe(name, expected):
    assert clean_filename(name) == expected


def test_the_default_name_can_be_chosen():
    assert clean_filename("", default="resume.pdf") == "resume.pdf"


@pytest.mark.parametrize(("data", "code"), [(b"%PDF-" + b"x" * 1024 * 1024, "too_large"), (b"hello", "not_pdf")])
def test_only_pdfs_within_the_size_limit_pass(data, code):
    with pytest.raises(Rejected) as error:
        check_pdf(data, max_mb=1)
    assert error.value.code == code


@pytest.mark.parametrize(("per_file", "together"), [(1, 20), (10, 200), (50, 200), (100, 200)])
def test_one_upload_holds_at_most_200_mb(per_file, together):
    assert upload_limit_mb(per_file) == together
