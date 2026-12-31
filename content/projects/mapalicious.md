---
title: "mapalicious"
date: 2026-12-30
description: "Delightful maps, expediently."
---

**Status**: In progress. Feature complete, still tweaking.

The Pacific is a handy place to put the edges of a world map. What do you
do if your world doesn't have one?

mapalicious figures out which way to turn a globe before flattening it.
It comes as a Rust library, a command-line tool, and a WebGPU viewer.

- **Find the land.** Give it an equirectangular picture and it'll show you
  what it thinks is land. If it's unsure, it stops and lets you check its
  work. You can also give it a land mask or a height map and a sea level.
- **Turn the globe.** The default projection unfolds a tetrahedron into a
  rectangle. Things get stretched near the four tips, so the solver tries
  to put those out at sea while keeping the edges off land.
- **Draw the map.** Pick from seven projections, drag the globe around in
  your browser, or feed the CLI a NetCDF file. Save the orientation once
  and your rainfall map will line up with your terrain map.

Source: [github.com/Sohex/mapalicious](https://github.com/Sohex/mapalicious)
