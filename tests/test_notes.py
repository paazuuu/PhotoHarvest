from conftest import verdict
from snapharvest.notes import grounded, render


def note(**kw):
    return render(verdict(**kw), embed="a.jpg", source="a.jpg", captured_at="2025-01-01T00:00:00", sha256="x")


def test_wrapped_and_indented_code_is_grounded():
    ocr = "config\npython train.py\nconfig/a.py\n  def f():\n return 1"
    assert grounded("python train.py config/a.py", ocr)
    assert grounded("def f():\n    return 1", ocr)
    assert grounded("karpathy/nanoGPT", "Karpathy / nanoGPT")


def test_invented_content_is_flagged_but_kept():
    n = note(ocr_text="API で認証を実装する", code_snippets=["var api = new API();"],
             urls=["https://made.up"], repos=["a/b"])
    assert n.count("⚠️") == 3 and "var api = new API();" in n and "https://made.up" in n


def test_real_content_is_not_flagged():
    assert "⚠️" not in note(ocr_text="https://x.io a / b\nx = 1", code_snippets=["x = 1"],
                            urls=["https://x.io"], repos=["a/b"])
