// 12/13 examples to look at before deciding (보고 48). Off unless the address asks for them:
//   ?try=zoom    ② -> ③: the box with the photo grows into the 3D box (View Transitions, where the browser has it)
//   ?try=shadow  a soft shadow on the floor under the 3D (viewer.js `shadow`)
//   ?try=zoom,shadow  both
//   ?try=showcase  the first screen as a product page, after apple.com's (보고 49; Showcase.js, showcase.css).
//                  Only on the default look: with ?look=figma it stays off.
// Kept apart so that taking an example back out is: delete this file and the lines that import it.
const asked = new Set((new URLSearchParams(location.search).get('try') || '').split(',').map(s => s.trim()));

/** True when the address asks to try `name`. */
export const trying = name => asked.has(name);
/** The Figma look (index.html loads app-figma.css instead of app.css for ?look=figma). */
export const figmaLook = /[?&]look=figma(&|$)/.test(location.search);
