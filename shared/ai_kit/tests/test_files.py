import pytest

from ai_kit.files import FileStore, clean_filename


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
