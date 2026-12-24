// The postcard of a portrait as one picture: the portrait, the name, the title and
// the line under it, to keep among the photos or to send.
//
// The page cannot photograph itself, so the postcard is drawn again on a canvas. The
// colours and the letters are read from the card on the page: if the style of the
// shop changes, the picture changes with it.
"use strict";

async function drawPostcard(imageAddress, { name, title, line }, card) {
  const WIDTH = 1200, EDGE = 56, SPACE = WIDTH - EDGE * 2;
  const picture = new Image();
  picture.src = imageAddress;
  await Promise.all([picture.decode(), document.fonts.ready]);

  const canvas = document.createElement("canvas");
  let pen = canvas.getContext("2d");
  const look = getComputedStyle(card);
  const colour = look.color, paper = look.backgroundColor;
  const letters = (node, size, style = "") => {
    const css = getComputedStyle(node ?? card);
    return `${style || css.fontStyle} ${css.fontWeight} ${size}px ${css.fontFamily}`;
  };

  // A text on as many lines as it takes; a single endless word is made smaller.
  function wrap(text, font, size) {
    pen.font = font(size);
    const widest = Math.max(...text.split(" ").map((word) => pen.measureText(word).width));
    if (widest > SPACE) size = Math.floor(size * SPACE / widest);
    pen.font = font(size);
    const lines = [];
    for (const word of text.split(" ")) {
      const longer = lines.length ? `${lines.at(-1)} ${word}` : word;
      if (lines.length && pen.measureText(longer).width <= SPACE) lines[lines.length - 1] = longer;
      else lines.push(word);
    }
    return { lines, font: font(size), height: size * 1.25 };
  }
  const blocks = [
    [name, (size) => letters(card.querySelector("strong"), size), 84, 30],
    [title, (size) => letters(card.querySelector("span"), size), 56, 4],
    [line, (size) => letters(card.querySelector("span"), size, "italic"), 54, 22],
  ].filter(([text]) => text).map(([text, font, size, before]) => ({ ...wrap(text, font, size), before }));

  // The height depends on the words. Changing it clears the canvas and its settings.
  canvas.width = WIDTH;
  canvas.height = Math.ceil(EDGE + SPACE + blocks.reduce((sum, b) => sum + b.before + b.height * b.lines.length, 0) + EDGE);
  pen = canvas.getContext("2d");
  pen.fillStyle = paper;
  pen.fillRect(0, 0, canvas.width, canvas.height);

  // The portrait fills its square, as on the page: what is too long is cut evenly.
  const side = Math.min(picture.naturalWidth, picture.naturalHeight);
  pen.drawImage(picture, (picture.naturalWidth - side) / 2, (picture.naturalHeight - side) / 2, side, side,
    EDGE, EDGE, SPACE, SPACE);
  // A thin black line, or a golden frame where the style of the page has one.
  const gold = look.getPropertyValue("--cornice-cartolina").split(",").map((c) => c.trim()).filter(Boolean);
  const thick = gold.length ? 30 : 6;
  pen.strokeStyle = "#111";
  if (gold.length) {
    pen.strokeStyle = pen.createLinearGradient(EDGE, EDGE, EDGE + SPACE, EDGE + SPACE);
    gold.forEach((c, i) => pen.strokeStyle.addColorStop(i / (gold.length - 1), c));
  }
  pen.lineWidth = thick;
  pen.strokeRect(EDGE + thick / 2, EDGE + thick / 2, SPACE - thick, SPACE - thick);

  pen.fillStyle = colour;
  pen.textAlign = "center";
  pen.textBaseline = "middle";
  let y = EDGE + SPACE;
  for (const block of blocks) {
    y += block.before;
    pen.font = block.font;
    for (const text of block.lines) {
      pen.fillText(text, WIDTH / 2, y + block.height / 2);
      y += block.height;
    }
  }
  return new Promise((done, fail) => canvas.toBlob(
    (data) => (data ? done(data) : fail(new Error("Cartolina non riuscita"))), "image/jpeg", 0.93));
}
