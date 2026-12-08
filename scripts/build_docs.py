"""Write docs/architecture.html from the same template the app serves at /architecture.

    python -m scripts.build_docs
"""
import tempfile
from pathlib import Path

from app import create_app


def main():
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app({"DATABASE": str(Path(tmp) / "docs.db"), "DATA_DIR": tmp,
                          "TESTING": True})
        with app.test_request_context():
            from flask import render_template
            html = render_template("architecture.html", in_app=False)
    target = Path(__file__).resolve().parent.parent / "docs" / "architecture.html"
    target.write_text(html, encoding="utf-8")
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()
