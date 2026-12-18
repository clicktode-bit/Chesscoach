// The app's own icons. Big navigation icons are two-tone; small ones follow the text colour.

const COLOUR = {
  home: '<path d="M5 13v13a2 2 0 0 0 2 2h18a2 2 0 0 0 2-2V13L16 5z" fill="#c9b79a"/><path d="M13 28v-8a3 3 0 0 1 6 0v8z" fill="#6d4a2f"/><path d="M16 2.6 2.9 13.2c-.9.7-.4 2.2.8 2.2H6L16 7.6l10 7.8h2.3c1.2 0 1.7-1.5.8-2.2z" fill="#4c63a8"/>',
  report: '<rect x="3" y="14" width="8" height="15" rx="2" fill="#1f9d8b"/><rect x="12.5" y="8" width="8" height="21" rx="2" fill="#2bc2a8"/><rect x="22" y="3" width="8" height="26" rx="2" fill="#f5a21b"/><rect x="3" y="26" width="27" height="3" rx="1.5" fill="#000" opacity=".25"/>',
  today: '<rect x="3" y="6" width="26" height="23" rx="4" fill="#e9e6df"/><path d="M3 10a4 4 0 0 1 4-4h18a4 4 0 0 1 4 4v3H3z" fill="#e2554a"/><rect x="8" y="2.5" width="3.4" height="7" rx="1.7" fill="#8d8a83"/><rect x="20.6" y="2.5" width="3.4" height="7" rx="1.7" fill="#8d8a83"/><path d="m10 21 4 4 8-8.5" fill="none" stroke="#1ea672" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>',
  train: '<rect x="8" y="13.5" width="16" height="5" rx="1.5" fill="#9a9a9a"/><rect x="2" y="9" width="5" height="14" rx="2" fill="#b8432f"/><rect x="6" y="6" width="6" height="20" rx="2.5" fill="#e2603f"/><rect x="20" y="6" width="6" height="20" rx="2.5" fill="#e2603f"/><rect x="25" y="9" width="5" height="14" rx="2" fill="#b8432f"/>',
  tools: '<path d="M11.5 3a8.500 8.500 0 0 0-1 15.500V26a5.500 5.500 0 0 0 11 0v-7.500A8.500 8.500 0 0 0 20.500 3v7.500L16 13l-4.500-2.500z" fill="#25a08e"/><path d="M13 19h6v7a3 3 0 0 1-6 0z" fill="#167567"/><circle cx="16" cy="25.500" r="1.800" fill="#d5f3ee"/>',
  games: '<rect x="3" y="3" width="26" height="26" rx="5" fill="#d9c8a4"/><path d="M3 8a5 5 0 0 1 5-5h8v13H3zM16 16h13v8a5 5 0 0 1-5 5h-8z" fill="#8a6a45"/>',
  cards: '<rect x="4" y="7" width="17" height="22" rx="3" transform="rotate(-9 12 18)" fill="#7c5cc4"/><rect x="11" y="4" width="17" height="23" rx="3" transform="rotate(7 20 16)" fill="#f1eee8"/><path d="m16 12 8 8m0-8-8 8" transform="rotate(7 20 16)" stroke="#e2554a" stroke-width="3" stroke-linecap="round"/>',
  tactics: '<path d="M6 10h6.500a4 4 0 1 1 7 0H26v6.500a4 4 0 1 1 0 7V29h-6.500a4 4 0 1 0-7 0H6v-6a4 4 0 1 0 0-7z" fill="#f59e0b"/><path d="M6 27h6.200l-.2 2H6z" fill="#b86e00"/>',
  blunders: '<g transform="rotate(-38 16 17)"><rect x="9.500" y="9" width="13" height="20" rx="3" fill="#e2503f"/><rect x="9.500" y="15" width="13" height="4" fill="#a8301f"/><rect x="11.500" y="11" width="3" height="16" rx="1.500" fill="#ff8a76"/></g><path d="M23 9c1-3 3-4 6-3" fill="none" stroke="#a89f93" stroke-width="2" stroke-linecap="round"/><path d="m29 2 1 3 3 1-3 1-1 3-1-3-3-1 3-1z" fill="#fbbf24"/>',
  conversion: '<path d="m3 9 7 6 6-10 6 10 7-6-3 16H6z" fill="#fbbf24"/><rect x="6" y="23" width="20" height="5" rx="2" fill="#d18a07"/><circle cx="16" cy="19" r="2.600" fill="#e2503f"/>',
  defence: '<path d="M16 2.500 28 7v8c0 7.500-5 12.500-12 15C9 27.500 4 22.500 4 15V7z" fill="#4b76c9"/><path d="M16 5.800 25 9.200V15c0 5.600-3.600 9.600-9 11.800z" fill="#3a5ea8"/><path d="m10.500 15.500 4 4 7.500-8" fill="none" stroke="#f1ede2" stroke-width="3.400" stroke-linecap="round" stroke-linejoin="round"/>',
  endgames: '<path d="M7 3v26" stroke="#8a6a45" stroke-width="3.200" stroke-linecap="round"/><path d="M9 4h19v14H9z" fill="#f1ede2"/><path d="M9 4h6.300v4.700H9zM21.700 4H28v4.700h-6.300zM15.300 8.700h6.400v4.600h-6.400zM9 13.300h6.300V18H9zM21.700 13.300H28V18h-6.300z" fill="#3a3631"/>',
  clock: '<rect x="6" y="2.500" width="20" height="4" rx="2" fill="#b07a3c"/><rect x="6" y="25.500" width="20" height="4" rx="2" fill="#b07a3c"/><path d="M9 6.500h14c0 5-4 7-5 9.500 1 2.500 5 4.500 5 9.500H9c0-5 4-7 5-9.500-1-2.500-5-4.500-5-9.500z" fill="#cfe3ea"/><path d="M11.500 11h9c-1 2-3 3-4.500 5-1.500-2-3.500-3-4.500-5zM10.500 25.500c.5-3 3-4.500 5.500-5.500 2.500 1 5 2.500 5.500 5.500z" fill="#f5a21b"/>',
  openings: '<path d="M3 6c5-2 9-1 13 2v21c-4-3-8-4-13-2z" fill="#4b76c9"/><path d="M29 6c-5-2-9-1-13 2v21c4-3 8-4 13-2z" fill="#3a5ea8"/><path d="M6 9c3-.5 5 0 8 2v14c-3-1.500-5-2-8-1.500zM26 9c-3-.5-5 0-8 2v14c3-1.500 5-2 8-1.500z" fill="#f1ede2"/>',
  spar: '<path d="M10 27h15c0-9-1-18-10-21l-.5-3.500-3.500 4c-3 3-6 8-6.500 11.500 0 2 2.500 3.500 4.500 2.500 1.500-.8 3-2 6-2.500 0 4-5 5-5 9z" fill="#c9c4bb"/><circle cx="12.500" cy="11.500" r="1.400" fill="#3a3631"/><rect x="7" y="26" width="21" height="4" rx="1.500" fill="#e2603f"/>',
  analysis: '<circle cx="13.500" cy="13.500" r="10.500" fill="#3d4b63"/><path d="M13.500 6v15M6 13.500h15" stroke="#dfe0e8" stroke-width="0"/><path d="M13.500 7h6.500v6.500h-6.500zM7 13.500h6.500V20H7z" fill="#dfe0e8"/><circle cx="13.500" cy="13.500" r="10.500" fill="none" stroke="#9fb0cc" stroke-width="2.500"/><path d="m21.500 21.500 7 7" stroke="#f5a21b" stroke-width="5" stroke-linecap="round"/>',
  coach: '<path d="M4 8a5 5 0 0 1 5-5h14a5 5 0 0 1 5 5v10a5 5 0 0 1-5 5h-8l-8 6v-6a5 5 0 0 1-3-5z" fill="#3b9ae1"/><circle cx="10.500" cy="13" r="2.200" fill="#fff"/><circle cx="16" cy="13" r="2.200" fill="#fff"/><circle cx="21.500" cy="13" r="2.200" fill="#fff"/>',
  progress: '<rect x="3" y="3" width="26" height="26" rx="5" fill="#1f3d34"/><path d="m7 22 6-7 5 4 7-10" fill="none" stroke="#2bd39a" stroke-width="3.400" stroke-linecap="round" stroke-linejoin="round"/><path d="M19 8h7v7" fill="none" stroke="#2bd39a" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
  settings: '<path fill-rule="evenodd" fill="#a7adb8" d="M13.500 2h5l.8 3.800 2.300 1 3.300-2.200 3.500 3.500-2.200 3.300 1 2.300 3.800.8v5l-3.800.8-1 2.300 2.200 3.300-3.500 3.500-3.300-2.200-2.300 1-.8 3.800h-5l-.8-3.800-2.300-1-3.300 2.200-3.500-3.500 2.200-3.300-1-2.300L1 19.500v-5l3.800-.8 1-2.300-2.200-3.300 3.500-3.500 3.300 2.200 2.300-1zM16 11.500a5.500 5.500 0 1 0 0 11 5.500 5.500 0 0 0 0-11z"/>',
  drills: '<circle cx="16" cy="18" r="12" fill="#e9e6df"/><rect x="12.5" y="1.5" width="7" height="3.600" rx="1.500" fill="#f5a21b"/><rect x="14.500" y="4" width="3" height="3" fill="#f5a21b"/><circle cx="16" cy="18" r="12" fill="none" stroke="#2bc2a8" stroke-width="3"/><path d="M17.500 9.500 11 19h4.500l-1 7.500L21 17h-4.500z" fill="#f59e0b"/>',
  level: '<rect x="3" y="21" width="8" height="8" rx="2" fill="#1f9d8b"/><rect x="12" y="15" width="8" height="14" rx="2" fill="#2bc2a8"/><rect x="21" y="10" width="8" height="19" rx="2" fill="#7c5cc4"/><path d="m4 13 8-6 4 3 9-7" fill="none" stroke="#f5a21b" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/><path d="M19.500 2.500H26V9" fill="none" stroke="#f5a21b" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
  flame: '<path d="M17 2c1 6 9 9 9 18a10 10 0 0 1-20 0c0-4 2-7 4-8 0 3 1 4.500 3 5-1-6 1-12 4-15z" fill="currentColor"/><path d="M16 29a5 5 0 0 1-5-5c0-4 5-5 5-9 3 3 5 6 5 9a5 5 0 0 1-5 5z" fill="#fff" opacity=".45"/>',
};

// One-colour glyphs on a 24 grid, drawn with the current text colour.
const LINE = {
  chevron: '<path d="m9 5 7 7-7 7"/>', down: '<path d="m5 9 7 7 7-7"/>', left: '<path d="m15 5-7 7 7 7"/>',
  collapse: '<path d="m12 5-7 7 7 7M19 5l-7 7 7 7"/>', first: '<path d="m18 5-7 7 7 7M6 5v14"/>', last: '<path d="m6 5 7 7-7 7M18 5v14"/>',
  flip: '<path d="M8 20V5m0 0L4 9m4-4 4 4M16 4v15m0 0 4-4m-4 4-4-4"/>',
  reset: '<path d="M20 12a8 8 0 1 1-2.500-5.800M19 2v5h-5"/>',
  edit: '<path d="M4 20h4L19 9a2.800 2.800 0 0 0-4-4L4 16z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>', trash: '<path d="M4 7h16M9 7V4h6v3m-8 0 1 13h8l1-13"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2.500"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
  users: '<circle cx="9" cy="8" r="3.500"/><path d="M3 20c0-4 2.500-6 6-6s6 2 6 6M16 5a3.500 3.500 0 0 1 0 7M18 14c2 .8 3 3 3 6"/>',
  trophy: '<path d="M7 4h10v6a5 5 0 0 1-10 0zM7 6H4c0 3 1 5 3 5m10-5h3c0 3-1 5-3 5m-5 4v4m-4 1h8"/>',
  target: '<circle cx="12" cy="12" r="8.500"/><circle cx="12" cy="12" r="3"/>',
  bar: '<path d="M5 20v-7M12 20V4M19 20v-11"/>',
  half: '<circle cx="12" cy="12" r="8.500"/><path d="M12 3.500a8.500 8.500 0 0 1 0 17z" fill="currentColor"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.500 9.500a2.500 2.500 0 1 1 3.500 2.300c-.8.4-1 .9-1 1.700M12 17h.01"/>',
  search: '<circle cx="11" cy="11" r="6.500"/><path d="m20 20-4.200-4.200"/>',
  play: '<path d="m8 5 11 7-11 7z" fill="currentColor"/>',
};

function make(markup) {
  const t = document.createElement("template");
  t.innerHTML = markup;
  return t.content.firstChild;
}

export function icon(name, size = 28) {
  if (COLOUR[name]) return make(`<svg class="ic" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="${size}" height="${size}" aria-hidden="true">${COLOUR[name]}</svg>`);
  return make(`<svg class="ic line-ic" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="2.400" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${LINE[name] || ""}</svg>`);
}
