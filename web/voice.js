// The coach who talks you through a game review: a face and a speech bubble, as on chess.com.
// "coach" is plain and neutral; "hikaru" is a fan-made streamer style for fun, not the real person.
import { h } from "./ui.js";
import { CHESSCOM_ART } from "./edition.js";

// Hikaru needs chess.com's coach picture, so a copy without chess.com's artwork has only the plain coach.
export const VOICES = [["coach", "Coach"], ["hikaru", "Hikaru"]].filter(([id]) => CHESSCOM_ART || id === "coach");
// Chess.com's Hikaru coach picture, packed into the app.
const HIKARU = "coach/hikaru.png";

const PLAIN = {
  brilliant: "is brilliant!", great: "is a great move.", best: "is the best move.", excellent: "is excellent.",
  good: "is good.", book: "is a book move.", inaccuracy: "is an inaccuracy.", miss: "misses a chance.",
  mistake: "is a mistake.", blunder: "is a blunder.",
};

// Your own moves.
const STREAMER = {
  brilliant: ["WHAT?! Chat, that's actually brilliant.", "Oh, this is so nice. You give it up and it just works.", "Chat, are you seeing this? That's insane."],
  great: ["Okay, okay, I see you. That's the move.", "Yeah, only move, and you found it. Great."],
  best: ["Obviously. This is just the move.", "Yeah, that's best. Very normal.", "Easy. Next move."],
  excellent: ["Totally fine. Very solid.", "Yeah, this is good, I like it."],
  good: ["It's okay. Not the best, but it's fine.", "Playable. I'd do something else, but whatever."],
  book: ["Theory. I've played this like a thousand times.", "Book. We know this, chat."],
  inaccuracy: ["Hmm. It's not terrible, but it's a bit weird.", "Chat, this is a little inaccurate."],
  miss: ["You just missed it! It was right there, chat.", "Bro, there was something here. Missed it."],
  mistake: ["No, no, no. This is just bad.", "Why would you play this? That's a mistake."],
  blunder: ["Oh no. Oh no no no. That's a blunder.", "And it's just hanging. Unbelievable, chat.", "Takes, takes, and it's over. Blunder."],
};

// Your opponent's moves.
const STREAMER_THEM = {
  brilliant: ["Wait, what? Okay, that's actually a nice move from them."],
  great: ["Hmm, they found it. Respect."],
  best: ["Yeah, they're playing well.", "Normal move from them."],
  excellent: ["Solid. They know what they're doing."],
  good: ["Fine move from them."],
  book: ["Still theory."],
  inaccuracy: ["Hmm, that's a little loose from them."],
  miss: ["They missed it! Lucky, chat."],
  mistake: ["They're cracking, chat."],
  blunder: ["And they just blunder! Thank you very much.", "They hang it. Free stuff, chat."],
};

const pick = (list, n) => list[Math.abs(n) % list.length];

// What the coach says first about a move.
export function says(voice, move, mine) {
  if (voice === "hikaru") return pick((mine ? STREAMER : STREAMER_THEM)[move.grade] || ["Hmm."], move.ply ?? 0);
  return `${move.san} ${PLAIN[move.grade] || "was played."}`;
}

export function opening(voice) {
  return voice === "hikaru" ? "Alright chat, let's look at this game." : "Here is how the game went.";
}

// The face and bubble. The rest of the explanation goes inside the bubble.
export function bubble(voice, line, ...rest) {
  return h("div.coach-say", face(voice), h("div.bubble", h("strong.say", line), ...rest));
}

export function face(voice, small = false) {
  return voice === "hikaru"
    ? h("img.coach-face.pic", { class: small ? "small" : "", src: HIKARU, alt: "Hikaru", title: "Coach Hikaru" })
    : h("span.coach-face", { class: small ? "small" : "", title: "Coach" }, "♞");
}

// The voice chosen in Settings, set by the app whenever the settings change.
let current = "coach";
export function setVoice(voice) {
  current = VOICES.some(([id]) => id === voice) ? voice : "coach";
}

const RIGHT = ["Yes! That's it, chat.", "There you go. Easy.", "That's the move. Obviously.", "Okay, okay, very nice."];
const WRONG = ["No, no, no. Look again.", "Hmm, that's not it, chat.", "Bro, there's something better here.", "Not this one. Think, chat."];
let turn = 0;

// A short reaction for solving or missing something in training. The plain coach lets the
// heading speak for itself, so it only shows up in the streamer voice.
export function react(right) {
  if (current !== "hikaru") return null;
  turn++;
  return quip(pick(right ? RIGHT : WRONG, turn));
}

// What the coach says about a move you tried on the board.
export function reactTo(grade) {
  if (current !== "hikaru" || !grade) return null;
  turn++;
  return quip(pick(STREAMER[grade] || ["Hmm."], turn));
}

function quip(line) {
  return h("div.quip", face("hikaru", true), h("span", line));
}

export const voiceNow = () => current;
