import os
import re
import pdfplumber
from flask import Flask, request, jsonify, render_template
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {"pdf"}


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def is_section_header(line):
    stripped = line.strip()
    if not stripped:
        return False
    if (
        re.match(r"^(step|part|section|chapter|phase)\s+\d+", stripped, re.IGNORECASE)
        and not stripped.endswith((".", "!", "?"))
    ):
        return True
    if re.match(r"^\d+\.\s+[A-Z]", stripped):
        return True
    if re.match(r"^[A-Z][\.\)]\s+[A-Z]", stripped):
        return True
    if stripped.isupper() and 3 <= len(stripped) <= 80:
        return True
    if (
        len(stripped) <= 60
        and stripped[0].isupper()
        and not stripped.endswith((".", ",", ";", ":", "?", "!"))
        and re.match(r"^[A-Z][^a-z]{0,2}.*", stripped)
        and stripped.count(" ") <= 8
    ):
        words = stripped.split()
        if all(w[0].isupper() or not w[0].isalpha() for w in words if w):
            return True
    return False


def clean_line(line):
    line = line.strip()
    line = re.sub(r"^[\u2022\u2023\u25e6\u2043\-\*\+]\s+", "", line)
    return line


def sections_from_lines(raw_lines):
    if not raw_lines:
        return []

    sections = []
    current_title = "General"
    current_bullets = []
    buffer = ""

    def flush_buffer():
        nonlocal buffer
        if buffer.strip():
            current_bullets.append(clean_line(buffer))
        buffer = ""

    for line in raw_lines:
        stripped = line.strip()

        if not stripped:
            flush_buffer()
            continue

        if is_section_header(stripped):
            flush_buffer()
            if current_bullets:
                sections.append({"title": current_title, "bullets": current_bullets})
            current_title = stripped
            current_bullets = []
            buffer = ""
        else:
            starts_new_item = bool(
                re.match(r"^[\u2022\u2023\u25e6\u2043\-\*\+]\s", stripped)
                or re.match(r"^\d+[\.\)]\s", stripped)
            )
            is_short_item = (
                len(stripped) <= 60
                and not stripped.endswith(",")
                and not (buffer and buffer.rstrip()[-1:] in (",", ";"))
            )
            if starts_new_item or (buffer and is_short_item and len(buffer) <= 60):
                flush_buffer()
                buffer = stripped
            else:
                if buffer and buffer.rstrip()[-1] in ".!?":
                    flush_buffer()
                    buffer = stripped
                elif buffer:
                    buffer = buffer.rstrip() + " " + stripped
                else:
                    buffer = stripped

    flush_buffer()
    if current_bullets:
        sections.append({"title": current_title, "bullets": current_bullets})

    if not sections:
        all_bullets = [clean_line(l) for l in raw_lines if l.strip()]
        sections = [{"title": "Directions", "bullets": all_bullets}]

    return sections


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload():
    if "file" not in request.files:
        return jsonify({"error": "No file provided."}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No file selected."}), 400
    if not allowed_file(file.filename):
        return jsonify({"error": "Only PDF files are accepted."}), 400

    filename = secure_filename(file.filename)
    save_path = os.path.join(UPLOAD_FOLDER, filename)
    file.save(save_path)

    try:
        raw_lines = []
        with pdfplumber.open(save_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    raw_lines.extend(text.splitlines())
        sections = sections_from_lines(raw_lines)
    except Exception as e:
        os.remove(save_path)
        return jsonify({"error": f"Failed to process PDF: {str(e)}"}), 500

    os.remove(save_path)

    if not sections:
        return jsonify({"error": "No text could be extracted from this PDF."}), 422

    return jsonify({"sections": sections})


@app.route("/process-text", methods=["POST"])
def process_text():
    data = request.get_json(silent=True)
    if not data or not data.get("text", "").strip():
        return jsonify({"error": "No text provided."}), 400

    sections = sections_from_lines(data["text"].splitlines())
    return jsonify({"sections": sections})


if __name__ == "__main__":
    app.run(debug=True)
