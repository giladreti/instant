"use strict";
// The icons, drawn for this page: one family, 20 by 20, lines of 1.5 with round ends (style.css, svg.i). An element with data-i="name" gets its icon here.
const ICONS={
 play:'<path d="M6.5 4.2v11.6a.7.7 0 0 0 1.1.6l8.6-5.8a.7.7 0 0 0 0-1.2L7.6 3.6a.7.7 0 0 0-1.1.6z" fill="currentColor" stroke="none"/>',
 pause:'<rect x="5" y="3.8" width="3.6" height="12.4" rx="1" fill="currentColor" stroke="none"/><rect x="11.4" y="3.8" width="3.6" height="12.4" rx="1" fill="currentColor" stroke="none"/>',
 prev:'<path d="M12.5 5 7.5 10l5 5"/><path d="M5 5v10"/>',
 next:'<path d="m7.5 5 5 5-5 5"/><path d="M15 5v10"/>',
 kprev:'<path d="m13 5.5 4 4.5-4 4.5L9 10z"/><path d="M6 6.5 2.8 10 6 13.5"/>',
 knext:'<path d="M7 5.5 11 10l-4 4.5L3 10z"/><path d="M14 6.5l3.2 3.5-3.2 3.5"/>',
 key:'<path d="M8.5 4.5 14 10l-5.5 5.5L3 10z"/><path d="M15.5 2.5v5M13 5h5"/>',
 look:'<circle cx="10" cy="10" r="6.8"/><path d="M3.2 10c0 1.5 3 2.7 6.8 2.7s6.8-1.2 6.8-2.7"/><path d="m8 10.8 2.2 1.9L8 14.7"/>',
 split:'<rect x="2.8" y="4.5" width="14.4" height="11" rx="1.8"/><path d="M10 2.5v15"/><path d="M5.2 12.5 10 7.7M5.2 9l2.6-2.6M8 14.5l2-2" stroke-width="1.1"/>',
 undo:'<path d="M7 4 3.5 7.5 7 11"/><path d="M4 7.5h7.5a4.5 4.5 0 0 1 0 9H8"/>',
 redo:'<path d="m13 4 3.5 3.5L13 11"/><path d="M16 7.5H8.5a4.5 4.5 0 0 0 0 9H12"/>',
 more:'<g fill="currentColor" stroke="none"><circle cx="4.5" cy="10" r="1.4"/><circle cx="10" cy="10" r="1.4"/><circle cx="15.5" cy="10" r="1.4"/></g>',
 info:'<circle cx="10" cy="10" r="7.2"/><path d="M10 9.2v4.3"/><circle cx="10" cy="6.5" r=".6" fill="currentColor"/>',
 help:'<circle cx="10" cy="10" r="7.2"/><path d="M7.9 8a2.1 2.1 0 1 1 3 1.9c-.7.4-.9.8-.9 1.6"/><circle cx="10" cy="13.9" r=".5" fill="currentColor"/>',
 cut:'<circle cx="5" cy="5.5" r="2.2"/><circle cx="5" cy="14.5" r="2.2"/><path d="M6.9 6.8 17 14M6.9 13.2 17 6"/>',
 cutin:'<path d="M6 4v12M6 4h3M6 16h3"/><path d="M17 10h-6m2.3-2.3L11 10l2.3 2.3"/>',
 cutout:'<path d="M14 4v12M14 4h-3M14 16h-3"/><path d="M3 10h6M6.7 7.7 9 10l-2.3 2.3"/>',
 plus:'<path d="M10 4v12M4 10h12"/>',
 trash:'<path d="M3.5 5.5h13M8 5.5V3.5h4v2M5.3 5.5l.7 11h8l.7-11M8.5 8.5v5M11.5 8.5v5"/>',
 star:'<path d="m10 2.8 2.2 4.6 5 .7-3.6 3.5.9 5-4.5-2.4-4.5 2.4.9-5L2.8 8.1l5-.7z"/>',
 sheet:'<rect x="3" y="3.5" width="14" height="13" rx="1.5"/><path d="M3 7.8h14M3 12.2h14M7.7 3.5v13M12.3 3.5v13"/>',
 search:'<circle cx="8.8" cy="8.8" r="5.3"/><path d="m12.8 12.8 4.2 4.2"/>',
 timeline:'<rect x="2.5" y="5" width="6" height="10" rx="1.3"/><rect x="11.5" y="5" width="6" height="10" rx="1.3"/><path d="M10 2.5v15"/>',
 view:'<circle cx="10" cy="10" r="7.2"/><path d="M2.8 10h14.4M10 2.8c-4 4-4 10.4 0 14.4M10 2.8c4 4 4 10.4 0 14.4"/>',
 objects:'<path d="M3 7V4.5A1.5 1.5 0 0 1 4.5 3H7M13 3h2.5A1.5 1.5 0 0 1 17 4.5V7M17 13v2.5a1.5 1.5 0 0 1-1.5 1.5H13M7 17H4.5A1.5 1.5 0 0 1 3 15.5V13"/><circle cx="10" cy="8.3" r="1.9"/><path d="M6.7 14c.3-2 1.6-3 3.3-3s3 1 3.3 3"/>',
 color:'<circle cx="10" cy="10" r="7.2"/><path d="M10 2.8v14.4a7.2 7.2 0 0 0 0-14.4z" fill="currentColor" stroke="none"/>',
 wave:'<path d="M3 8.5v3M6 6v8M9 3.5v13M12 7v6M15 5v10M17.8 9v2"/>',
 fix:'<path d="M3 6h7M14 6h3M3 14h3M10 14h7"/><circle cx="12" cy="6" r="2"/><circle cx="8" cy="14" r="2"/>',
 out:'<path d="M10 12.5V3.5M6.5 6.7 10 3.2l3.5 3.5"/><path d="M4 11v4.5A1.5 1.5 0 0 0 5.5 17h9a1.5 1.5 0 0 0 1.5-1.5V11"/>',
 close:'<path d="m5 5 10 10M15 5 5 15"/>',
 down:'<path d="m6 8 4 4 4-4"/>',
 left:'<path d="M12 4.5 6.5 10l5.5 5.5"/>',
 here:'<path d="M4 4v12"/><path d="M17 10H8m3-3-3 3 3 3"/>',
 wand:'<path d="m4 16 8.5-8.5M14 2.5v3M12.5 4h3M16.5 8v2.4M15.3 9.2h2.4M8 3v2M7 4h2"/>',
 person:'<circle cx="10" cy="6.5" r="3"/><path d="M4 16.5c.5-3.7 2.8-5.5 6-5.5s5.5 1.8 6 5.5"/>'};
for(const[k,w,h]of[["16:9",15,8.5],["4:3",13,10],["1:1",11,11],["3:4",10,13],["9:16",8.5,15]])ICONS[k]=`<rect x="${10-w/2}" y="${10-h/2}" width="${w}" height="${h}" rx="1.6"/>`;
const icon=name=>`<svg class="i" viewBox="0 0 20 20" aria-hidden="true">${ICONS[name]}</svg>`;
for(const e of document.querySelectorAll("[data-i]"))e.insertAdjacentHTML("afterbegin",icon(e.dataset.i));
// a button with an icon alone: its name is read out, and shown when the mouse rests on it
function iconButton(name,label,onclick,props={}){const b=document.createElement("button");Object.assign(b,{className:"ib",innerHTML:icon(name),title:label,onclick},props);b.setAttribute("aria-label",label);return b}
