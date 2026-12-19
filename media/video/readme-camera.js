// The camera of the README's videos of real pages: it shows one captured frame at a time, framed
// on a place of it, and moves a pointer that clicks. Places are boxes in the page's CSS pixels,
// as capture.mjs writes them to captures/points.js. Each call adds to the paused timeline `tl`.
//
// The camera cuts from one framing to the next and never pans or zooms: an animated WebP keeps
// a frame that did not change for almost nothing, and a zoom changes every pixel of every frame
// it lasts, which made a twenty-second video near three megabytes.
(function () {
  const W = 1280;
  const H = 720;

  // The camera's offset that puts a place at the middle of the view at a scale, kept so that
  // the page always covers the view.
  function aim(place, scale) {
    const fx = place.x + place.w / 2;
    const fy = place.y + place.h / 2;
    const x = Math.min(0, Math.max(W - W * scale, W / 2 - fx * scale));
    const y = Math.min(0, Math.max(H - H * scale, H / 2 - fy * scale));
    return { x, y, scale };
  }

  window.camera = {
    // One frame shown from `at`, over the one before it, or taken away.
    show(tl, id, at) {
      tl.set(id, { opacity: 1 }, at);
    },
    hide(tl, id, at) {
      tl.set(id, { opacity: 0 }, at);
    },
    // A cut to a place at a scale, or to the whole page with no place.
    frame(tl, at, place, scale) {
      tl.set("#cam", place ? aim(place, scale) : { x: 0, y: 0, scale: 1 }, at);
    },
    // The pointer moved to a place's middle, or a point a share across it.
    point(tl, at, place, duration = 0.8, across = 0.5) {
      const x = place.x + place.w * across;
      const y = place.y + place.h / 2;
      tl.to("#pointer", { opacity: 1, duration: 0.2, ease: "none" }, at);
      tl.to("#pointer", { x, y, duration, ease: "power2.inOut" }, at);
    },
    pointerAt(tl, at, x, y) {
      tl.set("#pointer", { x, y }, at);
    },
    hidePointer(tl, at) {
      tl.to("#pointer", { opacity: 0, duration: 0.25, ease: "none" }, at);
    },
    // A click where the pointer is: a ring that opens and fades.
    click(tl, at) {
      tl.set("#ring", { x: 0, y: 0 }, at);
      tl.fromTo("#ring", { opacity: 0.95, scale: 0.4 }, { opacity: 0, scale: 1.3, duration: 0.5, ease: "power1.out" }, at);
      tl.fromTo("#pointer", { scale: 1 }, { scale: 0.85, duration: 0.08, yoyo: true, repeat: 1, ease: "none" }, at);
    },
    // A frame drawn around a place, held, then taken away.
    spot(tl, id, place, from, to, pad = 6) {
      tl.set(id, { left: place.x - pad, top: place.y - pad, width: place.w + 2 * pad, height: place.h + 2 * pad }, 0);
      tl.to(id, { opacity: 1, duration: 0.3, ease: "sine.inOut" }, from);
      tl.to(id, { opacity: 0, duration: 0.3, ease: "sine.inOut" }, to);
    },
    // Each caption fades in at its start and is held for its cue.
    captions(tl) {
      document.querySelectorAll(".cap").forEach((cap) => {
        tl.fromTo(cap, { opacity: 0 }, { opacity: 1, duration: 0.18, ease: "none" }, parseFloat(cap.dataset.start));
      });
    },
    // The loop's seam: fade in from the ground, and out to it.
    seam(tl, length) {
      tl.fromTo("#fader", { opacity: 1 }, { opacity: 0, duration: 0.6, ease: "sine.inOut" }, 0);
      tl.to("#fader", { opacity: 1, duration: 0.35, ease: "sine.inOut" }, length - 0.4);
    },
  };
})();
