---
title: "musefs: a filesystem to tag my music without modifying it"
date: 2026-12-30
draft: false
description: "I'm trapped in a nightmare of music formats and I can't get out."
---

You ever have a bunch of music you want to tag, but you need to keep the original files untouched and you don't want to make copies? (There are dozens of us, dozens!) That's why I built [musefs](https://github.com/Sohex/musefs).

This has been a problem for me for well over a decade since I'm perpetually storage poor - Parkinson's Law of Data in motion.

> Data expands to fill the space available for storage

Say you have some music, whether that's a fresh CD rip, a digital release, whatever, and you want to keep this copy intact for archival purposes (like for incremental backups). You also want to be able to easily search/make playlists with it by tag, but a raw rip doesn't have the tags and on most digital releases they're far from comprehensive. What are the options then?

The obvious one is just copy the file and tag the copy, ezpz. That works great, until you have thousands of albums (and if you're the kind of person for whom this is a concern they're probably large FLACs), at which point that's nontrivial in storage usage.

Okay, then what about a reflink copy on a copy-on-write filesystem? Unfortunately most tagging operations are not clean, in-place, block-bounded byte swaps. The most common operation is adding a tag, which is (generally)\* adding some chunk of data in the metadata at the front of the file. Doing that immediately forces the rest of the file down, breaking block boundaries across the board, and now you're just duplicating the file again.

\* I'm going to be saying "generally" or otherwise qualifying the things I say here a lot. That's because media formats are profoundly cursed and every generalization has more nuance and exceptions than anyone should ever have to care about.

So the obvious solutions are out. Let's then turn to what solutions the software ecosystem offers. A lot of media servers and music players address this directly. Roon does a great job of automatically sorting things for you, but only within Roon. And that's the same problem for the other, more manual options, too: they all solve this by writing to an internal DB or to a sidecar file. That's perfectly fine if you only ever use one media player, but if you want to use something different on your phone vs your computer? You're SoL.

In that case, what's left? There have been a few projects over the years in this space. The one that originally planted the seed in my head years ago was [beetFs](https://github.com/jbaiter/beetfs), which tries to solve this with a FUSE filesystem in Python. Unfortunately it doesn't scale to large libraries and it doesn't handle all the weirdness that actually exists in audio files in the real world.

There's also [freezetag](https://github.com/x1ppy/freezetag), which works by letting you save a little metadata file that preserves the state of the original file so you can revert back to that after making changes to it. It supports a read-only FUSE mount of your original files, which is definitely the less complicated inverse to musefs, but it only supports FLAC and MP3. More concerning to me is the failure mode: a problem with freezetag means I don't have my original files. This project takes the opposite approach, with musefs your original files are always available, completely untouched.

Given that nothing solved this to a degree that I was happy with, I departed down the rabbit hole of doing it myself. To start then, what are the invariants and the must-haves here?

- Can't alter the original files in any way.
- Has to scale to large libraries.
- Has to support heterogeneous collections.
- Can't lock you in to a single player.

With that framing, the scope of the project narrowed down considerably. I didn't need a front end, I didn't need it to manage a music collection the way that something like beets does, I just needed a piece of transparent middleware that would solve the problem. That's what fundamentally decided the design of musefs and shaped the approach that I would take with how it handles music.

## The Architecture

With our constraints in hand we can actually figure out what this thing should look like. What I came up with is this:

```diagram
 beets, Picard, Lidarr             Music
           |                         |
           | tags, art               | audio bytes
           v                         | (read-only)
    +--------------+                 |
    |  library.db  |                 |
    |   (SQLite)   |                 |
    +--------------+                 |
           |                         |
           v                         v
    +----------------------------------------+
    |                 musefs                 |
    |     new metadata + original audio      |
    +----------------------------------------+
                        | (read-only)
                        v
                    /mnt/music
          Album Artist/Album/Title.flac
```

Using a SQLite DB as the source of truth for tags makes it easy for external tag writers to interface and update tags without having to talk directly to a service, and also helps by providing strict boundaries for correctness and security guarantees. Since the project's inception, I've considered on and off adding functionality for writes to the FUSE mount to land as updated tags in the database. To date I've continued to settle on the side of "down that road lies only pain and suffering". So, for now at least, the materialized library is purely read-only. 

Under the hood what musefs does is decompose each format into its constituent elements. It divides files into their metadata (distinguishing tags and art) and their actual audio. The metadata is split as well because art blobs are comparatively large relative to everything else, so rather than keep them in memory it's preferable to stream them as needed. When a reader accesses a file on the virtual filesystem, this is what it's actually seeing:

```diagram
        |<---------- one read() --------->|
        |                                 |
 +-------------+-------------+--------------------+
 |  text tags  |  cover art  |  audio             |
 +-------------+-------------+--------------------+
        ^             ^                 ^
        |             |                 |
    generated     streamed         pread() from
    in memory    from SQLite     the original file
```

That keeps the runtime resource usage low while ensuring that every consumer gets the same view of the files and that they can access them like they would any normal music file on disk. Internally the breakdown is a little more complex:

```diagram
 ResolvedFile
 +-------------------------------+
 | track_id:        i64          |
 | content_version: i64          |
 | backing_path:    PathBuf      |
 | stamp:           BackingStamp |
 | layout:          RegionLayout |---+
 | ...                           |   |
 +-------------------------------+   |
                                     |
     +-------------------------------+
     v
 RegionLayout
 +-------------------------------+
 | total_len:       u64          |
 | header_len:      u64          |
 | segments:        Vec<Segment> |---+
 +-------------------------------+   |
                                     |
     +-------------------------------+
     v
 enum Segment                          bytes come from
 +-------------------------------+
 | Inline(Vec<u8>)               |---> memory
 +-------------------------------+
 | ArtImage    { art_id, len }   |--+
 | BinaryTag   { payload_id,     |  |
 |               len }           |  +-> SQLite
 | OggArtSlice { art_id, offset, |  |
 |               len, base64,    |  |
 |               art_total }     |--+
 +-------------------------------+
 | BackingAudio { offset, len }  |--+
 | OggAudio     { offset, len,   |  +-> original file
 |                seq_delta,     |  |
 |                serial }       |--+
 +-------------------------------+
```

If you only take one thing away from that diagram, let it be this: Ogg just has to be different about everything.

Which leads us to the real problem. No two music formats are alike and they all choose to handle things rather differently.

## The Cursed Children

This project currently supports basically five audio formats: FLAC, MP3, M4A, Ogg, and WAV. I say basically five because FLAC-in-Ogg is a *thing* and it is supported, but we're not going to talk about it here.

I won't get too into the weeds here, [the project documentation](https://sohex.github.io/musefs/formats/overview.html) has pages laying out all the nonsense if you're curious, but high level it breaks down like this:

- **FLAC:** Blessed. FLAC is a largely straightforward format that's easy to work with. Issues around it largely come from things people do to it out of spec, like putting ID3 tags where they don't belong. That does mean doing some slightly cursed things like running CRC-16 backwards to prevent accidentally truncating audio that looks like a trailing ID3v1 tag.

- **MP3:** Lightly cursed, but only because it's barely a music format. MP3 is very loose, it's essentially a collection of audio frames that people have spent years bolting whatever they want onto. Handled naively it's one of the worst formats to work with, but as long as you're aware of what you're getting into it's not *that* bad.

- **M4A:** Moderately cursed. This is a different flavor because it's internally consistent, there are just a lot of moving parts. Its problems are largely due to lineage: things in QuickTime that got carried forward, some of which iTunes handles very differently. A notable example of this is that older text data from QuickTime can be written in Mac OS Roman. Now most of you reading this just asked "what the hell is Mac OS Roman?" To the rest of you, I'm so sorry that you already know. It's an old text encoding format that's similar to ASCII, but not quite. If you've ever seen an album say "BeyoncŽ" instead of "Beyoncé", this is why.

- **WAV:** Also moderately cursed. This is the same camp as the problems with MP3 (both use ID3 tags and such). There's just more cruft to deal with, and considerations like the fact that it has a big-endian twin.

- **Ogg:** Profoundly cursed (in this use case). Ogg is actually a great container format. The problem is, that makes it inherently hostile to everything that musefs wants to do. Features that are normally great become highly problematic: every page is sequenced and checksummed, so change the metadata at the front and everything breaks; art is stored as base64 text, so you can't naively stream it. Which means handling it required thinking about horrors like **math**. Thankfully math acts as curse repellent because they too fear it. The per-page checksums Ogg uses are linear, which means the dark lord algebra can patch the header without reading the whole page. By padding the description of the art by up to two spaces we can align it to a base64 boundary letting us freely slice it.

## Byte Surgery

Typically the interface between a music player and a filesystem is straightforward: player asks for bytes, filesystem provides bytes. That works because they both have real bytes on a drive to deal with. We don't have that luxury, we have some bytes on disk that we're Frankensteining together with bytes from a database.

Let me illustrate the problem this way: say you're a surgeon and you're very good at what you do, but also a deeply literal person. You start your day with a list of operations and the patients receiving them, and you go around to each, marking where you'll be operating with a marker. Then when it's time to operate, you just follow your earlier markings. This works great right up until the day that someone swapped two patients on your roster and now little Jimmy is down a kidney and little Johnny has too many. That's a problem.

This is the other big source of complexity in musefs: ensuring that we actually know that the file we're splicing the audio from is the one we have the correct offsets for. The machinery here has several moving parts, but in summary we do a lot of tracking of timestamps (ctime, mtime), file size, and inodes. That way if anything ever doesn't line up, we can safely error rather than serving you little Jimmy's kidney. To that end we also build fingerprints of every song when it's scanned into the library. That lets us do a quick validation of the song when needed, just like a nurse checking a nameband at the hospital.


## Actually Using the Thing

Runtime is when the scaling concerns I brought up earlier really kick in. This has several facets: ingesting large libraries, responsive playback, serving multiple readers simultaneously, and so on. There's no magic bullet here that musefs relies on, but rather a lot of smaller, carefully chosen implementation details to keep everything performant. Most of them come from looking for the laziest options and avoiding having to do work in the first place. Some examples:

- **Ingestion:** Naively this would be reading the full file and writing the results to the DB. On a test library of 1,000 FLACs that took about 6 minutes. Instead we just read what we actually need to find the audio (which varies because not all formats keep metadata at the front and some put it at both ends, cursed, cursed I tell you) and probe the audio files using parallel readers. Then those results are batched and sent to a single writer to commit. That approach brought the scan time on the test library down to under 20 seconds.

- **Playback:** FUSE likes to ask for small chunks of data at a time, which is fine on a local drive, but in a lot of cases music is being served via NFS, so musefs notices sequential reads and fetches progressively bigger pieces ahead of time. On a test NFS mount with 200 ms of latency, that brought the throughput from 1.2 MB/s to 7.4 MB/s.

- **Multiple Readers:** A lot of media servers do background crawls even while you're playing something. So we try to prioritize the playback, while also giving turns to the crawler, by favoring reads over lookups and listings. I've been meaning to read up more on queueing theory, and this is something I'll be taking another pass at when I do.

- **Retagging:** musefs mounts are materialized in a file tree based on the template you provide at mount time and that lets you organize the view on the mount point however you want (e.g. albumartist/album/title). A DJ could for example organize everything by BPM. But what happens when you change one of those tags? The naive approach would be to rebuild the whole tree, but that's slow, especially as libraries scale up and when you have multiple tag writes landing. So instead we figure out what part of the tree is changing and then only rebuild those parts. At 20,000 tracks that dropped refresh times from 173 ms to 1 ms, and it no longer scales with library size.

## So Many Moving Parts

There's a lot going on here, and the more domains any given part crosses, the more possible points of failure it opens up. The upside for this project is that from a bird's-eye view everything simplifies down dramatically: file go in, music come out. That forms the bedrock of the testing infrastructure that the project uses, which breaks down roughly like this:

- **Unit Tests:** Does this function actually do what it's supposed to be doing?
- **Mutation Tests:** Do the unit tests actually check what they say they're checking?
- **Proptests:** If we make up a bunch of plausible input, does it come out looking right?
- **Fuzzing:** "Random bullshit go!" to find edge cases we didn't reason about yet.
- **ASAN/TSAN:** Are we handling memory and threads safely?
- **E2E Tests:** If file go in, do music come out?
- **Integration Tests:** What happens when beets actually tags things against the database?

We also do testing against external tools: if I play a song through musefs, does the audio come out byte-identical? If we check the files with other tools, do they validate? If we mangle the files and check them with other tools, do they **fail** to validate? The whole testing setup is built on the premise that nothing in audio is trustworthy. There's so much jank in the ecosystem that most players have a gratuitous amount of forgiveness toward the files that they'll play. That being the case, confident test results require pushing at everything until it breaks, including the testing setup itself.

By taking a defense-in-depth approach to testing, where each layer has supporting validation above and below, we can have a much higher degree of assurance that we're doing the correct things and, perhaps more importantly, that we know when we aren't. That couples with a foundational design that stays true to the invariants I opened this article with. musefs literally has no mechanism by which it can write to anything other than its own database, and even that's not available on the serve path. The whole project takes the constraint of never touching the files on disk and runs with that to its (in my opinion) logical conclusion.

## The Ecosystem

This project is just one small part of the broader environment of music software, and it tries to be mindful of that. It knows what it's about and for everything else the repo also ships with plugins for beets, Picard, and Lidarr, each validated by actually running music through them. The common Python library also provides a solid starting point for anyone else interested in building their own plugins for whatever media management solutions they employ.

## State of the Project

I'm posting this having just released [v2.0.0](https://github.com/Sohex/musefs/releases). I've been putting it through the wringer looking for edge cases around different backing filesystems, different use cases, the weird stuff that shows up in actual libraries, and all the failure modes I can think of. I hope you'll check it out if it sounds like it'd be useful to you, and please do let me know if you run into any issues, be those bugs or just bad ergonomics.

(I'm still out of disk space).
