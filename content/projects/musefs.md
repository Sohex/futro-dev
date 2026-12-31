---
title: "musefs"
date: 2026-12-27
description: "File go in, music come out."
---

**Status**: v2.0.0 released!

A read-only FUSE filesystem, written in Rust, that shows you a tagged and
organized view of your music library while the original files stay exactly as
they are. No copies, and it works with any player that can open a file.

- **Tag**: tags and art live in a SQLite database. Plugins for beets, Picard,
  and Lidarr write to it, and there's a Python library for building your own.
- **Serve**: each file is new metadata stitched onto the original audio as it's
  read. Folders come from a path template, so you can organize the same library
  however you like. Supports FLAC, MP3, M4A, Ogg, and WAV.
- **Verify**: if it detects a backing file has changed, musefs returns an error rather
  than the wrong bytes. That's backed by property tests, fuzzing, mutation
  testing, and end-to-end runs on real mounts.

Source: [github.com/Sohex/musefs](https://github.com/Sohex/musefs)\
Docs: [sohex.github.io/musefs](https://sohex.github.io/musefs/)\
Post: [musefs: tagging music without copying files](/posts/musefs/)
