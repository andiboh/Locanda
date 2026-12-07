// The dialogue box on the TV, like in a role playing video game.
//
// The scene fills the whole screen and the story appears in a box at the
// bottom: the portrait of who speaks on the left, their name on a tab, and
// the words. A long story does not scroll: it is cut into "pages" of a
// sentence or two, and the box turns the page by itself.
//
// - With the voice on, the box follows the voice: it shows the page the voice
//   is reading, and the words the voice has not reached yet stay dim.
// - Without the voice, every page stays on screen for the time it takes to
//   read it (about two and a half words a second), then the next one comes.
// - A tap on the box turns the page by hand. On the last page it reads the
//   story again from the start.
//
// The same box, with other clothes, is the "cinema" view: black bands above
// and below the scene and the words as subtitles. Only style.css changes.
//
// The diary of the classic view is still built underneath (comic.js): the box
// reads the same texts, so switching view during the game loses nothing.
//
// The box also knows how far the story has gone, so it drives the stage
// directions of the master (app/cues.py): the camera and the key moments
// (camera.js) start when the voice, or the page on screen, reaches them.

// makeDialogueBox(options) builds one box; the TV has two: the dialogue box of
// the game, and the opening, where the innkeeper tells the story before the
// characters (a bigger page, and his big portrait apart).
function makeDialogueBox(options = {}) {
  // About three lines on the TV. A sentence longer than this gets a page of its own.
  const PAGE_CHARS = options.pageChars || 220;
  const WORDS_PER_SECOND = 2.5;
  const MIN_PAGE_MS = 3500;
  // If the voice has not started after this long, the pages go on by time.
  const VOICE_WAIT_MS = 4000;

  let box = null, portraitSlot = null, nameTab = null, textEl = null, counter = null;
  let masterName = "Master";
  let reader = null;          // { isReading(text), progress(), read(text) }
  let story = null;           // what the box is showing, see show()
  let frame = null, timer = null;
  let onCue = () => {}, onCueEnd = () => {}, onStoryStart = () => {};

  // Pages ------------------------------------------------------------------

  // Cuts a text into sentences, each with where it starts in the text. A
  // sentence ends with . ! ? or … (and the closing quotes after it) followed by a space.
  function sentences(text, offset) {
    const found = [];
    const end = /[.!?…]+[»"”’)]*\s+/g;
    let from = 0, m;
    while ((m = end.exec(text)) !== null) {
      const piece = text.slice(from, m.index + m[0].length);
      if (piece.trim()) found.push({ text: piece.trim(), start: offset + from + (piece.length - piece.trimStart().length) });
      from = m.index + m[0].length;
    }
    const rest = text.slice(from);
    if (rest.trim()) found.push({ text: rest.trim(), start: offset + from + (rest.length - rest.trimStart().length) });
    return found;
  }

  // A sentence too long for one page is cut between two words.
  function cutLong(sentence) {
    if (sentence.text.length <= PAGE_CHARS * 1.4) return [sentence];
    const parts = [];
    let rest = sentence.text, start = sentence.start;
    while (rest.length > PAGE_CHARS * 1.4) {
      let at = rest.lastIndexOf(" ", PAGE_CHARS);
      if (at < PAGE_CHARS / 2) at = rest.indexOf(" ", PAGE_CHARS);
      if (at < 0) break;
      parts.push({ text: rest.slice(0, at), start });
      start += at + 1;
      rest = rest.slice(at + 1);
    }
    parts.push({ text: rest, start });
    return parts;
  }

  // The pages of a master's story. The same rule as the comic: a paragraph
  // "Name: «...»" is a character speaking, any other paragraph is narration.
  // A page never mixes two speakers.
  function paginate(text, host) {
    const pages = [];
    const paragraphs = /[^\n]+(?:\n(?!\s*\n)[^\n]*)*/g;
    let m;
    while ((m = paragraphs.exec(text)) !== null) {
      const paragraph = m[0];
      const line = paragraph.trim().match(Comic.LINE);
      const speaker = line ? line[1] : null;
      const body = line ? line[2] : paragraph;
      const bodyStart = line ? m.index + paragraph.indexOf(line[2]) : m.index;
      let page = null;
      for (const sentence of sentences(body, bodyStart).flatMap(cutLong)) {
        if (page && page.text.length + 1 + sentence.text.length <= PAGE_CHARS) {
          page.text += " " + sentence.text;
        } else {
          page = { speaker, host: !speaker && host, text: sentence.text, start: sentence.start };
          pages.push(page);
        }
      }
    }
    return pages;
  }

  // Stage directions ---------------------------------------------------------
  // reach: how far the story has gone, in characters of the text; a direction
  // starts once, when reach gets to it. passed: what is behind us; a key
  // moment ends when its paragraph is behind. With the voice the two are the
  // same point; with pages, reach is the end of the page on screen and passed
  // its start, so a key moment stays open while its paragraph is on screen.
  function checkCues(reach, passed = reach) {
    for (const cue of story.cues) {
      if (!cue.fired && cue.at <= reach) {
        cue.fired = true;
        onCue(cue, story.text);
      }
      if (cue.kind === "moment" && cue.fired && !cue.ended && cue.end < passed) {
        cue.ended = true;
        onCueEnd(cue);
      }
    }
  }

  // Without the voice the page on screen is "where the story is": everything
  // on it counts as reached.
  function pageEnd() {
    const next = story.pages[story.index + 1];
    return next ? next.start - 1 : story.text.length;
  }

  // When the story changes, a key moment still open closes.
  function endAll() {
    if (!story || !story.cues) return;
    for (const cue of story.cues) {
      if (cue.kind === "moment" && cue.fired && !cue.ended) { cue.ended = true; onCueEnd(cue); }
    }
  }

  // The directions of a story that got longer: the old ones keep their state.
  function mergeCues(old, fresh) {
    return (fresh || []).map((cue) => {
      const was = (old || []).find((c) => c.kind === cue.kind && c.at === cue.at);
      const merged = { ...cue, fired: Boolean(was && was.fired), ended: Boolean(was && was.ended) };
      // A key moment on screen whose paragraph got longer: its caption grows too.
      if (merged.kind === "moment" && merged.fired && !merged.ended && was && was.end !== cue.end) onCue(merged, story.text);
      return merged;
    });
  }

  // Drawing a page ---------------------------------------------------------

  function draw() {
    const page = story.pages[story.index];
    if (!page) return;
    const who = page.speaker || story.author || masterName;
    const isMaster = !page.speaker && !story.author;
    // The portrait changes only when the speaker does: no flicker between pages.
    const face = `${who}|${isMaster}|${page.host}`;
    if (portraitSlot && portraitSlot.dataset.face !== face) {
      portraitSlot.dataset.face = face;
      portraitSlot.replaceChildren(Comic.portrait(who, isMaster, page.host));
    }
    if (nameTab) nameTab.textContent = who;
    box.dataset.speaker = isMaster ? "master" : story.author ? "giocatore" : "png";
    // Every word remembers where it starts in the whole text, for the voice.
    let offset = page.start;
    const words = [];
    textEl.replaceChildren(...page.text.split(/(\s+)/).map((piece) => {
      const start = offset;
      offset += piece.length;
      if (!piece.trim()) return document.createTextNode(piece);
      const span = document.createElement("span");
      span.textContent = piece;
      words.push({ span, start });
      return span;
    }));
    story.words = words;
    if (counter) counter.textContent = story.pages.length > 1 ? `${story.index + 1} / ${story.pages.length}` : "";
    box.classList.toggle("ultima-pagina", story.index === story.pages.length - 1);
    if (!story.author && !reader.isReading(story.text)) checkCues(pageEnd(), page.start);
  }

  function goTo(index) {
    index = Math.max(0, Math.min(index, story.pages.length - 1));
    if (index === story.index && story.words) return;
    story.index = index;
    draw();
  }

  // Following the voice, or the clock ---------------------------------------

  function stop() {
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    frame = timer = null;
  }

  function revealAll() {
    (story.words || []).forEach((w) => w.span.classList.remove("da-leggere"));
  }

  function followVoice() {
    const done = reader.progress() * story.text.length;
    // The page the voice is in: the last one that starts before this point.
    let index = 0;
    story.pages.forEach((p, i) => { if (p.start <= done) index = i; });
    goTo(Math.max(index, story.index));
    // A few words ahead of the voice, so the eyes lead the ears a little.
    story.words.forEach((w) => w.span.classList.toggle("da-leggere", w.start > done + 25));
    checkCues(done);
  }

  function tick() {
    frame = null;
    if (!story || story.author) return;
    const reading = reader.isReading(story.text);
    if (reading) {
      story.started = true;
      if (reader.progress() >= 1) { goTo(story.pages.length - 1); revealAll(); checkCues(story.text.length, story.text.length + 1); return; }
      followVoice();
    } else if (story.started) {
      // The voice has finished: everything has been read.
      goTo(story.pages.length - 1);
      revealAll();
      checkCues(story.text.length, story.text.length + 1);
      return;
    } else if (performance.now() - story.shownAt > VOICE_WAIT_MS) {
      revealAll();
      return byTime();
    }
    frame = requestAnimationFrame(tick);
  }

  // Without the voice: each page for the time it takes to read it.
  function byTime() {
    clearTimeout(timer);
    if (!story || story.manual || story.index >= story.pages.length - 1) return;
    const words = story.pages[story.index].text.split(/\s+/).length;
    timer = setTimeout(() => {
      goTo(story.index + 1);
      byTime();
    }, Math.max(MIN_PAGE_MS, (words / WORDS_PER_SECOND) * 1000));
  }

  // Public -------------------------------------------------------------------

  // A master's story. If it is the same story getting longer (it arrives a few
  // sentences at a time, see app/story_stream.py), the box keeps its page.
  function showStory(text, options = {}) {
    if (!box || !text) return;
    const growing = story && !story.author && story.text && text.startsWith(story.text);
    if (growing && text === story.text) {
      // The same story again (the diary drawn again because a state arrived,
      // for example a painted picture): nothing to redraw. Redrawing rebuilt
      // the words without their "not read yet" dimming, and the whole page
      // flashed bright for a moment (bug of 7/12).
      story.cues = mergeCues(story.cues, options.cues);
      return;
    }
    if (growing) {
      story.text = text;
      story.cues = mergeCues(story.cues, options.cues);
      story.pages = paginate(text, Boolean(options.host));
      if (story.index >= story.pages.length) story.index = story.pages.length - 1;
      story.words = null;
      draw();
      // The words just rebuilt get their dimming back at once, not a frame later.
      if (story.started && reader.isReading(text)) followVoice();
      if (!frame) {
        // Already following the voice: frame is running. Otherwise go back to
        // the voice if it reads the longer text, or on with the clock.
        if (reader.isReading(text)) frame = requestAnimationFrame(tick);
        else if (!story.started || performance.now() - story.shownAt > VOICE_WAIT_MS) { revealAll(); byTime(); }
      }
      return;
    }
    stop();
    endAll();
    onStoryStart();
    story = { text, pages: paginate(text, Boolean(options.host)), index: 0, author: null,
      started: false, manual: false, shownAt: performance.now(), words: null,
      cues: mergeCues(null, options.cues) };
    if (!story.pages.length) return;
    draw();
    frame = requestAnimationFrame(tick);
  }

  // What a player wrote: their portrait and their words, until the master answers.
  function showAction(author, text) {
    if (!box || !text) return;
    // Already on screen (the diary was drawn again): leave it where it is.
    if (story && story.author === author && story.text === text) return;
    stop();
    endAll();
    onStoryStart();
    story = { cues: [], text, pages: sentences(text, 0).flatMap(cutLong).reduce((pages, s) => {
      const last = pages[pages.length - 1];
      if (last && last.text.length + 1 + s.text.length <= PAGE_CHARS) last.text += " " + s.text;
      else pages.push({ speaker: author, host: false, text: s.text, start: s.start });
      return pages;
    }, []), index: 0, author, started: false, manual: false, shownAt: performance.now(), words: null };
    if (!story.pages.length) return;
    draw();
    revealAll();
    byTime();
  }

  // A tap: the next page, or from the last page the story read again.
  function onTap() {
    if (!story) return;
    if (!story.author && reader.isReading(story.text)) return;
    if (story.index < story.pages.length - 1) {
      story.manual = true;
      clearTimeout(timer);
      goTo(story.index + 1);
      revealAll();
    } else if (!story.author) {
      stop();
      endAll();
      story.cues.forEach((c) => { c.fired = false; c.ended = false; });
      story.started = false;
      story.manual = false;
      story.shownAt = performance.now();
      goTo(0);
      reader.read(story.text);
      frame = requestAnimationFrame(tick);
    } else {
      goTo(0);
    }
  }

  return {
    // element: the box in tv.html. voice: how to ask the narrator what it is reading.
    // hooks.onCue(cue, text) and hooks.onCueEnd(cue): the stage directions.
    attach(element, voice, hooks = {}) {
      box = element;
      reader = voice;
      if (hooks.onCue) onCue = hooks.onCue;
      if (hooks.onCueEnd) onCueEnd = hooks.onCueEnd;
      // A new story or a player's action: the TV puts the camera back (tv.html).
      if (hooks.onStoryStart) onStoryStart = hooks.onStoryStart;
      portraitSlot = box.querySelector(".riquadro-ritratto");
      nameTab = box.querySelector(".riquadro-nome");
      textEl = box.querySelector(".riquadro-testo");
      counter = box.querySelector(".riquadro-conta");
      box.addEventListener("click", onTap);
    },
    update(stato) {
      if (stato.master_name) masterName = stato.master_name;
    },
    showStory,
    showAction,
    get empty() { return !story || !story.pages.length; },
    // On the last page: everything of the story is on screen, or has been.
    get atEnd() { return !story || story.index >= story.pages.length - 1; },
    paginate,
  };
}

const DialogueBox = makeDialogueBox();
