"""The pixel laboratory: large paintings become real 64x64 sprites."""

import io
import random

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter

import app.main as server
from app import pixel_lab, portraits
from tests.test_portraits import image_answer

SKIN, HAIR, TUNIC, GOLD = (226, 178, 146), (62, 64, 74), (24, 32, 84), (232, 186, 60)


def painting(kind="PNG", background=(246, 8, 238), side=1024, tunic=TUNIC):
    """What a model gives back: soft edges, noise, a magenta that is not exact."""
    image = Image.new("RGB", (side, side), background)
    draw = ImageDraw.Draw(image)
    unit = side / 64
    box = lambda *c: [round(v * unit) for v in c]
    draw.rectangle(box(12, 44, 52, 64), fill=tunic)
    draw.rectangle(box(12, 44, 52, 46), fill=GOLD)
    draw.ellipse(box(18, 10, 46, 46), fill=SKIN)
    draw.pieslice(box(16, 6, 48, 40), 180, 360, fill=HAIR)
    image = image.filter(ImageFilter.GaussianBlur(3))
    noise = random.Random(1)
    for _ in range(20000):
        x, y = noise.randrange(side), noise.randrange(side)
        image.putpixel((x, y), tuple(max(0, min(255, v + noise.randint(-14, 14))) for v in image.getpixel((x, y))))
    out = io.BytesIO()
    image.save(out, kind)
    return out.getvalue()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    with TestClient(server.app) as c:
        yield c


def google(monkeypatch, answers):
    sent = []

    async def ask(body):
        sent.append(body)
        status, data = answers.pop(0)
        return httpx.Response(status, json=image_answer(data) if status == 200 else {})

    monkeypatch.setattr(portraits, "ask_google", ask)
    return sent


def sprite(client, version, size=64):
    answer = client.get(f"/api/pixel/nemo/{version}/sprite?misura={size}")
    assert answer.status_code == 200, answer.text
    return Image.open(io.BytesIO(answer.content))


def visible(image):
    return {p[:3] for p in image.get_flattened_data() if p[3]}


@pytest.mark.parametrize("kind", ["PNG", "JPEG"])
@pytest.mark.parametrize("size", [64, 96, 128])
def test_reduction_makes_real_pixel_art(tmp_path, kind, size):
    path = tmp_path / "face.png"
    path.write_bytes(painting(kind))
    image = pixel_lab.reduce(path, pixel_lab.palette_of(path), size)
    assert image.size == (size, size) and image.mode == "RGBA"
    pixels = list(image.get_flattened_data())
    assert {p[3] for p in pixels} == {0, 255}          # no soft edges
    assert 4 <= len(visible(image)) <= 24
    # No magenta left around the character.
    assert all(min(r, b) - g < 40 for r, g, b in visible(image))
    # The background is out, the character is in.
    assert image.getpixel((0, 0))[3] == 0 and image.getpixel((size // 2, size // 2))[3] == 255


def test_a_background_that_cannot_be_cut_is_refused(tmp_path):
    path = tmp_path / "face.png"
    path.write_bytes(painting(background=(234, 219, 192)))
    with pytest.raises(portraits.PortraitError, match="magenta"):
        pixel_lab.palette_of(path)


def test_three_variants_then_an_expression_from_the_base(client, monkeypatch):
    # The expression comes back with another blue: the palette of the base must win.
    sent = google(monkeypatch, [(200, painting()), (500, b""), (200, painting()),
                                (200, painting(tunic=(40, 90, 90)))])
    made = client.post("/api/pixel", json={"nome": "Nemo", "descrizione": "tunica blu notte", "varianti": 3}).json()
    # One failed: the other two, already paid for, are kept.
    assert len(made["versioni"]) == 2 and len(made["errori"]) == 1
    text = sent[0]["contents"][0]["parts"][0]["text"]
    assert "tunica blu notte" in text and text.endswith(pixel_lab.RULES)

    # No expression before the base is chosen.
    sad = {"nome": "Nemo", "espressione": "triste", "varianti": 1}
    assert client.post("/api/pixel", json=sad).status_code == 502
    first, second = made["versioni"]
    assert client.post(f"/api/pixel/nemo/{first}/base").status_code == 200

    version = client.post("/api/pixel", json=sad).json()["versioni"][0]
    parts = sent[-1]["contents"][0]["parts"]
    assert parts[1]["inline_data"]["mime_type"] == "image/png"   # the base goes with the request
    base_palette = set(pixel_lab.palette_of(pixel_lab.original("nemo", first)))
    assert visible(sprite(client, version)) <= base_palette
    # Another base later does not change the colours of an expression already made.
    before = sprite(client, version).tobytes()
    client.post(f"/api/pixel/nemo/{second}/base")
    assert sprite(client, version).tobytes() == before
    # An expression cannot be the base.
    assert client.post(f"/api/pixel/nemo/{version}/base").status_code == 422

    # The large original stays as it came.
    assert client.get(f"/api/pixel/nemo/{first}/originale").content == painting()


def test_only_known_names_and_sizes(client, monkeypatch):
    google(monkeypatch, [(200, painting())])
    version = client.post("/api/pixel", json={"nome": "Nemo", "descrizione": "x", "varianti": 1}).json()["versioni"][0]
    assert client.get(f"/api/pixel/nemo/{version}/sprite?misura=5000").status_code == 422
    assert client.get("/api/pixel/nemo/999/sprite").status_code == 422
    assert client.get("/api/pixel/nemo/*/originale").status_code == 404
    assert client.get(f"/api/pixel/..%2Fnemo/{version}/originale").status_code == 404
    assert client.get("/pixel").status_code == 200


def test_no_key_nothing_is_asked(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    answer = client.post("/api/pixel", json={"nome": "Nemo", "descrizione": "x"})
    assert answer.status_code == 502 and "GEMINI_API_KEY" in answer.json()["detail"]
    assert client.get("/api/pixel").json()["possibile"] is False
